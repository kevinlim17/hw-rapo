"""C2 of results/round3.seed.yaml v1.0.0: stencil multi-seed. Exploratory, numbers only.

python3 experiments/r3_c2_seeds/run.py plan      # generation 0 and the random control: jobs and cache hits
python3 experiments/r3_c2_seeds/run.py search    # NSGA-II + random, seeds 20260931..20260934 (resumable)
python3 experiments/r3_c2_seeds/run.py score     # -> results/seeds_stencil.json  (--rescore after a C3 change)

hlsyn-stencil-2d and hlsyn-stencil-3d, cold NSGA-II and the random control exactly as Gate 2 (experiments/n2_set_search:
37-bit genome, setga.OPS, 20 x 10 = 200 evaluations, random control = 200 distinct draws of the initial distribution),
with the seed in place of 20260930: streams rng(seed, 'n2', 'nsga2'|'random', kernel). Seed 20260930 is Gate 2 itself
(results/nsga2_gate2_measurements.jsonl, not run again). Generation g of all 4 new seeds x 2 kernels is one batch.
The search ranks on the unconstrained objectives as Gate 2 did; scoring uses the C3 rule: HVR at 20/50/100/200
evaluations (points that do not fit add nothing) against the fixed denominator (round3 pre-work points that fit) plus the
fitting points every C2 run measured. Reported per kernel and evaluation count: HVR per seed and method, the 5 values of
(NSGA-II - random), and the number of seeds whose difference has the sign of seed 20260930's.
"""
import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import r3kit as K, r3score as S, setga  # noqa: E402
from common.runner import Logger  # noqa: E402
from common.seqgen import rng  # noqa: E402

SPEC = "round3.seed.yaml v1.0.0 (seed_9a2fb50d5a51) C2"
OUT, G2 = "seeds_stencil.json", "nsga2_gate2_measurements.jsonl"
KERNELS = ("hlsyn-stencil-2d", "hlsyn-stencil-3d")
OLD_SEED, NEW_SEEDS = 20260930, (20260931, 20260932, 20260933, 20260934)
METHODS = ("nsga2", "random")
EVAL_COUNTS = (20, 50, 100, 200)
RES = ROOT.parent / "results"
WORKERS = 3


def setup(res):
    N2 = S.n2()
    tg, base, _ = S.fixed(str(res))
    tg = {k: tg[k] for k in KERNELS}
    o2, _ = N2.load_o2(res)
    space = setga.Space(setga.load_sigma(), o2)
    return N2, tg, base, space, dict(setga.OPS)


def random_sets(space, ops, seed, k):
    g = setga.SetGA(space.n, rng(seed, "n2", "random", k), ops)
    return g.draw_distinct(ops["pop"] * ops["gens"], set())[0]


def search(res, log, measure=True):
    """Replay (and with measure=True extend) the search; returns (indiv rows, rc)."""
    N2, tg, base, space, ops = setup(res)
    pop, gens = ops["pop"], ops["gens"]
    store = K.results_by_id(HERE)
    ga = {(s, k): setga.SetGA(space.n, rng(s, "n2", "nsga2", k), ops) for s in NEW_SEEDS for k in tg}
    rnd = {(s, k): random_sets(space, ops, s, k) for s in NEW_SEEDS for k in tg}
    P, O = {}, {}
    seen = {(m, s, k): set() for m in METHODS for s in NEW_SEEDS for k in tg}
    neval = Counter()
    indiv, stats = [], []
    for g in range(gens):
        batch = {}
        for s in NEW_SEEDS:
            for k in tg:
                kids, st = ga[s, k].initial() if g == 0 else ga[s, k].offspring(P[s, k], O[s, k])
                stats.append(dict(seed=s, kernel=k, generation=g, **st))
                batch["nsga2", s, k] = kids
                batch["random", s, k] = rnd[s, k][g * pop:(g + 1) * pop]
        jobs = {}
        for (m, s, k), xs in batch.items():
            for x in xs:
                j = N2.job_for(k, space.passes(x), tg)
                jobs[j["id"]] = j
        todo = [j for j in jobs.values() if j["id"] not in store]
        if todo:
            if not measure:
                return indiv, stats, K.EXIT_LEFT
            log(f"generation {g}: {len(jobs)} distinct jobs, {len(todo)} to submit")
            rc = K.run(HERE, sorted(todo, key=lambda j: j["id"]), "c2", WORKERS, log)
            store = K.results_by_id(HERE)
            if rc:
                return indiv, stats, rc
        for (m, s, k), xs in batch.items():
            objs = []
            for slot, x in enumerate(xs):
                ps = space.passes(x)
                j = N2.job_for(k, ps, tg)
                lab, p = N2.point(store.get(j["id"]), tg[k]["mode"], base[k])
                new = x not in seen[m, s, k]
                if new:
                    seen[m, s, k].add(x)
                    neval[m, s, k] += 1
                indiv.append(dict(method=m, seed=s, kernel=k, generation=g, slot=slot, bits=setga.bits_str(x),
                                  passes=" ".join(ps), id=j["id"], new=new,
                                  eval_index=neval[m, s, k] if new else None, label=lab))
                objs.append(p)
            if m == "nsga2":
                ga[s, k].seen |= set(xs)
                P[s, k], O[s, k] = (xs, objs) if g == 0 else ga[s, k].survive(P[s, k], O[s, k], xs, objs)
        log(f"generation {g} done")
    return indiv, stats, K.EXIT_OK


