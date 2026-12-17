"""G1 / E-1 analysis: effect range, unique outcomes, IR->backend->outcome collapse, permutation control."""
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import stats
from common.expkit import PREREG_NOTE, noise_threshold, verdict_md
from common.results_io import group_by, load_results, md_table, write_csv

M5 = ("latency", "lut", "ff", "dsp", "bram")
NOISE = ROOT / "experiments" / "g3_noise_floor" / "results" / "noise.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--noise", default=str(NOISE))
    a = ap.parse_args()
    tau, tau_src = noise_threshold(0.05, Path(a.noise))
    R = load_results(HERE)
    out = HERE / "results"
    by_k = group_by(R, "kernel")
    krows, collapse, fig = [], [], []
    for k, rs in sorted(by_k.items()):
        base = next((r for r in rs if r["group"] == "baseline" and r["status"] == "ok"), None)
        pool = [r for r in rs if r["group"] in ("random", "baseline") and r["status"] == "ok"]
        fails = sum(1 for r in rs if r["group"] == "random" and r["status"] != "ok")
        if not pool:
            continue
        rr = {m: stats.rel_range([r[m] for r in pool]) for m in M5 + ("area",)}
        uo = stats.n_unique(pool, M5)
        uo_ir = len({r.get("opt_ir_hash") for r in pool if r.get("opt_ir_hash")})
        uo_be = len({r.get("backend_ir_hash") for r in pool if r.get("backend_ir_hash")})
        irdiff = (sum(1 for r in pool if base and r.get("opt_ir_hash") and r.get("opt_ir_hash") != base.get("opt_ir_hash"))
                  / max(len(pool) - 1, 1)) if base and base.get("opt_ir_hash") else float("nan")
        survive = max(rr["latency"], rr["area"]) >= tau and uo >= 3
        # permutation control
        perm = [r for r in rs if r["group"] == "perm" and r["status"] == "ok"]
        groups = group_by(perm, "perm_group")
        g_lat = [stats.rel_range([r["latency"] for r in g]) for g in groups.values()]
        g_area = [stats.rel_range([r["area"] for r in g]) for g in groups.values()]
        g_uo = [stats.n_unique(g, M5) for g in groups.values()]
        n_g = len(groups)
        frac_lat = sum(x >= tau for x in g_lat) / n_g if n_g else float("nan")
        frac_area = sum(x >= tau for x in g_area) / n_g if n_g else float("nan")
        pure = n_g > 0 and max(frac_lat, frac_area) >= 0.5
        eta_lat = stats.eta_squared([[r["latency"] for r in g] for g in groups.values()]) if n_g else float("nan")
        krows.append(dict(kernel=k, n=len(pool), fails=fails, range_latency=rr["latency"], range_lut=rr["lut"],
                          range_ff=rr["ff"], range_dsp=rr["dsp"], range_area=rr["area"], unique_outcomes=uo,
                          ir_diff_ratio=irdiff, combined_survives=survive, perm_groups=n_g,
                          perm_frac_lat_ge_tau=frac_lat, perm_frac_area_ge_tau=frac_area,
                          perm_mean_unique=(sum(g_uo) / n_g if n_g else float("nan")),
                          selection_share_eta2_lat=eta_lat, pure_order_effect=pure))
        collapse.append(dict(kernel=k, opt_ir=uo_ir, backend_ir=uo_be, outcomes=uo))
        for m in ("latency", "area", "lut", "ff"):
            fig.append(dict(kernel=k, condition="random(combined)", metric=m, rel_range=rr[m]))
        for gl, ga in zip(g_lat, g_area):
            fig.append(dict(kernel=k, condition="permutation(pure)", metric="latency", rel_range=gl))
            fig.append(dict(kernel=k, condition="permutation(pure)", metric="area", rel_range=ga))
    write_csv(out / "per_kernel.csv", krows)
    write_csv(out / "collapse.csv", collapse)
    write_csv(out / "fig_e1_ranges.csv", fig)
    write_csv(out / "fig_e1_collapse.csv", collapse)
    n_surv = sum(r["combined_survives"] for r in krows)
    n_pure = sum(r["pure_order_effect"] for r in krows)
    v = [(f"결합 효과: 커널별 max(latency, area) 상대 범위 ≥ τ 이고 결과 ≥ 3개인 커널 ≥ 3/8 → Go", f"{n_surv}/{len(krows)}",
          "Go" if n_surv >= 3 else ("Pivot(제어 흐름 커널로 축소)" if n_surv >= 1 else "Stop"))]
    v.append(("순수 순서 효과: 같은 다중집합 순열 그룹의 ≥ 50%가 범위 ≥ τ인 커널 ≥ 2 → Go; 1 → Pivot; 0 → Stop(순서 아닌 선택 문제로 전환)",
              f"{n_pure}/{len(krows)}", "Go" if n_pure >= 2 else ("Pivot" if n_pure == 1 else "Stop")))
    tot = {c: sum(r[c] for r in collapse) for c in ("opt_ir", "backend_ir", "outcomes")}
    md = ["# G1 / E-1 — Vitis 백엔드 통과 후 순서 효과 생존\n\n", PREREG_NOTE + "\n\n", f"- 임계값: {tau_src}\n\n",
          verdict_md("사전 등록 판정", v),
          "## 커널별 (per_kernel.csv)\n\n",
          md_table(krows, ["kernel", "n", "fails", "range_latency", "range_area", "unique_outcomes", "ir_diff_ratio",
                           "combined_survives", "perm_frac_lat_ge_tau", "perm_frac_area_ge_tau",
                           "selection_share_eta2_lat", "pure_order_effect"]),
          f"\n## 붕괴: opt IR → 백엔드 IR → 결과 (합계 {tot['opt_ir']} → {tot['backend_ir']} → {tot['outcomes']})\n\n",
          md_table(collapse, ["kernel", "opt_ir", "backend_ir", "outcomes"]),
          "\n`selection_share_eta2_lat` = 순열 그룹(다중집합) 간 분산 비율. 1에 가까우면 차이는 패스 선택에서 온다.\n",
          "\n반례: 결합 효과의 양성은 `-loop-rotate`·`-inline` 같은 패스 *선택*으로 설명될 수 있다 → 순열 대조(perm)와 "
          "η²로 가른다. 실행 간 비결정성일 가능성 → G-noise τ로 가른다.\n"]
    (out / "summary.md").write_text("".join(md))
    print("".join(md[:4]))


if __name__ == "__main__":
    main()
