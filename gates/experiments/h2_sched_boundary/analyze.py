"""H2 analysis stub: order-induced effect range per pragma level (reads results.jsonl with meta.level)."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import stats
from common.results_io import group_by, load_results, md_table, write_csv

if __name__ == "__main__":
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    R = load_results(HERE, ok_only=True)
    rows = [dict(kernel=k, level=l, n=len(rs), range_latency=stats.rel_range([r["latency"] for r in rs]),
                 range_area=stats.rel_range([r["area"] for r in rs]), unique=stats.n_unique(rs, ("latency", "lut", "ff")))
            for (k, l), rs in sorted(group_by(R, "kernel", "level").items())]
    write_csv(out / "fig_h2_levels.csv", rows)
    (out / "summary.md").write_text("# H2 — scheduling boundary\n\n" + (md_table(rows, ["kernel", "level", "n", "range_latency",
                                    "range_area", "unique"]) if rows else "미실행 (later stage)\n"))
