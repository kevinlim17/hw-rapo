"""Gate C (later stage) — refuses to generate jobs until the freeze file exists (proposal §4.7)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
REQUIRED = ["confirmatory_families", "oracle_targets", "M", "K", "ranking", "objectives", "reference_point_rule",
            "B_oracle", "alpha", "searcher", "alphabet"]


def main():
    f = HERE / "freeze.json"
    if not f.exists():
        sys.exit("Gate C is later-stage: create freeze.json (see README 선행 조건) after G0, G1, GA, GB, E3 are Go.")
    d = json.loads(f.read_text())
    miss = [k for k in REQUIRED if k not in d]
    if miss:
        sys.exit(f"freeze.json missing keys: {miss}")
    sys.exit("freeze.json is complete — implement confirmatory job generation here (budgeted HVR over K) "
             "using common.retrieval / common.nsga2; intentionally not written before the freeze.")


if __name__ == "__main__":
    main()
