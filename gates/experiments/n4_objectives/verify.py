"""Independent check of nsga2_gate4.json: imports nothing from common/ or from run.py. From the raw measurement files it
recomputes, in integers (objective i is scaled by 10 x its baseline, so the hypervolume ratio is an exact fraction) and
with a recursive slicing hypervolume (run.py uses exclusive contributions), every kernel's denominator, dropped
objectives, variation ratios, every HVR of the rescoring (a) and the pilot (b), reach counts, failure counts, family
means and τ marks; and the pilot choice (variation ratios over Gate 2, tiers, order, the other readings), the search's
objectives, and that the pilot's generation 0 is Gate 2's.

python3 experiments/n4_objectives/verify.py [/root/vitis/results/nsga2_gate4.json]
"""
import hashlib
import json
import sys
from collections import Counter
from fractions import Fraction as Q
from math import inf, prod
from pathlib import Path

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/vitis/results/nsga2_gate4.json")
TOL = 1e-9
CAP = (63400, 126800, 240, 270)
F = ("lut", "ff", "dsp", "bram", "latency")
SWEEP, E3 = "hlsyn_sweep_results.json", "transfer_e3_measurements.jsonl"
G2, G3, G4 = (f"nsga2_gate{g}_measurements.jsonl" for g in (2, 3, 4))
SRC = {"warm": (G3, "warm"), "cold": (G2, "nsga2"), "random": (G2, "random"), "obj5": (G4, "obj5")}
d = json.loads(OUT.read_text())
S = d["settings"]
assert S["ref"] == 1.1 and S["objectives"] == list(F) and tuple(S["capacity"][f] for f in F[:4]) == CAP
assert {m: tuple(v) for m, v in S["method_sources"].items()} == SRC
raw = {}
for name, s in d["source"].items():
    for key, p in ([(f"{name}:{x}", y) for x, y in s.items()] if name == "published" else [(name, s)]):
        raw[key] = Path(p["path"]).read_bytes()
        assert hashlib.sha256(raw[key]).hexdigest() == p["sha256"], f"{p['path']} changed after scoring"
res_dir = Path(d["source"][G2]["path"]).parent
want = {p.name for p in res_dir.glob("nsga2_gate*_measurements.jsonl")} | {
    p.name for p in res_dir.glob("transfer_cross_measurements.jsonl")}
point_files = sorted(n for n in raw if n.endswith(".jsonl"))
assert want | {E3} == set(point_files), want ^ set(point_files)
jsonl = {n: [json.loads(x) for x in raw[n].decode().splitlines() if x.strip()] for n in point_files}
err, n = 0.0, 0


def chk(got, want):
    global err, n
    n += 1
    if want is None or got is None:
        assert got is None and want is None, (got, want)
        return
    err = max(err, abs(got - float(want)))


def same(got, want, what):
    global n
    n += 1
    assert got == want, (what, got, want)


# ---- targets, baselines, measurements (raw 5-tuples)
tg, picks = {}, {}
for suite in ("hlsyn", "template"):
    pub = json.loads(raw["published:" + suite])
    for k, v in pub["kernels"].items():
        if v.get("baseline_hvr") is not None and v["baseline_hvr"] <= 0.999:
            tg[k] = (suite, v["family"], v["mode"])
    for r in pub["rows"]:
        if r["target"] in tg and r["method"] == "cache_hw" and r["rank"] == "nearest" and r["repeat"] is None:
            picks[r["target"]] = r["picks"][:4]
LAT = {"cosim": "latency_cosim_cycles", "csynth": "latency_est_cycles"}
B, C = {}, {k: {} for k in tg}
P = {k: [] for k in tg}                  # (file, raw point)
sweep = json.loads(raw[SWEEP])
for r in sweep:
    if r["kernel"] in tg:
        p = (r["LUT"], r["FF"], r["DSP"], r["BRAM"], r[LAT[r["mode"]]])
        if r["name"] == "baseline":
            B[r["kernel"]] = p
        if r["status"] == "ok" and isinstance(p[4], int):
            P[r["kernel"]].append((SWEEP, p))
            C[r["kernel"]]["|".join([r["name"]] + r["pass_seq"])] = p


def pt(r):
    if r["status"] != "ok":
        return r["status"], None
    if not (r.get("area") and r.get("latency")) or r.get("latency_source") != tg[r["kernel"]][2]:
        return "no_value", None
    return "ok", tuple(r[f] for f in F)


