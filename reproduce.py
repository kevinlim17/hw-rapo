#!/usr/bin/env python3
"""Check the results quoted in README.md.   Python 3.10+, standard library only.

  python3 reproduce.py                      recompute every quoted number from results/*.json (no Vitis)
  python3 reproduce.py --vitis [WORKERS]    re-synthesise 10 conditions with Vitis HLS, caches bypassed
  python3 reproduce.py --compare OLD NEW    compare two result files of the same experiment, run by run
"""
import json
import math
import os
import subprocess
import sys
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PO = ROOT / "code" / "phaseorder"
load = lambda f: json.loads((ROOT / "results" / f).read_text())
NUM = ("latency", "LUT", "FF", "DSP", "BRAM")
bad = 0


def check(what, got, want):
    global bad
    ok = got == want
    bad += not ok
    print(f"  {'ok      ' if ok else 'MISMATCH'} {what}: {got}" + ("" if ok else f"   (README says {want})"))


def nums(r):
    """(latency, LUT, FF, DSP, BRAM); cosim maximum, or the csynth worst case where only csynth was run."""
    if r["status"] != "ok":
        return None
    lat = r["latency_est_cycles"] if r.get("mode") == "csynth" else r["latency_cosim_cycles"]
    return (lat, r["LUT"], r["FF"], r["DSP"], r["BRAM"])


