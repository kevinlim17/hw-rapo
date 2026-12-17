"""Independent check of transfer_hlsyn_internal.json: imports nothing from common/.
Recomputes every HVR from the raw measurements and the stored proposals, rebuilds the proposals of the
global cache, and checks that no training kernel shares the target's family."""
import json
import sys
from fractions import Fraction as Q
from pathlib import Path

RES = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3] / "results" / "transfer_hlsyn_internal.json"
FAM = {"matmul": "gemm-blocked gemm-ncubed gemm-p 2mm 3mm", "matvec": "atax bicg mvt gemver gesummv",
       "stencil": "stencil-2d stencil-3d jacobi-1d jacobi-2d heat-3d seidel-2d fdtd-2d", "cov": "correlation covariance",
       "doitgen": "doitgen doitgen-red", "spmv": "spmv-crs spmv-ellpack", "syrk": "syrk syr2k", "trmm": "trmm trmm-opt",
       "adi": "adi", "aes": "aes", "md": "md", "nw": "nw", "symm-opt": "symm-opt"}
fam = {"hlsyn-" + k: f for f, v in FAM.items() for k in v.split()}
EST = {"hlsyn-" + k for k in "adi correlation covariance heat-3d jacobi-2d seidel-2d trmm".split()}
d = json.load(open(RES))
raw = {}
for r in json.load(open(RES.parent / Path(d["source"]["path"]).name)):
    raw.setdefault(r["kernel"], {})["|".join([r["name"]] + r["pass_seq"])] = r
P = {}
for k, rs in raw.items():
    f = "latency_est_cycles" if k in EST else "latency_cosim_cycles"
    ar = lambda r: Q(r["LUT"], 63400) + Q(r["FF"], 126800) + Q(r["DSP"], 240) + Q(r["BRAM"], 270)
    b = rs["baseline"]
    P[k] = {c: (ar(r) / ar(b), Q(r[f], b[f])) for c, r in rs.items() if r["status"] == "ok"}


def area_under(points, ref):          # exact union of boxes, by x-strips (not the sweep used in common/)
    pts = {p for p in points if p[0] < ref[0] and p[1] < ref[1]}
    xs = sorted({p[0] for p in pts}) + [ref[0]]
    return sum((x2 - x1) * (ref[1] - min(p[1] for p in pts if p[0] <= x1)) for x1, x2 in zip(xs, xs[1:]))


one, worst_err, bad, n = (Q(1), Q(1)), 0, 0, 0
REF, DEN = {}, {}
for k in P:
    pts = list(P[k].values())
    REF[k] = {"hvr": (Q(11, 10),) * 2, "hvr_worst_ref": tuple(max(p[i] for p in pts) * Q(11, 10) for i in (0, 1))}
    DEN[k] = {m: area_under(pts, r) for m, r in REF[k].items()}
    assert set(d["kernels"][k]["denominator"]) == set(P[k]), k
memo = {}
for r in d["rows"] + d["rows_distinct"]:
    t = r["target"]
    if any(fam[x] == fam[t] for x in r["train"] + r["cluster"]) or not set(r["cluster"]) <= set(r["train"]) | (
            set(r["cluster"]) if r["method"] == "random_pick" else set()):
        bad += 1
    assert "baseline" not in r["picks"] and "nohook" not in r["picks"] and len(set(r["picks"])) == len(r["picks"])
    for m in ("hvr", "hvr_worst_ref"):
        for b, v in r[m].items():
            pk = frozenset(P[t][c] for c in r["picks"][:int(b)] if c in P[t])
            if (t, m, pk) not in memo:
                memo[t, m, pk] = float(area_under(pk | {one}, REF[t][m]) / DEN[t][m])
            worst_err = max(worst_err, abs(memo[t, m, pk] - v)); n += 1
# rebuild every cache's proposals with exact arithmetic
conds = [c for c in raw["hlsyn-aes"] if c not in ("baseline", "nohook")]


def rebuilt(members, nearest, merge):
    if (members, merge) not in built:
        n_ = len(members)
        M = {c: (sum(P[k].get(c, one)[0] for k in members) / n_, sum(P[k].get(c, one)[1] for k in members) / n_) for c in conds}
        vals = set(M.values())
        good = {v for v in vals if not any(q[0] <= v[0] and q[1] <= v[1] and q != v for q in vals)}
        if merge:                  # one condition per identical mean: the first id
            first = {}
            for c in sorted(M):
                first.setdefault(M[c], c)
            M = {c: v for v, c in first.items()}
        built[members, merge] = {c: sum(v) for c, v in M.items() if v in good}
    S = built[members, merge]
    own = (lambda c: sum(P[nearest].get(c, one))) if nearest else S.get
    return sorted(S, key=lambda c: (own(c), S[c], c))[:4]


built = {}
diff = checked = 0
for merge, r in [(False, r) for r in d["rows"]] + [(True, r) for r in d["rows_distinct"]]:
    if not r["cluster"]:
        continue
    checked += 1
    assert (r["rank"] == "nearest") == (r["nearest"] is not None) and sorted(r["train"]) == sorted(
        k for k in fam if fam[k] != fam[r["target"]])
    want = rebuilt(tuple(r["cluster"]), r["nearest"], merge)
    if want != r["picks"]:
        diff += 1
        if diff <= 5:
            print("picks differ:", r["target"], r["method"], r["rank"], r["repeat"], r["picks"], want)
print(f"{n} HVR values, max abs error {worst_err:.2e}, leaking rows {bad}, proposal mismatches {diff} of {checked} cache rows")
sys.exit(worst_err > 1e-9 or bad > 0 or diff > 0)
