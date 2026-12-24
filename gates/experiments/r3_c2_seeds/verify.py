"""Independent check of results/seeds_stencil.json (round3 C2). No synthesis.

The evaluation series of the new seeds (job ids in the JSON) are looked up in results.jsonl, seed 20260930 is read from
nsga2_gate2_measurements.jsonl; HVR at 20/50/100/200 is recomputed with an exact hypervolume against an own rebuild of
the fixed denominator (pre-work points that fit) plus every fitting C2 point; then the differences and sign counts.

python3 experiments/r3_c2_seeds/verify.py
"""
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.r3verify import V, close, common_checks, fits, hv, prework, run, strict  # noqa: E402

RES = ROOT.parent / "results"
KERNELS = ("hlsyn-stencil-2d", "hlsyn-stencil-3d")
SEEDS = (20260930, 20260931, 20260932, 20260933, 20260934)
NS = (20, 50, 100, 200)


def main():
    t0 = time.time()
    v = V("r3_c2_seeds")
    out = json.loads((RES / "seeds_stencil.json").read_text())
    rows, excluded = common_checks(v, RES, out, HERE)
    st = {r["id"]: r for r in rows}
    info, base, pts = prework(RES)
    v.check("seeds", out["settings"]["seeds"] == list(SEEDS))
    ser = {}
    for key, ids in out["series"].items():
        m, s, k = key.split("|")
        v.check(f"{key}: 200 evaluations", len(ids) == 200)
        v.check(f"{key}: distinct sets", len(set(ids)) == 200)
        v.check(f"{key}: every evaluation measured", all(i in st for i in ids))
        ser[m, int(s), k] = [st.get(i) for i in ids]
    for r in strict(RES / "nsga2_gate2_measurements.jsonl"):
        if r["kernel"] in KERNELS:
            ser.setdefault((r["method"], SEEDS[0], r["kernel"]), []).append(r)
    for k in KERNELS:
        for m in ("nsga2", "random"):
            ser[m, SEEDS[0], k].sort(key=lambda r: r["eval_index"])
            v.check(f"{k} {m}: the new seeds draw other sets",
                    len({tuple(tuple(sorted(r["passes"].split() if isinstance(r["passes"], str) else r["passes"]))
                               for r in ser[m, s, k][:20]) for s in SEEDS}) == 5)
    sign = lambda x: (x > 0) - (x < 0)
    for k in KERNELS:
        b = base[k]
        mode = info[k]["mode"]
        pt = lambda r: ((r["area"] / b[0], r["latency"] / b[1]) if r and r["status"] == "ok" and r.get("area")
                        and r.get("latency") and r.get("latency_source") == mode and fits(r) else None)
        new = {r["id"]: pt(r) for (m, s, kk), rs in ser.items() if kk == k and s != SEEDS[0] for r in rs}
        D = [p for p, f in pts[k] if f] + [p for p in new.values() if p]
        kk = out["kernels"][k]
        v.check(f"{k}: denominator size", kk["n_denominator"] == len(D), f"{kk['n_denominator']} vs {len(D)}")
        den = hv([*D, (1.0, 1.0)])
        for m in ("nsga2", "random"):
            for s in SEEDS:
                got = [pt(r) for r in ser[m, s, k]]
                for n in NS:
                    want = float(hv([*[p for p in got[:n] if p], (1.0, 1.0)]) / den)
                    v.check(f"{k} {m} {s} @{n}: HVR", close(kk["hvr"][m][str(s)][str(n)], want, 1e-9),
                            f"{kk['hvr'][m][str(s)][str(n)]} vs {want}")
        for n in NS:
            d = [kk["hvr"]["nsga2"][str(s)][str(n)] - kk["hvr"]["random"][str(s)][str(n)] for s in SEEDS]
            e = kk["nsga2_minus_random"][str(n)]
            v.check(f"{k} @{n}: differences", all(close(e["values"][str(s)], x) for s, x in zip(SEEDS, d)))
            v.check(f"{k} @{n}: sign count", e["seeds_with_seed0_sign"] == sum(sign(x) == sign(d[0]) for x in d))
    v.check("excluded kernels are not here", not set(out["kernels"]) & set(excluded))
    return v.close(t0)


if __name__ == "__main__":
    run(main)
