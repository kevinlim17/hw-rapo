"""Gate 3 of nsga2.seed.yaml (v1.1.0): NSGA-II warm-started from the transfer cache.

python3 experiments/n3_warm_start/run.py convert   # cache picks -> set genomes, per kernel (no synthesis, read-only)
python3 experiments/n3_warm_start/run.py plan      # generation 0: jobs, cache hits, time (no synthesis, read-only)
python3 experiments/n3_warm_start/run.py search    # warm-start NSGA-II, one batch per generation (resumable)
python3 experiments/n3_warm_start/run.py score     # -> nsga2_gate3_measurements.jsonl, nsga2_gate3.json (re-runnable)
python3 experiments/n3_warm_start/verify.py        # independent recomputation of every HVR

Everything but the initial population is Gate 2's (experiments/n2_set_search/run.py, imported, not copied): the 24
target kernels, the 37-pass set genome, -O2 order + jump-threading repair, operators, budget, constrained-domination,
concurrent phaseorder/direct execution, the per-batch announcement and the resume-by-replay.

Initial population (pop 20) = up to B_CACHE (4) cache individuals + the first 20 - c individuals of Gate 2's initial
NSGA-II population of the kernel (same RNG stream "<seed>|n2|nsga2|<kernel>", so generation 0 differs from Gate 2
only in the cache slots). Every draw after that uses the separate stream "<seed>|n3|nsga2|<kernel>".
Cache individuals: picks[:4] of the Gate 1 row (rule "nsga", method cache_hw, rank nearest, repeat null, main table)
of nsga2_gate1_hlsyn_internal.json (HLSyn targets) or nsga2_gate1_e3.json (template targets), converted by convert_pick.
"""
import argparse
import hashlib
import importlib.util
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, setga, transfer as T  # noqa: E402
from common.phaseorder_adapter import make_job  # noqa: E402
from common.results_io import read_jsonl, write_jsonl  # noqa: E402
from common.runner import Logger  # noqa: E402
from common.seqgen import rng  # noqa: E402

N2_DIR = ROOT / "experiments" / "n2_set_search"