def offline():
    order = load("order_results.json")["results"]
    solo, pair, triple = (load(f"{n}_results.json") for n in ("solo", "pair", "triple"))
    S = {(r["kernel"], *r["pass_seq"]): nums(r) for r in solo}
    P = {(r["kernel"], *r["pass_seq"]): nums(r) for r in pair}
    T = {(r["kernel"], *r["pass_seq"]): nums(r) for r in triple}

    print("Q1. Does the order alone change the hardware?")
    check("adpcm cycles, -jump-threading -simplifycfg / reversed",
          (P["adpcm", "-jump-threading", "-simplifycfg"][0], P["adpcm", "-simplifycfg", "-jump-threading"][0]), (3382, 3683))
    check("dfadd cycles, -gvn -simplifycfg / reversed",
          (P["dfadd", "-gvn", "-simplifycfg"][0], P["dfadd", "-simplifycfg", "-gvn"][0]), (510, 554))
    for k, want in (("adpcm", 3), ("dfadd", 5)):
        pool = sorted({x for q in P if q[0] == k for x in q[1:]})
        check(f"{k}: order-sensitive pairs out of 55", sum(P[k, a, b] != P[k, b, a] for a, b in combinations(pool, 2)), want)
    for k, want in (("adpcm", 10), ("dfadd", 14)):
        sets = {}
        for q, v in T.items():
            if q[0] == k:
                sets.setdefault(frozenset(q[1:]), set()).add(v)
        check(f"{k}: order-sensitive sets of three out of {len(sets)}", sum(len(v) > 1 for v in sets.values()), want)

    print("Q2. How much of the difference survives the Vitis back end?")
    sh = {}
    for r in order:
        if r["name"].startswith("shuffle"):
            sh.setdefault(r["kernel"], []).append(r)
    distinct = lambda f: sum(len({f(r) for r in rs}) for rs in sh.values())
    check("48 shuffled runs: distinct IR after opt / after back end / distinct results",
          (distinct(lambda r: r["post_opt_ir_hash"]), distinct(lambda r: r["post_backend_ir_hash"]), distinct(nums)), (48, 27, 19))

    print("Q3. Order, or which passes are used?")
    check("dfadd cycles, baseline / -inline", (S["dfadd",][0], S["dfadd", "-inline"][0]), (554, 239))
    for k, want in (("adpcm", (3381, 3381)), ("dfadd", (239, 239))):
        best = lambda D: min(v[0] for q, v in D.items() if q[0] == k and v)
        check(f"{k}: best cycles with two / three passes", (best(P), best(T)), want)
    by = {}
    for r in load("hlsyn_sweep_results.json"):
        by.setdefault(r["kernel"], {})[(r["name"], *r["pass_seq"])] = r
    check("HLSyn: kernels, runs, ok runs", (len(by), sum(map(len, by.values())),
                                            sum(r["status"] == "ok" for v in by.values() for r in v.values())), (32, 4160, 4129))
    judged = big = 0
    for rs in by.values():
        b = nums(rs["baseline",])
        for x, y in combinations(sorted(q[1] for q in rs if q[0] == "solo"), 2):
            p, q = nums(rs["pair", x, y]), nums(rs["pair", y, x])
            if p and q:
                judged += 1
                big += any(p[i] != q[i] and 100 * abs(p[i] - q[i]) >= b[i] for i in range(3))
    check("HLSyn: decidable pairs / pairs whose order matters by 1% or more", (judged, big), (1750, 25))

    print("Q4. Does one pass list fit every kernel?")
    ratio = {k: {c: (nums(r)[0] / nums(rs["baseline",])[0] if nums(r) else 1.0) for c, r in rs.items()} for k, rs in by.items()}
    conds = next(iter(ratio.values()))
    gm = lambda v: round(math.exp(sum(map(math.log, v)) / len(v)), 3)
    check("latency vs baseline (geometric mean), best common condition / best per kernel",
          (min(gm([ratio[k][c] for k in ratio]) for c in conds), gm([min(v.values()) for v in ratio.values()])), (1.0, 0.956))
    check("kernels whose latency improves by 1% or more", sum(min(v.values()) <= 0.99 for v in ratio.values()), 7)
    lr = lambda k: round(100 * (ratio[k]["solo", "-loop-rotate"] - 1))
    check("-loop-rotate, latency change in %, gemm-blocked / heat-3d (estimate)", (lr("hlsyn-gemm-blocked"), lr("hlsyn-heat-3d")), (-59, 83))

    print("Q5. Do kernel features pick a useful cache for an unseen kernel?")
    d = load("transfer_hlsyn_internal.json")
    for key, name in (("summary", "main rule"), ("summary_distinct", "equal results merged")):
        s = {(x["method"], x["rank"], x["b"]): x for x in d[key] if x["metric"] == "hvr"}
        row = lambda m, r: tuple(round(s[m, r, b]["overall_room"]["mean"], 3) for b in (1, 2, 4))
        for m, r, want in EXPECT[key]:
            check(f"HVR b=1,2,4, {name}, {m}" + (f" ({r})" if r else ""), row(m, r), want)
    fam = {k: v["family"] for k, v in d["kernels"].items()}

    def overall(m, b):
        g = {}
        for r in d["rows"]:
            if (r["method"], r["rank"]) == (m, "nearest"):
                g.setdefault(r["repeat"], {}).setdefault(fam[r["target"]], []).append(r["hvr"][b])
        return [sum(sum(v) / len(v) for v in x.values()) / len(x) for x in g.values()]
    check("control runs out of 30 that reach the HW cache (32 kernels), b=1,2,4",
          tuple(sum(c >= overall("cache_hw", b)[0] - 1e-12 for c in overall("control_shuffled_hw", b)) for b in "124"), (8, 10, 11))
    print("  independent recomputation of every HVR and proposal:")
    v = subprocess.run([sys.executable, str(ROOT / "gates/experiments/t1_hlsyn_internal/verify.py")], capture_output=True, text=True)
    print("   ", (v.stdout + v.stderr).strip())
    check("verifier exit code", v.returncode, 0)

    round3()


