"""Write the Gate 1 section of NSGA2_REPORT.md from nsga2_gate1_*.json (numbers only, no verdict).

python3 experiments/n1_cache_select/report.py [--results DIR]
The section sits between <!-- gate1:begin --> and <!-- gate1:end -->; other sections are kept.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from common import config  # noqa: E402

EXPS = (("hlsyn_internal", "HLSyn 내부 전이"), ("e3", "템플릿 32커널 전이 (E3)"), ("cross", "템플릿에서 HLSyn으로의 교차 전이"))
METHODS = (("cache_global", "mean", "특징 없는 공통 캐시 (k=1), 평균 정렬"), ("cache_hw", "nearest", "HW 특징, 최근접 정렬"),
           ("cache_hw", "mean", "HW 특징, 평균 정렬"), ("cache_hw_nobw", "nearest", "HW 특징(비트폭 제외), 최근접 정렬"),
           ("cache_ir_opcode", "nearest", "IR opcode, 최근접 정렬"), ("cache_struct_lite", "nearest", "구조 요약, 최근접 정렬"),
           ("random_cluster", "mean", "무작위 군집 캐시"),
           ("control_shuffled_hw", "nearest", "대조: 섞은 HW 특징, 최근접 정렬"),
           ("control_shuffled_hw", "mean", "대조: 섞은 HW 특징, 평균 정렬"), ("random_pick", None, "무작위 선택"))
BEGIN, END = "<!-- gate1:begin -->", "<!-- gate1:end -->"
HEAD = """# NSGA-II 적용 gate 보고서

