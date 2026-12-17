"""H2 (secondary, after H1) — stub. Needs pragma-level kernel variants (free -> partial -> strong)."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
if __name__ == "__main__":
    sys.exit("H2 is later-stage: implement pragma presets (e.g. P0 none / P1 PIPELINE II=1 inner / P2 + ARRAY_PARTITION) "
             "in common/hls_kernels.py first; see README.")
