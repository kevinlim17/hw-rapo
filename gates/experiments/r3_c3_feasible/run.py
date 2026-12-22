"""C3 of results/round3.seed.yaml v1.0.0: device-capacity rescoring of existing results. No synthesis. Exploratory.

python3 experiments/r3_c3_feasible/run.py       # -> results/c3_feasible.json (written once; a re-run only compares)
python3 experiments/r3_c3_feasible/verify.py    # independent recomputation of every number
python3 experiments/r3_c3_feasible/report.py    # C3 section of results/ROUND3_REPORT.md

Rules (Seed C3 and shared verification rule (c)-(e)):
- A measurement fits the device when every resource's utilisation is <= 1: LUT/63400, FF/126800, DSP/240, BRAM/270.
- Constrained scoring drops points that do not fit from the denominator and from the proposals alike (a proposal that
  does not fit adds nothing, as a failed run does). A kernel with no point that fits is left out of the constrained
  tables and named; a family left without kernels drops out of the family means.
- The unconstrained tables are the published scoring, recomputed; they must equal the published values to 3 decimals.
- Best absolute improvement (%) = 100 x (1 - smallest ratio to the baseline) among the proposals and the baseline,
  for area and latency separately; "oracle" is the same over the whole denominator.
- epsilon-dominance (1 %, multiplicative): a front point q is covered when some proposal or the baseline p has
  p <= 1.01 q in both objectives. Reported: covered share of the Pareto front of the denominator plus baseline.
- room = the 24 kernels with baseline HVR <= 0.999 (keys of results/nsga2_gate2.json); excluded = room kernels with no
  ok measurement that fits, in any measurement file.
Sources: the five published results (transfer_hlsyn_internal, transfer_e3, transfer_cross, nsga2_gate2, nsga2_gate3)
and the measurement files they were scored from. Nothing in results/ other than c3_feasible.json is written.
"""
import argparse
import copy
import hashlib
import importlib.util
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, hlsyn_data, transfer as T  # noqa: E402
from common.pareto import hv2d, pareto_front  # noqa: E402

SPEC = "round3.seed.yaml v1.0.0 (seed_9a2fb50d5a51) C3"
OUT = "c3_feasible.json"
RESOURCES = ("lut", "ff", "dsp", "bram")
EPS = 0.01
SWEEP, E3, CROSS = "hlsyn_sweep_results.json", "transfer_e3_measurements.jsonl", "transfer_cross_measurements.jsonl"
GATE2_MEAS, GATE3_MEAS = "nsga2_gate2_measurements.jsonl", "nsga2_gate3_measurements.jsonl"
TRANSFER = {"hlsyn_internal": "transfer_hlsyn_internal.json", "e3": "transfer_e3.json", "cross": "transfer_cross.json"}
GATES = {"gate2": "nsga2_gate2.json", "gate3": "nsga2_gate3.json"}
GATE_METHODS = {"gate2": {"nsga2": (GATE2_MEAS, "nsga2"), "random": (GATE2_MEAS, "random")},
                "gate3": {"warm": (GATE3_MEAS, "warm"), "cold": (GATE2_MEAS, "nsga2"), "random": (GATE2_MEAS, "random")}}
