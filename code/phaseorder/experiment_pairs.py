#!/usr/bin/env python3
"""Single-pass effects, then ordered pairs.   experiment_pairs.py solo | pairs [extra passes...] | triples"""
import json, sys
from itertools import combinations, permutations
from phaseorder import evaluate_many
from phaseorder.core import RESULTS
from experiment_order import PASSES

KERNELS, WORKERS = ("adpcm", "dfadd"), 24
KEYS = ("LUT", "FF", "DSP", "BRAM", "latency_cosim_cycles")
nums = lambda r: tuple(r[k] for k in KEYS) if r["status"] == "ok" else r["status"]

def run(jobs, out):
    rs = [r.to_dict() for r in evaluate_many(jobs, workers=WORKERS)]
    json.dump(rs, open(RESULTS / out, "w"), indent=1)
    return {(r["kernel"], *r["pass_seq"]): r for r in rs}

def solo():
    o2 = json.load(open(RESULTS / "order_results.json"))["sequences"]["O2-expanded"]
    pool = list(dict.fromkeys(PASSES + o2))
    seqs = [[]] + [[p] for p in pool] + [["-sroa", p] for p in pool if p != "-sroa"]
    R = run([(k, s) for k in KERNELS for s in seqs], "solo_results.json")
    for k in KERNELS:
        print(f"\n{k}: {len(pool)} passes; baseline {nums(R[k,])}; -sroa {nums(R[k, '-sroa'])}")
        for p in pool:
            a, b = nums(R[k, p]), nums(R[k, "-sroa", p]) if p != "-sroa" else None
            if a != nums(R[k,]) or (b and b != nums(R[k, "-sroa"])):
                print(f"  {p:28} alone {a}   after sroa {b}")

def pairs(extra):
    pool = list(dict.fromkeys(PASSES + extra))
    R = run([(k, list(s)) for k in KERNELS for s in permutations(pool, 2)], "pair_results.json")
    for k in KERNELS:
        diff = [(a, b) for i, a in enumerate(pool) for b in pool[i + 1:] if nums(R[k, a, b]) != nums(R[k, b, a])]
        print(f"\n{k}: order matters in {len(diff)} of {len(pool) * (len(pool) - 1) // 2} pairs")
        for a, b in diff:
            print(f"  {a} {b}: {nums(R[k, a, b])}   reversed: {nums(R[k, b, a])}")

EFFECTIVE = ["-inline", "-jump-threading", "-simplifycfg", "-gvn", "-instcombine", "-loop-rotate"]

def triples():
    R = run([(k, list(s)) for k in KERNELS for s in permutations(EFFECTIVE, 3)], "triple_results.json")
    for k in KERNELS:
        print(f"\n{k}: results of the 6 orders of each set (LUT, FF, DSP, BRAM, latency)")
        for c in combinations(EFFECTIVE, 3):
            by = {}
            for s in permutations(c):
                by.setdefault(nums(R[(k, *s)]), []).append(" ".join(s))
            print(f"  {' '.join(c)}: {len(by)} distinct")
            for v, ss in sorted(by.items(), key=lambda x: str(x[0][-1])):
                print(f"      {v}  x{len(ss)}  e.g. {ss[0]}")

if __name__ == "__main__":
    {"solo": solo, "pairs": lambda: pairs(sys.argv[2:]), "triples": triples}[sys.argv[1]]()
