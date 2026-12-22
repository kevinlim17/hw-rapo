"""Independent check of results/c3_feasible.json (round3.seed.yaml v1.0.0 C3). No synthesis, no Vitis.

python3 experiments/r3_c3_feasible/verify.py [--results <dir>]

Rebuilds every point from the raw measurement files with its own loaders, its own 2-D hypervolume and its own family
means; it imports nothing from common/transfer.py, common/hlsyn_data.py or the Gate drivers. Checks:
  source hashes; room (24, = nsga2_gate2.json kernels, = baseline HVR <= 0.999 in the published transfer results);
  excluded (room kernels with no ok measurement that fits, from all measurement files); the constrained tables (a)
  and their left-out kernels / dropped families; the unconstrained tables (b) against c3_feasible.json and, to 3
  decimals, against the published results; best improvement (c) and oracle; eps share (d); every JSONL line parses;
  runtime under 600 s. Exit code 0 only when everything holds.
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CAP = {"lut": 63400, "ff": 126800, "dsp": 240, "bram": 270}
REF = (1.1, 1.1)
MARGIN = 1.1
HEADROOM = 0.999
BUDGETS = (1, 2, 4)
COUNTS = (20, 50, 100, 200)
EPS = 0.01
TOL = 1e-9
TRANSFER = {"hlsyn_internal": "transfer_hlsyn_internal.json", "e3": "transfer_e3.json", "cross": "transfer_cross.json"}
GATES = {"gate2": "nsga2_gate2.json", "gate3": "nsga2_gate3.json"}
G2, G3 = "nsga2_gate2_measurements.jsonl", "nsga2_gate3_measurements.jsonl"
GATE_METHODS = {"gate2": {"nsga2": (G2, "nsga2"), "random": (G2, "random")},
                "gate3": {"warm": (G3, "warm"), "cold": (G2, "nsga2"), "random": (G2, "random")}}
FAIL = []


def check(what, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + what + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        FAIL.append(what)


def jsonl(path):
    out = []
    for i, line in enumerate(Path(path).read_text().splitlines(), 1):
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                check(f"{Path(path).name}:{i} parses", False)
    return out


def area(v):
    return v["lut"] / CAP["lut"] + v["ff"] / CAP["ff"] + v["dsp"] / CAP["dsp"] + v["bram"] / CAP["bram"]


def fit(v):
    return v["lut"] <= CAP["lut"] and v["ff"] <= CAP["ff"] and v["dsp"] <= CAP["dsp"] and v["bram"] <= CAP["bram"]


def sw(r):
    return {"lut": r["LUT"], "ff": r["FF"], "dsp": r["DSP"], "bram": r["BRAM"]}


def hv(points, ref):
    """Area dominated by the points (minimisation) inside the box below ref: x-strips of the staircase."""
    P = sorted({p for p in points if p[0] < ref[0] and p[1] < ref[1]})
    if not P:
        return 0.0
    xs = [p[0] for p in P] + [ref[0]]
    total, ymin = 0.0, ref[1]
    for i, p in enumerate(P):
        ymin = min(ymin, p[1])
        total += (xs[i + 1] - xs[i]) * (ref[1] - ymin)
    return total


def hvr(picks, denom, ref):
    return hv([*picks, (1.0, 1.0)], ref) / hv([*denom, (1.0, 1.0)], ref)


def worst_ref(denom):
    pts = [*denom, (1.0, 1.0)]
    return (max(p[0] for p in pts) * MARGIN, max(p[1] for p in pts) * MARGIN)


def front(points):
    P = set(points)
    return [p for p in P if not any(q != p and q[0] <= p[0] and q[1] <= p[1] for q in P)]


def eps_share(picks, denom):
    F = front([*denom, (1.0, 1.0)])
    P = [*picks, (1.0, 1.0)]
    return sum(any(p[0] <= (1 + EPS) * q[0] and p[1] <= (1 + EPS) * q[1] for p in P) for q in F) / len(F)


def improvement(points):
    P = [*points, (1.0, 1.0)]
    return {"area": 100 * (1 - min(p[0] for p in P)), "latency": 100 * (1 - min(p[1] for p in P))}


def diff(a, b):
    """Largest absolute difference between two nested structures (None must match None)."""
    if isinstance(a, dict):
        if set(a) != set(b):
            return float("inf")
        return max([diff(a[k], b[k]) for k in a] or [0.0])
    if isinstance(a, (list, tuple)):
        if len(a) != len(b):
            return float("inf")
        return max([diff(x, y) for x, y in zip(a, b)] or [0.0])
    if a is None or b is None:
        return 0.0 if a is b else float("inf")
    if isinstance(a, (int, float)):
        return abs(a - b)
    return 0.0 if a == b else float("inf")


def same_3dp(a, b):
    if isinstance(a, dict):
        return set(a) == set(b) and all(same_3dp(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(same_3dp(x, y) for x, y in zip(a, b))
    if isinstance(a, float) or isinstance(b, float):
        return a is not None and b is not None and round(a, 3) == round(b, 3)
    return a == b


# ------------------------------------------------------------------ raw points
def sweep_points(res):
    """HLSyn sweep: kernel -> condition 'name|pass...' -> (ratio point, fits); baseline (area, latency)."""
    rows = json.loads((res / "hlsyn_sweep_results.json").read_text())
    base, out = {}, {}
    for r in rows:
        if r["name"] == "baseline" and r["status"] == "ok":
            lat = r["latency_cosim_cycles" if r["mode"] == "cosim" else "latency_est_cycles"]
            if isinstance(lat, int):
                base[r["kernel"]] = (area(sw(r)), lat)
    for r in rows:
        k, lat = r["kernel"], r["latency_cosim_cycles" if r["mode"] == "cosim" else "latency_est_cycles"]
        if k in base and r["status"] == "ok" and isinstance(lat, int):
            out.setdefault(k, {})["|".join([r["name"], *r["pass_seq"]])] = (
                (area(sw(r)) / base[k][0], lat / base[k][1]), fit(sw(r)))
    return out, base, {r["kernel"]: r["mode"] for r in rows}


def e3_points(res):
    rows = sorted(jsonl(res / "transfer_e3_measurements.jsonl"), key=lambda r: (r["kernel"], r["phase"], r["order_id"]))
    last = {}
    for r in rows:
        last[r["kernel"], r["order_id"]] = r
    good = lambda r: r["status"] == "ok" and r.get("area") and r.get("latency")
    out = {}
    for (k, c), r in last.items():
        b = last.get((k, "BASE"))
        if b and good(b) and good(r):
            out.setdefault(k, {})[c] = ((r["area"] / b["area"], r["latency"] / b["latency"]), fit(r))
    return out


def transfer_points(name, res, sweep, sbase, mode):
    if name == "hlsyn_internal":
        return {k: dict(v) for k, v in sweep.items()}
    if name == "e3":
        return e3_points(res)
    out = {k: dict(v) for k, v in sweep.items()}
    for r in sorted(jsonl(res / "transfer_cross_measurements.jsonl"), key=lambda r: (r["kernel"], r["order_id"])):
        k = r["kernel"]
        if r["status"] == "ok" and r.get("area") and r.get("latency"):
            out[k][r["order_id"]] = ((r["area"] / sbase[k][0], r["latency"] / sbase[k][1]), fit(r))
    return out


# ------------------------------------------------------------------ transfer tables
def fam_table(cells, fam, room):
    """cells[(method, rank, b)][repeat][kernel] = value -> family means then their mean per repeat, mean/min/max."""
    out = {}
    for key, reps in cells.items():
        per, fams = {"all": [], "room": []}, {}
        for rep in reps.values():
            for scope in per:
                g = {}
                for k, v in rep.items():
                    if scope == "all" or k in room:
                        g.setdefault(fam[k], []).append(v)
                fm = {f: sum(v) / len(v) for f, v in g.items()}
                per[scope].append(sum(fm.values()) / len(fm) if fm else None)
                for f, v in fm.items():
                    fams.setdefault((scope, f), []).append(v)
        red = lambda v: {"mean": sum(v) / len(v), "min": min(v), "max": max(v)} if v and v[0] is not None else None
        out[key] = dict(overall=red(per["all"]), overall_room=red(per["room"]),
                        family={f: red(v) for (s, f), v in sorted(fams.items()) if s == "all"},
                        family_room={f: red(v) for (s, f), v in sorted(fams.items()) if s == "room"})
    return out


def as_map(summary, metric):
    return {(s["method"], s["rank"], s["b"]): {x: s[x] for x in ("overall", "overall_room", "family", "family_room")}
            for s in summary if s["metric"] == metric}


def verify_transfer(name, res, C, sweep, sbase, mode):
    P = json.loads((res / TRANSFER[name]).read_text())
    pts = transfer_points(name, res, sweep, sbase, mode)
    E = C["experiments"][name]
    kernels = {k: v for k, v in P["kernels"].items() if v.get("denominator") is not None}
    check(f"{name}: denominators rebuild from raw measurements",
          all(sorted(pts.get(k, {})) == v["denominator"] for k, v in kernels.items()))
    fam = {k: v["family"] for k, v in kernels.items()}
    room = {k for k, v in kernels.items() if v["baseline_hvr"] <= HEADROOM}
    no_fit = sorted(k for k in kernels if not any(f for _, f in pts[k].values()))
    check(f"{name}: kernels with no fitting point = {no_fit}", E["no_fit"] == no_fit and E["n_no_fit"] == len(no_fit))
    kept_fams = {fam[k] for k in kernels if k not in no_fit}
    check(f"{name}: dropped families", E["families_dropped"] == sorted({fam[k] for k in no_fit} - kept_fams))
    for v in ("constrained", "unconstrained"):
        tab = E["variants"][v]
        ks = [k for k in kernels if v == "unconstrained" or k not in no_fit]
        obj = {k: {c: p for c, (p, f) in pts[k].items() if v == "unconstrained" or f} for k in ks}
        D = {k: list(obj[k].values()) for k in ks}
        refs = {k: {"hvr": REF, "hvr_worst_ref": worst_ref(D[k])} for k in ks}
        den = {(k, m): hv([*D[k], (1.0, 1.0)], r) for k in ks for m, r in refs[k].items()}
        for part, skey in (("rows", "summary"), ("rows_distinct", "summary_distinct")):
            cells = {m: {} for m in ("hvr", "hvr_worst_ref", "eps")}
            imp = {}
            for r in P[part]:
                t = r["target"]
                if t not in obj:
                    continue
                for b in BUDGETS:
                    picks = [obj[t][c] for c in r["picks"][:b] if c in obj[t]]
                    key = (r["method"], r["rank"], b)
                    for m, ref in refs[t].items():
                        val = hv([*picks, (1.0, 1.0)], ref) / den[t, m]
                        cells[m].setdefault(key, {}).setdefault(r["repeat"], {})[t] = val
                    cells["eps"].setdefault(key, {}).setdefault(r["repeat"], {})[t] = eps_share(picks, D[t])
                    if part == "rows":
                        i = improvement(picks)
                        c = imp.setdefault((r["method"], r["rank"], b, t), {"area": [], "latency": []})
                        c["area"].append(i["area"])
                        c["latency"].append(i["latency"])
            mine = {m: fam_table(cells[m], fam, room) for m in cells}
            got = {"hvr": as_map(tab[skey], "hvr"), "hvr_worst_ref": as_map(tab[skey], "hvr_worst_ref"),
                   "eps": as_map(tab[f"eps_{skey}"], "eps")}
            for m in mine:
                d = diff(mine[m], got[m])
                check(f"{name} {v} {skey} {m}: recomputed (max diff {d:.1e})", d < TOL, f"{d}")
            if v == "constrained":
                fams = {f for s in tab[skey] for f in s["family"]}
                check(f"{name} {v} {skey}: no left-out kernel's family remains",
                      not fams & ({fam[k] for k in no_fit} - kept_fams))
            if v == "unconstrained":
                pub = {"hvr": as_map(P[skey], "hvr"), "hvr_worst_ref": as_map(P[skey], "hvr_worst_ref")}
                check(f"{name} unconstrained {skey} = published to 3 decimals (b)",
                      all(same_3dp(got[m], pub[m]) for m in pub))
            if part == "rows":
                red = lambda x: {"mean": sum(x) / len(x), "min": min(x), "max": max(x)}
                mi = {key: {"area": red(c["area"]), "latency": red(c["latency"])} for key, c in imp.items()}
                gi = {(e["method"], e["rank"], e["b"], e["kernel"]): {"area": e["area"], "latency": e["latency"]}
                      for e in tab["improvement"]}
                d = diff(mi, gi)
                check(f"{name} {v} best improvement per kernel (c) (max diff {d:.1e})", d < TOL, f"{d}")
                d = diff({k: improvement(D[k]) for k in ks}, tab["oracle"])
                check(f"{name} {v} oracle improvement (max diff {d:.1e})", d < TOL, f"{d}")


# ------------------------------------------------------------------ gates
def verify_gates(res, C, sweep, sbase, mode, excluded_expected):
    G2J = json.loads((res / GATES["gate2"]).read_text())
    room = sorted(G2J["kernels"])
    info = {k: G2J["kernels"][k] for k in room}
    base = {}
    for k in room:
        if info[k]["suite"] == "hlsyn":
            base[k] = sbase[k]
    for r in jsonl(res / "transfer_e3_measurements.jsonl"):
        if r["kernel"] in info and r["order_id"] == "BASE" and r["phase"] == 1:
            base[r["kernel"]] = (r["area"], r["latency"])
    check("gate baselines: one per room kernel", sorted(base) == room)

    def pt(r, k):
        if r["status"] != "ok" or not (r.get("area") and r.get("latency")) or r.get("latency_source") != info[k]["mode"]:
            return None
        return (r["area"] / base[k][0], r["latency"] / base[k][1])
    pts = {k: [] for k in room}
    cond = {k: {} for k in room}
    for k in room:
        if info[k]["suite"] == "hlsyn":
            for c, (p, f) in sweep[k].items():
                pts[k].append((p, f))
                cond[k][c] = (p, f)
    files = ["transfer_e3_measurements.jsonl", "transfer_cross_measurements.jsonl"] + sorted(
        p.name for p in res.glob("nsga2_gate*_measurements.jsonl"))
    for f in files:
        for r in jsonl(res / f):
            k = r["kernel"]
            if k in info and (p := pt(r, k)):
                pts[k].append((p, fit(r)))
                if f.startswith("transfer_e3") and r["phase"] == 1:
                    cond[k][r["order_id"]] = (p, fit(r))
    check("gate denominators: sizes = published n_denominator",
          all(len(pts[k]) == info[k]["n_denominator"] for k in room))
    excluded = sorted(k for k in room if not any(f for _, f in pts[k]))
    check(f"excluded recomputed from all measurement files = {excluded}",
          excluded == C["excluded"] == excluded_expected)
    meas = {G2: jsonl(res / G2), G3: jsonl(res / G3)}
    for g, gf in GATES.items():
        P = json.loads((res / gf).read_text())
        E = C["experiments"][g]
        for v in ("constrained", "unconstrained"):
            tab = E["variants"][v]
            ks = [k for k in room if v == "unconstrained" or k not in excluded]
            check(f"{g} {v}: kernels = {len(ks)}, left out {sorted(set(room) - set(ks))}",
                  sorted(tab["kernels"]) == ks and tab["left_out"] == sorted(set(room) - set(ks)))
            mine = {}
            for k in ks:
                D = [p for p, f in pts[k] if v == "unconstrained" or f]
                refs = {"hvr": REF, "hvr_worst_ref": worst_ref(D)}
                cp = [p for p, f in (cond[k][c] for c in P["kernels"][k]["cache"]["picks"] if c in cond[k])
                      if v == "unconstrained" or f]
                kk = {"baseline_hvr": {m: hvr([], D, r) for m, r in refs.items()},
                      "cache": {"eps": eps_share(cp, D), "improvement": improvement(cp),
                                **{m: hvr(cp, D, r) for m, r in refs.items()}},
                      "oracle": improvement(D), "methods": {}}
                for m, (f, src) in GATE_METHODS[g].items():
                    rows = sorted((r for r in meas[f] if r["kernel"] == k and r["method"] == src),
                                  key=lambda r: r["eval_index"])
                    series = []
                    for r in rows:
                        p = pt(r, k)
                        series.append(p if p is not None and (v == "unconstrained" or fit(r)) else None)
                    md = {"final": {}, "eps": {}, "improvement": {}}
                    for met, ref in refs.items():
                        md[met] = {}
                        for n in COUNTS:
                            got = [p for p in series[:n] if p is not None]
                            md[met][str(n)] = hvr(got, D, ref) if n <= len(series) else None
                        md["final"][met] = hvr([p for p in series if p is not None], D, ref)
                    for n in [*COUNTS, "final"]:
                        got = [p for p in (series if n == "final" else series[:n]) if p is not None]
                        ok = n == "final" or n <= len(series)
                        md["eps"][str(n)] = eps_share(got, D) if ok else None
                        md["improvement"][str(n)] = improvement(got) if ok else None
                    kk["methods"][m] = md
                mine[k] = kk
            stored = {k: {"baseline_hvr": s["baseline_hvr"],
                          "cache": {x: s["cache"][x] for x in ("eps", "improvement", "hvr", "hvr_worst_ref")},
                          "oracle": s["oracle"],
                          "methods": {m: {x: s["methods"][m][x] for x in
                                          ("final", "eps", "improvement", "hvr", "hvr_worst_ref")}
                                      for m in s["methods"]}}
                      for k, s in tab["kernels"].items()}
            d = diff(mine, stored)
            check(f"{g} {v}: per-kernel HVR, eps, improvement recomputed (max diff {d:.1e})", d < TOL, f"{d}")
            # family means: suite:family, then mean over families
            summ = {(r["metric"], r["n"], r["method"]): r for r in tab["summary"]}
            worst = 0.0
            for (met, n, m), r in summ.items():
                vals = {}
                for k in ks:
                    if m == "cache":
                        x = mine[k]["cache"][met]
                    elif met == "eps":
                        x = mine[k]["methods"][m]["eps"][n]
                    else:
                        x = mine[k]["methods"][m]["final"][met] if n == "final" else mine[k]["methods"][m][met][n]
                    if x is not None:
                        vals.setdefault(f"{info[k]['suite']}:{info[k]['family']}", []).append((k, x))
                fm = {f: sum(x for _, x in v) / len(v) for f, v in vals.items()}
                worst = max(worst, diff(fm, r["family"]), abs(sum(fm.values()) / len(fm) - r["all"]["mean"]))
                for s in ("hlsyn", "template"):
                    sub = {f: x for f, x in fm.items() if f.startswith(s + ":")}
                    want = sum(sub.values()) / len(sub) if sub else None
                    worst = max(worst, diff(want, r[s]["mean"]))
            check(f"{g} {v}: family means recomputed (max diff {worst:.1e})", worst < TOL, f"{worst}")
            if v == "constrained":
                fams = {f for r in tab["summary"] for f in r["family"]}
                check(f"{g} constrained: no excluded kernel's family remains",
                      not fams & {f"{info[k]['suite']}:{info[k]['family']}" for k in excluded})
            else:
                ok = all(same_3dp({x: mine[k]["methods"][m][x] for x in ("hvr", "hvr_worst_ref", "final")},
                                  {x: P["kernels"][k]["methods"][m][x] for x in ("hvr", "hvr_worst_ref", "final")})
                         and same_3dp({x: mine[k]["cache"][x] for x in ("hvr", "hvr_worst_ref")},
                                      {x: P["kernels"][k]["cache"][x] for x in ("hvr", "hvr_worst_ref")})
                         for k in ks for m in GATE_METHODS[g])
                pub = {(r["metric"], r["n"], r["method"]): r for r in P["summary"]}
                ok2 = all(same_3dp(r["family"], pub[key]["family"])
                          and all(same_3dp(r[s]["mean"], pub[key][s]["mean"]) for s in ("all", "hlsyn", "template"))
                          for key, r in summ.items() if key[0] != "eps")
                check(f"{g} unconstrained per-kernel and family means = published to 3 decimals (b)", ok and ok2)
    return room


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(ROOT.parent / "results"))
    ap.add_argument("--c3", default=None, help="default <results>/c3_feasible.json")
    a = ap.parse_args()
    t0 = time.time()
    res = Path(a.results)
    C = json.loads(Path(a.c3 or res / "c3_feasible.json").read_text())
    check("c3_feasible.json: source hashes match the files now",
          all(hashlib.sha256((res / f).read_bytes()).hexdigest() == v["sha256"] for f, v in C["source"].items()))
    check("settings: eps 0.01 multiplicative, capacity, reference point",
          C["settings"]["eps"] == EPS and C["settings"]["capacity"] == CAP and tuple(C["settings"]["ref_fixed"]) == REF)
    sweep, sbase, mode = sweep_points(res)
    rooms = set()
    for f in ("transfer_hlsyn_internal.json", "transfer_e3.json"):
        rooms |= {k for k, v in json.loads((res / f).read_text())["kernels"].items()
                  if v.get("baseline_hvr") is not None and v["baseline_hvr"] <= HEADROOM}
    g2 = sorted(json.loads((res / GATES["gate2"]).read_text())["kernels"])
    check(f"room: {len(g2)} kernels = nsga2_gate2.json keys = baseline HVR <= 0.999",
          len(g2) == 24 and g2 == sorted(rooms) == C["room"])
    # excluded from every ok measurement of the room kernels, any file
    ok_fit = {k: False for k in g2}
    for r in json.loads((res / "hlsyn_sweep_results.json").read_text()):
        if r["kernel"] in ok_fit and r["status"] == "ok":
            ok_fit[r["kernel"]] |= fit(sw(r))
    for f in ["transfer_e3_measurements.jsonl", "transfer_cross_measurements.jsonl"] + sorted(
            p.name for p in res.glob("nsga2_gate*_measurements.jsonl")):
        for r in jsonl(res / f):
            if r["kernel"] in ok_fit and r["status"] == "ok" and all(r.get(x) is not None for x in CAP):
                ok_fit[r["kernel"]] |= fit(r)
    excluded = sorted(k for k, v in ok_fit.items() if not v)
    check(f"excluded (room kernels with no fitting ok measurement) = {excluded}", excluded == C["excluded"])
    for name in TRANSFER:
        verify_transfer(name, res, C, sweep, sbase, mode)
    verify_gates(res, C, sweep, sbase, mode, excluded)
    el = time.time() - t0
    check(f"verify finished in {el:.0f} s (< 600 s)", el < 600)
    print(f"{'ALL PASS' if not FAIL else f'{len(FAIL)} FAILED'}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
