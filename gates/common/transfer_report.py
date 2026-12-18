"""results/TRANSFER_REPORT.md from the transfer result JSONs (Seed AC 1). Missing experiments are marked as not run.

python3 -m common.transfer_report [--results DIR]
An experiment's section = tables from its JSON + the hand-written common/report_notes/<experiment>.md.
"""
import argparse
import json
from pathlib import Path

NOTES = Path(__file__).resolve().parent / "report_notes"
EXPS = [("hlsyn_internal", "HLSyn 내부 전이", "transfer_hlsyn_internal.json"),
        ("e3_templates", "템플릿 32커널 전이 (E3)", "transfer_e3.json"),
        ("cross", "템플릿에서 HLSyn으로의 교차 전이", "transfer_cross.json")]
ORDER = [("baseline", None, "기본 Vitis (baseline)"), ("random_pick", None, "무작위 선택"),
         ("cache_global", "mean", "특징 없는 공통 캐시 (k=1), 평균 정렬"),
         ("random_cluster", "mean", "무작위 군집 캐시, 평균 정렬"),
         ("cache_hw", "nearest", "HW 특징, 최근접 정렬"),
         ("control_shuffled_hw", "nearest", "대조: 섞은 HW 특징, 최근접 정렬"),
         ("cache_hw", "mean", "HW 특징, 평균 정렬"),
         ("control_shuffled_hw", "mean", "대조: 섞은 HW 특징, 평균 정렬"),
         ("cache_hw_nobw", "nearest", "HW 특징(비트폭 제외), 최근접 정렬"),
         ("cache_hw_nobw", "mean", "HW 특징(비트폭 제외), 평균 정렬"),
         ("cache_ir_opcode", "nearest", "IR opcode, 최근접 정렬"), ("cache_ir_opcode", "mean", "IR opcode, 평균 정렬"),
         ("cache_struct_lite", "nearest", "struct_lite, 최근접 정렬"), ("cache_struct_lite", "mean", "struct_lite, 평균 정렬")]
METRIC = {"hvr": "주 지표 (참조점 1.1 x baseline)", "hvr_worst_ref": "보조 지표 (참조점 = 분모 집합 최악값 x 1.1)"}


def cell(v, rng):
    if v is None:
        return "N/A"
    return f"{v['mean']:.3f}" + (f" ({v['min']:.3f}~{v['max']:.3f})" if rng else "")


def table(head, rows):
    return "\n".join("| " + " | ".join(r) + " |" for r in [head, ["---"] * len(head), *rows]) + "\n"


