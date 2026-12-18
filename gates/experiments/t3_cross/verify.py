"""Independent check of transfer_cross.json: imports nothing from common/. From the three measurement files
(E3 phase 1, the existing HLSyn sweep, the new runs) it recomputes every HVR, every cache's proposals and the
family means with exact arithmetic, and checks that no excluded template trained a target and that the proposals
are the ones saved before the new runs."""
import hashlib
import json
import sys
from fractions import Fraction as Q

RES = sys.argv[1] if len(sys.argv) > 1 else "/root/vitis/results/transfer_cross.json"
d = json.load(open(RES))
src = {}
for n, s in d["source"].items():
    src[n] = open(s["path"], "rb").read()
    assert hashlib.sha256(src[n]).hexdigest() == s["sha256"], f"{n} file changed after scoring"
FAM = {"matmul": "gemm-blocked gemm-ncubed gemm-p 2mm 3mm", "matvec": "atax bicg mvt gemver gesummv",
       "stencil": "stencil-2d stencil-3d jacobi-1d jacobi-2d heat-3d seidel-2d fdtd-2d", "cov": "correlation covariance",
       "doitgen": "doitgen doitgen-red", "spmv": "spmv-crs spmv-ellpack", "syrk": "syrk syr2k", "trmm": "trmm trmm-opt",
       "adi": "adi", "aes": "aes", "md": "md", "nw": "nw", "symm-opt": "symm-opt"}
fam = {"hlsyn-" + k: f for f, v in FAM.items() for k in v.split()}
EST = {"hlsyn-" + k for k in "adi correlation covariance heat-3d jacobi-2d seidel-2d trmm".split()}
SKIP = {"matmul": {"gemm"}, "matvec": {"gemv"}, "syrk": {"syrk"}, "stencil": {"jacobi1d", "conv2d"}}
util = lambda l, f, s, b: Q(l, 63400) + Q(f, 126800) + Q(s, 240) + Q(b, 270)
one, METS = (Q(1), Q(1)), ("hvr", "hvr_worst_ref")
lines = lambda n: map(json.loads, src[n].decode().splitlines())
# training side: template kernels, E3 phase 1
tr, tfam = {}, {}
for r in lines("train"):
    if r["phase"] == 1:
        tr.setdefault(r["kernel"], {})[r["order_id"]] = r
        tfam[r["kernel"]] = r["family"]
assert len(tr) == 32 and all(len(v) == 68 and v["BASE"]["status"] == "ok" for v in tr.values())
X = {}
for k, rs in tr.items():
    u = lambda r: util(r["lut"], r["ff"], r["dsp"], r["bram"])
    X[k] = {c: (u(r) / u(rs["BASE"]), Q(r["latency"], rs["BASE"]["latency"])) for c, r in rs.items() if r["status"] == "ok"}
# target side: existing runs + new runs, over the existing baseline
P, B, passes = {}, {}, {}
old = json.loads(src["existing"])
for r in old:
    if r["name"] == "baseline":
        B[r["kernel"]] = (util(r["LUT"], r["FF"], r["DSP"], r["BRAM"]),
                          r["latency_est_cycles" if r["kernel"] in EST else "latency_cosim_cycles"])
for r in old:
    if r["status"] == "ok":
        k = r["kernel"]
        P.setdefault(k, {})["|".join([r["name"]] + r["pass_seq"])] = (
            util(r["LUT"], r["FF"], r["DSP"], r["BRAM"]) / B[k][0],
            Q(r["latency_est_cycles" if k in EST else "latency_cosim_cycles"], B[k][1]))
new, fails = {}, {}
for r in lines("new"):
    k, c = r["kernel"], r["order_id"]
    assert (k, c) not in new and c not in P[k] and r["passes"] == tr["tpl_gemm_u16_S"][c]["passes"]
    new[k, c] = r
    if r["status"] == "ok":
        assert r["latency_source"] == ("csynth" if k in EST else "cosim"), (k, c)
        P[k][c] = (util(r["lut"], r["ff"], r["dsp"], r["bram"]) / B[k][0], Q(r["latency"], B[k][1]))
    else:
        fails[k, r["status"]] = fails.get((k, r["status"]), 0) + 1
assert fails == {(k, s): n for k, v in d["kernels"].items() for s, n in v["failures"].items()}


