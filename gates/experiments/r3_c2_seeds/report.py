"""C2 section of results/ROUND3_REPORT.md from results/seeds_stencil.json (numbers only, exploratory)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.round3_report import f3, table, write_section  # noqa: E402

RES = ROOT.parent / "results"
# a nonzero difference below 0.0005 would print as +/-0.000: show it in e-notation
dfmt = lambda x: f"{x:+.3f}" if x == 0 or abs(x) >= 5e-4 else f"{x:+.1e}"


def body(d):
    seeds = d["settings"]["seeds"]
    rows, dist = [], []
    for k, kk in d["kernels"].items():
        for m, name in (("nsga2", "NSGA-II"), ("random", "무작위")):
            for n in ("20", "50", "100", "200"):
                rows.append([f"`{k}`", name, n] + [f3(kk["hvr"][m][str(s)][n]) for s in seeds])
        for n in ("20", "50", "100", "200"):
            e = kk["nsga2_minus_random"][n]
            dist.append([f"`{k}`", n] + [dfmt(e['values'][str(s)]) for s in seeds] +
                        [dfmt(e['mean']), f"{dfmt(e['min'])} ~ {dfmt(e['max'])}", f"{e['n_positive']}/{e['n_negative']}/{e['n_zero']}",
                         e["seeds_with_seed0_sign"]])
    sh = [str(s) for s in seeds]
    return f"""## C2

**탐색적.** `hlsyn-stencil-2d`, `hlsyn-stencil-3d`에서 cold NSGA-II와 무작위 대조를 기존 시드 20260930(Gate 2)과 새 시드
20260931~20260934로 돌렸다(시드당 방법마다 200 평가, 새 평가 {d['n_evaluations_new']}개). 탐색 규칙은 Gate 2와 같고 시드만 다르다.
HVR은 장치 제약 본(C3 규칙)으로, 분모는 round3 이전 측정 + C2의 새 점이고 참조점은 (1.1, 1.1)이다.

평가 수별 (NSGA-II − 무작위). 마지막 열은 시드 20260930과 부호가 같은 시드 수(그 시드 포함, 5개 중)다.

{table(["커널", "평가"] + sh + ["평균", "범위", "양/음/0", "부호 유지 시드"], dist)}

시드별 HVR:

{table(["커널", "방법", "평가"] + sh, rows)}

절댓값이 0.0005보다 작은 0 아닌 차이는 지수 표기로 적었다. 수치는 `results/seeds_stencil.json`, 측정은 `gates/experiments/r3_c2_seeds/results/results.jsonl`, 검산은
`gates/experiments/r3_c2_seeds/verify.py`에 있다. 시드가 5개뿐이라 분포는 거칠다."""


def main():
    d = json.loads((RES / "seeds_stencil.json").read_text())
    write_section(RES / "ROUND3_REPORT.md", "c2", body(d))
    print("C2 section written")


if __name__ == "__main__":
    main()