def _load_n2():
    sys.dont_write_bytecode = True          # do not leave files in Gate 2's directory
    spec = importlib.util.spec_from_file_location("n2_set_search_run", N2_DIR / "run.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


N2 = _load_n2()

RES = config.VITIS_RESULTS
SPEC = "nsga2.seed.yaml v1.3.0 Gate 3"
SEED = config.SEED
B_CACHE = 4
METHOD = "warm"
EVAL_COUNTS = N2.EVAL_COUNTS
REACH_TOL = N2.REACH_TOL
GATE1 = {"hlsyn": "nsga2_gate1_hlsyn_internal.json", "template": "nsga2_gate1_e3.json"}
MEAS, OUT = "nsga2_gate3_measurements.jsonl", "nsga2_gate3.json"
G2_MEAS = N2.MEAS
G2_METHODS = {"cold": "nsga2", "random": "random"}         # Gate 3 name -> method in nsga2_gate2_measurements.jsonl
PIPELINE = re.compile(r"^-O[0-3sz]$")
KEEP = N2.KEEP + ("origin",)
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


# ------------------------------------------------------------------ cache picks -> set genomes
def gate1_picks(res: Path, tg: dict) -> dict:
    """kernel -> picks[:B_CACHE] of the Gate 1 rule ('nsga'), HW feature cache, nearest ranking, main table."""
    out = {}
    for suite, name in GATE1.items():
        d = json.loads((res / name).read_text())
        for r in d["rows"]:
            if (r["target"] in tg and tg[r["target"]]["suite"] == suite and r.get("rule") == "nsga"
                    and r["method"] == "cache_hw" and r["rank"] == "nearest" and r["repeat"] is None):
                assert r["target"] not in out, r["target"]
                out[r["target"]] = list(r["picks"][:B_CACHE])
    assert set(out) == set(tg), set(tg) - set(out)
    return out


def condition_passes(res: Path) -> dict:
    """(suite, condition id) -> pass list as it was run. HLSyn ids are 'name|pass|pass...' (hlsyn_sweep_results.json
    pass_seq); E3 ids are order ids (transfer_e3_measurements.jsonl phase 1 'passes', space separated)."""
    out = {}
    for r in json.loads((res / N2.SWEEP).read_text()):
        cid = "|".join([r["name"], *r["pass_seq"]])
        assert out.setdefault(("hlsyn", cid), list(r["pass_seq"])) == list(r["pass_seq"]), cid
    for r in read_jsonl(res / N2.E3):
        if r["phase"] == 1:
            ps = r["passes"].split() if isinstance(r["passes"], str) else list(r["passes"])
            assert out.setdefault(("template", r["order_id"]), ps) == ps, r["order_id"]
    return out


def convert_pick(passes, space, levels: dict) -> dict:
    """One cache condition -> set genome (default rule, deterministic):
    * a pipeline flag (-O1/-O2/-O3/-Os/-Oz) is replaced by its expanded pass list when `levels` has one (the repo has
      only LLVM 7 -O2, common/o2list.py); a pick holding a flag without an expanded list is dropped whole;
    * passes outside the 37-pass alphabet are dropped (recorded, first-occurrence order, no repeats);
    * order and repeats are lost (it is a set; Gate 2's canonical order + repair is applied when it is run);
    * an empty remainder is dropped.
    Returns dict(genome or None, status, expanded, dropped, n_in_alphabet)."""
    rec = dict(expanded=[], dropped=[], status="kept", genome=None, n_in_alphabet=0)
    flat = []
    for p in passes:
        if PIPELINE.match(p):
            if p not in levels:
                rec.update(status="pipeline_flag_without_list", dropped=[p])
                return rec
            rec["expanded"].append(p)
            flat += levels[p]
        else:
            flat.append(p)
    alpha = set(space.sigma)
    on = {p for p in flat if p in alpha}
    rec["dropped"] = list(dict.fromkeys(p for p in flat if p not in alpha))
    rec["n_in_alphabet"] = len(on)
    if not on:
        rec["status"] = "empty"
        return rec
    rec["genome"] = space.genome(on)
    return rec


def gate2_initial(k, space, ops) -> list:
    """Gate 2's initial NSGA-II population of kernel k (same RNG stream and calls as n2 run.py cmd_search)."""
    return setga.SetGA(space.n, rng(SEED, "n2", "nsga2", k), ops).initial()[0]


def warm_initial(k, picks, cond, suite, space, ops, levels) -> tuple[list, list, dict]:
    """(population, origin per slot, record). Cache individuals first (pick order), then Gate 2's initial population
    in its order, skipping sets already taken by a cache individual, until pop is reached."""
    pop = ops["pop"]
    cache, rec_picks = [], []
    for i, cid in enumerate(picks):
        r = dict(pick=i, condition=cid)
        ps = cond.get((suite, cid))
        if ps is None:
            r.update(status="not_found", passes=None, expanded=[], dropped=[], genome=None, n_in_alphabet=0)
        else:
            r.update(passes=list(ps), **convert_pick(ps, space, levels))
            g = r["genome"]
            if g is not None:
                prev = [j for j, x in enumerate(rec_picks) if x.get("genome") == g and x["status"] == "kept"]
                if prev:
                    r["status"] = f"duplicate_of_pick_{prev[0]}"
                elif len(cache) >= min(B_CACHE, pop):
                    r["status"] = "no_slot"
                else:
                    cache.append(g)
        rec_picks.append(r)
    g2 = gate2_initial(k, space, ops)
    rnd, skipped = [], []
    for i, g in enumerate(g2):
        if len(cache) + len(rnd) == pop:
            break
        if g in cache:
            skipped.append(i)
            continue
        rnd.append((i, g))
    assert len(cache) + len(rnd) == pop, k
    P = cache + [g for _, g in rnd]
    origin = [f"cache:{rec_picks[[x.get('genome') for x in rec_picks].index(g)]['condition']}" for g in cache] + \
             [f"gate2_init:{i}" for i, _ in rnd]
    for r in rec_picks:
        r["bits"] = setga.bits_str(r["genome"]) if r.get("genome") is not None else None
        r["set_passes"] = space.passes(r["genome"]) if r.get("genome") is not None else None
        del r["genome"]
        if r["status"] == "kept":
            r["in_gate2_initial"] = r["bits"] in {setga.bits_str(g) for g in g2}
    rec = dict(picks=rec_picks, n_cache=len(cache), n_random=len(rnd),
               gate2_init_used=[i for i, _ in rnd], gate2_init_skipped_same_as_cache=skipped)
    return P, origin, rec


def levels_from(o2: list) -> dict:
    return {"-O2": list(o2)}


def conversion_counts(conv: dict) -> dict:
    """Aggregate of the per-kernel conversion records."""
    st, drop, picks_drop = Counter(), Counter(), Counter()
    n_cache = Counter()
    exp = Counter()
    for k, rec in conv.items():
        n_cache[rec["n_cache"]] += 1
        for p in rec["picks"]:
            st[p["status"]] += 1
            for x in p["dropped"]:
                drop[x] += 1
            if p["dropped"] and p["status"] == "kept":
                picks_drop["kept_with_passes_dropped"] += 1
            for x in p["expanded"]:
                exp[x] += 1
    return dict(kernels=len(conv), pick_status=dict(sorted(st.items())),
                kernels_by_n_cache={str(c): n for c, n in sorted(n_cache.items())},
                dropped_pass_occurrences=dict(sorted(drop.items(), key=lambda x: (-x[1], x[0]))),
                kept_picks_with_dropped_passes=picks_drop["kept_with_passes_dropped"],
                expanded_flags=dict(exp),
                cache_individuals_total=sum(r["n_cache"] for r in conv.values()),
                gate2_init_skipped_total=sum(len(r["gate2_init_skipped_same_as_cache"]) for r in conv.values()))


# ------------------------------------------------------------------ search
def job_for(k, passes, tg):
    return make_job(k, passes, group="n3", cosim=tg[k]["mode"] == "cosim", family=tg[k]["family"])


def setup(a):
    res, work, tg, space, ops, o2src = N2.setup(a)
    o2, _ = N2.load_o2(res)
    picks = gate1_picks(res, tg)
    cond = condition_passes(res)
    levels = levels_from(o2)
    init, conv = {}, {}
    for k in sorted(tg):
        P, origin, rec = warm_initial(k, picks[k], cond, tg[k]["suite"], space, ops, levels)
        init[k] = (P, origin)
        conv[k] = rec
    return res, work, tg, space, ops, o2src, init, conv


def cmd_convert(a):
    _, _, tg, _, _, _, _, conv = setup(a)
    for k in sorted(conv):
        r = conv[k]
        print(f"{k} ({tg[k]['suite']}): {r['n_cache']} cache individuals, Gate 2 initial slots used "
              f"{r['gate2_init_used']}, skipped {r['gate2_init_skipped_same_as_cache']}")
        for p in r["picks"]:
            print(f"   pick {p['pick']} {p['condition'][:60]!r}: {p['status']}, {p['n_in_alphabet']} passes kept, "
                  f"expanded {p['expanded']}, dropped {p['dropped']}")
    print(json.dumps(conversion_counts(conv), indent=1))
    return 0


def cmd_plan(a):
    """Generation 0 (the only batch known before any result): jobs, backend cache hits, time; read-only."""
    res, work, tg, space, ops, _, init, conv = setup(a)
    log = Logger(None)
    jobs = {}
    cache_ids = set()
    for k in tg:
        for x, o in zip(*init[k]):
            j = job_for(k, space.passes(x), tg)
            jobs[j["id"]] = j
            if o.startswith("cache:"):
                cache_ids.add(j["id"])
    store = N2.load_store(work)
    todo = [j for j in jobs.values() if j["id"] not in store or store[j["id"]]["status"] == "error"]
    log(f"{SPEC}: {len(tg)} kernels, generation 0 = {sum(r['n_cache'] for r in conv.values())} cache individuals + "
        f"{sum(r['n_random'] for r in conv.values())} of Gate 2's initial individuals")
    N2.announce(0, jobs, todo, a.backend, a.workers, log)
    # Gate 2's own results (read-only): its timeouts are not in any backend cache and would run again
    n2 = N2.load_store(Path(a.n2_work)) if a.n2_work else {}
    if n2:
        st = Counter(n2[i]["status"] for i in jobs if i in n2)
        log(f"Gate 2 results.jsonl ({a.n2_work}): {sum(st.values())} of the {len(jobs)} generation-0 jobs measured by "
            f"Gate 2 {dict(st)}; of the {len(cache_ids)} cache-slot jobs {sum(i in n2 for i in cache_ids)}. "
            f"timeouts are not cached by either backend and run again")
    rest = len(tg) * ops["pop"] * (ops["gens"] - 1)
    log(f"generations 1..{ops['gens'] - 1}: at most {rest} jobs before cache hits "
        f"(≈ {config.hours_for(rest, a.workers):.2f} h); known only after each generation's results")
    log("conversion: " + json.dumps(conversion_counts(conv)))
    return 0


def cmd_search(a):
    res, work, tg, space, ops, o2src, init, conv = setup(a)
    log = Logger(work / "logs" / f"search_{time.strftime('%Y%m%d_%H%M%S')}.log")
    base = N2.baselines(res, tg)
    secs = N2.kernel_secs(res, tg)
    store = N2.load_store(work)
    pop, gens = ops["pop"], ops["gens"]
    ga = {k: setga.SetGA(space.n, rng(SEED, "n3", "nsga2", k), ops) for k in tg}
    P, O, pops = {}, {}, {k: [] for k in tg}
    stats = {k: [] for k in tg}
    seen = {k: set() for k in tg}
    neval = Counter()
    indiv = []
    log(f"{SPEC}: {len(tg)} kernels, warm-start NSGA-II, pop {pop}, gens {gens}, seed {SEED}, backend {a.backend}, "
        f"cache individuals {sum(r['n_cache'] for r in conv.values())}")

    def save(done):
        write_jsonl(work / "results" / "individuals.jsonl", indiv)
        (work / "results" / "search.json").write_text(json.dumps(dict(
            spec=SPEC, seed=SEED,
            seed_salts={"init_random": f"{SEED}|n2|nsga2|<kernel> (Gate 2's initial population, first individuals)",
                        "search": f"{SEED}|n3|nsga2|<kernel> (every draw after the initial population)"},
            ops=ops, methods=[METHOD], generations_done=done, kernels=tg, o2_source=o2src, sigma=space.sigma,
            b_cache=B_CACHE, gate1_files=GATE1, warm_start=conv, conversion_counts=conversion_counts(conv),
            nsga2_stats=stats, nsga2_populations=pops), indent=1))

    for g in range(gens):
        batch, origin = {}, {}
        for k in tg:
            if g == 0:
                kids, origin[k] = list(init[k][0]), list(init[k][1])
                st = dict(init_cache=conv[k]["n_cache"], init_gate2=conv[k]["n_random"])
            else:
                kids, st = ga[k].offspring(P[k], O[k])
                origin[k] = ["offspring"] * len(kids)
            stats[k].append(dict(generation=g, **st))
            batch[k] = kids
        jobs = {}
        for k, gs in batch.items():
            for x in gs:
                j = job_for(k, space.passes(x), tg)
                jobs[j["id"]] = j
        todo = sorted((j for j in jobs.values() if j["id"] not in store or store[j["id"]]["status"] == "error"),
                      key=lambda j: (-secs.get(j["kernel"], 0), j["kernel"], j["id"]))
        if todo:
            N2.announce(g, jobs, todo, a.backend, a.workers, log)
            known = {j["id"] for j in read_jsonl(work / "jobs.jsonl")}
            write_jsonl(work / "jobs.jsonl", [dict(j, meta=dict(j["meta"], generation=g)) for j in todo
                                              if j["id"] not in known], mode="a")
            N2.run_concurrent(work, todo, a.workers, a.backend, log, secs)
            store = N2.load_store(work)
            left = [j["id"] for j in todo if j["id"] not in store or store[j["id"]]["status"] == "error"]
            if left and not a.accept_errors:
                save(g)
                log(f"generation {g}: {len(left)} jobs without a result (disk floor or tool error) — rerun to resume, "
                    f"or --accept-errors to count them as failures")
                return 2
        for k, gs in batch.items():
            objs = []
            for slot, x in enumerate(gs):
                ps = space.passes(x)
                j = job_for(k, ps, tg)
                lab, p = N2.point(store.get(j["id"]), tg[k]["mode"], base[k])
                new = x not in seen[k]
                if new:
                    seen[k].add(x)
                    neval[k] += 1
                indiv.append(dict(method=METHOD, kernel=k, generation=g, slot=slot, bits=setga.bits_str(x),
                                  passes=" ".join(ps), id=j["id"], new=new, eval_index=neval[k] if new else None,
                                  label=lab, repaired=space.repaired(x), origin=origin[k][slot]))
                objs.append(p)
            ga[k].seen |= set(gs)
            P[k], O[k] = (gs, objs) if g == 0 else ga[k].survive(P[k], O[k], gs, objs)
            pops[k].append([setga.bits_str(x) for x in P[k]])
        save(g + 1)
        log(f"generation {g} done: warm {sum(neval.values())} evaluations")
    return 0


# ------------------------------------------------------------------ scoring
def cmd_score(a):
    t0 = time.time()
    res, work = Path(a.results), Path(a.work)
    tg = N2.targets(res)
    base = N2.baselines(res, tg)
    store = N2.load_store(work)
    search = json.loads((work / "results" / "search.json").read_text())
    indiv = read_jsonl(work / "results" / "individuals.jsonl")
    rows = []
    for e in indiv:
        if e["new"]:
            r = store.get(e["id"]) or dict(id=e["id"], kernel=e["kernel"], passes=e["passes"], status="missing")
            row = {f: r.get(f) for f in N2.KEEP}
            row.update(family=tg[e["kernel"]]["family"], order_id=e["bits"], method=e["method"],
                       generation=e["generation"], eval_index=e["eval_index"], bits=e["bits"], origin=e["origin"])
            rows.append(row)
    rows.sort(key=lambda r: (r["kernel"], r["method"], r["eval_index"]))
    write_jsonl(res / MEAS, rows)
    g2_rows = read_jsonl(res / G2_MEAS) if (res / G2_MEAS).exists() else None
    methods = [METHOD] + (list(G2_METHODS) if g2_rows is not None else [])
    series_rows = {METHOD: rows}
    for m, src in G2_METHODS.items():
        if g2_rows is not None:
            series_rows[m] = [r for r in g2_rows if r["method"] == src]
    pts, cond, src = N2.denominator(res, tg, base)
    picks = N2.cache_picks(res, tg)
    tau = json.loads(N2.NOISE.read_text())["tau_rel"]
    pairs = [("warm", "cold"), ("warm", "random"), ("cold", "random")]
    K = {}
    for k in sorted(tg):
        D = pts[k]
        refs = {"hvr": T.REF_FIXED, "hvr_worst_ref": T.ref_worst(D)}
        cp = [cond[k][c] for c in picks[k] if c in cond[k]]
        kk = dict(tg[k], baseline=list(base[k]), n_denominator=len(D), ref_worst=list(refs["hvr_worst_ref"]),
                  baseline_hvr={m: T.hvr([], D, r) for m, r in refs.items()},
                  cache=dict(picks=picks[k], picks_ok=len(cp), **{m: T.hvr(cp, D, r) for m, r in refs.items()}),
                  warm_start=search["warm_start"][k], methods={})
        for m in methods:
            mine = sorted((r for r in series_rows[m] if r["kernel"] == k), key=lambda r: r["eval_index"])
            assert [r["eval_index"] for r in mine] == list(range(1, len(mine) + 1)), (k, m)
            series = [N2.point(r, tg[k]["mode"], base[k])[1] for r in mine]
            fails = Counter(N2.point(r, tg[k]["mode"], base[k])[0] for r in mine)
            fails.pop("ok", None)
            md = dict(n_evals=len(series), failures=dict(sorted(fails.items())), reach={}, final={})
            for met, ref in refs.items():
                ph = N2.prefix_hvr(series, D, ref)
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
                for x, y in pairs:
                    if x in val and y in val and None not in (val[x], val[y]):
                        d[f"{x}-{y}"] = val[x] - val[y]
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
                    mean, fm, cnt = N2.fam_mean(v, tg, keys)
                    row[s] = dict(mean=mean, n_kernels=cnt)
                    if s == "all":
                        row["family"] = fm
                summary.append(row)
    cell = {(r["metric"], r["n"], r["method"]): r for r in summary}
    for row in summary:
        for other in {"warm": ("cold", "random", "cache"), "cold": ("random", "cache"),
                      "random": ("cache",)}.get(row["method"], ()):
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
        gate=3, spec=SPEC, parent_spec="transfer.seed.yaml v1.4.0", generated=time.strftime("%Y-%m-%d %H:%M:%S"),
        gate2_present=g2_rows is not None,
        gate2_note=(None if g2_rows is not None else
                    f"{G2_MEAS} not found: Gate 3 (warm) scored alone, no cold NSGA-II or random control"),
        source=dict(src, gate3_search=dict(path=str(work / "results" / "search.json"),
                                           sha256=sha(work / "results" / "search.json")),
                    gate3_measurements=dict(path=str(res / MEAS), sha256=sha(res / MEAS), n_rows=len(rows)),
                    published={s: dict(path=str(res / f), sha256=sha(res / f)) for s, f in N2.PUBLISHED.items()},
                    gate1={s: dict(path=str(res / f), sha256=sha(res / f)) for s, f in GATE1.items()}),
        settings=dict(seed=SEED, seed_salts=search["seed_salts"], ops=search["ops"], methods=methods,
                      method_sources={"warm": f"{MEAS} method=warm",
                                      **{m: f"{G2_MEAS} method={s}" for m, s in G2_METHODS.items()}},
                      generations_done=search["generations_done"], eval_counts=list(EVAL_COUNTS),
                      ref_fixed=list(T.REF_FIXED), ref_margin=T.REF_MARGIN, headroom=T.HEADROOM, tau=tau,
                      tau_source=str(N2.NOISE), tau_rule="below_tau: |difference of two HVRs| < tau (absolute, HVR units)",
                      reach_rule=f"smallest evaluation count n (0 = baseline only) with HVR(n) >= cache HVR - {REACH_TOL}",
                      cache="transfer.seed.yaml v1.4.0 cache_hw, rank nearest, b=4, from the published results, "
                            "rescored on this denominator (the reach target, as in Gate 2)",
                      warm_start_rule=dict(
                          b_cache=search["b_cache"], gate1_files=search["gate1_files"],
                          picks="Gate 1 rule 'nsga', cache_hw, rank nearest, repeat null, main table (rows), picks[:4]",
                          conversion="pipeline flag -> expanded list if one exists (only -O2: common/o2list.py), else the "
                                     "pick is dropped; passes outside the 37-pass alphabet dropped; order and repeats "
                                     "lost; empty -> dropped; same set as an earlier pick -> dropped",
                          fill="Gate 2's initial NSGA-II population of the kernel in order, skipping sets equal to a "
                               "cache individual, until pop; cache individuals take slots 0..c-1",
                          counts=search["conversion_counts"]),
                      denominator="every ok measurement of the kernel in the source files, plus the baseline",
                      sigma=search["sigma"], o2_source=search["o2_source"],
                      order_rules=[list(r) for r in setga.ORDER_RULES], nsga2_stats=search["nsga2_stats"]),
        kernels=K, summary=summary, reach=reach)
    (res / OUT).write_text(json.dumps(out, ensure_ascii=False))
    print(f"{len(K)} kernels, {len(rows)} warm evaluations, methods {methods}, {time.time() - t0:.0f} s -> {res / OUT}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["convert", "plan", "search", "score"])
    ap.add_argument("--results", default=str(RES))
    ap.add_argument("--work", default=str(HERE), help="experiment dir holding jobs.jsonl, results/, logs/")
    ap.add_argument("--n2-work", default=None, help="Gate 2's experiment dir, read-only (plan: its timeouts)")
    ap.add_argument("--backend", default="phaseorder", choices=["phaseorder", "direct", "mock"])
    ap.add_argument("--workers", type=int, default=24)
    ap.add_argument("--kernels", default=None, help="comma separated subset (tests)")
    ap.add_argument("--pop", type=int, default=setga.OPS["pop"])
    ap.add_argument("--gens", type=int, default=setga.OPS["gens"])
    ap.add_argument("--accept-errors", action="store_true", help="count jobs still in 'error' as failures")
    a = ap.parse_args()
    sys.exit({"convert": cmd_convert, "plan": cmd_plan, "search": cmd_search, "score": cmd_score}[a.cmd](a))
