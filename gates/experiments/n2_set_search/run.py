"""Gate 2 of nsga2.seed.yaml (v1.1.0): per-kernel pass-set search with NSGA-II, and a random control.

python3 experiments/n2_set_search/run.py plan      # generation 0 + the whole random control: jobs, cache hits, time
python3 experiments/n2_set_search/run.py search    # NSGA-II and random control, one batch per generation (resumable)
python3 experiments/n2_set_search/run.py score     # -> nsga2_gate2_measurements.jsonl, nsga2_gate2.json (re-runnable)
python3 experiments/n2_set_search/verify.py        # independent recomputation of every HVR

Targets: kernels with baseline HVR <= 0.999 in transfer_hlsyn_internal.json and transfer_e3.json (v1.4.0 main metric).
Generation g of every target kernel is one batch: 20 NSGA-II children and the random control's draws 20g..20g+19.
`search` replays the whole search from results/results.jsonl, so an interrupted run resumes where it stopped; only
jobs without a result are submitted. The scorer's denominator for a kernel is every ok measurement of it in the
measurement files that exist when it runs, so `score` is re-run after later gates add measurements.
"""
import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import cachecheck, config, o2list, setga, transfer as T  # noqa: E402
from common.pareto import hv2d, pareto_front  # noqa: E402
from common.phaseorder_adapter import area_of, make_job  # noqa: E402
from common.results_io import read_jsonl, write_jsonl  # noqa: E402
from common import disk_guard  # noqa: E402
from common.phaseorder_adapter import get_backend, route  # noqa: E402
from common.runner import Logger, run_jobs  # noqa: E402
from common.seqgen import rng  # noqa: E402

RES = config.VITIS_RESULTS
SPEC = "nsga2.seed.yaml v1.3.0 Gate 2"
SEED = config.SEED
METHODS = ("nsga2", "random")
EVAL_COUNTS = (20, 50, 100, 200)
REACH_TOL = 1e-12            # "reached" = HVR >= cache HVR - REACH_TOL (float noise only)
SWEEP, E3 = "hlsyn_sweep_results.json", "transfer_e3_measurements.jsonl"
MEAS, OUT = "nsga2_gate2_measurements.jsonl", "nsga2_gate2.json"
OTHER_MEAS = ("transfer_cross_measurements.jsonl",)          # plus every nsga2_gate*_measurements.jsonl
PUBLISHED = {"hlsyn": "transfer_hlsyn_internal.json", "template": "transfer_e3.json"}
NOISE = ROOT / "experiments" / "g3_noise_floor" / "results" / "noise.json"
KEEP = ("id", "kernel", "family", "order_id", "passes", "status", "latency", "latency_source", "lut", "ff", "dsp", "bram",
        "area", "cached", "wall_s", "backend", "opt_ir_hash", "backend_ir_hash")
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


# ------------------------------------------------------------------ inputs
def targets(res: Path) -> dict:
    """kernel -> suite, family, mode; kernels with room to improve under the v1.4.0 main metric."""
    out = {}
    for suite, name in PUBLISHED.items():
        for k, v in sorted(json.loads((res / name).read_text())["kernels"].items()):
            if v.get("baseline_hvr") is not None and v["baseline_hvr"] <= T.HEADROOM:
                out[k] = dict(suite=suite, family=v["family"], mode=v["mode"])
    return out


def load_o2(res: Path) -> tuple[list, str]:
    lst, src = o2list.load(str(res / "order_results.json"))
    assert len(lst) == 89, f"LLVM 7 -O2 expanded list not found: {src}"
    return lst, src


def point(r, mode, base):
    """Measurement row (KEEP fields) -> (label, ratio point or None). ok needs area, latency and the kernel's latency
    source (cosim max for cosim kernels, worst csynth estimate for csynth-only ones)."""
    if r is None:
        return "missing", None
    if r["status"] != "ok":
        return r["status"], None
    if not (r.get("area") and r.get("latency")) or r.get("latency_source") != mode:
        return "no_value", None
    return "ok", (r["area"] / base[0], r["latency"] / base[1])