VARIANTS = ("constrained", "unconstrained")
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load_n2():
    spec = importlib.util.spec_from_file_location("r3c3_n2", ROOT / "experiments" / "n2_set_search" / "run.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_jsonl_strict(path) -> list[dict]:
    """Every line must parse (r3 rule for truncated JSONL); the shared read_jsonl drops bad lines silently."""
    out = []
    for i, line in enumerate(Path(path).read_text().splitlines(), 1):
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as e:
                sys.exit(f"{path}:{i}: line does not parse ({e}); not scored")
    return out


def utilisation(v: dict) -> float:
    return max(v[r] / config.CAP[r] for r in RESOURCES)


def fits(v: dict) -> bool:
    return all(v[r] / config.CAP[r] <= 1 for r in RESOURCES)


def sweep_res(r) -> dict:
    return dict(lut=r["LUT"], ff=r["FF"], dsp=r["DSP"], bram=r["BRAM"])


def eps_share(picks, denom) -> float:
    front = pareto_front([*denom, T.BASE])
    P = [*picks, T.BASE]
    return sum(any(p[0] <= (1 + EPS) * q[0] and p[1] <= (1 + EPS) * q[1] for p in P) for q in front) / len(front)


def improvement(points) -> dict:
    P = [*points, T.BASE]
    return dict(area=100 * (1 - min(p[0] for p in P)), latency=100 * (1 - min(p[1] for p in P)))


def red(v):
    return {"mean": sum(v) / len(v), "min": min(v), "max": max(v)} if v else None


# ------------------------------------------------------------------ transfer experiments (stage 1-3 of transfer.seed)
def transfer_points(name, res):
    """obj[k][cid] ratio point and fit[k][cid] for every condition of the published experiment, rebuilt as it was."""
    if name in ("hlsyn_internal", "cross"):
        rows = json.loads((res / SWEEP).read_text())
        obj, _, _ = hlsyn_data.load(res / SWEEP)
        obj = {k: dict(v) for k, v in obj.items()}
        fit = {k: {} for k in obj}
        for r in rows:
            c = hlsyn_data.cid(r)
            if r["kernel"] in obj and c in obj[r["kernel"]]:
                fit[r["kernel"]][c] = fits(sweep_res(r))
        if name == "cross":
            info = {k: v for k, v in hlsyn_data.load(res / SWEEP)[2].items()}
            base = {}
            for r in rows:
                if r["name"] == "baseline":
                    lat = r["latency_cosim_cycles" if r["mode"] == "cosim" else "latency_est_cycles"]
                    base[r["kernel"]] = (hlsyn_data.area_of(sweep_res(r)), lat)
            for r in sorted(read_jsonl_strict(res / CROSS), key=lambda r: (r["kernel"], r["order_id"])):
                k = r["kernel"]
                if r["status"] == "ok" and r["area"] and r["latency"]:
                    assert r["latency_source"] == info[k]["mode"], r["id"]
                    obj[k][r["order_id"]] = (r["area"] / base[k][0], r["latency"] / base[k][1])
                    fit[k][r["order_id"]] = fits(r)
        return obj, fit
    R = sorted(read_jsonl_strict(res / E3), key=lambda r: (r["kernel"], r["phase"], r["order_id"]))
    obj, _, _, dropped = T.from_results(R)
    last = {}
    for r in R:
        last[r["kernel"], r["order_id"]] = r          # from_results keeps the last row of each condition
    fit = {k: {c: fits(last[k, c]) for c in obj[k]} for k in obj}
    return obj, fit


def summarise_metric(rows, key, fam, base_hvr):
    """transfer.summarise for one per-budget metric (family means, then their mean, per repeat; mean/min/max)."""
    mean = lambda v: sum(v) / len(v)
    room = {k for k, v in base_hvr.items() if v <= T.HEADROOM}
    cell = {}
    for r in rows:
        for b, v in r[key].items():
            cell.setdefault((r["method"], r["rank"], int(b)), {}).setdefault(r["repeat"], {})[r["target"]] = v
    out = []
    for (m, rk, b), reps in cell.items():
        per = {"all": [], "room": []}
        fams = {}
        for rep in reps.values():
            for scope in per:
                g = {}
                for k, v in rep.items():
                    if scope == "all" or k in room:
                        g.setdefault(fam[k], []).append(v)
                fm = {f: mean(v) for f, v in g.items()}
                per[scope].append(mean(list(fm.values())) if fm else None)
                for f, v in fm.items():
                    fams.setdefault((scope, f), []).append(v)
        r2 = lambda v: {"mean": mean(v), "min": min(v), "max": max(v)} if v and v[0] is not None else None
        out.append(dict(method=m, rank=rk, metric=key, b=b, repeats=len(reps), overall=r2(per["all"]),
                        overall_room=r2(per["room"]),
                        family={f: r2(v) for (s, f), v in sorted(fams.items()) if s == "all"},
                        family_room={f: r2(v) for (s, f), v in sorted(fams.items()) if s == "room"}))
    return out


def rescore(rows, obj, denom):
    """Copies of the published rows with hvr / hvr_worst_ref (transfer.score, the denominator HV computed once per
    kernel), eps share and best improvement per budget."""
    D = {k: [obj[k][c] for c in denom[k] if c in obj[k]] for k in denom}
    R = {k: {"hvr": T.REF_FIXED, "hvr_worst_ref": T.ref_worst(D[k])} for k in D}
    den = {(k, m): hv2d([*D[k], T.BASE], ref) for k in D for m, ref in R[k].items()}
    out = []
    for r0 in rows:
        t = r0["target"]
        if t not in D:
            continue
        r = {f: r0[f] for f in ("target", "method", "rank", "repeat", "family", "picks")}
        for b in T.BUDGETS:
            P = [obj[t][c] for c in r["picks"][:b] if c in obj[t]]
            for m, ref in R[t].items():
                r.setdefault(m, {})[str(b)] = hv2d([*P, T.BASE], ref) / den[t, m]
            r.setdefault("eps", {})[str(b)] = eps_share(P, D[t])
            r.setdefault("improvement", {})[str(b)] = improvement(P)
        out.append(r)
    return out, D


def max_diff(a, b, path="") -> float:
    """Largest absolute difference between two nested structures of the same shape (numbers only)."""
    if isinstance(a, dict):
        assert set(a) == set(b), (path, set(a) ^ set(b))
        return max([max_diff(a[x], b[x], f"{path}.{x}") for x in a] or [0.0])
    if isinstance(a, list):
        assert len(a) == len(b), path
        return max([max_diff(x, y, path) for x, y in zip(a, b)] or [0.0])
    if isinstance(a, (int, float)) and not isinstance(a, bool) and a is not None:
        return abs(a - b)
    assert a == b, (path, a, b)
    return 0.0


def transfer_experiment(name, res):
    P = json.loads((res / TRANSFER[name]).read_text())
    obj, fit = transfer_points(name, res)
    denom = {k: v["denominator"] for k, v in P["kernels"].items() if v.get("denominator") is not None}
    for k in denom:
        assert sorted(obj[k]) == denom[k], f"{name} {k}: denominator does not rebuild"
    fam = {k: P["kernels"][k]["family"] for k in denom}
    base = T.headroom(obj, denom)
    assert max_diff({k: P["kernels"][k]["baseline_hvr"] for k in denom}, base) == 0, name
    no_fit = sorted(k for k in denom if not any(fit[k].values()))
    removed = {k: sum(not f for f in fit[k].values()) for k in denom if k not in no_fit}
    out = dict(published=TRANSFER[name], n_kernels=len(denom), no_fit=no_fit, n_no_fit=len(no_fit),
               families_dropped=sorted({fam[k] for k in no_fit} - {fam[k] for k in denom if k not in no_fit}),
               points=dict(n=sum(len(v) for v in denom.values()),
                           n_not_fitting=sum(not f for v in fit.values() for f in v.values()),
                           n_removed_in_kept_kernels=sum(removed.values())),
               variants={})
    for v in VARIANTS:
        if v == "constrained":
            objv = {k: {c: p for c, p in obj[k].items() if fit[k][c]} for k in denom if k not in no_fit}
        else:
            objv = obj
        dv = {k: denom[k] for k in objv}
        tabs = {}
        for part in ("rows", "rows_distinct"):
            rows, D = rescore(P[part], objv, dv)
            if v == "unconstrained":
                pub = {(r["target"], r["method"], r["rank"], r["repeat"], tuple(r["picks"])): r for r in P[part]}
                diff = 0.0
                for r in rows:
                    q = pub[r["target"], r["method"], r["rank"], r["repeat"], tuple(r["picks"])]
                    diff = max(diff, max_diff({m: r[m] for m in ("hvr", "hvr_worst_ref")},
                                              {m: q[m] for m in ("hvr", "hvr_worst_ref")}))
                tabs[f"{part}_max_abs_diff_to_published"] = diff
            summ = T.summarise(rows, fam, base)
            key = "summary" if part == "rows" else "summary_distinct"
            if v == "unconstrained":
                tabs[f"{key}_max_abs_diff_to_published"] = max_diff(
                    sorted(summ, key=lambda s: (s["method"], str(s["rank"]), s["metric"], s["b"])),
                    sorted(P[key], key=lambda s: (s["method"], str(s["rank"]), s["metric"], s["b"])))
            sk = lambda s: (s["method"], str(s["rank"]), s["metric"], s["b"])
            mine = summarise_metric(rows, "hvr", fam, base) + summarise_metric(rows, "hvr_worst_ref", fam, base)
            assert max_diff(sorted(summ, key=sk), sorted(mine, key=sk)) == 0, "summarise_metric differs"
            tabs[key] = summ
            tabs[f"eps_{key}"] = summarise_metric(rows, "eps", fam, base)
            if part == "rows":
                cell = {}
                for r in rows:
                    for b, d in r["improvement"].items():
                        c = cell.setdefault((r["method"], r["rank"], int(b), r["target"]), {"area": [], "latency": []})
                        c["area"].append(d["area"])
                        c["latency"].append(d["latency"])
                tabs["improvement"] = [dict(method=m, rank=rk, b=b, kernel=k, family=fam[k], repeats=len(c["area"]),
                                            area=red(c["area"]), latency=red(c["latency"]))
                                       for (m, rk, b, k), c in sorted(cell.items(), key=lambda x: str(x[0]))]
                tabs["oracle"] = {k: improvement(D[k]) for k in sorted(D)}
                tabs["n_kernels"] = len(D)
        out["variants"][v] = tabs
    return out


# ------------------------------------------------------------------ NSGA-II gates 2 and 3
def gate_points(N2, res, tg, base):
    """Gate denominator (every ok measurement of the room kernels in every measurement file, as N2.denominator) with
    the fit of each point; cond[k][cid] for the cache picks."""
    pts, cond = {k: [] for k in tg}, {k: {} for k in tg}
    for r in json.loads((res / SWEEP).read_text()):
        k = r["kernel"]
        if k in tg:
            lat = r["latency_cosim_cycles" if r["mode"] == "cosim" else "latency_est_cycles"]
            if r["status"] == "ok" and isinstance(lat, int):
                p = (hlsyn_data.area_of(sweep_res(r)) / base[k][0], lat / base[k][1])
                pts[k].append((p, fits(sweep_res(r))))
                cond[k]["|".join([r["name"], *r["pass_seq"]])] = (p, fits(sweep_res(r)))
    for f in [res / E3] + N2.meas_files(res):
        for r in read_jsonl_strict(f):
            k = r["kernel"]
            if k in tg:
                lab, p = N2.point(r, tg[k]["mode"], base[k])
                if p:
                    pts[k].append((p, fits(r)))
                    if f.name == E3 and r["phase"] == 1:
                        cond[k][r["order_id"]] = (p, fits(r))
    ref, _, _ = N2.denominator(res, tg, base)
    for k in tg:
        assert [p for p, _ in pts[k]] == ref[k], f"gate denominator of {k} does not rebuild"
    return pts, cond


def gate_experiment(name, N2, res, tg, base, pts, cond, picks, excluded):
    P = json.loads((res / GATES[name]).read_text())
    meas = {f: read_jsonl_strict(res / f) for f in {f for f, _ in GATE_METHODS[name].values()}}
    methods = list(GATE_METHODS[name])
    out = dict(published=GATES[name], methods=methods, eval_counts=list(N2.EVAL_COUNTS), variants={})
    for v in VARIANTS:
        K = {}
        for k in sorted(tg):
            D = [p for p, f in pts[k] if v == "unconstrained" or f]
            if not D:
                continue
            refs = {"hvr": T.REF_FIXED, "hvr_worst_ref": T.ref_worst(D)}
            cp = [p for p, f in (cond[k][c] for c in picks[k] if c in cond[k]) if v == "unconstrained" or f]
            kk = dict(suite=tg[k]["suite"], family=tg[k]["family"], n_denominator=len(D),
                      n_not_fitting=sum(not f for _, f in pts[k]), ref_worst=list(refs["hvr_worst_ref"]),
                      baseline_hvr={m: T.hvr([], D, r) for m, r in refs.items()},
                      cache=dict(picks=picks[k], picks_used=len(cp), eps=eps_share(cp, D), improvement=improvement(cp),
                                 **{m: T.hvr(cp, D, r) for m, r in refs.items()}),
                      oracle=improvement(D), methods={})
            for m, (f, src) in GATE_METHODS[name].items():
                mine = sorted((r for r in meas[f] if r["kernel"] == k and r["method"] == src),
                              key=lambda r: r["eval_index"])
                assert [r["eval_index"] for r in mine] == list(range(1, len(mine) + 1)), (name, k, m)
                series = []
                for r in mine:
                    p = N2.point(r, tg[k]["mode"], base[k])[1]
                    series.append(p if p is not None and (v == "unconstrained" or fits(r)) else None)
                md = dict(n_evals=len(series), n_not_fitting=sum(1 for r in mine if N2.point(
                    r, tg[k]["mode"], base[k])[1] is not None and not fits(r)), final={}, eps={}, improvement={})
                for met, ref in refs.items():
                    ph = N2.prefix_hvr(series, D, ref)
                    md[met] = {str(n): (ph[n] if n < len(ph) else None) for n in N2.EVAL_COUNTS}
                    md["final"][met] = ph[-1]
                for n in [*N2.EVAL_COUNTS, "final"]:
                    upto = series if n == "final" else series[:n]
                    got = [p for p in upto if p is not None]
                    md["eps"][str(n)] = eps_share(got, D) if n == "final" or n <= len(series) else None
                    md["improvement"][str(n)] = improvement(got) if n == "final" or n <= len(series) else None
                kk["methods"][m] = md
            K[k] = kk
        summary = []
        scopes = {"all": None, "hlsyn": {k for k in K if tg[k]["suite"] == "hlsyn"},
                  "template": {k for k in K if tg[k]["suite"] == "template"}}
        for met in ("hvr", "hvr_worst_ref", "eps"):
            for n in [*map(str, N2.EVAL_COUNTS), "final"]:
                vals = {"cache": {k: K[k]["cache"][met] for k in K}}
                for m in methods:
                    if met == "eps":
                        vals[m] = {k: K[k]["methods"][m]["eps"][n] for k in K}
                    else:
                        vals[m] = {k: (K[k]["methods"][m]["final"][met] if n == "final" else K[k]["methods"][m][met][n])
                                   for k in K}
                for m, val in vals.items():
                    row = dict(metric=met, n=n, method=m)
                    for s, keys in scopes.items():
                        mean, fm, cnt = N2.fam_mean(val, tg, keys)
                        row[s] = dict(mean=mean, n_kernels=cnt)
                        if s == "all":
                            row["family"] = fm
                    summary.append(row)
        tab = dict(n_kernels=len(K), left_out=sorted(set(tg) - set(K)), kernels=K, summary=summary)
        if v == "unconstrained":
            diff = 0.0
            for k, kk in K.items():
                q = P["kernels"][k]
                diff = max(diff, max_diff({m: kk["cache"][m] for m in ("hvr", "hvr_worst_ref")},
                                          {m: q["cache"][m] for m in ("hvr", "hvr_worst_ref")}),
                           max_diff(kk["baseline_hvr"], q["baseline_hvr"]))
                for m in methods:
                    diff = max(diff, max_diff({x: kk["methods"][m][x] for x in ("hvr", "hvr_worst_ref", "final")},
                                              {x: q["methods"][m][x] for x in ("hvr", "hvr_worst_ref", "final")}))
            pub = {(r["metric"], r["n"], r["method"]): r for r in P["summary"]}
            sdiff = 0.0
            for r in summary:
                if r["metric"] == "eps":
                    continue
                q = pub[r["metric"], r["n"], r["method"]]
                sdiff = max(sdiff, max_diff({s: r[s]["mean"] for s in scopes}, {s: q[s]["mean"] for s in scopes}),
                            max_diff(r["family"], q["family"]))
            tab["kernels_max_abs_diff_to_published"] = diff
            tab["summary_max_abs_diff_to_published"] = sdiff
        else:
            assert not set(excluded) & set(K)
        out["variants"][v] = tab
    return out


def build(res: Path) -> dict:
    t0 = time.time()
    N2 = load_n2()
    tg = N2.targets(res)
    room = sorted(json.loads((res / GATES["gate2"]).read_text())["kernels"])
    assert room == sorted(tg) and len(room) == 24, "room kernels differ between the published results"
    base = N2.baselines(res, tg)
    pts, cond = gate_points(N2, res, tg, base)
    excluded = sorted(k for k in room if not any(f for _, f in pts[k]))
    picks = N2.cache_picks(res, tg)
    util = {}
    for r in json.loads((res / SWEEP).read_text()):
        if r["status"] == "ok":
            util.setdefault(r["kernel"], []).append(utilisation(sweep_res(r)))
    for f in [E3, CROSS] + [p.name for p in sorted(res.glob("nsga2_gate*_measurements.jsonl"))]:
        for r in read_jsonl_strict(res / f):
            if r["status"] == "ok" and all(r.get(x) is not None for x in RESOURCES):
                util.setdefault(r["kernel"], []).append(utilisation(r))
    fitting = {k: dict(n_ok=len(u), n_fit=sum(x <= 1 for x in u), min_util=min(u), max_util=max(u))
               for k, u in sorted(util.items())}
    exps = {n: transfer_experiment(n, res) for n in TRANSFER}
    exps.update({n: gate_experiment(n, N2, res, tg, base, pts, cond, picks, excluded) for n in GATES})
    files = sorted({SWEEP, E3, CROSS, *TRANSFER.values(), *GATES.values()}
                   | {p.name for p in res.glob("nsga2_gate*_measurements.jsonl")})
    return dict(
        experiment="r3_c3_feasible", seed_spec=SPEC, analysis="exploratory (designed after the results were seen)",
        generated=time.strftime("%Y-%m-%d %H:%M:%S"),
        source={f: dict(sha256=sha(res / f)) for f in files},
        settings=dict(capacity=config.CAP, fits="every resource utilisation <= 1 (LUT, FF, DSP, BRAM)",
                      eps=EPS, eps_rule="multiplicative: p <= (1 + eps) q in both objectives",
                      ref_fixed=T.REF_FIXED, ref_margin=T.REF_MARGIN, headroom=T.HEADROOM, budgets=T.BUDGETS,
                      eval_counts=N2.EVAL_COUNTS,
                      improvement="100 x (1 - smallest ratio to the baseline) among proposals and baseline",
                      notes=["constrained: points that do not fit are removed from denominator and proposals; "
                             "kernels with no fitting point are left out and named; empty families drop",
                             "unconstrained: published scoring recomputed (supplementary table)",
                             "room scope uses the published room set in every variant",
                             "transfer_e3 / transfer_cross / hlsyn_internal: rows and rows_distinct rescored; "
                             "sensitivity and order_vs_set are not rescored"]),
        room=room, excluded=excluded, fitting=fitting, experiments=exps, elapsed_s=round(time.time() - t0, 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(ROOT.parent / "results"))
    ap.add_argument("--out", default=None, help="default <results>/c3_feasible.json")
    a = ap.parse_args()
    res = Path(a.results)
    out = build(res)
    f = Path(a.out) if a.out else res / OUT
    if f.exists():
        old = json.loads(f.read_text())
        strip = lambda d: {k: v for k, v in d.items() if k not in ("generated", "elapsed_s")}
        if strip(old) != strip(json.loads(json.dumps(out))):
            sys.exit(f"{f} exists with other content; written once, not overwritten")
        print(f"{f} unchanged")
        return
    f.write_text(json.dumps(out, ensure_ascii=False))
    print(f"room {len(out['room'])}, excluded {out['excluded']}, {out['elapsed_s']} s -> {f}")


if __name__ == "__main__":
    main()
