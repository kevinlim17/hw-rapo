"""Score the reduced pragma measurement (pragma_sweep.seed.yaml v1.0.0). No synthesis. Exploratory, numbers only.

python3 experiments/r3_pragma_sweep/score.py [--rescore]
  -> results/pragma_sweep_measurements.jsonl (one line per run of set A, failures included)
  -> results/pragma_sweep.json (counts, cost, pragma application, H2 and Q5 per suite x level, L0 included)

H2 (per kernel, then median / min / max over the kernels of a suite x level): ok conditions, failures, distinct
results (LUT, FF, DSP, BRAM, latency all equal), the latency range orders make (max / min; HLSyn O2-expanded and the 6
shuffles, templates R01..R64), best latency and area gain over the baseline (%), whether any condition has a lower
latency than the baseline, and the Spearman rank correlation of latency / baseline between L0 and the level over the
conditions ok at both (none below 5). A kernel whose level baseline is not ok is left out of the gains and the
correlation. C3 rule (e): excluded kernels are left out of every H2 and Q5 table.
Q5: the transfer code of t1_hlsyn_internal (HLSyn) and t2_e3 (templates; proposals and denominator from the 68
phase-1 conditions) with the published L0 features; only the measurements change. Constrained (every resource
utilisation <= 1) and unconstrained tables, as in C3.
"""
import argparse
import hashlib
import importlib.util
import json
import statistics as st
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, hlsyn_data, r3kit as K, transfer as T  # noqa: E402