def baselines(res: Path, tg: dict) -> dict:
    """kernel -> (area, latency) of its baseline: HLSyn sweep 'baseline' row, E3 phase-1 BASE row."""
    base = {}
    for r in json.loads((res / SWEEP).read_text()):
        if r["kernel"] in tg and r["name"] == "baseline":
            assert r["mode"] == tg[r["kernel"]]["mode"] and r["status"] == "ok", r["kernel"]
            lat = r["latency_cosim_cycles" if r["mode"] == "cosim" else "latency_est_cycles"]
            base[r["kernel"]] = (area_of(dict(lut=r["LUT"], ff=r["FF"], dsp=r["DSP"], bram=r["BRAM"])), lat)
    for r in read_jsonl(res / E3):
        if r["kernel"] in tg and r["order_id"] == "BASE" and r["phase"] == 1:
            assert r["kernel"] not in base and r["status"] == "ok"
            base[r["kernel"]] = (r["area"], r["latency"])
    assert set(base) == set(tg), set(tg) - set(base)
    return base


def kernel_secs(res: Path, tg: dict) -> dict:
    """Mean wall time of an earlier non-cached run, to submit the slowest kernels first."""
    s = {}
    for r in json.loads((res / SWEEP).read_text()):
        if r["kernel"] in tg and not r["cached"] and not r["dedup_of"] and r.get("elapsed_s"):
            s.setdefault(r["kernel"], []).append(r["elapsed_s"])
    for r in read_jsonl(res / E3):
        if r["kernel"] in tg and not r.get("cached") and r.get("wall_s"):
            s.setdefault(r["kernel"], []).append(r["wall_s"])
    return {k: sum(v) / len(v) for k, v in s.items()}


def meas_files(res: Path) -> list[Path]:
    fs = [res / f for f in OTHER_MEAS] + sorted(res.glob("nsga2_gate*_measurements.jsonl"))
    return [f for f in fs if f.exists()]


def denominator(res: Path, tg: dict, base: dict) -> tuple[dict, dict, dict]:
    """Every ok measurement of the target kernels in every measurement file that exists now.
    Returns points[k] (ratio points), cond[k][condition id] (points of the existing conditions, for the cache picks),
    sources (path -> sha256 and rows used)."""
    pts, cond, src = {k: [] for k in tg}, {k: {} for k in tg}, {}
    n = Counter()
    for r in json.loads((res / SWEEP).read_text()):
        k = r["kernel"]
        if k in tg:
            lat = r["latency_cosim_cycles" if r["mode"] == "cosim" else "latency_est_cycles"]
            if r["status"] == "ok" and isinstance(lat, int):
                p = (area_of(dict(lut=r["LUT"], ff=r["FF"], dsp=r["DSP"], bram=r["BRAM"])) / base[k][0], lat / base[k][1])
                pts[k].append(p)
                cond[k]["|".join([r["name"], *r["pass_seq"]])] = p
                n[SWEEP] += 1
    for f in [res / E3] + meas_files(res):
        for r in read_jsonl(f):
            k = r["kernel"]
            if k in tg:
                lab, p = point(r, tg[k]["mode"], base[k])
                if p:
                    pts[k].append(p)
                    n[f.name] += 1
                    if f.name == E3 and r["phase"] == 1:
                        cond[k][r["order_id"]] = p
    for f in [res / SWEEP, res / E3] + meas_files(res):
        src[f.name] = dict(path=str(f), sha256=sha(f), points_used=n[f.name])
    return pts, cond, src


def cache_picks(res: Path, tg: dict) -> dict:
    """v1.4.0 HW feature cache, nearest ranking, b=4 picks from the published results."""
    out = {}
    for suite, name in PUBLISHED.items():
        for r in json.loads((res / name).read_text())["rows"]:
            if r["target"] in tg and r["method"] == "cache_hw" and r["rank"] == "nearest" and r["repeat"] is None:
                assert r["target"] not in out
                out[r["target"]] = r["picks"][:4]
    assert set(out) == set(tg), set(tg) - set(out)
    return out


