"""Gate 4 of nsga2.seed.yaml (v1.5.0): five objectives (LUT, FF, DSP, BRAM utilisation, latency).

python3 experiments/n4_objectives/run.py plan      # pilot kernels, jobs net of cache hits, time (no synthesis, read-only)
python3 experiments/n4_objectives/run.py search --fill ratio     # (b) 5-objective NSGA-II on the pilot (resumable)
python3 experiments/n4_objectives/run.py score     # (a) rescoring + (b) when it was run -> nsga2_gate4.json (re-runnable)
python3 experiments/n4_objectives/verify.py        # independent recomputation

(a) needs no synthesis: the Gate 2 cold and random searches and the Gate 3 warm search, rescored on five objectives.
(b) is Gate 2's search (experiments/n2_set_search/run.py, imported, not copied) with another objective vector: genome,
operators, budget, constrained-domination, concurrent execution, and the whole random stream "<seed>|n2|nsga2|<kernel>",
so generation 0 is Gate 2's and the two searches differ only in what selection sees.

Objectives: value / baseline value; baseline 0 -> 1 + utilisation in %. An objective with one value over every ok
measurement of the kernel (and its baseline) is dropped, for every method alike. Reference point 1.1 per objective.
The scorer decides the drops on every measurement that exists when it runs; the search decides them once, before it
starts, on every measurement except Gate 4's own file (so that a rerun replays the same search).

Pilot (Seed v1.5.0, user decision): --pilot-kernels hlsyn-correlation,hlsyn-2mm,hlsyn-bicg, the kernels whose DSP or
BRAM varies. The rule of v1.0.0-v1.4.0, kept in choose() as a record: kernels whose DSP *and* BRAM both vary over the ok Gate 2 measurements, by variation ratio, 3 per
suite. Fewer may qualify. `search` then stops unless the remaining places are filled explicitly (--fill ratio) or the
kernels are named (--pilot-kernels); both are recorded.
"""
import argparse
import importlib.util
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, setga  # noqa: E402
from common.pareto import hv_exact, hv_gain, pareto_front  # noqa: E402
from common.phaseorder_adapter import make_job, route  # noqa: E402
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
SPEC = "nsga2.seed.yaml v1.5.0 Gate 4"
SEED = config.SEED
OBJ = ("lut", "ff", "dsp", "bram", "latency")
RESOURCES = OBJ[:4]
REF = 1.1
METHOD = "obj5"
PER_SUITE = 3
METRIC = "hvr"
MEAS, OUT = "nsga2_gate4_measurements.jsonl", "nsga2_gate4.json"
G2_MEAS, G3_MEAS = N2.MEAS, "nsga2_gate3_measurements.jsonl"
SERIES = {"warm": (G3_MEAS, "warm"), "cold": (G2_MEAS, "nsga2"), "random": (G2_MEAS, "random"), METHOD: (MEAS, METHOD)}
RESCORED = ("warm", "cold", "random")
PILOT = (METHOD, "cold")
NS = [*map(str, N2.EVAL_COUNTS), "final"]
sha = N2.sha


# ------------------------------------------------------------------ raw values and objectives
def raw_baselines(res: Path, tg: dict) -> dict:
    """kernel -> (lut, ff, dsp, bram, latency) of the baseline rows N2.baselines() uses."""
    out = {}
    for r in json.loads((res / N2.SWEEP).read_text()):
        if r["kernel"] in tg and r["name"] == "baseline":
            out[r["kernel"]] = sweep_raw(r)
    for r in read_jsonl(res / N2.E3):
        if r["kernel"] in tg and r["order_id"] == "BASE" and r["phase"] == 1:
            out[r["kernel"]] = tuple(r[f] for f in OBJ)
    assert set(out) == set(tg), set(tg) - set(out)
    return out


def sweep_raw(r) -> tuple:
    return (r["LUT"], r["FF"], r["DSP"], r["BRAM"],
            r["latency_cosim_cycles" if r["mode"] == "cosim" else "latency_est_cycles"])


