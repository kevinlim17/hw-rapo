#!/usr/bin/env python3
"""Controlled checks of two explanations suggested by experiment_order.py."""
import json
from phaseorder import evaluate_many
from phaseorder.core import RESULTS

S = json.load(open(RESULTS / "order_results.json"))["sequences"]
drop = lambda s, p: [x for x in s if x != p]

def move(s, p, before=None):
    s = drop(s, p)
    i = s.index(before) if before else len(s)
    return s[:i] + [p] + s[i:]

jobs = []
for k in ("gemm", "k2mm"):                      # is -loop-rotate what blocks loop flattening?
    jobs += [(k, "rotate only", ["-loop-rotate"]), (k, "sroa only", ["-sroa"]),
             (k, "sroa+rotate", ["-sroa", "-loop-rotate"])]
    jobs += [(k, f"{n} without rotate", drop(S[n], "-loop-rotate")) for n in ("shuffle0", "shuffle1")]
for n in ("shuffle0", "shuffle4", "shuffle5"):  # slow ones: put indvars right before unroll
    jobs.append(("adpcm", f"{n}, indvars moved before unroll", move(S[n], "-indvars", "-loop-unroll")))
for n in ("shuffle1", "shuffle2", "shuffle3"):  # fast ones: put indvars last
    jobs.append(("adpcm", f"{n}, indvars moved last", move(S[n], "-indvars")))
# every pair order that separates the fast adpcm sequences (1,2,3) from the slow ones (0,4,5)
fast, slow = [S[f"shuffle{i}"] for i in (1, 2, 3)], [S[f"shuffle{i}"] for i in (0, 4, 5)]
P = sorted(fast[0])
pairs = [(a, b) for a in P for b in P if a != b and all(s.index(a) < s.index(b) for s in fast)
         and all(s.index(a) > s.index(b) for s in slow)]
print("separating pairs (a before b = fast):", pairs)
for a, b in pairs:
    jobs += [("adpcm", f"shuffle{i}, {a} moved before {b}", move(S[f"shuffle{i}"], a, b)) for i in (0, 4)]
for p in P:                                     # leave one pass out of a fast and a slow sequence
    jobs += [("adpcm", f"shuffle{i} without {p}", drop(S[f"shuffle{i}"], p)) for i in (0, 1)]
J, C = "-jump-threading", "-simplifycfg"        # smallest sequences showing the order effect
jobs += [("adpcm", "minimal " + " ".join(q), q) for q in
         ([J], [C], [J, C], [C, J], ["-sroa", J], ["-sroa", C], ["-sroa", J, C], ["-sroa", C, J])]
rs = evaluate_many([(k, s) for k, _, s in jobs], workers=16)
json.dump([dict(r.to_dict(), name=n) for (_, n, _), r in zip(jobs, rs)], open(RESULTS / "cause_results.json", "w"), indent=1)
for (k, n, _), r in zip(jobs, rs):
    print(f"{k:6}{n:42}{r.status:6}LUT {r.LUT} FF {r.FF} DSP {r.DSP} cosim {r.latency_cosim_cycles}", r.message[:150])