def area_under(points, ref):          # exact union of boxes, by x-strips (not the sweep used in common/)
    pts = {p for p in points if p[0] < ref[0] and p[1] < ref[1]}
    xs = sorted({p[0] for p in pts}) + [ref[0]]
    return sum((x2 - x1) * (ref[1] - min(p[1] for p in pts if p[0] <= x1)) for x1, x2 in zip(xs, xs[1:]))


REF, DEN, memo, built = {}, {}, {}, {}
for k in P:
    pts = list(P[k].values())
    REF[k] = {"hvr": (Q(11, 10),) * 2, "hvr_worst_ref": tuple(max(p[i] for p in pts) * Q(11, 10) for i in (0, 1))}
    DEN[k] = {m: area_under(pts, r) for m, r in REF[k].items()}
    assert set(d["kernels"][k]["denominator"]) == set(P[k]), k


def hvr(t, m, picks):
    pk = frozenset(P[t][c] for c in picks if c in P[t])
    if (t, m, pk) not in memo:
        memo[t, m, pk] = float(area_under(pk | {one}, REF[t][m]) / DEN[t][m])
    return memo[t, m, pk]


def rebuilt(members, nearest, merge):
    if (members, merge) not in built:
        n_ = len(members)
        M = {c: tuple(sum(X[k].get(c, one)[i] for k in members) / n_ for i in (0, 1)) for c in tr["tpl_gemm_u16_S"] if c != "BASE"}
        vals = set(M.values())
        good = {v for v in vals if not any(q[0] <= v[0] and q[1] <= v[1] and q != v for q in vals)}
        if merge:
            first = {}
            for c in sorted(M):
                first.setdefault(M[c], c)
            M = {c: v for v, c in first.items()}
        built[members, merge] = {c: sum(v) for c, v in M.items() if v in good}
    S = built[members, merge]
    own = (lambda c: sum(X[nearest].get(c, one))) if nearest else S.get
    return sorted(S, key=lambda c: (own(c), S[c], c))[:4]


saved = json.loads(src["proposals"])
err = bad = n = diff = checked = 0
used = set()
for merge, key in ((False, "rows"), (True, "rows_distinct")):
    assert len(saved[key]) == len(d[key])
    for r, s in zip(d[key], saved[key]):
        assert all(r[f] == s[f] for f in s), "proposal differs from the one saved before the new runs"
        t = r["target"]
        want = sorted(k for k in tr if tfam[k] not in SKIP.get(fam[t], set()))
        if r["train"] != (want if r["cluster"] else []) or not set(r["cluster"]) <= set(want):
            bad += 1
        assert "BASE" not in r["picks"] and len(set(r["picks"])) == len(r["picks"])
        used |= {(t, c) for c in r["picks"]}
        for m in METS:
            for b, v in r[m].items():
                err = max(err, abs(hvr(t, m, r["picks"][:int(b)]) - v)); n += 1
        if r["cluster"]:
            checked += 1
            assert (r["rank"] == "nearest") == (r["nearest"] is not None)
            w = rebuilt(tuple(r["cluster"]), r["nearest"], merge)
            diff += w != r["picks"]
assert used == set(new), "measured pairs are not exactly the proposed ones"
avg = lambda v: sum(v) / len(v)
for rows, summ in ((d["rows"], d["summary"]), (d["rows_distinct"], d["summary_distinct"])):
    cell = {}
    for r in rows:
        for m in METS:
            for b, v in r[m].items():
                cell.setdefault((r["method"], r["rank"], m, int(b)), {}).setdefault(r["repeat"], {})[r["target"]] = v
    for s in summ:
        reps = cell[s["method"], s["rank"], s["metric"], s["b"]]
        assert len(reps) == (3 if s["method"] in ("random_pick", "random_cluster", "control_shuffled_hw") else 1)
        for scope, ks in (("overall", set(P)), ("overall_room", {k for k in P if hvr(k, "hvr", []) <= 0.999})):
            per = []
            for rep in reps.values():
                g = {}
                for k, v in rep.items():
                    if k in ks:
                        g.setdefault(fam[k], []).append(v)
                per.append(avg([avg(v) for v in g.values()]))
            for got, w in ((s[scope]["mean"], avg(per)), (s[scope]["min"], min(per)), (s[scope]["max"], max(per))):
                err = max(err, abs(got - w)); n += 1
print(f"{n} values, max abs error {err:.2e}, leaking rows {bad}, proposal mismatches {diff} of {checked} cache rows, "
      f"{len(new)} new runs")
sys.exit(err > 1e-9 or bad > 0 or diff > 0)