def raw_point(r, mode, base2):
    """(label, raw 5-tuple or None); which rows count is Gate 2's rule (N2.point)."""
    lab, p = N2.point(r, mode, base2)
    return lab, (tuple(r[f] for f in OBJ) if p else None)


def raw_points(res: Path, tg: dict, base2: dict, skip=()) -> tuple[dict, dict]:
    """The denominator rows of N2.denominator() as raw 5-tuples: points[k], cond[k][condition id]. `skip`: file names
    left out."""
    pts, cond = {k: [] for k in tg}, {k: {} for k in tg}
    for r in json.loads((res / N2.SWEEP).read_text()):
        k = r["kernel"]
        if k in tg:
            p = sweep_raw(r)
            if r["status"] == "ok" and isinstance(p[4], int):
                pts[k].append(p)
                cond[k]["|".join([r["name"], *r["pass_seq"]])] = p
    for f in [res / N2.E3] + N2.meas_files(res):
        if f.name in skip:
            continue
        for r in read_jsonl(f):
            k = r["kernel"]
            if k in tg:
                _, p = raw_point(r, tg[k]["mode"], base2[k])
                if p:
                    pts[k].append(p)
                    if f.name == N2.E3 and r["phase"] == 1:
                        cond[k][r["order_id"]] = p
    return pts, cond


def norm1(i: int, v, b) -> float:
    """Objective i (index into OBJ) of value v against baseline b; the baseline itself is always 1."""
    if b:
        return v / b
    assert i < len(RESOURCES), "latency baseline is 0"
    return 1.0 + 100.0 * v / config.CAP[OBJ[i]]


def active(points, b) -> list[int]:
    """Objectives with more than one value over the measurements and the baseline."""
    return [i for i in range(len(OBJ)) if len({p[i] for p in points} | {b[i]}) > 1]


def vec(p, b, act):
    return None if p is None else tuple(norm1(i, p[i], b[i]) for i in act)


def variation(points, b) -> dict:
    """Per objective: raw min and max, and max/min of the normalised value (= raw max/min unless the baseline is 0).
    min = 0 < max: the ratio is undefined -> None with min_zero true (ranked as infinite)."""
    out = {}
    for i, f in enumerate(OBJ):
        lo, hi = min(p[i] for p in points), max(p[i] for p in points)
        nlo, nhi = norm1(i, lo, b[i]), norm1(i, hi, b[i])
        zero = nlo == 0 and nhi > 0
        out[f] = dict(min=lo, max=hi, min_zero=zero, ratio=None if zero else (nhi / nlo if nhi else 1.0))
    return out


# ------------------------------------------------------------------ pilot kernels
def _r(v, f):
    return math.inf if v[f]["min_zero"] else v[f]["ratio"]


def _varies(v, f):
    return v[f]["max"] > v[f]["min"]


