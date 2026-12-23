"""N2 section of results/ROUND3_REPORT.md from results/perm_control.json (numbers only, exploratory)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.round3_report import f3, table, write_section  # noqa: E402

RES = ROOT.parent / "results"


def body(d):
    s = d["summary"]
    scope = [["전체", s["n_sets"], s["n_sets_changed"], f"{100 * s['share_sets_changed']:.1f}%",
              f"{s['hvr_diff_family_mean']:+.4f}"]]
    for sc, name in (("hlsyn", "HLSyn"), ("template", "템플릿")):
        x = s[sc]
        scope.append([name, x["n_sets"], x["n_sets_changed"],
                      "—" if x["share_sets_changed"] is None else f"{100 * x['share_sets_changed']:.1f}%",
                      "—" if x["hvr_diff_family_mean"] is None else f"{x['hvr_diff_family_mean']:+.4f}"])
    rows = []
    for k, kk in d["kernels"].items():
        rows.append([f"`{k}`", kk["n_sets"], kk["n_sets_changed"], f3(kk["hvr_o2_order"]),
                     " / ".join(f"{x:.3f}" for x in kk["hvr_perm"]), f"{kk['hvr_diff_mean']:+.4f}",
                     f"{min(kk['hvr_diff']):+.4f} ~ {max(kk['hvr_diff']):+.4f}"])
    st = ", ".join(f"{k} {v}" for k, v in sorted(s["statuses"].items()))
    return f"""## N2

**탐색적.** Gate 2 전면 집합(공통 검산 규칙 (d)의 excluded `{', '.join(d['settings']['excluded'])}`를 뺀 23커널,
{s['n_sets']}개)마다 패스 순서를 시드 20260930으로 5번 섞어 쟀다({s['n_permutation_runs']}회, 서로 다른 작업
{s['n_distinct_jobs']}개). 바뀜은 순열 측정의 LUT, FF, DSP, BRAM, latency 중 하나라도 원래 순서 측정과 다르거나 상태가 ok가
아닌 경우다. HVR은 장치 제약 본(C3 규칙)이고 분모는 round3 이전 측정 + 이 실험의 새 점, 참조점은 (1.1, 1.1)이다.
(순열 HVR − -O2 순서 HVR)은 순열 번호 i마다 모든 전면 집합을 i번째 순열의 측정으로 바꾼 값과 원래 순서 값의 차이다.

{table(["범위", "전면 집합", "바뀐 집합", "바뀐 비율", "HVR 차이(계열 평균, 순열 5개 평균)"], scope)}

순열 측정 {s['n_permutation_runs']}회 중 결과가 바뀐 것은 {s['n_permutations_changed']}회
({100 * s['share_permutations_changed']:.1f}%)다. 상태별 건수: {st}.

{table(["커널", "전면 집합", "바뀐 집합", "-O2 순서 HVR", "순열 1~5 HVR", "차이 평균", "차이 범위"], rows)}

수치는 `results/perm_control.json`, 측정은 `gates/experiments/r3_n2_perm/results/results.jsonl`, 검산은
`gates/experiments/r3_n2_perm/verify.py`에 있다."""


def main():
    d = json.loads((RES / "perm_control.json").read_text())
    write_section(RES / "ROUND3_REPORT.md", "n2", body(d))
    print("N2 section written")


if __name__ == "__main__":
    main()
