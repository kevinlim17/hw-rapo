"""G1 / E-1 — random orders over Σ_final on 8 bench kernels + pure-order permutation control."""
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import alphabet, config, passes as P
from common.expkit import write_jobs
from common.phaseorder_adapter import make_job
from common.seqgen import permutations_of, random_orders

SHUFFLES = {  # REPORT appendix A (already measured; cache hits, kept for continuity)
    "shuffle0": "-loop-unroll -reassociate -instcombine -loop-rotate -licm -gvn -simplifycfg -sroa -jump-threading -indvars",
    "shuffle1": "-indvars -reassociate -jump-threading -loop-unroll -loop-rotate -licm -sroa -gvn -instcombine -simplifycfg",
    "shuffle2": "-loop-rotate -jump-threading -licm -gvn -indvars -loop-unroll -simplifycfg -reassociate -instcombine -sroa",
    "shuffle3": "-instcombine -loop-rotate -indvars -sroa -jump-threading -gvn -loop-unroll -simplifycfg -reassociate -licm",
    "shuffle4": "-reassociate -simplifycfg -sroa -loop-unroll -indvars -jump-threading -loop-rotate -instcombine -gvn -licm",
    "shuffle5": "-simplifycfg -licm -instcombine -sroa -reassociate -loop-unroll -indvars -loop-rotate -gvn -jump-threading",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--alphabet", default=None)
    ap.add_argument("--n-orders", type=int, default=64)
    ap.add_argument("--length", type=int, default=12)
    ap.add_argument("--n-groups", type=int, default=8)
    ap.add_argument("--n-perms", type=int, default=8)
    ap.add_argument("--kernels", default=",".join(config.BENCH_KERNELS))
    a = ap.parse_args()
    alpha, src = alphabet.load(a.alphabet)
    kernels = a.kernels.split(",")
    orders = random_orders(alpha, a.n_orders, a.length, config.SEED, "g1")
    jobs = []
    for k in kernels:
        jobs.append(make_job(k, [], group="baseline", order_id="BASE"))
        for i, o in enumerate(orders):
            jobs.append(make_job(k, P.flags(o), group="random", order_id=f"R{i + 1:02d}"))
        for name, s in SHUFFLES.items():
            jobs.append(make_job(k, s.split(), group="shuffle", order_id=name))
        for g in range(a.n_groups):
            for j, perm in enumerate(permutations_of(orders[g], a.n_perms, config.SEED, f"g1perm{g}")):
                jobs.append(make_job(k, P.flags(perm), group="perm", order_id=f"G{g + 1:02d}P{j:02d}",
                                     perm_group=f"G{g + 1:02d}"))
    write_jobs(HERE, jobs, {"note": f"alphabet: {src}", "alphabet": alpha, "kernels": kernels,
                            "orders": orders, "seed": config.SEED})


if __name__ == "__main__":
    main()