for name in point_files:
    for r in jsonl[name]:
        if r["kernel"] in tg:
            _, p = pt(r)
            if name == E3 and r["phase"] == 1 and r["order_id"] == "BASE":
                B[r["kernel"]] = p
            if p:
                P[r["kernel"]].append((name, p))
                if name == E3 and r["phase"] == 1:
                    C[r["kernel"]][r["order_id"]] = p
assert set(B) == set(tg) == set(picks)


# ---- objectives as integers: 10 x baseline x normalised value; reference point = 11 x baseline
def scaled(i, v, b):
    """(scaled value, scaled reference 1.1): baseline 0 -> 1 + 100 v / capacity, scaled by 10 x capacity."""
    return (10 * v, 11 * b) if b else (10 * CAP[i] + 1000 * v, 11 * CAP[i])


def normed(i, v, b):
    return Q(v, b) if b else 1 + Q(100 * v, CAP[i])


def kept(points, b):
    return [i for i in range(5) if any(p[i] != b[i] for p in points)]


def hv(points, ref):
    """Recursive slicing along the first objective; integer arithmetic."""
    pts = {p for p in points if all(x < r for x, r in zip(p, ref))}
    if not pts:
        return 0
    if len(ref) == 1:
        return ref[0] - min(p[0] for p in pts)
    tot, act = 0, []
    xs = sorted({p[0] for p in pts})
    for x, nxt in zip(xs, xs[1:] + [ref[0]]):
        for q in {p[1:] for p in pts if p[0] == x}:
            if not any(all(a <= b for a, b in zip(o, q)) for o in act):
                act = [o for o in act if not all(a <= b for a, b in zip(q, o))] + [q]
        tot += (nxt - x) * hv(act, ref[1:])
    return tot


def ratios(points, b):
    """objective -> (min, max, exact normalised ratio or inf)."""
    out = {}
    for i, f in enumerate(F):
        lo, hi = min(p[i] for p in points), max(p[i] for p in points)
        a, z = normed(i, lo, b[i]), normed(i, hi, b[i])
        out[f] = (lo, hi, inf if a == 0 and z > 0 else z / a if z else Q(1))
    return out


def chk_var(got, want, what):
    same(set(got), set(F), what)
    for f, (lo, hi, r) in want.items():
        g = got[f]
        same((g["min"], g["max"], g["min_zero"]), (lo, hi, r == inf), (what, f))
        chk(g["ratio"], None if r == inf else r)


# ---- the pilot choice
sel = d["selection"]
R = {k: ratios([p for r in jsonl[G2] if r["kernel"] == k for p in [pt(r)[1]] if p], B[k]) for k in tg}
same(set(sel["table"]), set(tg), "selection table")
tier = {k: sum(R[k][f][0] == R[k][f][1] for f in ("dsp", "bram")) for k in tg}
for k, t in sel["table"].items():
    same((t["suite"], t["family"], t["tier"]), (*tg[k][:2], tier[k]), k)
    chk_var(t["variation"], R[k], k)
x = lambda k, *fs: prod((R[k][f][2] for f in fs), start=Q(1))
db, rest = (lambda k: -x(k, "dsp", "bram")), (lambda k: -x(k, "lut", "ff", "latency"))
KEYS = {
    "main": lambda k: (tier[k], db(k), rest(k), k),
    "either (DSP or BRAM varies, one tier)": lambda k: (tier[k] == 2, db(k), rest(k), k),
    "max(DSP, BRAM) instead of the product": lambda k: (tier[k], -max(R[k]["dsp"][2], R[k]["bram"][2]), rest(k), k),
    "fill by LUT x FF (no latency)": lambda k: (tier[k], db(k), -x(k, "lut", "ff"), k),
    "fill by max of LUT, FF, latency": lambda k: (tier[k], db(k), -max(R[k][f][2] for f in ("lut", "ff", "latency")), k),
    "fill by latency alone": lambda k: (tier[k], db(k), -R[k]["latency"][2], k),
    "fill by name (literal tie)": lambda k: (tier[k], db(k), k)}
rank = {m: {s: sorted((k for k in tg if tg[k][0] == s), key=key) for s in ("hlsyn", "template")} for m, key in KEYS.items()}
same(sel["rankings"], rank["main"], "rankings")
same(sel["filled"], {s: v[:3] for s, v in rank["main"].items()}, "filled")
same(sel["qualified"], {s: [k for k in v if tier[k] == 0][:3] for s, v in rank["main"].items()}, "qualified")
same(sel["alternatives"], {m: {s: v[:3] for s, v in r.items()} for m, r in rank.items() if m != "main"}, "alternatives")