def cmd_plan(a):
    N2, tg, base, space, ops = setup(a.results)
    from common import cachecheck
    js = {}
    for s in NEW_SEEDS:
        for k in tg:
            for x in setga.SetGA(space.n, rng(s, "n2", "nsga2", k), ops).initial()[0] + random_sets(space, ops, s, k):
                j = N2.job_for(k, space.passes(x), tg)
                js[j["id"]] = j
    hits, note = cachecheck.cached_ids(list(js.values()), "phaseorder")
    print(f"C2: generation 0 + random control: {len(js)} distinct jobs, {len(hits)} in the cache [{note}]; "
          f"generations 1..9 at most {len(NEW_SEEDS) * len(tg) * ops['pop'] * (ops['gens'] - 1)} more")
    return 0


def cmd_search(a):
    log = Logger(HERE / "logs" / f"search_{time.strftime('%Y%m%d_%H%M%S')}.log")
    try:
        K.c3_check(a.results, a.results / OUT)
        indiv, stats, rc = search(a.results, log)
    except K.Stop as e:
        log(str(e))
        return e.code
    return rc                                   # individuals are rebuilt from results.jsonl by score


def cmd_score(a):
    c3sha = K.c3_check(a.results, a.results / OUT, rescore=a.rescore)
    log = lambda m: None
    indiv, stats, rc = search(a.results, log, measure=False)
    assert rc == 0, "the search is not finished (run search first)"
    N2, tg, base, space, ops = setup(a.results)
    store = K.results_by_id(HERE)
    series = {}                                     # (method, seed, kernel) -> [(point or None, fits)]
    for e in indiv:
        if e["new"]:
            r = store[e["id"]]
            lab, p, f = S.point(r, tg[e["kernel"]]["mode"], base[e["kernel"]])
            series.setdefault((e["method"], e["seed"], e["kernel"]), []).append(dict(e, point=p, fits=f,
                                                                                      status=r["status"]))
    old = {}
    for r in K.strict_jsonl(a.results / G2):
        if r["kernel"] in tg:
            lab, p, f = S.point(r, tg[r["kernel"]]["mode"], base[r["kernel"]])
            old.setdefault((r["method"], OLD_SEED, r["kernel"]), []).append(dict(eval_index=r["eval_index"], point=p,
                                                                                  fits=f, status=r["status"]))
    for v in old.values():
        v.sort(key=lambda x: x["eval_index"])
    series.update(old)
    new_pts = {k: list({x["id"]: x["point"] for (m, s, kk), v in series.items() if kk == k and s != OLD_SEED for x in v
                        if x["point"] is not None and x["fits"]}.values()) for k in tg}       # one point per measured job
    seeds = (OLD_SEED, *NEW_SEEDS)
    kern = {}
    for k in tg:
        D = S.denominator(a.results, k, new_pts[k])
        hv = {}
        for m in METHODS:
            for s in seeds:
                v = series[m, s, k]
                assert [x["eval_index"] for x in v] == list(range(1, len(v) + 1)), (m, s, k)
                ph = S.prefix_hvr([x["point"] if x["fits"] else None for x in v], D)
                hv[m, s] = {str(n): ph[n] for n in EVAL_COUNTS}
        diff = {str(n): [hv["nsga2", s][str(n)] - hv["random", s][str(n)] for s in seeds] for n in EVAL_COUNTS}
        sign = lambda x: (x > 0) - (x < 0)
        kern[k] = dict(n_denominator=len(D), n_new_points=len(new_pts[k]),
                       hvr={m: {str(s): hv[m, s] for s in seeds} for m in METHODS},
                       nsga2_minus_random={n: dict(values=dict(zip(map(str, seeds), d)), mean=sum(d) / len(d),
                                                   min=min(d), max=max(d),
                                                   seeds_with_seed0_sign=sum(sign(x) == sign(d[0]) for x in d),
                                                   n_positive=sum(x > 0 for x in d), n_negative=sum(x < 0 for x in d),
                                                   n_zero=sum(x == 0 for x in d))
                                           for n, d in diff.items()},
                       failures={f"{m}:{s}": dict(Counter(x["status"] for x in series[m, s, k] if x["status"] != "ok"))
                                 for m in METHODS for s in seeds})
    out = dict(experiment="C2", seed_spec=SPEC, analysis="exploratory (designed after seeing earlier results)",
               generated=time.strftime("%Y-%m-%d %H:%M:%S"), c3_sha256=c3sha,
               settings=dict(seeds=list(seeds), seed_source={str(OLD_SEED): G2, "new": "experiments/r3_c2_seeds"},
                             streams="rng(seed, 'n2', 'nsga2'|'random', kernel)", ops=ops, eval_counts=list(EVAL_COUNTS),
                             ref=[1.1, 1.1], denominator="pre-work points that fit (C3) + every C2 run's fitting points",
                             sign_rule="seeds whose (NSGA-II - random) has the sign of seed 20260930's (that seed counts)",
                             nsga2_stats=stats),
               source={f: dict(sha256=K.sha256(a.results / f)) for f in (G2, "c3_feasible.json")},
               n_evaluations_new=sum(len(v) for (m, s, k), v in series.items() if s != OLD_SEED),
               series={f"{m}|{s}|{k}": [x.get("id") for x in v] for (m, s, k), v in sorted(series.items())
                       if s != OLD_SEED},
               kernels=kern)
    (a.results / OUT).write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"-> {a.results / OUT}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "search", "score"])
    ap.add_argument("--results", type=Path, default=RES)
    ap.add_argument("--rescore", action="store_true")
    a = ap.parse_args()
    sys.exit({"plan": cmd_plan, "search": cmd_search, "score": cmd_score}[a.cmd](a))
