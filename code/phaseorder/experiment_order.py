#!/usr/bin/env python3
"""AC1/AC2/AC3/AC6 evidence: the same 10 passes in 6 shuffled orders, plus references."""
import json, random, subprocess, sys
from phaseorder import convergence, evaluate_many, list_kernels
from phaseorder.core import BUNDLED_OPT, DATA, RESULTS, _opt_env

PASSES = ["-sroa", "-instcombine", "-simplifycfg", "-licm", "-gvn", "-loop-rotate",
          "-indvars", "-loop-unroll", "-reassociate", "-jump-threading"]
# analyses and bookkeeping that opt lists but that are scheduled automatically
SKIP = set("""tti tbaa scoped-noalias assumption-cache-tracker targetlibinfo verify targetpassconfig
profile-summary-info domtree postdomtree basicaa aa loops lazy-branch-prob lazy-block-freq branch-prob block-freq
opt-remark-emitter basiccg globals-aa memoryssa lazy-value-info memdep scalar-evolution loop-accesses
demanded-bits lcssa-verification ee-instrument barrier""".split())

def o2():
    bc = next((DATA / "frontend").glob("*.bc"))
    out = subprocess.run([BUNDLED_OPT, "-O2", "-disable-output", "-debug-pass=Arguments", bc],
                         env=_opt_env(), capture_output=True, text=True).stderr
    return [p for l in out.splitlines() if l.startswith("Pass Arguments:")
            for p in l.split()[2:] if p[1:] not in SKIP]

if __name__ == "__main__":
    ks, w = list_kernels(), int(sys.argv[1]) if len(sys.argv) > 1 else 16
    base = evaluate_many([(k, []) for k in ks], workers=w)
    nohook = evaluate_many([(k, []) for k in ks], workers=w, use_hook=False)
    seqs = {}
    for i in range(6):
        p = PASSES[:]
        random.Random(i).shuffle(p)
        seqs[f"shuffle{i}"] = p
    seqs["O2-expanded"] = o2()
    jobs = [(k, n) for k in ks for n in seqs]
    rs = evaluate_many([(k, seqs[n]) for k, n in jobs], workers=w)
    rows = [dict(r.to_dict(), name=n) for n, group in (("baseline", base), ("nohook", nohook)) for r in group]
    rows += [dict(r.to_dict(), name=n) for (_, n), r in zip(jobs, rs)]
    json.dump({"sequences": seqs, "results": rows}, open(RESULTS / "order_results.json", "w"), indent=1)
    print(json.dumps(convergence(), indent=1))
