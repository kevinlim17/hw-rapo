"""Independent check of results/perm_control.json (round3 N2). No synthesis.

Rebuilds the front sets from nsga2_gate2_measurements.jsonl, the 5 shuffles per set (own copy of the seeded RNG), the
'changed' flags from results.jsonl, and the HVR differences with an exact hypervolume, using the denominator sizes and
the kernels' baselines recorded in the JSON only as cross-checks.

python3 experiments/r3_n2_perm/verify.py
"""
import hashlib
import json
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.r3verify import V, close, common_checks, fits, hvr, prework, run, strict  # noqa: E402

RES = ROOT.parent / "results"
RESF = ("lut", "ff", "dsp", "bram", "latency")


def rng(*salt):
    h = hashlib.sha256("|".join(map(str, salt)).encode()).hexdigest()
    return random.Random(int(h[:16], 16))


def jid(k, passes):
    return hashlib.sha1(f"{k}||{' '.join(passes)}".encode()).hexdigest()[:12]


def dominated(p, q):
    return q[0] <= p[0] and q[1] <= p[1] and q != p


def main():
    t0 = time.time()
    v = V("r3_n2_perm")
    out = json.loads((RES / "perm_control.json").read_text())
    rows, excluded = common_checks(v, RES, out, HERE)
    st = {r["id"]: r for r in rows}
    g2 = strict(RES / "nsga2_gate2_measurements.jsonl")
    g2json = json.loads((RES / "nsga2_gate2.json").read_text())["kernels"]
    by = {}
    for r in g2:
        k = r["kernel"]
        if k in excluded or r["status"] != "ok" or not r.get("area") or not r.get("latency") \
                or r.get("latency_source") != g2json[k]["mode"]:
            continue
        by.setdefault(k, []).append(r)
    F = []
    for k in sorted(by):
        pts = sorted({(r["area"], r["latency"]) for r in by[k]})
        for p in pts:
            if not any(dominated(p, q) for q in pts):
                F.append(min((r for r in by[k] if (r["area"], r["latency"]) == p), key=lambda r: r["id"]))
    v.check("front sets rebuild", [(s["kernel"], s["row_id"]) for s in out["sets"]] == [(r["kernel"], r["id"]) for r in F],
            f"{len(out['sets'])} vs {len(F)}")
    v.check("42 sets, 210 permutation runs", (out["summary"]["n_sets"], out["summary"]["n_permutation_runs"]) == (42, 210))
    n_ch = 0
    new_pts = {}
    for s, r in zip(out["sets"], F):
        ps = r["passes"].split()
        perm = []
        for i in range(5):
            p = list(ps)
            rng(20260930, "r3n2", r["kernel"], r["id"], i).shuffle(p)
            perm.append(p)
        ch_any = False
        for i, (x, p) in enumerate(zip(s["permutations"], perm)):
            v.check(f"{s['kernel']} {r['id']} perm {i}: order", x["passes"].split() == p)
            m = st.get(jid(r["kernel"], p))
            v.check(f"{s['kernel']} {r['id']} perm {i}: measured", m is not None)
            if m is None:
                continue
            ch = m["status"] != "ok" or any(m.get(f) != r.get(f) for f in RESF)
            v.check(f"{s['kernel']} {r['id']} perm {i}: changed", x["changed"] == ch)
            ch_any |= ch
            mode = g2json[r["kernel"]]["mode"]
            if m["status"] == "ok" and m.get("area") and m.get("latency") and m.get("latency_source") == mode and fits(m):
                b = g2json[r["kernel"]]["baseline"]
                new_pts.setdefault(r["kernel"], set()).add((jid(r["kernel"], p), m["area"] / b[0], m["latency"] / b[1]))
        v.check(f"{s['kernel']} {r['id']}: set changed", s["changed"] == ch_any)
        n_ch += ch_any
    v.check("sets changed", out["summary"]["n_sets_changed"] == n_ch, f"{out['summary']['n_sets_changed']} vs {n_ch}")
    v.check("share", close(out["summary"]["share_sets_changed"], n_ch / len(F)))
    # HVR, exact: denominator = pre-work fitting points (own rebuild) + every fitting point N2 measured
    info, base, pts = prework(RES)
    for k, kk in out["kernels"].items():
        newp = [(x, y) for _, x, y in sorted(new_pts.get(k, ()))]
        D = [p for p, f in pts[k] if f] + newp
        v.check(f"{k}: denominator size", kk["n_denominator"] == len(D), f"{kk['n_denominator']} vs {len(D)}")
        ss = [s for s in out["sets"] if s["kernel"] == k]
        b = base[k]
        orig = [(s["original"]["area"] / b[0], s["original"]["latency"] / b[1]) for s in ss if s["original_fits"]]
        v.check(f"{k}: -O2 order HVR", close(kk["hvr_o2_order"], hvr(orig, D)), f"{kk['hvr_o2_order']} vs {hvr(orig, D)}")
        for i in range(5):
            P = [(x["area"] / b[0], x["latency"] / b[1]) for s in ss for x in [s["permutations"][i]]
                 if x.get("status") == "ok" and x.get("fits")]
            v.check(f"{k}: permutation {i} HVR", close(kk["hvr_perm"][i], hvr(P, D)))
            v.check(f"{k}: diff {i}", close(kk["hvr_diff"][i], kk["hvr_perm"][i] - kk["hvr_o2_order"]))
    return v.close(t0)


if __name__ == "__main__":
    run(main)