def choose(var: dict, tg: dict) -> dict:
    """var: kernel -> variation() over the ok Gate 2 measurements. Deterministic.
    tier 0: DSP and BRAM both vary (the Seed's rule); 1: one of them varies; 2: neither.
    Order: tier, DSP ratio x BRAM ratio, LUT ratio x FF ratio x latency ratio, kernel name."""
    def tier(v):
        return 2 - _varies(v, "dsp") - _varies(v, "bram")
    table = {}
    for k in sorted(var):
        v = var[k]
        table[k] = dict(suite=tg[k]["suite"], family=tg[k]["family"], tier=tier(v), variation=v)
    prod = lambda *fs: (lambda v: math.prod(_r(v, f) for f in fs))
    main = [tier, lambda v: -prod("dsp", "bram")(v), lambda v: -prod("lut", "ff", "latency")(v)]
    orders = {   # other readings of "by variation ratio", to show whether they change the choice
        "main": main,
        "either (DSP or BRAM varies, one tier)": [lambda v: tier(v) == 2, *main[1:]],
        "max(DSP, BRAM) instead of the product": [tier, lambda v: -max(_r(v, "dsp"), _r(v, "bram")), main[2]],
        "fill by LUT x FF (no latency)": [tier, main[1], lambda v: -prod("lut", "ff")(v)],
        "fill by max of LUT, FF, latency": [tier, main[1], lambda v: -max(_r(v, f) for f in ("lut", "ff", "latency"))],
        "fill by latency alone": [tier, main[1], lambda v: -_r(v, "latency")],
        "fill by name (literal tie)": main[:2]}

    def ranked(keys, s):
        return sorted((k for k in var if tg[k]["suite"] == s), key=lambda k: (*(f(var[k]) for f in keys), k))
    suites = ("hlsyn", "template")
    qualified = {s: [k for k in ranked(main, s) if table[k]["tier"] == 0][:PER_SUITE] for s in suites}
    filled = {s: ranked(main, s)[:PER_SUITE] for s in suites}
    return dict(table=table, qualified=qualified, filled=filled,
                rankings={s: ranked(main, s) for s in suites},
                alternatives={n: {s: ranked(ks, s)[:PER_SUITE] for s in suites} for n, ks in orders.items() if n != "main"})


def selection(res: Path, tg: dict, base2: dict, rawb: dict) -> dict:
    pts = {k: [] for k in tg}
    for r in read_jsonl(res / G2_MEAS):
        if r["kernel"] in tg:
            _, p = raw_point(r, tg[r["kernel"]]["mode"], base2[r["kernel"]])
            if p:
                pts[r["kernel"]].append(p)
    assert all(pts.values()), [k for k in pts if not pts[k]]
    return choose({k: variation(pts[k], rawb[k]) for k in tg}, tg)


def pilot_kernels(a, sel, tg) -> tuple[list | None, str]:
    """(kernels, rule) that a search would use, or (None, why not)."""
    if a.pilot_kernels:
        ks = list(dict.fromkeys(a.pilot_kernels.split(",")))
        assert set(ks) <= set(tg), set(ks) - set(tg)
        return ks, "explicit"
    if a.fill == "ratio":
        return [k for s in sel["filled"].values() for k in s], "seed+fill"
    if all(len(v) == PER_SUITE for v in sel["qualified"].values()):
        return [k for s in sel["qualified"].values() for k in s], "seed"
    short = ", ".join(f"{s} {len(v)}/{PER_SUITE} {v}" for s, v in sel["qualified"].items())
    return None, f"kernels whose DSP and BRAM both vary in Gate 2: {short}"


# ------------------------------------------------------------------ search
def job_for(k, passes, tg):
    return make_job(k, passes, group="n4", cosim=tg[k]["mode"] == "cosim", family=tg[k]["family"])


def wall_secs(res: Path, tg: dict) -> dict:
    """Mean wall time of the non-cached Gate 2 and 3 runs per kernel (earlier runs where there are none)."""
    s = {}
    for f in (G2_MEAS, G3_MEAS):
        for r in read_jsonl(res / f):
            if r["kernel"] in tg and not r["cached"] and r.get("wall_s"):
                s.setdefault(r["kernel"], []).append(r["wall_s"])
    return {**N2.kernel_secs(res, tg), **{k: sum(v) / len(v) for k, v in s.items()}}