def section(d):
    S = {(s["method"], s["rank"], s["metric"], s["b"]): s for s in d["summary"]}
    B = d["settings"]["budgets"]
    K = d["kernels"]
    used = {k: v for k, v in K.items() if v["baseline_hvr"] is not None}
    none = sorted(k for k, v in used.items() if v["baseline_hvr"] > d["settings"]["headroom"])
    fams = sorted({v["family"] for v in used.values()})
    live = sorted({v["family"] for k, v in used.items() if k not in none})
    est = sorted(k for k, v in K.items() if v["mode"] == "csynth")
    fail = {}
    for v in K.values():
        for c, n in v["failures"].items():
            fail[c] = fail.get(c, 0) + n
    o = [f"- 커널 {len(used)}개, 계열 {len(fams)}개. 개선 여지가 없는 커널(baseline HVR > {d['settings']['headroom']}) "
         f"{len(none)}개: {', '.join(none) or '없음'}\n",
         f"- \"여지 있는 커널\" 평균에 쓴 계열 {len(live)}개: {', '.join(live)}\n",
         f"- latency가 csynth 추정치인 커널 {len(est)}개: {', '.join(est) or '없음'}. 나머지는 cosim 실측 최댓값이다.\n",
         f"- 실패한 조건: {', '.join(f'{c} {n}건' for c, n in sorted(fail.items())) or '없음'}. 커널별: "
         + ("; ".join(f"{k} {v['failures']}" for k, v in K.items() if v["failures"]) or "없음") + "\n",
         f"- baseline이 실패해 뺀 커널: {', '.join(k for k in K if k not in used) or '없음'}\n"]
    short = {}
    for r in d["rows"]:
        if r["method"] != "baseline" and len(r["picks"]) < max(B):
            m = short.setdefault((r["method"], r["rank"]), [0, 0])
            m[0] += 1
    tot = {}
    for r in d["rows"]:
        tot[r["method"], r["rank"]] = tot.get((r["method"], r["rank"]), 0) + 1
    lab = {(m, k): n for m, k, n in ORDER}
    o.append(f"- 캐시의 조건이 {max(B)}개보다 적어 있는 만큼만 제안한 평가: "
             + (", ".join(f"{lab[k]} {v[0]}/{tot[k]}" for k, v in short.items()) or "없음") + "\n")
    rows_of = [(m, k, n) for m, k, n in ORDER if (m, k, "hvr", B[0]) in S]
    for met, title in METRIC.items():
        o.append(f"\n### {title}: 계열 평균\n\n무작위 방법과 대조 실행은 평균 (최소~최대)이다.\n\n")
        head = ["방법", *[f"전체, b={b}" for b in B], *[f"여지 있는 커널, b={b}" for b in B]]
        o.append(table(head, [[n, *[cell(S[m, k, met, b][sc], S[m, k, met, b]["repeats"] > 1)
                                    for sc in ("overall", "overall_room") for b in B]] for m, k, n in rows_of]))
    if "summary_distinct" in d:
        S2 = {(s["method"], s["rank"], s["metric"], s["b"]): s for s in d["summary_distinct"]}
        for met, title in METRIC.items():
            o.append(f"\n### 보조 표: 결과가 같은 조건을 합친 캐시, {title}\n\n")
            o.append(table(head, [[n, *[cell(S2[m, k, met, b][sc], S2[m, k, met, b]["repeats"] > 1)
                                        for sc in ("overall", "overall_room") for b in B]] for m, k, n in rows_of]))
    for met, title in METRIC.items():
        for sc, st in (("family", "전체 커널"), ("family_room", "여지 있는 커널만")):
            for b in B:
                o.append(f"\n#### 계열별 값: {title}, {st}, b={b}\n\n")
                o.append(table(["방법", *fams], [[n, *[cell(S[m, k, met, b][sc].get(f), S[m, k, met, b]["repeats"] > 1)
                                                     for f in fams]] for m, k, n in rows_of]))
    if "order_vs_set" in d:
        o.append(order_vs_set(d["order_vs_set"], B, fams, none))
    return "".join(o)


def order_vs_set(v, B, fams, none):
    """E3 only: the proposed orders against other orders of the same passes."""
    mean = lambda x: sum(x) / len(x)
    o = ["\n### 순서까지 저장한 캐시와 패스 집합만 저장한 캐시\n\n",
         "HW 특징 캐시(k=3, 최근접 정렬)의 후보를 같은 패스들의 다른 순열로 바꾼 세 번의 평균이 \"집합\"이다. 차이 = 순서 - 집합.\n",
         f"후보 {v['n_candidates']}개 중 다른 순열이 1~2개뿐이어서 있는 만큼만 쓴 것 {v['n_fewer_than_3']}개, 하나도 없어 원래 후보를 쓴 것 "
         f"{v['n_no_permutation']}개.\n"]
    for met, title in METRIC.items():
        o.append(f"\n#### {title}\n\n")
        rows = []
        for name, keep in (("전체 커널", lambda r: True), ("여지 있는 커널", lambda r: r["target"] not in none)):
            for b in B:
                g = {}
                for r in v["rows"]:
                    if keep(r):
                        g.setdefault(r["family"], []).append(r[met][str(b)])
                fm = {f: [mean([x[s] for x in xs]) for s in ("order", "set")] for f, xs in g.items()}
                avg = [mean([x[i] for x in fm.values()]) for i in (0, 1)] if fm else None
                rows.append([f"{name}, b={b}", *([f"{avg[0]:.3f}", f"{avg[1]:.3f}", f"{avg[0] - avg[1]:+.3f}"] if avg else ["N/A"] * 3),
                             *[f"{fm[f][0] - fm[f][1]:+.3f}" if f in fm else "N/A" for f in fams]])
        o.append(table(["범위", "순서 (계열 평균)", "집합 (계열 평균)", "차이", *[f"차이: {f}" for f in fams]], rows))
    return "".join(o)


