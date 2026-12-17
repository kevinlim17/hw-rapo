"""E3 analysis: LOFO HVR for HW / HW-no-bitwidth / IR-opcode / structure-lite / random-cluster / global /
random-pick / default / O-levels, and the ordered-vs-set-only cache ablation."""
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
from e3_features import feature_sets  # noqa: E402
from common import stats  # noqa: E402
from common.expkit import verdict_md  # noqa: E402
from common.pareto import nauc  # noqa: E402
from common.qor import build_obj  # noqa: E402
from common.results_io import group_by, load_results, md_table, objective, write_csv  # noqa: E402
from common.retrieval import lofo  # noqa: E402

BUDGETS = (1, 2, 4)


def main():
    out = HERE / "results"
    R = load_results(HERE)
    p1 = [r for r in R if r.get("phase") == 1]
    obj = build_obj(p1)
    base = {r["kernel"]: r for r in p1 if r.get("order_id") == "BASE" and r["status"] == "ok"}
    setd = {}
    for r in R:
        if r.get("phase") == 2 and r["status"] == "ok" and r["kernel"] in base:
            setd.setdefault((r["kernel"], r["order_id"]), []).append(objective(r, "2d", base[r["kernel"]]))
    fsets, fam = feature_sets()
    kernels = sorted(k for k in obj if all(k in F for F in fsets.values()))
    orders = sorted({o for k in obj for o in obj[k] if o.startswith("R")})
    rows = lofo(kernels, fam, None, obj, orders, budgets=BUDGETS, ks=(1, 3), feature_sets=fsets,
                baselines={"default": ["BASE"], "O_levels": ["O2", "O1", "O3"]},
                set_eval=(lambda t, o: setd.get((t, o))) if setd else None)
    write_csv(out / "hvr_by_kernel.csv", rows)
    famrows = []
    for (m, k, b, f), rs in sorted(group_by(rows, "method", "k", "b", "family").items()):
        famrows.append(dict(method=m, k=k, b=b, family=f, hvr=statistics.mean(r["hvr"] for r in rs if r["hvr"] == r["hvr"])
                            if any(r["hvr"] == r["hvr"] for r in rs) else float("nan")))
    write_csv(out / "hvr_by_family.csv", famrows)
    summ = []
    for (m, k, b), rs in sorted(group_by(famrows, "method", "k", "b").items()):
        v = [r["hvr"] for r in rs if r["hvr"] == r["hvr"]]
        summ.append(dict(method=m, k=k, b=b, hvr_mean=statistics.mean(v) if v else float("nan"),
                         hvr_sd=statistics.pstdev(v) if len(v) > 1 else float("nan"), n_fam=len(v)))
    write_csv(out / "hvr_summary.csv", summ)
    write_csv(out / "fig_e3_hvr_curve.csv", summ, ["method", "k", "b", "hvr_mean", "hvr_sd", "n_fam"])
    F = {(r["method"], r["k"], r["b"], r["family"]): r["hvr"] for r in famrows}
    fams = sorted({r["family"] for r in famrows})

    def fam_nauc(method, k):
        return {f: nauc(BUDGETS, [F.get((method, k, b, f), float("nan")) for b in BUDGETS]) for f in fams}

    def delta(m1, m2, k=3, b=4):
        return [F.get((m1, k, b, f), float("nan")) - F.get((m2, k, b, f), float("nan")) for f in fams]

    def wins(d, eps=0.0):
        return sum(1 for x in d if x == x and x > eps)

    v = []
    d_hi = delta("cache_hw", "cache_ir_opcode")
    nh, ni = fam_nauc("cache_hw", 3), fam_nauc("cache_ir_opcode", 3)
    dn = [nh[f] - ni[f] for f in fams]
    p = stats.signflip_test(dn) if dn else float("nan")
    mean_d = statistics.mean(x for x in d_hi if x == x) if any(x == x for x in d_hi) else float("nan")
    v.append(("H1 사전 신호: b=4에서 HW > IR(opcode)인 계열 ≥ 6/8 이고 평균 ΔHVR ≥ 0.02 → Go(Full H1); 아니면 Negative path",
              f"{wins(d_hi)}/{len(fams)}, 평균 Δ={mean_d:.3f}; nAUC Δ sign-flip p={p:.3f} (기술 통계)",
              "Go" if wins(d_hi) >= 6 and mean_d >= 0.02 else "Negative path(표현 재고·경계 보고)"))
    d_bw = delta("cache_hw", "cache_hw_nobw")
    mb = statistics.mean(x for x in d_bw if x == x) if any(x == x for x in d_bw) else float("nan")
    v.append(("비트폭 기여: HW − HW(비트폭 제외) 평균 ≥ 0.02 → HW 우위의 출처가 비트폭 특징", f"평균 Δ={mb:.3f}",
              "비트폭 기여" if mb >= 0.02 else "비트폭 비기여"))
    if setd:
        d_so = delta("cache_hw", "cache_hw_setonly")
        near = sum(1 for x in d_so if x == x and abs(x) <= 0.02)
        v.append(("선택 vs 순서: |ordered − set-only| ≤ 0.02인 계열 ≥ 6/8 → 이득은 '패스 선택'에서 온다(캐시를 집합으로 재정의)",
                  f"{near}/{len(fams)}", "선택" if near >= 6 else "순서도 기여"))
    d_rc = delta("cache_hw", "cache_random")
    d_gl = [F.get(("cache_hw", 3, 4, f), float("nan")) - F.get(("cache_hw", 1, 4, f), float("nan")) for f in fams]
    v.append(("H1-M: HW 군집 캐시 > 무작위 군집, > 전역(k=1) 계열 수 (b=4)", f"vs random {wins(d_rc)}/{len(fams)}, vs global {wins(d_gl)}/{len(fams)}",
              "지지" if wins(d_rc) >= 6 and wins(d_gl) >= 6 else "약함"))
    main_rows = [r for r in summ if (r["k"] in (0, 3) and r["method"] != "cache_hw") or (r["method"] == "cache_hw")]
    md = ["# E3 — 값싼 전이 게이트 (개발 계열, F1)\n\n",
          "개발 데이터 결과이며 확증 검정이 아니다(계열 8개, 후보 풀 고정). 기준은 결과 전에 README에 고정했다.\n\n",
          verdict_md("사전 등록 판정", v), "## 방법별 HVR (계열 평균의 평균)\n\n",
          md_table(main_rows, ["method", "k", "b", "hvr_mean", "hvr_sd", "n_fam"]),
          "\n반례: HW 캐시 우위가 'HW 특징이 좋아서'가 아니라 군집 크기 차이(큰 군집 = 큰 캐시)일 수 있다 → hvr_by_kernel.csv의 "
          "`cache_size`를 방법별로 비교하고, 크기 보존 무작위 군집(cache_random)과 비교한다. 순서 대신 패스 선택이 이득의 출처일 "
          "수 있다 → set-only 절제(phase 2).\n"]
    (out / "summary.md").write_text("".join(md))
    print("".join(md[:3]))


if __name__ == "__main__":
    main()
