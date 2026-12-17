"""Gate D analysis (ready now): break-even N* = C_offline / (C_per_design_search − C_retrieval+verification)
and regret–synthesis-call curves. Inputs: results/costs.json, optional results/regret_curves.csv
(columns profile, method, calls, regret)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.expkit import verdict_md
from common.results_io import read_csv


def break_even(c_off, c_search, c_ret):
    den = c_search - c_ret
    return c_off / den if den > 0 else float("inf")


def main():
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    f = out / "costs.json"
    if not f.exists():
        (out / "summary.md").write_text("# Gate D — 미실행 (later stage)\n\ncosts.json 필요 (README).\n")
        print("no costs.json — stub"); return
    c = json.loads(f.read_text())
    rows = []
    for mode in ("mode_a", "mode_b2", "mode_b4"):
        if mode in c:
            n = break_even(c["C_offline"], c["C_per_design_search"], c[mode])
            rows.append((f"N* ({mode}) — 유한하고 예상 배포량 {c.get('expected_queries', '?')} 이하 → positive",
                         f"{n:.1f}" if n != float('inf') else "∞ (분모 ≤ 0)",
                         "positive" if n != float("inf") and n <= c.get("expected_queries", float("inf")) else
                         ("conditional" if n != float("inf") else "negative")))
    md = ["# Gate D — 상각(break-even)\n\n", verdict_md("판정", rows)]
    if (out / "regret_curves.csv").exists():
        md.append(f"regret 곡선 {len(read_csv(out / 'regret_curves.csv'))}행 — fig용으로 그대로 사용.\n")
    (out / "summary.md").write_text("".join(md))
    print("".join(md))


if __name__ == "__main__":
    main()