# ------------------------------------------------------------------ search
DEFAULT_SECS = 600.0        # a kernel with no earlier wall time
# Worker split between the concurrent backends (Seed v1.3.0, user decision 2026-12-18 20:40): in proportion to
# n_jobs x mean measured wall time per job of that backend, taken from the non-cached runs already in results.jsonl
# (batch 0 measured ~48 s per template job and ~167 s per HLSyn job). Before any measurement: the kernels' earlier
# wall times (kernel_secs). History: job counts (16:10), fixed 2/22 (16:49), measured times (20:40).


def measured_secs(work: Path) -> dict:
    """backend -> mean wall_s of the non-cached runs in this experiment's results.jsonl."""
    acc = {}
    for r in read_jsonl(work / "results" / "results.jsonl"):
        if not r.get("cached") and r.get("wall_s") and r.get("backend"):
            acc.setdefault(r["backend"], []).append(r["wall_s"])
    return {b: sum(v) / len(v) for b, v in acc.items()}


def split_workers(sizes: dict, workers: int) -> dict:
    """Share `workers` among backends in proportion to `sizes` (estimated seconds of work since 2026-12-18 16:50;
    job counts before), at least 1 each, summing to `workers`."""
    names = sorted(sizes)
    if len(names) == 1:
        return {names[0]: workers}
    tot = sum(sizes.values())
    w = {b: max(1, round(workers * sizes[b] / tot)) for b in names}
    big = max(names, key=lambda b: sizes[b])
    w[big] += workers - sum(w.values())
    return w


def run_concurrent(work: Path, todo: list, workers: int, backend: str, log, secs: dict | None = None):
    """Like common.runner.run_jobs, but the phaseorder (HLSyn) and direct (template) jobs of one batch run at the same
    time, sharing `workers` (the Seed's 24) in proportion to their work: n_jobs x the backend's measured mean wall time
    (measured_secs), or the kernels' earlier wall times (`secs`) before anything was measured. Each backend's results
    are appended as soon as that backend finishes (only this thread writes)."""
    groups = {}
    for j in todo:
        groups.setdefault(route(j, backend), []).append(j)
    if len(groups) < 2:
        return run_jobs(work, todo, workers, backend, 10 ** 6, log)
    from concurrent.futures import ThreadPoolExecutor, as_completed
    secs = secs if secs is not None else {}
    meas = measured_secs(work)
    if all(b in meas for b in groups):
        load = {b: len(js) * meas[b] for b, js in groups.items()}
        how = "measured " + ", ".join(f"{b} {meas[b]:.0f} s/job" for b in sorted(groups))
    else:
        load = {b: sum(secs.get(j["kernel"], DEFAULT_SECS) for j in js) for b, js in groups.items()}
        how = "earlier kernel wall times"
    w = split_workers(load, workers)
    mb = config.EST_MB_PER_RUN
    ok, msg = disk_guard.check(None, need_mb=len(todo) * mb)
    log(("disk OK: " if ok else "disk STOP: ") + msg)
    if not ok:
        log("stopping before the batch; rerun later — finished jobs are kept")
        return []
    log(f"concurrent backends (workers by {how}): "
        + ", ".join(f"{b} {len(groups[b])} jobs on {w[b]} workers" for b in sorted(groups)))

    def one(b):
        t0 = time.time()
        res = get_backend(b).run(groups[b], w[b], log)
        return b, res, time.time() - t0
    out = []
    with ThreadPoolExecutor(len(groups)) as ex:
        for f in as_completed([ex.submit(one, b) for b in sorted(groups)]):
            b, res, dt = f.result()
            write_jsonl(work / "results" / "results.jsonl", res, mode="a")
            out += res
            st = Counter(r["status"] for r in res)
            log(f"backend={b} n={len(res)} {dict(st)} in {dt:.0f}s")
    return out


def job_for(k, passes, tg):
    return make_job(k, passes, group="n2", cosim=tg[k]["mode"] == "cosim", family=tg[k]["family"])


