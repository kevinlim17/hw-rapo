"""G-crash — step 1: reproduce the adpcm O2-expanded csynth segfault (3 cache-bypassing repeats)."""
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, o2list
from common.expkit import write_jobs
from common.phaseorder_adapter import make_job


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--o2-from", default=str(config.VITIS_RESULTS / "order_results.json"))
    ap.add_argument("--o2-list", default=str(HERE / "o2_expanded.txt"))
    ap.add_argument("--kernel", default="adpcm")
    a = ap.parse_args()
    lst, src = o2list.load(a.o2_from, a.o2_list)
    if not lst:
        sys.exit(f"O2-expanded list {src}")
    (HERE / "o2_expanded.txt").write_text(" ".join(lst) + "\n")
    jobs = [make_job(a.kernel, [], group="repro_base", step="repro")]
    for rep in range(3):
        jobs.append(make_job(a.kernel, lst, group="repro_full", variant=f"rep{rep}", no_cache=rep > 0, step="repro", rep=rep))
    write_jobs(HERE, jobs, {"note": f"O2-expanded {len(lst)} passes, {src}"})


if __name__ == "__main__":
    main()
