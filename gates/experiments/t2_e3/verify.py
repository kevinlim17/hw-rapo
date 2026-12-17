"""Independent check of transfer_e3.json: imports nothing from common/. Everything is recomputed from
transfer_e3_measurements.jsonl with exact arithmetic: HVR of every row, the proposals of every cache, the
order/set comparison, and that no training kernel shares the target's family."""
import hashlib
import json
import sys
from collections import Counter
from fractions import Fraction as Q

RES = sys.argv[1] if len(sys.argv) > 1 else "/root/vitis/results/transfer_e3.json"
d = json.load(open(RES))
text = open(d["source"]["path"], "rb").read()
assert hashlib.sha256(text).hexdigest() == d["source"]["sha256"], "measurement file changed after scoring"
raw, p1 = {}, {}
for r in map(json.loads, text.decode().splitlines()):
    assert r["kernel"].split("_")[1] == r["family"] and r["order_id"] not in raw.get(r["kernel"], {})
    raw.setdefault(r["kernel"], {})[r["order_id"]] = r
    if r["phase"] == 1:
        p1.setdefault(r["kernel"], set()).add(r["order_id"])
fam = {k: next(iter(rs.values()))["family"] for k, rs in raw.items()}
assert len(fam) == 32 and len(set(fam.values())) == 8 and all(len(v) == 68 for v in p1.values())
ar = lambda r: Q(r["lut"], 63400) + Q(r["ff"], 126800) + Q(r["dsp"], 240) + Q(r["bram"], 270)
P = {}
for k, rs in raw.items():
    b = rs["BASE"]
    if b["status"] != "ok":
        assert k not in {r["target"] for r in d["rows"]} and d["kernels"][k]["baseline_hvr"] is None
        continue
    assert all(r["latency_source"] == "cosim" for r in rs.values() if r["status"] == "ok")
    P[k] = {c: (ar(r) / ar(b), Q(r["latency"], b["latency"])) for c, r in rs.items() if r["status"] == "ok"}
    assert set(d["kernels"][k]["denominator"]) == set(P[k]), k


def area_under(points, ref):          # exact union of boxes, by x-strips (not the sweep used in common/)
    pts = {p for p in points if p[0] < ref[0] and p[1] < ref[1]}
    xs = sorted({p[0] for p in pts}) + [ref[0]]
    return sum((x2 - x1) * (ref[1] - min(p[1] for p in pts if p[0] <= x1)) for x1, x2 in zip(xs, xs[1:]))


one, METS = (Q(1), Q(1)), ("hvr", "hvr_worst_ref")
REF, DEN, memo = {}, {}, {}
for k in P:
    pts = list(P[k].values())
    REF[k] = {"hvr": (Q(11, 10),) * 2, "hvr_worst_ref": tuple(max(p[i] for p in pts) * Q(11, 10) for i in (0, 1))}
    DEN[k] = {m: area_under(pts, r) for m, r in REF[k].items()}


def hvr(t, m, picks):
    pk = frozenset(P[t][c] for c in picks if c in P[t])
    if (t, m, pk) not in memo:
        memo[t, m, pk] = float(area_under(pk | {one}, REF[t][m]) / DEN[t][m])
    return memo[t, m, pk]


built = {}


def rebuilt(train, members, nearest, merge):
    key = (train, members, merge)
    if key not in built:
        conds = set.intersection(*(p1[k] for k in train)) - {"BASE"}
        n_ = len(members)
        M = {c: tuple(sum(P[k].get(c, one)[i] for k in members) / n_ for i in (0, 1)) for c in conds}
        vals = set(M.values())
        good = {v for v in vals if not any(q[0] <= v[0] and q[1] <= v[1] and q != v for q in vals)}
        if merge:
            first = {}
            for c in sorted(M):
                first.setdefault(M[c], c)
            M = {c: v for v, c in first.items()}
        built[key] = {c: sum(v) for c, v in M.items() if v in good}
    S = built[key]
    own = (lambda c: sum(P[nearest].get(c, one))) if nearest else S.get
    return sorted(S, key=lambda c: (own(c), S[c], c))[:4]


err = bad = n = diff = checked = 0
for merge, rows in ((False, d["rows"]), (True, d["rows_distinct"])):
    for r in rows:
        t = r["target"]
        want_train = sorted(k for k in P if fam[k] != fam[t])
        if r["train"] != (want_train if r["cluster"] else []) or not set(r["cluster"]) <= set(want_train):
            bad += 1
        assert set(r["picks"]) <= p1[t] - {"BASE"} and len(set(r["picks"])) == len(r["picks"])
        for m in METS:
            for b, v in r[m].items():
                err = max(err, abs(hvr(t, m, r["picks"][:int(b)]) - v)); n += 1
        if r["cluster"]:
            checked += 1
            assert (r["rank"] == "nearest") == (r["nearest"] is not None)
            want = rebuilt(tuple(want_train), tuple(r["cluster"]), r["nearest"], merge)
            diff += want != r["picks"]
            if want != r["picks"] and diff <= 5:
                print("picks differ:", t, r["method"], r["rank"], r["repeat"], r["picks"], want)
# order vs set
main = {r["target"]: r["picks"] for r in d["rows"] if (r["method"], r["rank"]) == ("cache_hw", "nearest")}
assert {r["target"]: r["picks"] for r in d["order_vs_set"]["rows"]} == main
for r in d["order_vs_set"]["rows"]:
    t = r["target"]
    for s in r["set_picks"]:
        for o, x in zip(r["picks"], s):
            a, b = raw[t][o]["passes"].split(), raw[t][x]["passes"].split()
            assert Counter(a) == Counter(b) and ((a != b) if r["n_perms"][o] else o == x), (t, o, x)
    for i, o in enumerate(r["picks"]):
        assert len({s[i] for s in r["set_picks"]}) == max(1, r["n_perms"][o])
    for m in METS:
        for b, v in r[m].items():
            reps = [hvr(t, m, s[:int(b)]) for s in r["set_picks"]]
            err = max(err, abs(hvr(t, m, r["picks"][:int(b)]) - v["order"]), abs(sum(reps) / 3 - v["set"])); n += 2
# summaries: family means, then their mean, per repeat
for rows, summ in ((d["rows"], d["summary"]), (d["rows_distinct"], d["summary_distinct"])):
    cell = {}
    for r in rows:
        for m in METS:
            for b, v in r[m].items():
                cell.setdefault((r["method"], r["rank"], m, int(b)), {}).setdefault(r["repeat"], {})[r["target"]] = v
    avg = lambda v: sum(v) / len(v)
    for s in summ:
        for scope, ks in (("overall", set(P)), ("overall_room", {k for k in P if hvr(k, "hvr", []) <= 0.999})):
            per = []
            for rep in cell[s["method"], s["rank"], s["metric"], s["b"]].values():
                g = {}
                for k, v in rep.items():
                    if k in ks:
                        g.setdefault(fam[k], []).append(v)
                if g:
                    per.append(avg([avg(v) for v in g.values()]))
            if not per:
                assert s[scope] is None
                continue
            for got, want in ((s[scope]["mean"], avg(per)), (s[scope]["min"], min(per)), (s[scope]["max"], max(per))):
                err = max(err, abs(got - want)); n += 1
print(f"{n} values, max abs error {err:.2e}, leaking rows {bad}, proposal mismatches {diff} of {checked} cache rows")
sys.exit(err > 1e-9 or bad > 0 or diff > 0)
