"""G-noise analysis -> results/noise.json (τ used by every other experiment), summary.md, CSVs."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import stats
from common.expkit import verdict_md
from common.results_io import group_by, load_results, md_table, write_csv

M = ("latency", "lut", "ff", "dsp", "bram")
PRACTICAL_FLOOR = 0.01   # pre-registered practical-relevance floor (arbitrary, see README)


def main():
    R = load_results(HERE)
    out = HERE / "results"
    rows, maxspread, n_nondet = [], 0.0, 0
    for (k, o), rs in sorted(group_by(R, "kernel", "order_name").items()):
        ok = [r for r in rs if r["status"] == "ok"]
        st = sorted({r["status"] for r in rs})
        sp = {m: stats.rel_range([r[m] for r in ok]) if ok else float("nan") for m in M}
        nd = stats.n_unique(ok, M) > 1 or len(st) > 1
        n_nondet += nd
        for m in M:
            if sp[m] == sp[m]:
                maxspread = max(maxspread, sp[m])
        rows.append(dict(kernel=k, order=o, reps=len(rs), statuses=" ".join(st), distinct_outcomes=stats.n_unique(ok, M),
                         distinct_backend_ir=len({r.get("backend_ir_hash") for r in ok}),
                         cached_any=any(r.get("cached") for r in rs),
                         **{f"spread_{m}": sp[m] for m in M},
                         wall_s_median=stats.median([r.get("wall_s") or float("nan") for r in rs])))
    write_csv(out / "noise_by_case.csv", rows)
    write_csv(out / "fig_noise.csv", [dict(kernel=r["kernel"], order=r["order"], metric=m, rel_spread=r[f"spread_{m}"])
                                      for r in rows for m in M])
    tau = max(3 * maxspread, PRACTICAL_FLOOR)
    cached = sum(r["cached_any"] for r in rows)
    (out / "noise.json").write_text(json.dumps({"tau_rel": tau, "max_rel_spread": maxspread,
                                                 "n_cases": len(rows), "n_nondeterministic": n_nondet,
                                                 "rule": "tau = max(3 x max observed relative spread, 1% practical floor)"},
                                                indent=1))
    v = [("모든 (커널, 순서)에서 반복 5회 결과·백엔드 IR 해시 동일 → '결정적', τ = 1% 실용 하한",
          f"비결정 {n_nondet}/{len(rows)}", "결정적" if n_nondet == 0 else "잡음 있음 → τ=3×최대 편차"),
         ("캐시를 실제로 우회했는가 (cached=True 0건)", f"{cached}건", "OK" if cached == 0 else "무효 — 재실행")]
    md = ["# G-noise — 합성 반복 잡음 하한\n\n", verdict_md("판정", v),
          f"- τ_rel = **{tau:.4g}** (최대 상대 편차 {maxspread:.4g}) → `results/noise.json`, G1/G2/G4/G6 analyze가 읽는다.\n\n",
          md_table(rows, ["kernel", "order", "reps", "statuses", "distinct_outcomes", "distinct_backend_ir",
                          "spread_latency", "spread_lut", "spread_ff", "wall_s_median"]),
          "\n반례: '잡음 0'은 같은 서버·같은 시점·같은 병렬도에서만의 결론일 수 있다 → 병렬도(--workers)를 바꿔 한 번 더 "
          "돌리고, 서로 다른 날의 G0 repro와 비교한다.\n"]
    (out / "summary.md").write_text("".join(md))
    print("".join(md[:3]))


if __name__ == "__main__":
    main()