class Search:
    """State of the pilot search: ask with batch(g), tell with absorb(g, batch, store)."""

    def __init__(self, ks, tg, space, ops, base2, rawb, acts):
        self.ks, self.tg, self.space, self.ops = ks, tg, space, ops
        self.base2, self.rawb, self.acts = base2, rawb, acts
        self.ga = {k: setga.SetGA(space.n, rng(SEED, "n2", "nsga2", k), ops) for k in ks}    # Gate 2's stream
        self.P, self.O = {}, {}
        self.pops, self.stats, self.seen = ({k: [] for k in ks}, {k: [] for k in ks}, {k: set() for k in ks})
        self.indiv = []

    def batch(self, g) -> tuple[dict, dict]:
        out, jobs = {}, {}
        for k in self.ks:
            out[k], st = self.ga[k].initial() if g == 0 else self.ga[k].offspring(self.P[k], self.O[k])
            self.stats[k].append(dict(generation=g, **st))
            for x in out[k]:
                j = job_for(k, self.space.passes(x), self.tg)
                jobs[j["id"]] = j
        return out, jobs

    def absorb(self, g, batch, store):
        for k, gs in batch.items():
            objs = []
            for slot, x in enumerate(gs):
                ps = self.space.passes(x)
                jid = job_for(k, ps, self.tg)["id"]
                lab, p = raw_point(store.get(jid), self.tg[k]["mode"], self.base2[k])
                new = x not in self.seen[k]
                self.seen[k].add(x)
                self.indiv.append(dict(method=METHOD, kernel=k, generation=g, slot=slot, bits=setga.bits_str(x),
                                       passes=" ".join(ps), id=jid, new=new,
                                       eval_index=len(self.seen[k]) if new else None, label=lab,
                                       repaired=self.space.repaired(x)))
                objs.append(vec(p, self.rawb[k], self.acts[k]))
            self.ga[k].seen |= set(gs)
            self.P[k], self.O[k] = (gs, objs) if g == 0 else self.ga[k].survive(self.P[k], self.O[k], gs, objs)
            self.pops[k].append([setga.bits_str(x) for x in self.P[k]])


def setup(a):
    a.kernels = None
    res, work, tg, space, ops, o2src = N2.setup(a)
    if not (res / G2_MEAS).exists():
        sys.exit(f"{res / G2_MEAS} not found: Gate 4 needs the Gate 2 measurements")
    base2, rawb = N2.baselines(res, tg), raw_baselines(res, tg)
    return res, work, tg, space, ops, o2src, base2, rawb, selection(res, tg, base2, rawb)


def search_objectives(res, tg, base2, rawb, ks) -> dict:
    pts, _ = raw_points(res, {k: tg[k] for k in ks}, base2, skip=(MEAS,))
    acts = {k: active(pts[k], rawb[k]) for k in ks}
    assert all(acts.values()), "a kernel has no objective left"
    return acts


def fmt_var(v):
    return ", ".join(f"{f} " + (f"inf ({v[f]['min']}~{v[f]['max']})" if v[f]["min_zero"] else f"{v[f]['ratio']:.4f}") for f in OBJ)


def batch_hours(n_by_kernel: dict, secs: dict, workers: int, backend: str) -> float:
    """Rough time of one batch: each backend's jobs on its share of the workers, not below its longest mean job."""
    load, longest = {}, {}
    for k, n in n_by_kernel.items():
        if n:
            b, s = route(dict(kernel=k), backend), secs.get(k, N2.DEFAULT_SECS)
            load[b] = load.get(b, 0) + n * s
            longest[b] = max(longest.get(b, 0), s)
    if not load:
        return 0.0
    w = N2.split_workers(load, workers)
    return max(max(load[b] / w[b], longest[b]) for b in load) / 3600


