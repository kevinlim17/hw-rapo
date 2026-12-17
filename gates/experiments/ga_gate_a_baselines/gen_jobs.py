"""Gate A needs no synthesis: it builds the representations and checks they plug into one backend.
This writes an empty jobs.jsonl so run_gate.sh treats every experiment the same way."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.expkit import write_jobs

if __name__ == "__main__":
    write_jobs(HERE, [], {"note": "no synthesis; run build_features.py then analyze.py"})