tau = json.loads(Path(S["tau_source"]).read_text())["tau_rel"]
assert tau == S["tau"]
NS = [*map(str, S["eval_counts"]), "final"]
assert NS == ["20", "50", "100", "200", "final"]


def tau_ok(cell, v):
    chk(cell["diff"], v)
    assert cell["below_tau"] == (abs(float(v)) < tau) or abs(abs(float(v)) - tau) < TOL


def check(part, ks, pairs):
    methods = part["methods"]
    pairs = [p for p in pairs if set(p) <= set(methods)]
    same([tuple(p) for p in part["pairs"]], pairs, "pairs")
    same(set(part["kernels"]), set(ks), "kernels")
    V = {}                               # (kernel, n, method) -> exact HVR
    for k, kk in part["kernels"].items():
        b, D = B[k], [p for _, p in P[k]]
        act = kept(D, b)
        same((kk["suite"], kk["family"], kk["mode"]), tg[k], k)
        same([kk["baseline"][f] for f in F], list(b), k)
        same(kk["objectives"], [F[i] for i in act], k)
        same(kk["dropped"], [dict(objective=F[i], value=b[i]) for i in range(5) if i not in act], k)
        same(kk["zero_baseline"], [F[i] for i in range(5) if b[i] == 0], k)
        same(kk["n_denominator"], len(D), k)
        chk_var(kk["variation"], ratios(D + [b], b), k)
        ref = tuple(scaled(i, b[i], b[i])[1] for i in act)
        sc = lambda p: tuple(scaled(i, p[i], b[i])[0] for i in act)
        memo = {}

        def vol(ps):
            key = frozenset([sc(p) for p in ps] + [sc(b)])
            if key not in memo:
                memo[key] = hv(key, ref)
            return memo[key]
        den = vol(D)
        allp = {sc(p) for p in D} | {sc(b)}
        same(kk["n_front"], sum(not any(q != p and all(u <= v for u, v in zip(q, p)) for q in allp) for p in allp), k)
        hvr = lambda ps: Q(vol(ps), den)
        same(kk["cache"]["picks"], picks[k], k)
        cp = [C[k][c] for c in picks[k] if c in C[k]]
        same(kk["cache"]["picks_ok"], len(cp), k)
        V[k, "cache"] = hvr(cp)
        chk(kk["cache"]["hvr"], V[k, "cache"])
        chk(kk["baseline_hvr"]["hvr"], hvr([]))
        same(set(kk["methods"]), set(methods), k)
        for m in methods:
            rows = sorted((r for r in jsonl[SRC[m][0]] if r["method"] == SRC[m][1] and r["kernel"] == k),
                          key=lambda r: r["eval_index"])
            assert [r["eval_index"] for r in rows] == list(range(1, len(rows) + 1))
            assert len({r["passes"] for r in rows}) == len(rows), "a set was counted twice"
            md, lab = kk["methods"][m], [pt(r) for r in rows]
            same(md["n_evals"], len(rows), (k, m))
            same(md["failures"], dict(Counter(l for l, _ in lab if l != "ok")), (k, m))
            upto = lambda c: hvr([p for _, p in lab[:c] if p])
            for c in NS:
                V[k, c, m] = upto(len(rows)) if c == "final" else upto(int(c)) if int(c) <= len(rows) else None
                chk(md["final"]["hvr"] if c == "final" else md["hvr"][c], V[k, c, m])
            goal, r = float(V[k, "cache"]) - 1e-12, md["reach"]["hvr"]
            if r == "not reached":
                assert float(V[k, "final", m]) < goal, (k, m)
            else:
                assert float(upto(r)) >= goal and (r == 0 or float(upto(r - 1)) < goal), (k, m, r)
        for c in NS:
            exp = {f"{u}-{v}": V[k, c, u] - V[k, c, v] for u, v in pairs if None not in (V[k, c, u], V[k, c, v])}
            exp.update({f"{m}-cache": V[k, c, m] - V[k, "cache"] for m in methods if V[k, c, m] is not None})
            got = kk["diff"][f"hvr@{c}"]
            same(set(got), set(exp), (k, c))
            for e, v in exp.items():
                tau_ok(got[e], v)
    cell = {}
    for c in NS:
        for m in ["cache", *methods]:
            for scope in ("all", "hlsyn", "template"):
                fam = {}
                for k in ks:
                    v = V[k, "cache"] if m == "cache" else V[k, c, m]
                    if v is not None and scope in ("all", tg[k][0]):
                        fam.setdefault(tg[k][0] + ":" + tg[k][1], []).append(v)
                fm = {f: sum(v) / len(v) for f, v in fam.items()}
                cell[c, m, scope] = (sum(fm.values()) / len(fm) if fm else None, fm, sum(map(len, fam.values())))
    same(sorted((r["n"], r["method"]) for r in part["summary"]), sorted((c, m) for c in NS for m in ["cache", *methods]), "rows")
    for r in part["summary"]:
        for scope in ("all", "hlsyn", "template"):
            mean, fm, cnt = cell[r["n"], r["method"], scope]
            chk(r[scope]["mean"], mean)
            same(r[scope]["n_kernels"], cnt, scope)
            if scope == "all":
                same(set(r["family"]), set(fm), "families")
                for f, v in fm.items():
                    chk(r["family"][f], v)
            others = [v for u, v in [*pairs, *((m, "cache") for m in methods)] if u == r["method"]]
            exp = {v: mean - cell[r["n"], v, scope][0] for v in others if None not in (mean, cell[r["n"], v, scope][0])}
            same({x for x in r[scope] if x.startswith("minus_")}, {f"minus_{v}" for v in exp}, "differences")
            for v, e in exp.items():
                tau_ok(r[scope][f"minus_{v}"], e)
    same(sorted((r["method"], r["scope"]) for r in part["reach"]),
         sorted((m, s) for m in methods for s in ("all", "hlsyn", "template")), "reach rows")
    for r in part["reach"]:
        sc_ks = [k for k in ks if r["scope"] in ("all", tg[k][0])]
        got = [g for g in (part["kernels"][k]["methods"][r["method"]]["reach"]["hvr"] for k in sc_ks) if g != "not reached"]
        same((r["n_kernels"], r["reached"]), (len(sc_ks), len(got)), "reach")
        chk(r["mean_evals_when_reached"], Q(sum(got), len(got)) if got else None)
    return sum(v["n_evals"] for kk in part["kernels"].values() for v in kk["methods"].values())