def cmd_plan(a):
    """Pilot kernels, and the jobs of every generation that is already determined by existing measurements. Read-only."""
    res, work, tg, space, ops, _, base2, rawb, sel = setup(a)
    log = Logger(None)
    log(f"{SPEC}: (a) rescoring needs no synthesis")
    for s, ks in sel["filled"].items():
        q = sel["qualified"][s]
        log(f"pilot, {s}: {len(q)}/{PER_SUITE} kernels have both DSP and BRAM variation in Gate 2")
        for k in ks:
            how = "Seed rule" if k in q else f"FILL (tier {sel['table'][k]['tier']}: " + \
                ("only one of DSP/BRAM varies)" if sel["table"][k]["tier"] == 1 else "neither DSP nor BRAM varies)")
            log(f"   {k} [{how}] max/min: {fmt_var(sel['table'][k]['variation'])}")
    for n, alt in sel["alternatives"].items():
        ch = {s: alt[s] for s in alt if set(alt[s]) != set(sel["filled"][s])}
        log(f"   other reading, {n}: " + (f"changes {ch}" if ch else "same kernels"))
    ks, rule = pilot_kernels(a, sel, tg)
    if ks is None:
        log(f"search would stop: {rule}. Give --fill ratio or --pilot-kernels. Counted below: the filled list")
        ks = [k for s in sel["filled"].values() for k in s]
    else:
        log(f"search would run [{rule}]: {ks}")
    acts = search_objectives(res, tg, base2, rawb, ks)
    for k in ks:
        log(f"   {k}: search objectives {[OBJ[i] for i in acts[k]]}, dropped {[f for i, f in enumerate(OBJ) if i not in acts[k]]}")
    secs = wall_secs(res, tg)
    store = {r["id"]: r for f in N2.meas_files(res) for r in read_jsonl(f) if r.get("status") not in (None, "error", "missing")}
    own = {i: r for i, r in N2.load_store(work).items() if r["status"] != "error"}
    S = Search(ks, tg, space, ops, base2, rawb, acts)
    synth = hours = 0
    for g in range(ops["gens"]):
        batch, jobs = S.batch(g)
        todo = [j for j in jobs.values() if j["id"] not in own]
        N2.announce(g, jobs, todo, a.backend, a.workers, log)
        hits, _ = N2.cachecheck.cached_ids(todo, a.backend)
        miss = Counter(j["kernel"] for j in todo if j["id"] not in hits)
        synth += sum(miss.values())
        hours += batch_hours(miss, secs, a.workers, a.backend)
        known = {**store, **own}
        if any(i not in known for i in jobs):
            break
        S.absorb(g, batch, known)
    rest = ops["gens"] - 1 - g
    full = batch_hours({k: ops["pop"] for k in ks}, secs, a.workers, a.backend)
    log(f"generations 0..{g} are determined by existing measurements: {synth} to synthesise, ≈ {hours:.2f} h")
    log(f"generations {g + 1}..{ops['gens'] - 1}: at most {rest * ops['pop'] * len(ks)} jobs before cache hits, "
        f"≈ {rest * full:.2f} h; known only after each generation's results")
    log(f"total: {len(ks)} kernels, {len(ks) * ops['pop'] * ops['gens']} evaluations, at most "
        f"{synth + rest * ops['pop'] * len(ks)} to synthesise, ≈ {hours + rest * full:.2f} h at {a.workers} workers "
        f"(mean non-cached wall time of each kernel in Gates 2 and 3: "
        + ", ".join(f"{k} {secs.get(k, N2.DEFAULT_SECS):.0f} s" for k in ks) + ")")
    return 0


def cmd_search(a):
    res, work, tg, space, ops, o2src, base2, rawb, sel = setup(a)
    ks, rule = pilot_kernels(a, sel, tg)
    if ks is None:
        print(f"not started — {rule}. The Seed does not say how to fill the other places: "
              f"--fill ratio takes {sel['filled']}, --pilot-kernels K1,K2,... names them")
        return 3
    acts = search_objectives(res, tg, base2, rawb, ks)
    now = dict(pilot=ks, search_objectives={k: [OBJ[i] for i in acts[k]] for k in ks}, ops=json.loads(json.dumps(ops)))
    old = work / "results" / "search.json"
    if old.exists():
        d = json.loads(old.read_text())
        diff = [x for x in now if d[x] != now[x]]
        if diff:
            print(f"not started — {old} holds a search with other {diff}; use another --work or the same options")
            return 3
    log = Logger(work / "logs" / f"search_{time.strftime('%Y%m%d_%H%M%S')}.log")
    secs = wall_secs(res, tg)
    store = N2.load_store(work)
    S = Search(ks, tg, space, ops, base2, rawb, acts)
    log(f"{SPEC}: {len(ks)} pilot kernels [{rule}] {ks}, 5-objective NSGA-II, pop {ops['pop']}, gens {ops['gens']}, "
        f"seed {SEED}, backend {a.backend}")

    def save(done):
        write_jsonl(work / "results" / "individuals.jsonl", S.indiv)
        old.write_text(json.dumps(dict(
            spec=SPEC, seed=SEED, seed_salts={METHOD: f"{SEED}|n2|nsga2|<kernel> (Gate 2's stream, whole search)"},
            methods=[METHOD], generations_done=done, pilot_rule=rule, **now, selection=sel,
            kernels={k: tg[k] for k in ks}, o2_source=o2src, sigma=space.sigma,
            nsga2_stats=S.stats, nsga2_populations=S.pops), indent=1))

    for g in range(ops["gens"]):
        batch, jobs = S.batch(g)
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
        S.absorb(g, batch, store)
        save(g + 1)
        log(f"generation {g} done: {METHOD} {sum(map(len, S.seen.values()))} evaluations")
    return 0


