"""G-noise — identical runs repeated with every cache bypassed (no_cache=True).
Default routing: no_cache jobs -> direct backend (fresh vitis_hls project per run)."""
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config
from common.expkit import write_jobs
from common.phaseorder_adapter import make_job

ORDERS = {"baseline": [],
          "shuffle1": "-indvars -reassociate -jump-threading -loop-unroll -loop-rotate -licm -sroa -gvn -instcombine -simplifycfg".split()}
TPL = ["tpl_clip_u8_S", "tpl_gemm_u32_S", "tpl_jacobi1d_f32_S", "tpl_dotnorm_f64_S"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--no-bench", action="store_true", help="only tpl_* kernels (if bench sources are unknown)")
    a = ap.parse_args()
    kernels = ([] if a.no_bench else config.BENCH_KERNELS) + TPL
    jobs = []
    for k in kernels:
        for name, seq in ORDERS.items():
            for rep in range(a.reps):
                jobs.append(make_job(k, seq, group="noise", variant=f"rep{rep}", no_cache=True, order_name=name, rep=rep))
    write_jobs(HERE, jobs, {"note": f"{len(kernels)} kernels x {len(ORDERS)} orders x {a.reps} reps, cache bypassed"})


if __name__ == "__main__":
    main()
