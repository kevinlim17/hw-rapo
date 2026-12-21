"""Shared pieces of the NSGA2_REPORT.md section writers (experiments/n*/report.py): splicing one gate's section into
the report, and the family-mean / reach / failure tables of Gates 2 and 3. Numbers only, no verdicts."""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

HEAD = """# NSGA-II 적용 gate 보고서

측정 환경은 Vitis HLS 2024.2, xc7a100tcsg324-1, 10 ns, Vitis 번들 LLVM 7 `opt`이다. 설계는 `nsga2.seed.yaml`(v1.1.0)을 따르고,
환경, 측정 규칙과 HVR 정의는 `transfer.seed.yaml`(v1.4.0)과 같다. 이 문서는 비교 수치만 보고하고 합격 여부를 판정하지 않는다.
네 gate 모두 기존 결과를 본 뒤에 설계했다. csynth만 잰 커널의 latency는 실측이 아니라 최악 추정치이다.
"""
MARK = re.compile(r"<!-- gate(\d+):begin -->")
SCOPES = (("hlsyn", "HLSyn"), ("template", "템플릿"), ("all", "전체"))
NS = ("20", "50", "100", "200", "final")
N_LABEL = {"20": "20", "50": "50", "100": "100", "200": "200", "final": "최종"}
METRICS = (("hvr", "주 지표(참조점 1.1 x baseline)"), ("hvr_worst_ref", "보조 지표(참조점 = 분모 집합의 최악값 x 1.1)"))


def begin(g):
    return f"<!-- gate{g}:begin -->"


def end(g):
    return f"<!-- gate{g}:end -->"


def splice(txt: str, gate: int, section: str) -> str:
    """Replace gate `gate`'s section (markers included in `section`); if missing, insert it before the first section of
    a later gate, else append it. Other sections are kept byte for byte."""
    b, e = begin(gate), end(gate)
    if b in txt:
        a, rest = txt.split(b, 1)
        return a + section + rest.split(e, 1)[1]
    later = [(m.start(), int(m.group(1))) for m in MARK.finditer(txt) if int(m.group(1)) > gate]
    if later:
        pos = min(later)[0]
        return txt[:pos] + section + "\n\n" + txt[pos:]
    return txt.rstrip() + "\n\n" + section + "\n"


def write_section(path: Path, gate: int, section: str) -> Path:
    path = Path(path)
    txt = path.read_text() if path.exists() else HEAD
    path.write_text(splice(txt, gate, section))
    return path


# ------------------------------------------------------------------ formatting
def f3(v):
    return "—" if v is None else f"{v:.3f}"


def reach_str(v):
    return "미도달" if v == "not reached" else str(v)


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "| " + " | ".join("---" for _ in head) + " |"]
    out += ["| " + " | ".join(map(str, r)) + " |" for r in rows]
    return "\n".join(out)


def summary_index(d):
    return {(r["metric"], r["n"], r["method"]): r for r in d["summary"]}


def mark(cell: dict, symbols: dict) -> str:
    """τ marks of one summary cell: the symbol of every comparison whose difference is below τ."""
    return "".join(s for other, s in symbols.items() if cell.get(f"minus_{other}", {}).get("below_tau"))


def legend(symbols: dict, names: dict, tau) -> str:
    return ("τ 표시: " + ", ".join(f"`{s}` = {names[o]}와의 차이가 τ({tau}) 미만" for o, s in symbols.items())
            + ". τ는 측정값의 상대 잡음(G-noise `tau_rel`)이라 HVR 차이에 쓰는 것은 근사다.")


