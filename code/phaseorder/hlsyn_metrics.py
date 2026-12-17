#!/usr/bin/env python3
"""The four per-kernel metrics of results/hlsyn-usability.seed.yaml.   hlsyn_metrics.py [check]

check: reproduce the Seed's reference values for adpcm and dfadd from the earlier experiments.
Otherwise: read hlsyn_baseline/sweep_results.json, write hlsyn_metrics.json, print a table.

Only status=ok runs count; the rest are left out and counted in "dropped".
A pair is undecided when one of its two orders was dropped (order metric), or when a single pass
result or both orders were dropped (synergy metric).
"""
import json, sys
from itertools import combinations
from phaseorder.core import RESULTS

VAL = ("latency", "LUT", "FF")
RES = ("LUT", "FF", "DSP", "BRAM")
load = lambda f: json.loads((RESULTS / f).read_text())

def metrics(rows, mode):
    """rows: one kernel, dicts with name, pass_seq, status and numbers."""
    lat = "latency_cosim_cycles" if mode == "cosim" else "latency_est_cycles"
    base = next(r for r in rows if r["name"] == "baseline")
    assert base["status"] == "ok"
    has_lat = isinstance(base[lat], int)              # else the latency metrics are "추정 불가"
    vals = VAL if has_lat else VAL[1:]
    def point(r):
        if r["status"] != "ok" or (has_lat and not isinstance(r[lat], int)):
            return None
        return dict({k: r[k] for k in RES}, latency=r[lat] if has_lat else None)
    b = point(base)
    good = [p for r in rows if (p := point(r))]
    solo = {r["pass_seq"][0]: point(r) for r in rows if r["name"] == "solo"}
    pair = {tuple(r["pass_seq"]): point(r) for r in rows if r["name"] == "pair"}
    assert len(rows) == 130 and len(solo) == 11 and len(pair) == 110
    frac = lambda x, k: x / b[k] if b[k] else None
    tup = lambda p: tuple(p[k] for k in ("latency",) + RES)
    differ, differ1, undecided = [], [], 0
    syn, syn_undecided = {k: [] for k in vals}, 0
    for x, y in combinations(sorted(solo), 2):
        p, q = pair[x, y], pair[y, x]
        if p and q:
            if tup(p) != tup(q):
                differ.append([x, y])
                if any(100 * abs(p[k] - q[k]) >= b[k] and p[k] != q[k] for k in vals):
                    differ1.append([x, y])
        else:
            undecided += 1
        if not (p or q) or not solo[x] or not solo[y]:
            syn_undecided += 1
            continue
        for k in vals:
            best = min(v[k] for v in (p, q) if v)
            gain = min(b[k], solo[x][k], solo[y][k]) - best
            if gain > 0 and 100 * gain >= b[k]:
                syn[k].append([x, y])
    out = {"mode": mode, "dropped": len(rows) - len(good), "distinct": len({tup(p) for p in good}),
           "order_pairs": len(differ), "order_pairs_1pct": len(differ1), "order_undecided": undecided,
           "order_pairs_1pct_list": differ1, "synergy_undecided": syn_undecided, "base": b}
    for k in VAL:
        if k not in vals:
            out[k] = "추정 불가"
            continue
        best = min(good, key=lambda p: p[k])[k]
        alone = min([b[k]] + [p[k] for p in solo.values() if p])
        pairs = [p[k] for p in pair.values() if p]
        out[k] = {"max_gain": frac(b[k] - best, k), "worst": frac(max(p[k] for p in good) - b[k], k),
                  "pair_extra": frac(alone - min(pairs), k) if pairs else None, "synergy": syn[k],
                  "best_by": next((r["pass_seq"] for r in sorted(rows, key=lambda r: len(r["pass_seq"]))
                                   if (p := point(r)) and p[k] == best))}
    return out

def check():
    order, solo, pair = load("order_results.json")["results"], load("solo_results.json"), load("pair_results.json")
    pool = {p for r in pair for p in r["pass_seq"]}
    want = {"adpcm": (12, 3, 1, 0, 0, 0), "dfadd": (19, 5, 4, 1, 1, 1)}
    for k, w in want.items():
        rows = [r for r in order if r["kernel"] == k]
        rows += [dict(r, name="solo") for r in solo if r["kernel"] == k and len(r["pass_seq"]) == 1 and r["pass_seq"][0] in pool]
        rows += [dict(r, name="pair") for r in pair if r["kernel"] == k]
        m = metrics(rows, "cosim")
        got = (m["distinct"], m["order_pairs"], m["order_pairs_1pct"], *(len(m[v]["synergy"]) for v in VAL))
        print(k, got, "ok" if got == w else f"EXPECTED {w}")
        assert got == w

def main():
    check()
    rows = load("hlsyn_sweep_results.json")
    out = {}
    for b in load("hlsyn_baseline_results.json"):
        mine = [r for r in rows if r["kernel"] == b["kernel"]]
        if b["mode"] == "exclude":
            out[b["kernel"]] = {"mode": "exclude", "reason": b["message"]}
        elif len(mine) < 130:
            print("incomplete:", b["kernel"], len(mine))
        else:
            out[b["kernel"]] = metrics(mine, b["mode"])
    (RESULTS / "hlsyn_metrics.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    pc = lambda x: "-" if x is None else f"{100 * x:.1f}"
    for k, m in out.items():
        if m["mode"] == "exclude":
            print(k, "exclude", m["reason"])
            continue
        print(f"{k:20}{m['mode']:7} drop {m['dropped']:3} distinct {m['distinct']:3} order {m['order_pairs']:2}/{m['order_pairs_1pct']:2}(?{m['order_undecided']}) "
              + " ".join(f"{v} {pc(m[v]['max_gain'])}/{pc(m[v]['pair_extra'])}/{len(m[v]['synergy'])}" if isinstance(m[v], dict) else f"{v} {m[v]}" for v in VAL))

if __name__ == "__main__":
    check() if sys.argv[1:] == ["check"] else main()
