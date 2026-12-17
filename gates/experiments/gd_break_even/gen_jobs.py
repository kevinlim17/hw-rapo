"""Gate D (later stage) — no new synthesis: re-uses Gate C logs. Writes an empty job file."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.expkit import write_jobs

if __name__ == "__main__":
    write_jobs(HERE, [], {"note": "Gate D reuses Gate C cost logs (results/costs.json, results/regret_curves.csv)"})