def load_store(work: Path) -> dict:
    """job id -> result; a non-error result is never replaced by a later error."""
    st = {}
    for r in read_jsonl(work / "results" / "results.jsonl"):
        if r["id"] not in st or st[r["id"]]["status"] == "error":
            st[r["id"]] = r
    return st


def setup(a):
    res, work = Path(a.results), Path(a.work)
    tg = targets(res)
    if a.kernels:
        tg = {k: v for k, v in tg.items() if k in a.kernels.split(",")}
    o2, o2src = load_o2(res)
    space = setga.Space(setga.load_sigma(), o2)
    assert space.n == setga.N_BITS
    ops = dict(setga.OPS, pop=a.pop, gens=a.gens)
    return res, work, tg, space, ops, o2src


def random_sets(space, ops, k):
    g = setga.SetGA(space.n, rng(SEED, "n2", "random", k), ops)
    return g.draw_distinct(ops["pop"] * ops["gens"], set())


def announce(g, jobs, todo, backend, workers, log):
    hits, note = cachecheck.cached_ids(todo, backend)
    n = len(todo) - len(hits)
    log(f"batch {g}: {len(jobs)} distinct jobs, {len(jobs) - len(todo)} already in results.jsonl, {len(todo)} to submit, "
        f"{len(hits)} of those in the backend cache -> {n} to synthesise, est ≈ {config.hours_for(n, workers):.2f} h "
        f"at {workers} workers (upper bound: every miss is a full run) [{note}]")
    return n


def cmd_plan(a):
    """Generation 0 of NSGA-II and the whole random control: the only batches known before any result."""
    res, work, tg, space, ops, _ = setup(a)
    log = Logger(None)
    jobs0, jobs_r = {}, {}
    for k in tg:
        ga = setga.SetGA(space.n, rng(SEED, "n2", "nsga2", k), ops)
        for x in ga.initial()[0]:
            j = job_for(k, space.passes(x), tg); jobs0[j["id"]] = j
        for x in random_sets(space, ops, k)[0]:
            j = job_for(k, space.passes(x), tg); jobs_r[j["id"]] = j
    store = load_store(work)
    both = dict(jobs0, **jobs_r)
    for name, js in (("NSGA-II generation 0", jobs0), ("random control, all 10 batches", jobs_r),
                     ("both (shared sets counted once)", both)):
        todo = [j for j in js.values() if j["id"] not in store or store[j["id"]]["status"] == "error"]
        log(f"{name}: {len(tg)} kernels")
        announce(name, js, todo, a.backend, a.workers, log)
    rest = len(tg) * ops["pop"] * (ops["gens"] - 1)
    log(f"NSGA-II generations 1..{ops['gens'] - 1}: at most {rest} jobs before cache hits "
        f"(≈ {config.hours_for(rest, a.workers):.2f} h); known only after each generation's results")
    return 0


