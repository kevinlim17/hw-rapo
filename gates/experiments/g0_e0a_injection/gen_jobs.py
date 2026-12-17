"""G0 / E-0a — jobs: (B) solo sweep of Σ_cand(38)+probed exclusions on the 8 bench kernels,
(C) cache-bypassing reproducibility repeats. (A, opt-only sweep) is opt_sweep.py — no synthesis."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, passes as P
from common.expkit import write_jobs
from common.phaseorder_adapter import make_job

REPRO_KERNELS = ["adpcm", "dfadd", "gemm"]
SHUFFLE1 = "-indvars -reassociate -jump-threading -loop-unroll -loop-rotate -licm -sroa -gvn -instcombine -simplifycfg".split()
SHUFFLE4 = "-reassociate -simplifycfg -sroa -loop-unroll -indvars -jump-threading -loop-rotate -instcombine -gvn -licm".split()


def main():
    sweep = P.SIGMA_CAND + [p for ps in P.PROBE_EXCLUDED.values() for p in ps]
    accepted = None
    f = HERE / "results" / "opt_sweep.json"
    if f.exists():                      # skip passes opt itself rejects on every IR
        d = json.loads(f.read_text())
        accepted = {p for p, r in d["per_pass"].items() if r["accepted_any"]}
    jobs = [make_job(k, [], group="baseline", pass_name="(none)") for k in config.BENCH_KERNELS]
    for k in config.BENCH_KERNELS:
        for p in sweep:
            if accepted is not None and p not in accepted:
                continue
            jobs.append(make_job(k, [P.flag(p)], group="solo", pass_name=p, tier=P.TIER_OF[p]))
    for k in REPRO_KERNELS:
        for name, seq in (("baseline", []), ("shuffle1", SHUFFLE1), ("shuffle4", SHUFFLE4)):
            for rep in (0, 1):
                jobs.append(make_job(k, seq, group="repro", variant=f"repro{rep}", no_cache=True,
                                     order_name=name, rep=rep))
    write_jobs(HERE, jobs, {"note": "solo sweep + repro", "sweep": sweep,
                            "filtered_by_opt_sweep": accepted is not None})


if __name__ == "__main__":
    main()