def mean_table(d, metric, scope, methods, names, symbols):
    """Rows = methods (+ v1.4.0 cache), columns = evaluation counts; family means then their mean (n kernels)."""
    idx = summary_index(d)
    rows = []
    for m in [*methods, "cache"]:
        r = []
        for n in NS:
            c = idx.get((metric, n, m))
            if c is None or c[scope]["mean"] is None:
                r.append("—")
                continue
            mk = mark(c[scope], symbols.get(m, {}))
            r.append(f3(c[scope]["mean"]) + (f" {mk}" if mk else ""))
        nk = idx[(metric, "final", m)][scope]["n_kernels"]
        rows.append([names[m] + ("" if m != "cache" else " (평가 수와 무관)"), *r, nk])
    return table(["방법", *(N_LABEL[n] for n in NS), "커널 수"], rows)


def family_table(d, metric, n, methods, names):
    idx = summary_index(d)
    fams = sorted(idx[(metric, n, "cache")]["family"])
    rows = [[f, *(f3(idx[(metric, n, m)]["family"].get(f)) for m in [*methods, "cache"])] for f in fams]
    return table(["계열", *(names[m] for m in [*methods, "cache"])], rows)


def reach_table(d, methods, names, metrics=METRICS):
    rows = []
    for metric, mname in metrics:
        for m in methods:
            cells = []
            for s, _ in SCOPES:
                r = next(x for x in d["reach"] if (x["method"], x["metric"], x["scope"]) == (m, metric, s))
                mean = r["mean_evals_when_reached"]
                cells.append(f"{r['reached']}/{r['n_kernels']}" + (f" ({mean:.1f})" if mean is not None else ""))
            rows.append([mname.split("(")[0], names[m], *cells])
    return table(["지표", "방법", *(f"{lab}: 도달 커널 (도달한 커널의 평균 평가 수)" for _, lab in SCOPES)], rows)


def failure_table(d, methods, names):
    tot = {m: {s: Counter() for s, _ in SCOPES} for m in methods}
    for k, kk in d["kernels"].items():
        for m in methods:
            for st, c in kk["methods"][m]["failures"].items():
                tot[m][kk["suite"]][st] += c
                tot[m]["all"][st] += c
    sts = sorted({st for m in methods for s, _ in SCOPES for st in tot[m][s]})
    if not sts:
        return "실패한 평가가 없다."
    ev = {m: {s: sum(kk["methods"][m]["n_evals"] for kk in d["kernels"].values() if s in ("all", kk["suite"]))
              for s, _ in SCOPES} for m in methods}
    rows = [[names[m], lab, ev[m][s], *(tot[m][s].get(st, 0) for st in sts), sum(tot[m][s].values())]
            for m in methods for s, lab in SCOPES]
    return table(["방법", "범위", "평가 수", *sts, "실패 합"], rows)


def kernel_table(d, metric, methods, names, short):
    head = ["커널", "계열", "측정", "분모", "baseline", "캐시"]
    for m in methods:
        head += [f"{short[m]} {N_LABEL[n]}" for n in NS] + [f"{short[m]} 도달", f"{short[m]} 실패"]
    rows = []
    for k in sorted(d["kernels"], key=lambda k: (d["kernels"][k]["suite"], k)):
        kk = d["kernels"][k]
        r = [f"`{k}`", kk["family"], kk["mode"], kk["n_denominator"], f3(kk["baseline_hvr"][metric]), f3(kk["cache"][metric])]
        for m in methods:
            md = kk["methods"][m]
            r += [f3(md["final"][metric] if n == "final" else md[metric][n]) for n in NS]
            r += [reach_str(md["reach"][metric]), sum(md["failures"].values())]
        rows.append(r)
    return table(head, rows)


def kernel_tau_marks(d, metric, pairs, n="final"):
    """Per-kernel differences below τ at `n`: list of 'kernel: a-b' strings."""
    out = []
    for k in sorted(d["kernels"]):
        dd = d["kernels"][k]["diff"][f"{metric}@{n}"]
        hits = [p for p in pairs if p in dd and dd[p]["below_tau"]]
        if hits:
            out.append(f"`{k}` ({', '.join(hits)})")
    return out