want_methods = ["warm"] * (G3 in jsonl) + ["cold", "random"]
assert [m for m in d["rescoring"]["methods"]] == want_methods, d["rescoring"]["methods"]
ev = check(d["rescoring"], sorted(tg), [("warm", "cold"), ("warm", "random"), ("cold", "random")])
msg = "pilot not run"
pil = d["pilot"]
assert (pil is not None) == (G4 in jsonl)
if pil:
    s4 = json.loads(raw["gate4_search"])
    ks = s4["pilot"]
    same((pil["rule"], pil["generations_done"], pil["search_objectives"]),
         (s4["pilot_rule"], s4["generations_done"], s4["search_objectives"]), "search record")
    if pil["rule"] != "explicit":
        same(ks, [k for v in sel["filled" if pil["rule"] == "seed+fill" else "qualified"].values() for k in v], "pilot kernels")
    same({r["kernel"] for r in jsonl[G4]} <= set(ks), True, "pilot rows")
    assert pil["methods"] == (["obj5", "cold"] if jsonl[G4] else ["cold"])
    for k in ks:
        before = [F[i] for i in kept([p for f, p in P[k] if f != G4], B[k])]
        same(pil["search_objectives"][k], before, k)
        same(pil["scored_not_searched"][k], [f for f in pil["kernels"][k]["objectives"] if f not in before], k)
        g0 = lambda f, m: [r["bits"] for r in jsonl[f] if (r["kernel"], r["method"], r["generation"]) == (k, m, 0)]
        if g0(G4, "obj5"):
            same(g0(G4, "obj5"), g0(G2, "nsga2"), f"{k}: generation 0 is not Gate 2's")
    msg = f"pilot {ks} ({check(pil, ks, [('obj5', 'cold')])} evaluations)"
print(f"{n} values, max abs error {err:.2e}, {len(tg)} kernels ({dict(Counter(s for s, _, _ in tg.values()))}), "
      f"rescoring {d['rescoring']['methods']} {ev} evaluations, {msg}")
sys.exit(err > TOL)