KEY_METHODS = [("baseline", None), ("random_pick", None), ("cache_global", "mean"), ("cache_hw", "nearest"),
               ("control_shuffled_hw", "nearest")]
CAUSES = [("timeout", "시간 초과"), ("opt_fail", "opt 실패"), ("csynth_fail", "csynth 실패"), ("cosim_fail", "cosim 실패"),
          ("cosim_mismatch", "cosim 불일치")]


def overview(R):
    """Short cross-experiment tables at the top: main metric on kernels with room, and failures by cause."""
    data = [(t, json.loads((R / f).read_text())) for k, t, f in EXPS if (R / f).exists()]
    if not data:
        return ""
    label = {(m, r): l for m, r, l in ORDER}
    rows = []
    for t, d in data:
        S = {(s["method"], s["rank"], s["b"]): s for s in d["summary"] if s["metric"] == "hvr"}
        n_room = sum(1 for v in d["kernels"].values() if v["baseline_hvr"] <= 0.999)
        n_fam = len({v["family"] for v in d["kernels"].values() if v["baseline_hvr"] <= 0.999})
        for m, r in KEY_METHODS:
            rows.append([f"{t}: 여지 {n_room}커널, {n_fam}계열", label[m, r],
                         *[cell(S[m, r, b]["overall_room"], m in ("random_pick", "control_shuffled_hw")) for b in (1, 2, 4)]])
    fails = []
    for t, d in data:
        c = {}
        for v in d["kernels"].values():
            for k, n in v["failures"].items():
                c[k] = c.get(k, 0) + n
        other = sorted(set(c) - {k for k, _ in CAUSES})
        fails.append([t, *[str(c.get(k, 0)) for k, _ in CAUSES], ", ".join(f"{k} {c[k]}" for k in other) or "0"])
    return ("## 한눈에 보기\n\n주 지표(참조점 1.1 x baseline)의 계열 평균, 개선 여지가 있는 커널만이다. 무작위 선택과 대조 실행은 평균 (최소~최대)이다.\n"
            "나머지 방법과 보조 지표, 계열별 값은 각 실험 절에 있다.\n\n"
            + table(["실험", "방법", "b=1", "b=2", "b=4"], rows)
            + "\n실패한 조건 수 (HLSyn 내부 전이는 기존 측정, E3와 교차 전이는 새 측정):\n\n"
            + table(["실험", *[l for _, l in CAUSES], "기타"], fails) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="/root/vitis/results")
    a = ap.parse_args()
    R = Path(a.results)
    note = lambda n: (NOTES / f"{n}.md").read_text() + "\n" if (NOTES / f"{n}.md").exists() else ""
    md = ["# 커널 간 패스 캐시 전이 실험\n\n", note("intro"), overview(R), note("summary")]
    for key, title, f in EXPS:
        md.append(f"## {title}\n\n")
        if not (R / f).exists():
            md.append("아직 실행하지 않았다.\n\n")
            continue
        md += [note(key), f"### 조건\n\n원자료: `{f}`\n\n", section(json.loads((R / f).read_text())), "\n"]
        if key == "hlsyn_internal" and note("gates"):
            md.append(note("gates"))
    (R / "TRANSFER_REPORT.md").write_text("".join(md))
    print(R / "TRANSFER_REPORT.md")


if __name__ == "__main__":
    main()