# ------------------------------------------------------------------ scoring
def prefix_hvr(series, den, ref):
    """HVR after 0, 1, ..., len(series) evaluations (None = failure, adds nothing); the baseline is always included."""
    front = [(1.0,) * len(ref)]
    hv = hv_exact(front, ref)
    out = [hv / den]
    for p in series:
        if p is not None:
            gain = hv_gain(p, front, ref)
            if gain > 0:
                hv += gain
                front = pareto_front(front + [p])
        out.append(hv / den)
    return out


def score_kernel(k, info, pts, cond, picks, b, base2, series_rows, pairs, tau) -> dict:
    act = active(pts, b)
    assert act, f"{k}: every objective is constant"
    ref = (REF,) * len(act)
    one = (1.0,) * len(act)
    D = [vec(p, b, act) for p in pts]
    den = hv_exact([*D, one], ref)
    hvr = lambda ps: hv_exact([*ps, one], ref) / den
    cp = [vec(cond[c], b, act) for c in picks if c in cond]
    kk = dict(info, baseline=dict(zip(OBJ, b)), objectives=[OBJ[i] for i in act],
              dropped=[dict(objective=f, value=b[i]) for i, f in enumerate(OBJ) if i not in act],
              zero_baseline=[f for i, f in enumerate(OBJ) if not b[i]], variation=variation([*pts, b], b),
              n_denominator=len(D), n_front=len(pareto_front([*D, one])), baseline_hvr={METRIC: hvr([])},
              cache=dict(picks=picks, picks_ok=len(cp), **{METRIC: hvr(cp)}), methods={}, diff={})
    for m, rows in series_rows.items():
        mine = sorted((r for r in rows if r["kernel"] == k), key=lambda r: r["eval_index"])
        assert [r["eval_index"] for r in mine] == list(range(1, len(mine) + 1)), (k, m)
        lab = [raw_point(r, info["mode"], base2) for r in mine]
        ph = prefix_hvr([vec(p, b, act) for _, p in lab], den, ref)
        fails = Counter(x for x, _ in lab if x != "ok")
        hit = next((n for n, v in enumerate(ph) if v >= kk["cache"][METRIC] - N2.REACH_TOL), "not reached")
        kk["methods"][m] = {"n_evals": len(mine), "failures": dict(sorted(fails.items())),
                            METRIC: {str(n): (ph[n] if n < len(ph) else None) for n in N2.EVAL_COUNTS},
                            "final": {METRIC: ph[-1]}, "reach": {METRIC: hit}}
    for n in NS:
        val = {m: at(kk["methods"][m], n) for m in series_rows}
        d = {f"{x}-{y}": val[x] - val[y] for x, y in pairs if None not in (val.get(x), val.get(y))}
        d.update({f"{m}-cache": v - kk["cache"][METRIC] for m, v in val.items() if v is not None})
        kk["diff"][f"{METRIC}@{n}"] = {x: dict(diff=v, below_tau=abs(v) < tau) for x, v in d.items()}
    return kk