def round3():
    """Round 3 (exploratory): the numbers README quotes, read from each result JSON, and each experiment's verifier."""
    print("Round 3 (exploratory; numbers only).")
    c3 = load("c3_feasible.json")
    g2 = {x["method"]: x for x in c3["experiments"]["gate2"]["variants"]["constrained"]["summary"]
          if x["metric"] == "hvr" and x["n"] == "200"}
    check("C3: room kernels with no fitting point", c3["excluded"], ["hlsyn-aes"])
    check("C3: Gate 2 HLSyn HVR at 200 evals under device capacity, NSGA-II / random",
          (round(g2["nsga2"]["hlsyn"]["mean"], 3), round(g2["random"]["hlsyn"]["mean"], 3)), (0.989, 0.975))
    hi = c3["experiments"]["hlsyn_internal"]["variants"]
    q5 = lambda v, m, r: next(x["overall_room"]["mean"] for x in hi[v]["summary"]
                              if x["method"] == m and x["rank"] == r and x["metric"] == "hvr" and x["b"] == 1)
    check("C3: HLSyn internal HVR at b = 1, baseline / HW nearest, unconstrained -> device capacity",
          tuple(round(q5(v, m, r), 3) for m, r in (("baseline", None), ("cache_hw", "nearest"))
                for v in ("unconstrained", "constrained")), (0.721, 0.686, 0.824, 0.804))
    c4 = load("impl_check.json")["summary"]
    check("C4: csynth-different point pairs, sign kept / flipped / tie after Vivado impl",
          (c4["n_pairs"], c4["kept"], c4["flipped"], c4["tie"]), (26, 21, 4, 1))
    c2 = load("seeds_stencil.json")["kernels"]
    check("C2: seeds (of 5) where NSGA-II - random at 200 evals keeps seed 20260930's sign, stencil-2d / stencil-3d",
          tuple(c2[k]["nsga2_minus_random"]["200"]["seeds_with_seed0_sign"] for k in ("hlsyn-stencil-2d", "hlsyn-stencil-3d")),
          (2, 5))
    c1 = load("genome_probe.json")
    check("C1: kernels whose -O2 point the expanded -O2 list reaches", (c1["n_explained"], c1["n_kernels"]), (4, 4))
    n2 = load("perm_control.json")["summary"]
    check("N2: Gate 2 front sets whose result changes when the order is shuffled", (n2["n_sets_changed"], n2["n_sets"]),
          (17, 42))
    check("N2: changed sets, HLSyn / templates", (n2["hlsyn"]["n_sets_changed"], n2["hlsyn"]["n_sets"],
                                                 n2["template"]["n_sets_changed"], n2["template"]["n_sets"]), (13, 24, 4, 18))
    pp = load("pragma_pilot.json")
    gain = {lv: [v for v in pp["per_kernel_level"].values() if v["level"] == lv and v["counted"]] for lv in ("L-1", "L1", "L2")}
    check("pragma pilot: counted kernels where some condition beats the baseline latency, L-1 / L1 / L2",
          tuple((sum(1 for v in g if (v["best_latency_ratio"] or 1) < 1), len(g)) for g in gain.values()),
          ((18, 19), (7, 19), (6, 17)))
    check("pragma pilot: runs, ok / timeout / memory", (pp["n_runs"], pp["statuses"]["ok"], pp["statuses"]["timeout"],
                                                        pp["statuses"]["memory"]), (1827, 1654, 149, 8))
    check("pragma pilot: full-set estimate, wall clock h on 24 workers / disk GB",
          (round(pp["estimate"]["full"]["wall_h_24w"], 1), round(pp["estimate"]["full"]["disk_gb"], 1)), (91.3, 21.9))
    est = pp["estimate"]["per_suite_level"]
    check("pragma pilot: runs of the reduced set without HLSyn L2", sum(v["n_runs"] for k, v in est.items() if k != "hlsyn|L2"),
          14848)
    load("pragma_placement.json")
    sw = load("pragma_sweep.json")
    check("pragma sweep (set A): runs, ok / timeout / csynth_fail / memory / opt_fail",
          (sw["n_runs"], *(sw["statuses"].get(k, 0) for k in ("ok", "timeout", "csynth_fail", "memory", "opt_fail"))),
          (14848, 14506, 306, 22, 12, 2))
    check("pragma sweep: runs from the pilot / measured here / memory record",
          tuple(sw["sources"][k] for k in ("pilot", "sweep", "sweep_memory")), (1450, 13392, 6))
    check("pragma sweep: ids recorded twice (same measurements, last one used)", sw["recorded_twice"], 36)
    check("pragma sweep H2: kernels where some condition beats the baseline latency, template L0/L-1/L1/L2, HLSyn L0/L-1/L1",
          tuple((sw["h2"][k]["n_any_lower_latency"], sw["h2"][k]["n_with_baseline"]) for k in
                ("template|L0", "template|L-1", "template|L1", "template|L2", "hlsyn|L0", "hlsyn|L-1", "hlsyn|L1")),
          ((8, 32), (30, 32), (4, 32), (5, 32), (15, 31), (29, 30), (15, 30)))

    def q5(key, method, rank):
        return next(round(x["overall_room"]["mean"], 3) for x in sw["q5"][key]["constrained"]["summary"]
                    if x["method"] == method and x["rank"] == rank and x["b"] == 1 and x["metric"] == "hvr")
    check("pragma sweep Q5 (capacity-constrained, b=1): baseline / HW features nearest, HLSyn L0, L-1, L1",
          tuple((q5(k, "baseline", None), q5(k, "cache_hw", "nearest")) for k in ("hlsyn|L0", "hlsyn|L-1", "hlsyn|L1")),
          ((0.686, 0.804), (0.824, 0.923), (0.914, 0.935)))
    for d in ("r3_c3_feasible", "r3_c4_impl", "r3_c2_seeds", "r3_c1_genome", "r3_n2_perm", "r3_pragma_pilot",
              "r3_pragma_sweep"):
        env = {**os.environ, "PHASEORDER_ROOT": os.environ.get("PHASEORDER_ROOT", str(PO))}   # this checkout's variants
        v = subprocess.run([sys.executable, str(ROOT / "gates/experiments" / d / "verify.py")], capture_output=True,
                           text=True, cwd=ROOT / "gates", env=env)
        print("   ", ((v.stdout + v.stderr).strip().splitlines() or [""])[-1])
        check(f"{d} verifier exit code", v.returncode, 0)