측정 환경은 Vitis HLS 2024.2, xc7a100tcsg324-1, 10 ns, Vitis 번들 LLVM 7 `opt`이다. 설계는 `nsga2.seed.yaml`(v1.1.0)을 따르고,
환경, 측정 규칙과 HVR 정의는 `transfer.seed.yaml`(v1.4.0)과 같다. 이 문서는 비교 수치만 보고하고 합격 여부를 판정하지 않는다.
네 gate 모두 기존 결과를 본 뒤에 설계했다. csynth만 잰 커널의 latency는 실측이 아니라 최악 추정치이다.
"""


def cell(s, scope):
    v = s[scope]
    if v is None:
        return "N/A"
    if s["repeats"] > 1:
        return f"{v['mean']:.3f} ({v['min']:.3f}~{v['max']:.3f})"
    return f"{v['mean']:.3f}"


def table(d, metric, scope, distinct=False):
    sfx = "_distinct" if distinct else ""
    idx = {}
    for tag in ("summary_v140", "summary"):
        for s in d[tag + sfx]:
            if s["metric"] == metric:
                idx[tag, s["method"], s["rank"], s["b"]] = s
    out = ["| 방법 | 규칙 | b=1 | b=2 | b=4 |", "| --- | --- | --- | --- | --- |"]
    for m, rk, name in METHODS:
        if ("summary", m, rk, 1) not in idx:
            continue
        for tag, rule in (("summary_v140", "v1.4.0"), ("summary", "Gate 1")):
            out.append(f"| {name} | {rule} | " + " | ".join(cell(idx[tag, m, rk, b], scope) for b in (1, 2, 4)) + " |")
    return "\n".join(out)


def family_table(d):
    """HW feature cache, nearest ranking, main metric, every family, both rules."""
    pick = lambda tag, b: next(s for s in d[tag] if (s["method"], s["rank"], s["metric"], s["b"]) ==
                               ("cache_hw", "nearest", "hvr", b))
    fams = sorted(pick("summary", 1)["family"])
    out = ["| 계열 | v1.4.0 b=2 | Gate 1 b=2 | v1.4.0 b=4 | Gate 1 b=4 |", "| --- | --- | --- | --- | --- |"]
    for f in fams:
        v = [pick(t, b)["family"][f]["mean"] for b in (2, 4) for t in ("summary_v140", "summary")]
        out.append(f"| {f} | " + " | ".join(f"{x:.3f}" for x in v) + " |")
    return "\n".join(out)


yes = lambda v: "예" if v else "아니오"


def n_room(d):
    return sum(v <= 0.999 for v in d["baseline_hvr"].values()), len({r["family"] for r in d["rows"] if r["headroom"]})


def section(res):
    L = [BEGIN, "## Gate 1: 캐시 후보를 비지배 등급과 crowding으로 고르기", "",
         "캐시 방법과 대조 실행에서 후보의 순서만 바꿨다. 첫 후보는 v1.4.0과 같고(기존 점수로 고른 첫 후보), 둘째부터는 정렬에 쓰는 점"
         "(최근접 정렬이면 가장 가까운 학습 커널의 비율, 평균 정렬이면 군집 평균)에 비지배 정렬을 적용해 등급 순, 같은 등급 안에서는 crowding "
         "distance가 큰 순으로 채운다. 캐시에는 파레토 최적 조건만이 아니라 모든 후보 조건을 넣는다. 학습 커널, 군집, 반복 횟수, 시드는 "
         "v1.4.0과 같다. 무작위 선택은 규칙이 없으므로 두 행이 같다.", "",
         "표의 v1.4.0 행은 같은 분모 집합으로 다시 채점한 값이다. HLSyn 내부 전이와 E3는 분모가 바뀌지 않아 TRANSFER_REPORT.md와 같고, "
         "교차 전이는 Gate 1에서 새로 잰 조건이 분모에 더해져 TRANSFER_REPORT.md의 값과 다를 수 있다.", ""]
    for key, title in EXPS:
        f = res / f"nsga2_gate1_{key}.json"
        if not f.exists():
            L += [f"### {title}", "", "아직 결과가 없다.", ""]
            continue
        d = json.loads(f.read_text())
        nr, nf = n_room(d)
        b1 = d["check_b1"]
        L += [f"### {title}", "",
              f"개선 여지가 있는 커널 {nr}개({nf}계열), 전체 {len(d['baseline_hvr'])}개. "
              f"b=1 일치 검사: 본 표 {b1['']['rows'] - b1['']['mismatched']}/{b1['']['rows']}행, "
              f"보조 표 {b1['_distinct']['rows'] - b1['_distinct']['mismatched']}/{b1['_distinct']['rows']}행이 같은 분모의 "
              f"v1.4.0과 같다. v1.4.0 규칙의 제안이 발표된 결과와 같은가: "
              f"본 표 {yes(d['check_v140_reproduced'][''])}, 보조 표 {yes(d['check_v140_reproduced']['_distinct'])}.", ""]
        if key == "cross":
            g = d["kernels_denominator_grown"]
            bp = d["check_b1_published"]
            pub = json.loads((res / "transfer_cross.json").read_text())
            k = lambda r: (r["target"], r["method"], r["rank"], r["repeat"])
            P = {k(r): r for r in pub["rows"]}
            diff = max(abs(v - P[k(r)][m][b]) for r in d["rows_v140"] for m in ("hvr", "hvr_worst_ref")
                       for b, v in r[m].items())
            fails = [json.loads(x) for x in (res / "nsga2_gate1_measurements.jsonl").read_text().splitlines()]
            fails = [f"`{r['kernel']}` {r['order_id']} ({r['status']})" for r in fails if r["status"] != "ok"]
            L += [f"Gate 1에서 새로 합성한 조건은 {d['source']['new']['n_runs']}건이고, 실패는 {len(fails)}건이다: "
                  + ", ".join(fails) + "."]
            if bp[""]["rows"]:
                L += [f"분모가 그대로인 커널에서 TRANSFER_REPORT.md의 값과 b=1이 같은 행은 본 표 "
                      f"{bp['']['rows'] - bp['']['mismatched']}/{bp['']['rows']}행이다."]
            L += [f"새 측정이 {len(g)}개 커널 모두의 분모에 들어갔다. 같은 분모로 다시 채점한 v1.4.0 행과 TRANSFER_REPORT.md의 값은 "
                  f"주·보조 지표에서 최대 {diff:.4f} 다르다.", "",
                  "`hlsyn-nw`의 `-O2` 시간 초과는 따로 재현했다. 같은 입력 IR에 Vitis 번들 `opt -O2`만 돌려도 `needwun` 함수의 "
                  "`Loop Vectorization`에서 끝나지 않고(`-O3`도 같다), 그 직전 IR에 `-loop-vectorize`만 돌려도 같다. 벡터 폭을 "
                  "강제하면(`-force-vector-width` 1~4096) 바로 끝나므로, 패스가 벡터 폭을 스스로 고르는 단계에서 멈춘다. 정확한 "
                  "위치는 디버그 정보가 없는 빌드라 확인하지 못했다. 이 패스는 Gate 2~4의 유전자에 없다.", ""]
        L += ["주 지표(참조점 1.1 x baseline), 개선 여지가 있는 커널만의 계열 평균:", "", table(d, "hvr", "overall_room"), "",
              "<details><summary>주 지표, 전체 커널</summary>", "", table(d, "hvr", "overall"), "", "</details>", "",
              "<details><summary>보조 지표(참조점 = 분모 집합의 최악값 x 1.1), 개선 여지가 있는 커널</summary>", "",
              table(d, "hvr_worst_ref", "overall_room"), "", "</details>", "",
              "<details><summary>보조 표: 평균이 같은 조건을 합친 캐시, 주 지표, 개선 여지가 있는 커널</summary>", "",
              table(d, "hvr", "overall_room", distinct=True), "", "</details>", "",
              "<details><summary>계열별: HW 특징, 최근접 정렬, 주 지표, 전체 커널</summary>", "", family_table(d), "",
              "</details>", ""]
    L.append(END)
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(config.VITIS_RESULTS))
    res = Path(ap.parse_args().results)
    f = res / "NSGA2_REPORT.md"
    txt = f.read_text() if f.exists() else HEAD
    new = section(res)
    if BEGIN in txt:
        a, rest = txt.split(BEGIN, 1)
        txt = a + new + rest.split(END, 1)[1]
    else:
        txt = txt.rstrip() + "\n\n" + new + "\n"
    f.write_text(txt)
    print("->", f)


if __name__ == "__main__":
    main()