_spec = importlib.util.spec_from_file_location("r3_pragma_sweep_run", HERE / "run.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)
P = S.P
RES = S.RES
KEEP = ("id", "kernel", "variant", "status", "latency", "latency_source", "lut", "ff", "dsp", "bram", "area",
        "cached", "wall_s", "backend", "backend_ir_hash", "kept_bytes", "peak_work_bytes")
SUITE_LEVELS = [("template", "L0"), ("template", "L-1"), ("template", "L1"), ("template", "L2"),
                ("hlsyn", "L0"), ("hlsyn", "L-1"), ("hlsyn", "L1")]
MAIN = [("baseline", None), ("cache_hw", "nearest"), ("cache_hw", "mean"), ("cache_global", "mean"),
        ("control_shuffled_hw", "nearest"), ("random_cluster", "mean"), ("random_pick", None)]


def fits(v):
    return all((v.get(r) or 0) / c <= 1 for r, c in (("lut", 63400), ("ff", 126800), ("dsp", 240), ("bram", 270)))


def area_of(v):
    return hlsyn_data.area_of(dict(lut=v["lut"], ff=v["ff"], dsp=v["dsp"], bram=v["bram"]))


# ------------------------------------------------------------------ runs
def runs(res):
    """Every run of set A with its final record and its source (sweep, pilot, memory)."""
    info, jobs = S.sweep_jobs(res)
    mine = {i: r for i, r in K.results_by_id(HERE).items() if r.get("status") in K.FINAL}
    pf, mem = S.pilot_final(), S.memory_rows()
    out = []
    for j in jobs:
        src, r = ("sweep", mine.get(j["id"])) if j["id"] in mine else ("pilot", pf.get(j["id"])) \
            if j["id"] in pf else ("sweep_memory", mem.get(j["id"])) if j["id"] in mem else ("missing", None)
        m = j["meta"]
        row = dict(suite=info[m["base_kernel"]]["suite"], family=info[m["base_kernel"]]["family"],
                   base_kernel=m["base_kernel"], level=m["level"], condition=m["condition"], kind=m["kind"],
                   mode=info[m["base_kernel"]]["mode"], passes=j["passes"], source=src)
        if r is None:
            row.update(id=j["id"], status="missing")
        else:
            row.update({k: r.get(k) for k in KEEP})
            row["id"] = j["id"]
            raw = r.get("raw") if isinstance(r.get("raw"), dict) else {}
            row["dedup"] = bool(raw.get("dedup_of"))      # answered by by_ir reuse: no synthesis time of its own
            if r.get("status") == "memory":
                row.update(vmpeak_gb_max=r.get("vmpeak_gb_max"), limits_gb=r.get("limits_gb"))
            p = r.get("pragma") or {}
            row["pragma"] = {k: p.get(k) for k in ("report", "n_targets", "n_applied", "n_ii1")} if p else None
        out.append(row)
    return info, out


def point(r, mode):
    """(lut, ff, dsp, bram, latency) of an ok run measured the kernel's L0 way, else None."""
    if r.get("status") != "ok" or not isinstance(r.get("latency"), int):
        return None
    if mode == "cosim" and r.get("latency_source") != "cosim":     # a cosim kernel counts its cosim latency only
        return None
    return dict(lut=r["lut"], ff=r["ff"], dsp=r["dsp"], bram=r["bram"], latency=r["latency"])


def l0_points(res, info):
    """kernel -> condition -> point or status (the L0 measurements of the same vocabulary)."""
    out = {}
    for r in json.loads((res / P.SWEEP).read_text()):
        k = r["kernel"]
        lat = r["latency_cosim_cycles" if r["mode"] == "cosim" else "latency_est_cycles"]
        ok = r["status"] == "ok" and isinstance(lat, int)
        out.setdefault(k, {})[hlsyn_data.cid(r)] = dict(lut=r["LUT"], ff=r["FF"], dsp=r["DSP"], bram=r["BRAM"],
                                                        latency=lat) if ok else r["status"]
    for r in K.strict_jsonl(res / P.E3):
        if r["phase"] == 1:
            ok = r["status"] == "ok" and r.get("latency") and r.get("area")
            out.setdefault(r["kernel"], {})[r["order_id"]] = dict(
                lut=r["lut"], ff=r["ff"], dsp=r["dsp"], bram=r["bram"], latency=r["latency"]) if ok else r["status"]
    for k, v in info.items():
        assert set(out[k]) == {c for c, _, _ in v["conditions"]}, k
    return out


def level_points(rows):
    out = {}
    for r in rows:
        p = point(r, r["mode"])
        out.setdefault((r["level"], r["base_kernel"]), {})[r["condition"]] = p if p else r["status"]
    return out


# ------------------------------------------------------------------ H2
def spearman(x, y):
    def rank(v):
        o = sorted(range(len(v)), key=lambda i: v[i])
        rk = [0.0] * len(v)
        i = 0
        while i < len(o):
            j = i
            while j + 1 < len(o) and v[o[j + 1]] == v[o[i]]:
                j += 1
            for t in range(i, j + 1):
                rk[o[t]] = (i + j) / 2 + 1
            i = j + 1
        return rk
    a, b = rank(x), rank(y)
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    num = sum((p - ma) * (q - mb) for p, q in zip(a, b))
    den = (sum((p - ma) ** 2 for p in a) * sum((q - mb) ** 2 for q in b)) ** 0.5
    return num / den if den else None


def order_conds(suite, conds):
    if suite == "hlsyn":
        return [c for c in conds if c.startswith(("O2-expanded|", "shuffle"))]
    return [c for c in conds if c.startswith("R")]


def base_cond(suite):
    return "baseline" if suite == "hlsyn" else "BASE"


def h2_kernel(suite, pts, l0):
    ok = {c: p for c, p in pts.items() if isinstance(p, dict)}
    out = dict(n=len(pts), n_ok=len(ok), failures=dict(Counter(p for p in pts.values() if not isinstance(p, dict))),
               distinct=len({tuple(p[x] for x in ("lut", "ff", "dsp", "bram", "latency")) for p in ok.values()}))
    oc = [ok[c]["latency"] for c in order_conds(suite, ok)]
    out["order_range"] = max(oc) / min(oc) if len(oc) >= 2 and min(oc) > 0 else None
    b = ok.get(base_cond(suite))
    out["baseline_ok"] = b is not None
    if b is None:
        out.update(best_latency_gain=None, best_area_gain=None, any_lower_latency=None, spearman_l0=None, n_common=0)
        return out
    out["best_latency_gain"] = 100 * (1 - min(p["latency"] for p in ok.values()) / b["latency"])
    out["best_area_gain"] = 100 * (1 - min(area_of(p) for p in ok.values()) / area_of(b))
    out["any_lower_latency"] = any(p["latency"] < b["latency"] for p in ok.values())
    if l0 is None:
        out.update(spearman_l0=None, n_common=0)
        return out
    l0ok = {c: p for c, p in l0.items() if isinstance(p, dict)}
    b0 = l0ok.get(base_cond(suite))
    common = sorted(c for c in ok if c in l0ok) if b0 else []
    out["n_common"] = len(common)
    out["spearman_l0"] = spearman([l0ok[c]["latency"] / b0["latency"] for c in common],
                                  [ok[c]["latency"] / b["latency"] for c in common]) if len(common) >= 5 else None
    return out


def dist(v):
    v = [x for x in v if x is not None]
    return dict(n=len(v), median=st.median(v), min=min(v), max=max(v)) if v else dict(n=0)


def h2(info, L0, LV, excluded):
    out = {}
    for suite, lv in SUITE_LEVELS:
        ks = sorted(k for k, v in info.items() if v["suite"] == suite and k not in excluded)
        per = {}
        for k in ks:
            pts = L0[k] if lv == "L0" else LV[lv, k]
            per[k] = h2_kernel(suite, pts, None if lv == "L0" else L0[k])
        out[f"{suite}|{lv}"] = dict(
            n_kernels=len(ks), no_baseline=sorted(k for k, v in per.items() if not v["baseline_ok"]),
            n_any_lower_latency=sum(bool(v["any_lower_latency"]) for v in per.values()),
            n_with_baseline=sum(v["baseline_ok"] for v in per.values()),
            failures=dict(sum((Counter(v["failures"]) for v in per.values()), Counter())),
            **{f: dist([v[f] for v in per.values()]) for f in ("n_ok", "distinct", "order_range", "best_latency_gain",
                                                               "best_area_gain", "spearman_l0")},
            kernels=per)
    return out


# ------------------------------------------------------------------ Q5
def q5_inputs(suite, pts_of, ks):
    """obj, tried, fit, info in the form of hlsyn_data.load / transfer.from_results, from points."""
    obj, tried, fit, info = {}, {}, {}, {}
    bc = base_cond(suite)
    for k in ks:
        pts = pts_of(k)
        b = pts.get(bc)
        info[k] = dict(baseline_ok=isinstance(b, dict), n=len(pts))
        if not isinstance(b, dict):
            continue
        ok = {c: p for c, p in pts.items() if isinstance(p, dict)}
        obj[k] = {c: (area_of(p) / area_of(b), p["latency"] / b["latency"]) for c, p in ok.items()}
        fit[k] = {c: fits(p) for c, p in ok.items()}
        tried[k] = set(pts)
    return obj, tried, fit, info


_c3 = importlib.util.spec_from_file_location("r3_c3_run", ROOT / "experiments" / "r3_c3_feasible" / "run.py")
C3 = importlib.util.module_from_spec(_c3)
_c3.loader.exec_module(C3)


def q5_cell(suite, obj, tried, fit, fam, feats, excluded):
    """The published method on these measurements, then C3's two tables: proposals from every kernel (as published);
    unconstrained = every kernel; constrained = points that do not fit removed from the denominator and the picks,
    kernels without a fitting point and the C3-excluded kernels left out (C3 transfer_experiment)."""
    ks = sorted(obj)
    F = {n: {k: f[k] for k in ks} for n, f in feats.items()}
    pool = sorted(set().union(*tried.values()) - ({"baseline", "nohook"} if suite == "hlsyn" else {"BASE"}))
    denom = {k: sorted(obj[k]) for k in ks}
    train_of = lambda t: [k for k in ks if fam[k] != fam[t]]
    base = T.headroom(obj, denom)
    rows = T.score(T.proposals(ks, train_of, F, obj, tried, pool), obj, denom)
    for r in rows:
        r["family"] = fam[r["target"]]
    no_fit = sorted(k for k in ks if not any(fit[k].values()))
    out = dict(n_kernels=len(ks), kernels=ks, no_fit=no_fit, baseline_hvr=base,
               n_room=sum(v <= T.HEADROOM for v in base.values()))
    out["unconstrained"] = dict(n_kernels=len(ks), summary=T.summarise(rows, fam, base))
    objv = {k: {c: q for c, q in obj[k].items() if fit[k][c]} for k in ks if k not in no_fit and k not in excluded}
    rows_c, D = C3.rescore(rows, objv, {k: denom[k] for k in objv})
    out["constrained"] = dict(n_kernels=len(objv), kernels=sorted(objv), summary=T.summarise(rows_c, fam, base),
                              eps=C3.summarise_metric(rows_c, "eps", fam, base))
    return out


def q5(info, L0, LV, res, excluded):
    pub = {"hlsyn": json.loads((res / "transfer_hlsyn_internal.json").read_text()),
           "template": json.loads((res / "transfer_e3.json").read_text())}
    out = {}
    for suite, lv in SUITE_LEVELS:
        ks = sorted(k for k, v in info.items() if v["suite"] == suite)
        fam = {k: info[k]["family"] for k in ks}
        pts_of = (lambda k: L0[k]) if lv == "L0" else (lambda k, lv=lv: LV[lv, k])
        obj, tried, fit, inf = q5_inputs(suite, pts_of, ks)
        cell = q5_cell(suite, obj, tried, fit, fam, pub[suite]["features"], excluded)
        cell["no_baseline"] = sorted(k for k, v in inf.items() if not v["baseline_ok"])
        out[f"{suite}|{lv}"] = cell
    return out


def pick(summary, method, rank, b, metric="hvr"):
    for s in summary:
        if (s["method"], s["rank"], s["b"], s["metric"]) == (method, rank, b, metric):
            return s
    return None


# ------------------------------------------------------------------ cost and application
def cost(rows, pilot_est):
    cell = {}
    for r in rows:
        if r["status"] == "missing":
            continue
        cell.setdefault((r["suite"], r["level"]), []).append(r)
    out = {}
    for (s, lv), rs in sorted(cell.items()):
        timed = [r["wall_s"] for r in rs if r.get("wall_s") and not r.get("cached") and not r.get("dedup")
                 and r["source"] != "pilot"]
        kept = [r["kept_bytes"] for r in rs if r.get("kept_bytes")]
        work = [r["peak_work_bytes"] for r in rs if r.get("peak_work_bytes")]
        e = pilot_est.get(f"{s}|{lv}") or {}
        out[f"{s}|{lv}"] = dict(n=len(rs), n_new=sum(r["source"] != "pilot" for r in rs), n_timed_new=len(timed),
                                cpu_h_new=sum(timed) / 3600, median_s_new=st.median(timed) if timed else None,
                                kept_gb=sum(kept) / 1e9, kept_median_mb=st.median(kept) / 1e6 if kept else None,
                                max_work_mb=max(work) / 1e6 if work else None,
                                failure_rate=sum(r["status"] != "ok" for r in rs) / len(rs),
                                pilot_estimate=dict(runs=e.get("runs"), cpu_h=e.get("cpu_h"), disk_gb=e.get("disk_gb")))
    return out


def application(rows):
    cell = {}
    for r in rows:
        p = r.get("pragma") or {}
        if r["level"] in ("L1", "L2") and r["status"] == "ok" and p.get("report") and p.get("n_targets"):
            c = cell.setdefault(f"{r['suite']}|{r['level']}|{r['kind']}", [0, 0, 0, 0])
            c[0] += 1
            c[1] += p["n_targets"]
            c[2] += p["n_applied"]
            c[3] += p["n_ii1"]
    return {k: dict(runs=v[0], targets=v[1], applied=v[2] / v[1], ii1=v[3] / v[1]) for k, v in sorted(cell.items())}


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", type=Path, default=RES)
    ap.add_argument("--rescore", action="store_true")
    ap.add_argument("--allow-missing", action="store_true", help="score a run in progress (not written to results/)")
    a = ap.parse_args()
    t0 = time.time()
    c3sha = K.c3_check(a.results, a.results / S.OUT, rescore=a.rescore)
    excluded = set(json.loads((a.results / "c3_feasible.json").read_text())["excluded"])
    info, rows = runs(a.results)
    st_ = Counter(r["status"] for r in rows)
    if st_["missing"] and not a.allow_missing:
        sys.exit(f"{st_['missing']} of {len(rows)} runs have no final record yet: {dict(st_)}")
    L0, LV = l0_points(a.results, info), level_points(rows)
    for (lv, k), v in list(LV.items()):
        v.update({c: "missing" for c, _, _ in info[k]["conditions"] if c not in v})
    pilot = json.loads((a.results / P.OUT).read_text())
    est = pilot["estimate"]["per_suite_level"]
    out = dict(experiment="r3_pragma_sweep", seed_spec=S.SPEC, analysis="exploratory (designed after the pilot)",
               generated=time.strftime("%Y-%m-%d %H:%M:%S"), c3_sha256=c3sha, excluded=sorted(excluded),
               source={f: dict(sha256=K.sha256(a.results / f)) for f in (P.SWEEP, P.E3, P.OUT, P.PLACE,
                                                                          "transfer_hlsyn_internal.json",
                                                                          "transfer_e3.json", "c3_feasible.json")},
               n_runs=len(rows), statuses=dict(st_), sources=dict(Counter(r["source"] for r in rows)),
               recorded_twice=sum(n > 1 for n in Counter(r["id"] for r in K.strict_jsonl(HERE / "results" / "results.jsonl")
                                                         if r.get("status") in K.FINAL).values()),
               statuses_by_level={f"{s}|{lv}": dict(Counter(r["status"] for r in rows if (r["suite"], r["level"]) ==
                                                            (s, lv))) for s, lv in SUITE_LEVELS if lv != "L0"},
               cost=cost(rows, est), application=application(rows), h2=h2(info, L0, LV, excluded),
               q5=q5(info, L0, LV, a.results, excluded), main_methods=MAIN)
    if a.allow_missing:
        p = HERE / "results" / "partial_score.json"
        p.write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"partial -> {p}: {dict(st_)} ({time.time() - t0:.0f} s)")
        return 0
    with (a.results / S.MEAS).open("w") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    out["measurements"] = dict(path=S.MEAS, sha256=K.sha256(a.results / S.MEAS))
    (a.results / S.OUT).write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"-> {a.results / S.OUT}: {dict(st_)} ({time.time() - t0:.0f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
