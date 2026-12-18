"""Independent check of nsga2_gate2.json: imports nothing from common/. From the raw measurement files it recomputes,
with exact arithmetic and an x-strip hypervolume (not the sweep in common/pareto.py), every kernel's denominator,
reference points, the HVR of each method after 20/50/100/200 evaluations and at the end, the v1.4.0 cache HVR, the
evaluation count at which the cache HVR is reached, failure counts, the family means and the τ marks.

python3 experiments/n2_set_search/verify.py [/root/vitis/results/nsga2_gate2.json]
"""
import hashlib
import json
import sys
from collections import Counter
from fractions import Fraction as Q
from pathlib import Path

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/vitis/results/nsga2_gate2.json")
TOL = 1e-9
d = json.loads(OUT.read_text())
S = d["settings"]
raw = {}
for name, s in d["source"].items():
    if name == "published":
        for suite, p in s.items():
            raw["published:" + suite] = Path(p["path"]).read_bytes()
            assert hashlib.sha256(raw["published:" + suite]).hexdigest() == p["sha256"], f"{p['path']} changed"
        continue
    raw[name] = Path(s["path"]).read_bytes()
    assert hashlib.sha256(raw[name]).hexdigest() == s["sha256"], f"{s['path']} changed after scoring"
res_dir = Path(d["source"]["gate2_measurements"]["path"]).parent
want_files = {p.name for p in res_dir.glob("nsga2_gate*_measurements.jsonl")} | (
    {"transfer_cross_measurements.jsonl"} if (res_dir / "transfer_cross_measurements.jsonl").exists() else set())
point_files = sorted(n for n in d["source"] if n.endswith(".jsonl") and n not in ("gate2_measurements",))
assert want_files <= set(point_files), f"measurement files not in the denominator: {want_files - set(point_files)}"
jsonl = lambda name: [json.loads(x) for x in raw[name].decode().splitlines() if x.strip()]
util = lambda l, f, s, b: Q(l, 63400) + Q(f, 126800) + Q(s, 240) + Q(b, 270)

# targets: room to improve in the published v1.4.0 results
tg = {}
for suite in ("hlsyn", "template"):
    pub = json.loads(raw["published:" + suite])
    for k, v in pub["kernels"].items():
        if v.get("baseline_hvr") is not None and v["baseline_hvr"] <= 0.999:
            tg[k] = (suite, v["family"], v["mode"])
assert set(tg) == set(d["kernels"]), set(tg) ^ set(d["kernels"])
n_suite = Counter(s for s, _, _ in tg.values())

# baselines and the existing conditions
sweep = json.loads(raw["hlsyn_sweep_results.json"])
LAT = {"cosim": "latency_cosim_cycles", "csynth": "latency_est_cycles"}
B, P, C = {}, {k: [] for k in tg}, {k: {} for k in tg}
for r in sweep:
    if r["kernel"] in tg and r["name"] == "baseline":
        assert r["mode"] == tg[r["kernel"]][2]
        B[r["kernel"]] = (util(r["LUT"], r["FF"], r["DSP"], r["BRAM"]), r[LAT[r["mode"]]])
e3 = jsonl("transfer_e3_measurements.jsonl")
for r in e3:
    if r["kernel"] in tg and r["order_id"] == "BASE" and r["phase"] == 1:
        B[r["kernel"]] = (util(r["lut"], r["ff"], r["dsp"], r["bram"]), r["latency"])
assert set(B) == set(tg)
for r in sweep:
    k = r["kernel"]
    if k in tg and r["status"] == "ok" and isinstance(r[LAT[r["mode"]]], int):
        p = (util(r["LUT"], r["FF"], r["DSP"], r["BRAM"]) / B[k][0], Q(r[LAT[r["mode"]]], B[k][1]))
        P[k].append(p)
        C[k]["|".join([r["name"]] + r["pass_seq"])] = p


def pt(r):
    k = r["kernel"]
    if r["status"] != "ok":
        return r["status"], None
    if not (r.get("area") and r.get("latency")) or r.get("latency_source") != tg[k][2]:
        return "no_value", None
    return "ok", (util(r["lut"], r["ff"], r["dsp"], r["bram"]) / B[k][0], Q(r["latency"], B[k][1]))


for name in point_files:
    for r in jsonl(name):
        if r["kernel"] in tg:
            lab, p = pt(r)
            if p:
                P[r["kernel"]].append(p)
                if name == "transfer_e3_measurements.jsonl" and r["phase"] == 1:
                    C[r["kernel"]][r["order_id"]] = p


def hv(points, ref):
    """Union of the boxes [p, ref], in vertical strips between consecutive x values."""
    pts = sorted(p for p in set(points) if p[0] < ref[0] and p[1] < ref[1])
    tot, low, i = Q(0), ref[1], 0
    xs = sorted({p[0] for p in pts}) + [ref[0]]
    for x1, x2 in zip(xs, xs[1:]):
        while i < len(pts) and pts[i][0] <= x1:
            low = min(low, pts[i][1]); i += 1
        tot += (x2 - x1) * (ref[1] - low)
    return tot


one = (Q(1), Q(1))
meas = jsonl("nsga2_gate2_measurements.jsonl")
err, n = 0.0, 0


def chk(got, want):
    global err, n
    n += 1
    if want is None or got is None:
        assert got is None and want is None, (got, want)
        return
    err = max(err, abs(got - float(want)))


pub_picks = {}
for suite in ("hlsyn", "template"):
    for r in json.loads(raw["published:" + suite])["rows"]:
        if r["target"] in tg and r["method"] == "cache_hw" and r["rank"] == "nearest" and r["repeat"] is None:
            pub_picks[r["target"]] = r["picks"][:4]