EXPECT = {
    "summary": [("baseline", None, (0.721, 0.721, 0.721)), ("random_pick", None, (0.778, 0.826, 0.886)),
                ("cache_global", "mean", (0.726, 0.858, 0.879)), ("cache_hw", "nearest", (0.824, 0.837, 0.841)),
                ("control_shuffled_hw", "nearest", (0.784, 0.807, 0.816))],
    "summary_distinct": [("cache_global", "mean", (0.726, 0.858, 0.903)), ("cache_hw", "nearest", (0.824, 0.840, 0.906)),
                         ("control_shuffled_hw", "nearest", (0.784, 0.823, 0.890))]}

SPOT = [("order_results.json", "adpcm", []), ("pair_results.json", "adpcm", ["-jump-threading", "-simplifycfg"]),
        ("pair_results.json", "adpcm", ["-simplifycfg", "-jump-threading"]), ("solo_results.json", "dfadd", []),
        ("solo_results.json", "dfadd", ["-inline"]), ("order_results.json", "gemm", []),
        ("cause_results.json", "gemm", ["-loop-rotate"]), ("hlsyn_sweep_results.json", "hlsyn-bicg", []),
        ("hlsyn_sweep_results.json", "hlsyn-bicg", ["-loop-rotate"]), ("hlsyn_sweep_results.json", "hlsyn-nw", ["-gvn"])]


def vitis(workers=5):
    sys.path.insert(0, str(PO))
    from phaseorder import evaluate_many
    path = lambda k: k if (PO / "benchmarks" / k).is_dir() else PO / "benchmarks_hlsyn" / k
    new = evaluate_many([(path(k), s) for _, k, s in SPOT], workers=workers, use_cache=False, timeout_s=3600)
    for (f, k, s), r in zip(SPOT, new):
        old = load(f)
        old = old["results"] if isinstance(old, dict) else old
        want = next(nums(o) for o in old if o["kernel"] == k and o["pass_seq"] == s and o.get("name") != "nohook")
        r = r.to_dict()
        if r["status"] != "ok":
            print("   ", r["status"], r["message"][:300])
        check(f"{k} {' '.join(s) or '(no passes)'} [{', '.join(NUM)}] {r['elapsed_s']:.0f} s", nums(r), want)


def compare(old, new):
    def rows(f):
        d = json.loads(Path(f).read_text())
        return {(r["kernel"], r.get("name"), *r["pass_seq"]): (r["status"], nums(r)) for r in (d["results"] if isinstance(d, dict) else d)}
    a, b = rows(old), rows(new)
    diff = [k for k in a if k in b and a[k] != b[k]]
    for k in diff[:20]:
        print("  differs:", *k, a[k], b[k])
    print(f"{len(a.keys() & b.keys())} runs in both, {len(diff)} differ; only in old {len(a.keys() - b.keys())}, only in new {len(b.keys() - a.keys())}")
    return bool(diff or a.keys() ^ b.keys())


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--compare"] and len(a) == 3:
        sys.exit(compare(*a[1:]))
    if a[:1] == ["--vitis"] and len(a) <= 2:
        vitis(*map(int, a[1:]))
    elif a:
        sys.exit(__doc__)
    else:
        offline()
    print(f"\n{'all checks passed' if not bad else f'{bad} mismatches'}")
    sys.exit(bad > 0)