def at(md, n):
    return md["final"][METRIC] if n == "final" else md[METRIC][n]


def summarise(K, methods, pairs, tau) -> tuple[list, list]:
    """Family means then their mean, per scope, with τ marks; and the cache-reach counts. Layout of Gates 2 and 3."""
    scopes = {"all": None, "hlsyn": {k for k in K if K[k]["suite"] == "hlsyn"},
              "template": {k for k in K if K[k]["suite"] == "template"}}
    cell, summary = {}, []
    for n in NS:
        for m in ["cache", *methods]:
            v = {k: (K[k]["cache"][METRIC] if m == "cache" else at(K[k]["methods"][m], n)) for k in K}
            row = dict(metric=METRIC, n=n, method=m)
            for s, keys in scopes.items():
                mean, fm, cnt = N2.fam_mean(v, K, keys)
                row[s] = dict(mean=mean, n_kernels=cnt)
                if s == "all":
                    row["family"] = fm
            cell[n, m] = row
            summary.append(row)
    for row in summary:
        for x, y in [*pairs, *((m, "cache") for m in methods)]:
            if row["method"] == x:
                for s in scopes:
                    u, w = row[s]["mean"], cell[row["n"], y][s]["mean"]
                    if None not in (u, w):
                        row[s][f"minus_{y}"] = dict(diff=u - w, below_tau=abs(u - w) < tau)
    reach = []
    for m in methods:
        for s, keys in scopes.items():
            ks = [k for k in K if keys is None or k in keys]
            got = [r for r in (K[k]["methods"][m]["reach"][METRIC] for k in ks) if r != "not reached"]
            reach.append(dict(method=m, metric=METRIC, scope=s, n_kernels=len(ks), reached=len(got),
                              mean_evals_when_reached=(sum(got) / len(got) if got else None)))
    return summary, reach


def pilot_rows(work: Path, tg: dict, search: dict) -> list:
    store = N2.load_store(work)
    rows = []
    for e in read_jsonl(work / "results" / "individuals.jsonl"):
        if e["new"]:
            r = store.get(e["id"]) or dict(id=e["id"], kernel=e["kernel"], passes=e["passes"], status="missing")
            row = {f: r.get(f) for f in N2.KEEP}
            row.update(family=tg[e["kernel"]]["family"], order_id=e["bits"], method=e["method"],
                       generation=e["generation"], eval_index=e["eval_index"], bits=e["bits"])
            rows.append(row)
    assert {r["kernel"] for r in rows} <= set(search["pilot"])
    return sorted(rows, key=lambda r: (r["kernel"], r["method"], r["eval_index"]))