tau = json.loads(Path(S["tau_source"]).read_text())["tau_rel"]
assert tau == S["tau"]
methods = S["methods"]
V = {}                                   # (kernel, metric, n, method) -> exact value
for k, kk in d["kernels"].items():
    D = P[k]
    assert len(D) == kk["n_denominator"], (k, len(D), kk["n_denominator"])
    refs = {"hvr": (Q(11, 10), Q(11, 10)), "hvr_worst_ref": tuple(max(p[i] for p in D + [one]) * Q(11, 10) for i in (0, 1))}
    for i in (0, 1):
        chk(kk["ref_worst"][i], refs["hvr_worst_ref"][i])
    den = {m: hv(D + [one], r) for m, r in refs.items()}
    hvr = lambda pts, m: hv(list(pts) + [one], refs[m]) / den[m]
    assert kk["cache"]["picks"] == pub_picks[k]
    cp = [C[k][c] for c in pub_picks[k] if c in C[k]]
    assert len(cp) == kk["cache"]["picks_ok"]
    for m in refs:
        V[k, m, "cache"] = hvr(cp, m)
        chk(kk["cache"][m], V[k, m, "cache"])
        chk(kk["baseline_hvr"][m], hvr([], m))
    for meth in methods:
        rows = sorted((r for r in meas if r["kernel"] == k and r["method"] == meth), key=lambda r: r["eval_index"])
        assert [r["eval_index"] for r in rows] == list(range(1, len(rows) + 1))
        assert len({r["passes"] for r in rows}) == len(rows), "a set was counted twice"
        md = kk["methods"][meth]
        assert md["n_evals"] == len(rows)
        lab = [pt(r) for r in rows]
        f = Counter(l for l, _ in lab if l != "ok")
        assert dict(f) == md["failures"], (k, meth, dict(f), md["failures"])
        ser = [p for _, p in lab]
        at = lambda c, m: hvr([p for p in ser[:c] if p], m)
        for m in refs:
            for c in S["eval_counts"]:
                want = at(c, m) if c <= len(ser) else None
                chk(md[m][str(c)], want)
                V[k, m, str(c), meth] = want
            V[k, m, "final", meth] = at(len(ser), m)
            chk(md["final"][m], V[k, m, "final", meth])
            goal, r = float(V[k, m, "cache"]) - 1e-12, md["reach"][m]
            if r == "not reached":
                assert float(V[k, m, "final", meth]) < goal, (k, meth, m)
            else:
                assert float(at(r, m)) >= goal and (r == 0 or float(at(r - 1, m)) < goal), (k, meth, m, r)
            n += 1
    for m in refs:
        for c in [*map(str, S["eval_counts"]), "final"]:
            val = {x: V[k, m, c, x] for x in methods}
            got = kk["diff"][f"{m}@{c}"]
            exp = {}
            if "nsga2" in val and "random" in val and None not in (val["nsga2"], val["random"]):
                exp["nsga2-random"] = val["nsga2"] - val["random"]
            for x in methods:
                if val[x] is not None:
                    exp[f"{x}-cache"] = val[x] - V[k, m, "cache"]
            assert set(got) == set(exp), (k, m, c)
            for x, v in exp.items():
                chk(got[x]["diff"], v)
                assert got[x]["below_tau"] == (abs(float(v)) < tau) or abs(abs(float(v)) - tau) < TOL


def fam_mean(vals, scope):
    g = {}
    for k, v in vals.items():
        if v is not None and scope in ("all", tg[k][0]):
            g.setdefault(tg[k][0] + ":" + tg[k][1], []).append(v)
    fm = {f: sum(v) / len(v) for f, v in g.items()}
    return (sum(fm.values()) / len(fm) if fm else None), fm, sum(len(v) for v in g.values())


cell = {}
for row in d["summary"]:
    m, c, meth = row["metric"], row["n"], row["method"]
    vals = {k: (V[k, m, "cache"] if meth == "cache" else V[k, m, c, meth]) for k in tg}
    cell[m, c, meth] = {}
    for scope in ("all", "hlsyn", "template"):
        mean, fm, cnt = fam_mean(vals, scope)
        chk(row[scope]["mean"], mean)
        assert row[scope]["n_kernels"] == cnt
        cell[m, c, meth][scope] = mean
        if scope == "all":
            assert set(row["family"]) == set(fm)
            for f, v in fm.items():
                chk(row["family"][f], v)
for row in d["summary"]:
    for other in {"nsga2": ("random", "cache"), "random": ("cache",)}.get(row["method"], ()):
        for scope in ("all", "hlsyn", "template"):
            a, b = cell[row["metric"], row["n"], row["method"]][scope], cell.get((row["metric"], row["n"], other), {}).get(scope)
            if a is not None and b is not None:
                x = row[scope][f"minus_{other}"]
                chk(x["diff"], a - b)
                assert x["below_tau"] == (abs(float(a - b)) < tau) or abs(abs(float(a - b)) - tau) < TOL
for r in d["reach"]:
    ks = [k for k in tg if r["scope"] in ("all", tg[k][0])]
    got = [d["kernels"][k]["methods"][r["method"]]["reach"][r["metric"]] for k in ks]
    got = [g for g in got if g != "not reached"]
    assert r["n_kernels"] == len(ks) and r["reached"] == len(got)
    chk(r["mean_evals_when_reached"], Q(sum(got), len(got)) if got else None)
print(f"{n} values, max abs error {err:.2e}, {len(tg)} kernels ({dict(n_suite)}), {len(meas)} gate 2 evaluations")
sys.exit(err > TOL)