def cmd_search(a):
    res, work, tg, space, ops, o2src = setup(a)
    methods = a.methods.split(",")
    assert set(methods) <= set(METHODS)
    log = Logger(work / "logs" / f"search_{time.strftime('%Y%m%d_%H%M%S')}.log")
    base = baselines(res, tg)
    secs = kernel_secs(res, tg)
    store = load_store(work)
    pop, gens = ops["pop"], ops["gens"]
    ga = {k: setga.SetGA(space.n, rng(SEED, "n2", "nsga2", k), ops) for k in tg}
    rnd = {k: random_sets(space, ops, k) for k in tg}
    P, O, pops = {}, {}, {k: [] for k in tg}
    stats = {k: [] for k in tg}
    seen = {(m, k): set() for m in methods for k in tg}
    neval = Counter()
    indiv = []
    log(f"{SPEC}: {len(tg)} kernels, methods {methods}, pop {pop}, gens {gens}, seed {SEED}, backend {a.backend}")

    def save(done):
        write_jsonl(work / "results" / "individuals.jsonl", indiv)
        (work / "results" / "search.json").write_text(json.dumps(dict(
            spec=SPEC, seed=SEED, seed_salts={"nsga2": f"{SEED}|n2|nsga2|<kernel>", "random": f"{SEED}|n2|random|<kernel>"},
            ops=ops, methods=methods, generations_done=done, kernels=tg, o2_source=o2src,
            sigma=space.sigma, nsga2_stats=stats if "nsga2" in methods else None,
            nsga2_populations=pops if "nsga2" in methods else None,
            random_rejected={k: v[1] for k, v in rnd.items()} if "random" in methods else None), indent=1))

    for g in range(gens):
        batch = {}
        for k in tg:
            if "nsga2" in methods:
                kids, st = ga[k].initial() if g == 0 else ga[k].offspring(P[k], O[k])
                stats[k].append(dict(generation=g, **st))
                batch["nsga2", k] = kids
            if "random" in methods:
                batch["random", k] = rnd[k][0][g * pop:(g + 1) * pop]
        jobs = {}
        for (m, k), gs in batch.items():
            for x in gs:
                j = job_for(k, space.passes(x), tg)
                jobs[j["id"]] = j
        todo = sorted((j for j in jobs.values() if j["id"] not in store or store[j["id"]]["status"] == "error"),
                      key=lambda j: (-secs.get(j["kernel"], 0), j["kernel"], j["id"]))
        if todo:
            announce(g, jobs, todo, a.backend, a.workers, log)
            known = {j["id"] for j in read_jsonl(work / "jobs.jsonl")}
            write_jsonl(work / "jobs.jsonl", [dict(j, meta=dict(j["meta"], generation=g)) for j in todo
                                              if j["id"] not in known], mode="a")
            run_concurrent(work, todo, a.workers, a.backend, log, secs)
            store = load_store(work)
            left = [j["id"] for j in todo if j["id"] not in store or store[j["id"]]["status"] == "error"]
            if left and not a.accept_errors:
                save(g)
                log(f"generation {g}: {len(left)} jobs without a result (disk floor or tool error) — rerun to resume, "
                    f"or --accept-errors to count them as failures")
                return 2
        for (m, k), gs in batch.items():
            objs = []
            for slot, x in enumerate(gs):
                ps = space.passes(x)
                j = job_for(k, ps, tg)
                lab, p = point(store.get(j["id"]), tg[k]["mode"], base[k])
                new = x not in seen[m, k]
                if new:
                    seen[m, k].add(x)
                    neval[m, k] += 1
                indiv.append(dict(method=m, kernel=k, generation=g, slot=slot, bits=setga.bits_str(x), passes=" ".join(ps),
                                  id=j["id"], new=new, eval_index=neval[m, k] if new else None, label=lab,
                                  repaired=space.repaired(x)))
                objs.append(p)
            if m == "nsga2":
                ga[k].seen |= set(gs)
                P[k], O[k] = (gs, objs) if g == 0 else ga[k].survive(P[k], O[k], gs, objs)
                pops[k].append([setga.bits_str(x) for x in P[k]])
        save(g + 1)
        log(f"generation {g} done: " + ", ".join(f"{m} {sum(neval[m, k] for k in tg)} evaluations" for m in methods))
    return 0


# ------------------------------------------------------------------ scoring
def prefix_hvr(series, D, ref):
    """HVR after 0, 1, ..., len(series) evaluations (failures = None add nothing); baseline always included."""
    den = hv2d([*D, T.BASE], ref)
    front, out = [], [hv2d([T.BASE], ref) / den]
    for p in series:
        if p is not None:
            front = pareto_front(front + [p])
        out.append(hv2d([*front, T.BASE], ref) / den)
    return out


def fam_mean(vals: dict, tg: dict, keys=None):
    """Family means, then their mean (as common/transfer.summarise). vals: kernel -> value (None skipped)."""
    g = {}
    for k, v in vals.items():
        if v is not None and (keys is None or k in keys):
            g.setdefault(f"{tg[k]['suite']}:{tg[k]['family']}", []).append(v)
    fm = {f: sum(v) / len(v) for f, v in sorted(g.items())}
    return (sum(fm.values()) / len(fm) if fm else None), fm, sum(len(v) for v in g.values())