def cmd_score(a):
    t0 = time.time()
    res, work, tg, _, _, _, base2, rawb, sel = setup(a)
    f = work / "results" / "search.json"
    search = json.loads(f.read_text()) if f.exists() else None
    if search is None and (res / MEAS).exists():
        print(f"{res / MEAS} exists but {f} does not: give the --work directory of the pilot search")
        return 2
    if search:
        write_jsonl(res / MEAS, pilot_rows(work, tg, search))
    _, _, src = N2.denominator(res, tg, base2)
    pts, cond = raw_points(res, tg, base2)
    assert sum(map(len, pts.values())) == sum(s["points_used"] for s in src.values()), "not Gate 2's denominator"
    picks = N2.cache_picks(res, tg)
    tau = json.loads(N2.NOISE.read_text())["tau_rel"]
    files = {n: read_jsonl(res / n) for n in (G2_MEAS, G3_MEAS, MEAS)}

    def part(ks, methods, pairs):
        methods = [m for m in methods if files[SERIES[m][0]]]
        pairs = [p for p in pairs if set(p) <= set(methods)]
        rows = {m: [r for r in files[SERIES[m][0]] if r["method"] == SERIES[m][1]] for m in methods}
        K = {k: score_kernel(k, tg[k], pts[k], cond[k], picks[k], rawb[k], base2[k], rows, pairs, tau) for k in ks}
        summary, reach = summarise(K, methods, pairs, tau)
        return dict(methods=methods, pairs=[list(p) for p in pairs], kernels=K, summary=summary, reach=reach)
    rescoring = part(sorted(tg), RESCORED, [("warm", "cold"), ("warm", "random"), ("cold", "random")])
    pilot = None
    if search:
        pilot = part(sorted(search["pilot"]), PILOT, [(METHOD, "cold")])
        pilot.update(rule=search["pilot_rule"], generations_done=search["generations_done"],
                     search_objectives=search["search_objectives"],
                     scored_not_searched={k: [o for o in v["objectives"] if o not in search["search_objectives"][k]]
                                          for k, v in pilot["kernels"].items()},
                     nsga2_stats=search["nsga2_stats"])
    out = dict(
        gate=4, spec=SPEC, parent_spec="transfer.seed.yaml v1.4.0", generated=time.strftime("%Y-%m-%d %H:%M:%S"),
        source=dict(src, published={s: dict(path=str(res / n), sha256=sha(res / n)) for s, n in N2.PUBLISHED.items()},
                    **({"gate4_search": dict(path=str(f), sha256=sha(f))} if search else {})),
        settings=dict(
            seed=SEED, seed_salts=search["seed_salts"] if search else None, ops=search["ops"] if search else None,
            sigma=search["sigma"] if search else None, o2_source=search["o2_source"] if search else None,
            method_sources={m: list(v) for m, v in SERIES.items()}, eval_counts=list(N2.EVAL_COUNTS),
            objectives=list(OBJ), capacity={r: config.CAP[r] for r in RESOURCES}, ref=REF, tau=tau,
            tau_source=str(N2.NOISE), tau_rule="below_tau: |difference of two HVRs| < tau (absolute, HVR units)",
            normalisation="value / baseline value; baseline 0: 1 + utilisation in %",
            drop_rule="an objective with one value over every ok measurement of the kernel and its baseline is dropped, "
                      "for every method",
            variation_rule="max/min of the normalised objective over the denominator set and the baseline; "
                           "min 0: ratio null, min_zero true",
            reach_rule=f"smallest evaluation count n (0 = baseline only) with HVR(n) >= cache HVR - {N2.REACH_TOL}",
            cache="transfer.seed.yaml v1.4.0 cache_hw, rank nearest, b=4, from the published results, rescored here",
            denominator="every ok measurement of the kernel in the source files, plus the baseline",
            search_drop_rule="decided once before the search on every measurement file except Gate 4's"),
        selection=sel, rescoring=rescoring, pilot=pilot)
    (res / OUT).write_text(json.dumps(out, ensure_ascii=False))
    print(f"{len(tg)} kernels rescored, methods {rescoring['methods']}, pilot "
          f"{len(pilot['kernels']) if pilot else 'not run'}, {time.time() - t0:.0f} s -> {res / OUT}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "search", "score"])
    ap.add_argument("--results", default=str(RES))
    ap.add_argument("--work", default=str(HERE), help="experiment dir holding jobs.jsonl, results/, logs/")
    ap.add_argument("--backend", default="phaseorder", choices=["phaseorder", "direct", "mock"])
    ap.add_argument("--workers", type=int, default=24)
    ap.add_argument("--fill", default="none", choices=["none", "ratio"],
                    help="ratio: fill places left by the Seed's rule, in choose()'s order")
    ap.add_argument("--pilot-kernels", default=None, help="comma separated; replaces the rule")
    ap.add_argument("--pop", type=int, default=setga.OPS["pop"])
    ap.add_argument("--gens", type=int, default=setga.OPS["gens"])
    ap.add_argument("--accept-errors", action="store_true", help="count jobs still in 'error' as failures")
    a = ap.parse_args()
    sys.exit({"plan": cmd_plan, "search": cmd_search, "score": cmd_score}[a.cmd](a))
