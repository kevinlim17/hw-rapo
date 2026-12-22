"""Write the C3 section of results/ROUND3_REPORT.md from results/c3_feasible.json (numbers only, no verdict).

python3 experiments/r3_c3_feasible/report.py [--results DIR]
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from common.round3_report import f1, f3, table, write_section  # noqa: E402

EXPS = (("hlsyn_internal", "HLSyn 내부 전이"), ("e3", "템플릿 32커널 전이 (E3)"), ("cross", "템플릿에서 HLSyn으로의 교차 전이"))
METHODS = (("baseline", None, "baseline만"),
           ("cache_global", "mean", "특징 없는 공통 캐시 (k=1), 평균 정렬"), ("cache_hw", "nearest", "HW 특징, 최근접 정렬"),
           ("cache_hw", "mean", "HW 특징, 평균 정렬"), ("cache_hw_nobw", "nearest", "HW 특징(비트폭 제외), 최근접 정렬"),
           ("cache_ir_opcode", "nearest", "IR opcode, 최근접 정렬"), ("cache_struct_lite", "nearest", "구조 요약, 최근접 정렬"),
           ("random_cluster", "mean", "무작위 군집 캐시"),
           ("control_shuffled_hw", "nearest", "대조: 섞은 HW 특징, 최근접 정렬"),
           ("control_shuffled_hw", "mean", "대조: 섞은 HW 특징, 평균 정렬"), ("random_pick", None, "무작위 선택"))
GATE_NAMES = {"cache": "v1.4.0 캐시 b=4", "nsga2": "NSGA-II", "random": "무작위 대조", "warm": "warm-start NSGA-II",
              "cold": "cold NSGA-II (Gate 2)"}
SCOPES = (("hlsyn", "HLSyn"), ("template", "템플릿"), ("all", "전체"))
NS = ("20", "50", "100", "200")
VNAME = {"unconstrained": "제약 없음", "constrained": "장치 제약"}


def tsum(E, v, key, metric):
    return {(s["method"], s["rank"], s["b"]): s for s in E["variants"][v][key] if s["metric"] == metric}


def cell(s, scope):
    return None if s is None or s[scope] is None else s[scope]["mean"]


def transfer_section(name, title, E, room):
    U, C = E["variants"]["unconstrained"], E["variants"]["constrained"]
    ks = sorted(U["oracle"])
    kroom = [k for k in ks if k in room]
    kept = sorted(C["oracle"])
    out = [f"### {title}", ""]
    gone = [k for k in ks if k not in kept]
    out.append((f"전체 {len(ks)}개 커널 중 장치에 들어가는 점이 없는 커널 {len(gone)}개"
                f"({', '.join(f'`{k}`' for k in gone)})를 뺐고, 비게 된 계열({', '.join(E['families_dropped'])})은 계열 "
                "평균에서 빠진다." if gone else f"전체 {len(ks)}개 커널 모두 장치에 들어가는 점이 있어 빠진 커널이 없다.")
               + f" 개선 여지가 있는 커널은 {len(kroom)}개에서 {len([k for k in kroom if k in kept])}개가 된다. "
               f"분모 점 {E['points']['n']}개 중 장치에 들어가지 않는 점은 {E['points']['n_not_fitting']}개이고, 남은 커널에서 "
               f"뺀 점은 {E['points']['n_removed_in_kept_kernels']}개이다. 제약 없는 값은 발표된 값과 행 단위로 같다"
               f"(최대 차 {U['rows_max_abs_diff_to_published']:.1e}, 계열 평균 {U['summary_max_abs_diff_to_published']:.1e}).")
    out.append("")
    for scope, label in (("overall_room", f"개선 여지가 있는 커널만의 계열 평균"), ("overall", "전체 커널의 계열 평균")):
        hu, hc = tsum(E, "unconstrained", "summary", "hvr"), tsum(E, "constrained", "summary", "hvr")
        eu, ec = tsum(E, "unconstrained", "eps_summary", "eps"), tsum(E, "constrained", "eps_summary", "eps")
        rows = []
        for m, rk, lab in METHODS:
            r = [lab]
            r += [f3(cell(hu.get((m, rk, b)), scope)) for b in (1, 2, 4)]
            r += [f3(cell(hc.get((m, rk, b)), scope)) for b in (1, 2, 4)]
            r += [f3(cell(eu.get((m, rk, 4)), scope)), f3(cell(ec.get((m, rk, 4)), scope))]
            rows.append(r)
        out.append(f"주 지표(참조점 1.1 x baseline) HVR과 ε(1%)-지배 비율, {label}(무작위 방법은 반복 평균):")
        out.append("")
        out.append(table(["방법", "제약 없음 b=1", "b=2", "b=4", "장치 제약 b=1", "b=2", "b=4", "ε 제약 없음 b=4",
                          "ε 장치 제약 b=4"], rows))
        out.append("")
    return out


def gate_section(name, E):
    title = {"gate2": "NSGA-II Gate 2 (패스 집합 탐색)", "gate3": "NSGA-II Gate 3 (warm-start)"}[name]
    U, C = E["variants"]["unconstrained"], E["variants"]["constrained"]
    methods = ["cache", *E["methods"]]
    nd = sum(kk["n_not_fitting"] for kk in C["kernels"].values())
    ns = sum(md["n_not_fitting"] for kk in C["kernels"].values() for md in kk["methods"].values())
    out = [f"### {title}", "",
           f"여지 커널 {U['n_kernels']}개 중 {', '.join(f'`{k}`' for k in C['left_out'])}를 빼 {C['n_kernels']}개를 "
           f"채점했다. 남은 커널에서 장치에 들어가지 않아 뺀 점은 분모 {nd}개, 탐색 {ns}개이다. 제약 없는 값은 발표된 값과 같다"
           f"(커널별 최대 차 {U['kernels_max_abs_diff_to_published']:.1e}, 계열 평균 "
           f"{U['summary_max_abs_diff_to_published']:.1e}).", ""]
    for metric, label in (("hvr", "주 지표(참조점 1.1 x baseline) HVR"), ("eps", "ε(1%)-지배 비율")):
        su = {(r["metric"], r["n"], r["method"]): r for r in U["summary"]}
        sc = {(r["metric"], r["n"], r["method"]): r for r in C["summary"]}
        rows = []
        for scope, sl in SCOPES:
            for m in methods:
                rows.append([sl, GATE_NAMES[m]] + [f3(su[metric, n, m][scope]["mean"]) for n in NS]
                            + [f3(sc[metric, n, m][scope]["mean"]) for n in NS])
        out.append(f"{label}, 평가 수별 계열 평균(캐시는 평가 수와 무관):")
        out.append("")
        out.append(table(["범위", "방법"] + [f"제약 없음 {n}" for n in NS] + [f"장치 제약 {n}" for n in NS], rows))
        out.append("")
    return out


def improvement_section(E2):
    K = E2["variants"]["constrained"]["kernels"]
    rows = []
    for k in sorted(K):
        kk = K[k]
        n, r = kk["methods"]["nsga2"], kk["methods"]["random"]
        rows.append([f"`{k}`", f1(kk["oracle"]["area"]), f1(kk["oracle"]["latency"]),
                     f1(n["improvement"]["200"]["area"]), f1(n["improvement"]["200"]["latency"]), f3(n["hvr"]["200"]),
                     f1(r["improvement"]["200"]["area"]), f1(r["improvement"]["200"]["latency"]), f3(r["hvr"]["200"]),
                     f1(kk["cache"]["improvement"]["area"]), f1(kk["cache"]["improvement"]["latency"]),
                     f3(kk["cache"]["hvr"])])
    return ["### 커널별 최선 절대 개선폭", "",
            "baseline 대비 면적과 latency 각각의 최선 개선폭(%, 100 x (1 - 최소 비율), baseline 포함이라 0 이상)이다. 분모 최선은 "
            "그 커널의 모든 측정(분모 집합)에서의 값이고, 나머지는 Gate 2의 200회 평가와 v1.4.0 캐시 b=4 제안에서의 값이다. "
            "같은 줄의 HVR(주 지표)과 함께 읽으면 작은 면적 차이가 HVR에서 커지는 경우가 보인다. 장치 제약 표이며, 다른 방법·평가 수와 "
            "전이 실험의 커널별 값은 `c3_feasible.json`의 `improvement`에 있다.", "",
            table(["커널", "분모 최선 면적", "분모 최선 latency", "NSGA-II 면적", "NSGA-II latency", "NSGA-II HVR",
                   "무작위 면적", "무작위 latency", "무작위 HVR", "캐시 면적", "캐시 latency", "캐시 HVR"], rows), ""]


def direction_notes(d, res):
    """For each excluded kernel: its baseline HVR in each published result, so the sign of the change is readable."""
    out = []
    for k in d["excluded"]:
        parts = []
        for name, f in (("HLSyn 내부 전이", "transfer_hlsyn_internal.json"), ("교차 전이", "transfer_cross.json")):
            kk = json.loads((res / f).read_text())["kernels"][k]
            parts.append(f"{name} {f3(kk['baseline_hvr'])}(분모 {len(kk['denominator'])}점)")
        g = d["experiments"]["gate2"]["variants"]["unconstrained"]["kernels"][k]
        parts.append(f"Gate 2 {f3(g['baseline_hvr']['hvr'])}(분모 {g['n_denominator']}점)")
        out.append(f"- `{k}`의 baseline HVR은 {', '.join(parts)}이다. 계열 평균에서 이 커널을 빼면 그 계열 값이 평균보다 높은 "
                   "표에서는 평균이 내려가고, 낮은 표에서는 올라간다.")
    return out


def build(d, c3_sha, res):
    room = set(d["room"])
    fit = d["fitting"]
    bad = [k for k, v in fit.items() if v["n_fit"] < v["n_ok"]]
    out = ["## C3: 장치 용량 제약으로 기존 결과 다시 채점하기", "",
           "합성 없이 기존 측정만으로 HLSyn 내부 전이, E3, 교차 전이, NSGA-II Gate 2·3을 다시 채점했다. 자원별 사용률"
           "(LUT/63400, FF/126800, DSP/240, BRAM/270)이 모두 1 이하인 점만 장치에 들어간다고 보고, 들어가지 않는 점은 분모와 "
           "제안에서 함께 뺐다(제안된 점이 들어가지 않으면 실패한 실행처럼 아무것도 더하지 않는다). 들어가는 점이 없는 커널은 표에서 "
           "빼고 이름을 적었으며, 비게 된 계열은 계열 평균에서 빠진다. 제약 없는 보조 표는 발표된 채점을 다시 계산한 것이다. "
           "ε-지배는 곱셈형 1%(두 목적 모두 p ≤ 1.01 q)이며, 보고 값은 분모 집합과 baseline의 파레토 전면 점 중 제안이나 "
           "baseline이 ε-지배하는 점의 비율이다. 여지 커널은 baseline HVR ≤ 0.999인 24개(`nsga2_gate2.json`의 커널)이다. "
           "결과 파일은 `results/c3_feasible.json`(sha256 `" + c3_sha + "`)이고, "
           "`gates/experiments/r3_c3_feasible/verify.py`가 모든 수치를 따로 다시 계산한다.", "",
           "### 장치에 들어가는 점", "",
           f"64개 커널의 ok 측정 중 장치 용량을 넘는 측정이 있는 커널은 {len(bad)}개이고, 두 커널 모두 들어가는 측정이 하나도 없다. "
           f"나머지 {len(fit) - len(bad)}개 커널은 모든 ok 측정이 들어간다. 그래서 장치 제약 표는 제약 없는 표에서 이 커널들을 뺀 것과 같다.", "",
           table(["커널", "여지 커널", "ok 측정", "들어가는 측정", "최대 자원 사용률 범위"],
                 [[f"`{k}`", "예" if k in room else "아니오", fit[k]["n_ok"], fit[k]["n_fit"],
                   f"{fit[k]['min_util']:.3f}–{fit[k]['max_util']:.3f}"] for k in bad]), "",
           f"여지 커널 중 들어가는 점이 없는 커널(excluded): {', '.join(f'`{k}`' for k in d['excluded'])}. "
           "`hlsyn-md`는 여지 커널이 아니어서 32커널 전체 범위의 표(HLSyn 내부 전이와 교차 전이)에서만 빠진다.", ""]
    for name, title in EXPS:
        out += transfer_section(name, title, d["experiments"][name], room)
    for g in ("gate2", "gate3"):
        out += gate_section(g, d["experiments"][g])
    out += improvement_section(d["experiments"]["gate2"])
    out += ["### 단서", "",
            "- 모든 분석은 결과를 본 뒤 설계했으므로 탐색적이다. 이 절은 수치만 보고하고 판정하지 않는다.",
            "- 공통 검산 규칙 (e)에 따라 excluded 커널은 장치 제약 표에서 빠진다. 제약 없는 보조 표는 완료 조건 (b)대로 발표된 값과 "
            "같아야 하므로 그 커널을 발표된 그대로 포함한다.",
            *direction_notes(d, res),
            "- 개선 여지 범위는 모든 변형에서 발표된 여지 커널 집합을 쓴다(제약으로 baseline HVR이 바뀌어도 범위는 바뀌지 않는다).",
            "- 전이 실험은 본 표의 행(`rows`)과 같은 결과를 한 번만 센 보조 표의 행(`rows_distinct`)을 다시 채점했다. k-means 시드 민감도와 "
            "E3의 순서 대 집합 비교는 다시 채점하지 않았다.",
            "- 이후 실험(C4, C2, C1, N2, pragma 파일럿)의 결과 JSON은 위 sha256을 `c3_sha256`으로 담는다.", ""]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(ROOT.parent / "results"))
    a = ap.parse_args()
    res = Path(a.results)
    f = res / "c3_feasible.json"
    d = json.loads(f.read_text())
    path = write_section(res / "ROUND3_REPORT.md", "c3", build(d, hashlib.sha256(f.read_bytes()).hexdigest(), res))
    print(f"C3 section -> {path}")


if __name__ == "__main__":
    main()