def cmd_score(a):
    t0 = time.time()
    res, work = Path(a.results), Path(a.work)
    tg = targets(res)
    base = baselines(res, tg)
    store = load_store(work)
    search = json.loads((work / "results" / "search.json").read_text())
    indiv = read_jsonl(work / "results" / "individuals.jsonl")
    rows = []
    for e in indiv:
        if e["new"]:
            r = store.get(e["id"]) or dict(id=e["id"], kernel=e["kernel"], passes=e["passes"], status="missing")
            row = {f: r.get(f) for f in KEEP}
            row.update(family=tg[e["kernel"]]["family"], order_id=e["bits"], method=e["method"],
                       generation=e["generation"], eval_index=e["eval_index"], bits=e["bits"])
            rows.append(row)
    rows.sort(key=lambda r: (r["kernel"], r["method"], r["eval_index"]))
    write_jsonl(res / MEAS, rows)
    pts, cond, src = denominator(res, tg, base)
    picks = cache_picks(res, tg)
    tau = json.loads(NOISE.read_text())["tau_rel"]
    methods = search["methods"]
    K = {}
    for k in sorted(tg):
        D = pts[k]
        refs = {"hvr": T.REF_FIXED, "hvr_worst_ref": T.ref_worst(D)}
        cp = [cond[k][c] for c in picks[k] if c in cond[k]]
        kk = dict(tg[k], baseline=list(base[k]), n_denominator=len(D), ref_worst=list(refs["hvr_worst_ref"]),
                  baseline_hvr={m: T.hvr([], D, r) for m, r in refs.items()},
                  cache=dict(picks=picks[k], picks_ok=len(cp), **{m: T.hvr(cp, D, r) for m, r in refs.items()}),
                  methods={})
        for m in methods:
            mine = [r for r in rows if r["kernel"] == k and r["method"] == m]
            assert [r["eval_index"] for r in mine] == list(range(1, len(mine) + 1)), (k, m)
            series = [point(r, tg[k]["mode"], base[k])[1] for r in mine]
            fails = Counter(point(r, tg[k]["mode"], base[k])[0] for r in mine)
            fails.pop("ok", None)
            md = dict(n_evals=len(series), failures=dict(sorted(fails.items())), reach={}, final={})
            for met, ref in refs.items():
                ph = prefix_hvr(series, D, ref)
                md[met] = {str(n): (ph[n] if n < len(ph) else None) for n in EVAL_COUNTS}
                md["final"][met] = ph[-1]
                hit = [n for n, v in enumerate(ph) if v >= kk["cache"][met] - REACH_TOL]
                md["reach"][met] = hit[0] if hit else "not reached"
            kk["methods"][m] = md
        diff = {}
        for met in refs:
            for n in [*map(str, EVAL_COUNTS), "final"]:
                val = {m: (kk["methods"][m]["final"][met] if n == "final" else kk["methods"][m][met][n]) for m in methods}
                d = {}
                if "nsga2" in val and "random" in val and None not in (val["nsga2"], val["random"]):
                    d["nsga2-random"] = val["nsga2"] - val["random"]
                for m in methods:
                    if val[m] is not None:
                        d[f"{m}-cache"] = val[m] - kk["cache"][met]
                diff[f"{met}@{n}"] = {x: dict(diff=v, below_tau=abs(v) < tau) for x, v in d.items()}
        kk["diff"] = diff
        K[k] = kk
    summary = []
    scopes = {"all": None, "hlsyn": {k for k in tg if tg[k]["suite"] == "hlsyn"},
              "template": {k for k in tg if tg[k]["suite"] == "template"}}
    for met in ("hvr", "hvr_worst_ref"):
        for n in [*map(str, EVAL_COUNTS), "final"]:
            vals = {"cache": {k: K[k]["cache"][met] for k in K}}
            for m in methods:
                vals[m] = {k: (K[k]["methods"][m]["final"][met] if n == "final" else K[k]["methods"][m][met][n]) for k in K}
            for m, v in vals.items():
                row = dict(metric=met, n=n, method=m)
                for s, keys in scopes.items():
                    mean, fm, cnt = fam_mean(v, tg, keys)
                    row[s] = dict(mean=mean, n_kernels=cnt)
                    if s == "all":
                        row["family"] = fm
                summary.append(row)
    cell = {(r["metric"], r["n"], r["method"]): r for r in summary}
    for row in summary:
        for other in {"nsga2": ("random", "cache"), "random": ("cache",)}.get(row["method"], ()):
            o = cell.get((row["metric"], row["n"], other))
            for s in scopes if o else ():
                if row[s]["mean"] is not None and o[s]["mean"] is not None:
                    d = row[s]["mean"] - o[s]["mean"]
                    row[s][f"minus_{other}"] = dict(diff=d, below_tau=abs(d) < tau)
    reach = []
    for m in methods:
        for met in ("hvr", "hvr_worst_ref"):
            for s, keys in scopes.items():
                ks = [k for k in K if keys is None or k in keys]
                got = [K[k]["methods"][m]["reach"][met] for k in ks if K[k]["methods"][m]["reach"][met] != "not reached"]
                reach.append(dict(method=m, metric=met, scope=s, n_kernels=len(ks), reached=len(got),
                                  mean_evals_when_reached=(sum(got) / len(got) if got else None)))
    out = dict(
        gate=2, spec=SPEC, parent_spec="transfer.seed.yaml v1.4.0", generated=time.strftime("%Y-%m-%d %H:%M:%S"),
        source=dict(src, gate2_search=dict(path=str(work / "results" / "search.json"),
                                           sha256=sha(work / "results" / "search.json")),
                    gate2_measurements=dict(path=str(res / MEAS), sha256=sha(res / MEAS), n_rows=len(rows)),
                    published={s: dict(path=str(res / f), sha256=sha(res / f)) for s, f in PUBLISHED.items()}),
        settings=dict(seed=SEED, seed_salts=search["seed_salts"], ops=search["ops"], methods=methods,
                      generations_done=search["generations_done"], eval_counts=list(EVAL_COUNTS),
                      ref_fixed=list(T.REF_FIXED), ref_margin=T.REF_MARGIN, headroom=T.HEADROOM, tau=tau,
                      tau_source=str(NOISE), tau_rule="below_tau: |difference of two HVRs| < tau (absolute, HVR units)",
                      reach_rule=f"smallest evaluation count n (0 = baseline only) with HVR(n) >= cache HVR - {REACH_TOL}",
                      cache="transfer.seed.yaml v1.4.0 cache_hw, rank nearest, b=4, from the published results, "
                            "rescored on this denominator",
                      denominator="every ok measurement of the kernel in the source files, plus the baseline",
                      sigma=search["sigma"], o2_source=search["o2_source"],
                      order_rules=[list(r) for r in setga.ORDER_RULES],
                      nsga2_stats=search["nsga2_stats"], random_rejected=search["random_rejected"]),
        kernels=K, summary=summary, reach=reach)
    (res / OUT).write_text(json.dumps(out, ensure_ascii=False))
    print(f"{len(K)} kernels, {len(rows)} evaluations, {time.time() - t0:.0f} s -> {res / OUT}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "search", "score"])
    ap.add_argument("--results", default=str(RES))
    ap.add_argument("--work", default=str(HERE), help="experiment dir holding jobs.jsonl, results/, logs/")
    ap.add_argument("--backend", default="phaseorder", choices=["phaseorder", "direct", "mock"])
    ap.add_argument("--workers", type=int, default=24)
    ap.add_argument("--methods", default="nsga2,random")
    ap.add_argument("--kernels", default=None, help="comma separated subset (tests)")
    ap.add_argument("--pop", type=int, default=setga.OPS["pop"])
    ap.add_argument("--gens", type=int, default=setga.OPS["gens"])
    ap.add_argument("--accept-errors", action="store_true", help="count jobs still in 'error' as failures")
    a = ap.parse_args()
    sys.exit({"plan": cmd_plan, "search": cmd_search, "score": cmd_score}[a.cmd](a))
