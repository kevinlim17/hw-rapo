"""nsga2.seed.yaml rules that the gates share."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import transfer as T  # noqa: E402


class Gate1Selection(unittest.TestCase):
    """First pick = v1.4.0 first pick; rest by nondominated rank, then crowding, then the old score key."""

    def setUp(self):
        # one training kernel, so the cluster mean equals its ratios
        self.obj = {"m": {"A": (0.5, 0.5), "B": (0.2, 0.9), "C": (0.9, 0.2), "D": (0.6, 0.6),
                          "E": (0.4, 0.7), "F": (1.0, 1.0)}}
        self.pool = ["A", "B", "C", "D", "E", "F"]

    def test_first_pick_is_v140(self):
        old = T.rank_cache(T.build_cache(["m"], self.pool, self.obj), self.obj)
        new = T.rank_nsga(["m"], self.pool, self.obj)
        self.assertEqual(new[0], old[0])
        self.assertEqual(new[0], "A")

    def test_rank_then_crowding(self):
        # rank 0 without A: B, C, D, E. B and C are extremes (infinite crowding, equal score 1.1 -> id);
        # crowding D = 0.5/0.7 + 0.5/0.7 = 1.43 > E = 0.4/0.7 + 0.3/0.7 = 1.0; F is rank 1
        new = T.rank_nsga(["m"], self.pool, self.obj)
        self.assertEqual(new, ["A", "B", "C", "D", "E", "F"])
        self.assertEqual(sorted(new), sorted(self.pool))

    def test_nearest_points_and_failures(self):
        obj = {"m": {"A": (0.5, 0.5), "B": (0.2, 0.9)}, "n": {"A": (0.8, 0.8)}}   # B failed on n -> counts as (1, 1)
        new = T.rank_nsga(["m", "n"], ["A", "B"], obj, nearest="n")
        self.assertEqual(new, ["A", "B"])

    def test_distinct_keeps_first_id(self):
        obj = {"m": {"A": (0.5, 0.5), "B": (0.5, 0.5), "C": (0.2, 0.9)}}
        self.assertEqual(T.rank_nsga(["m"], ["A", "B", "C"], obj, distinct=True), ["A", "C"])
        self.assertEqual(sorted(T.rank_nsga(["m"], ["A", "B", "C"], obj)), ["A", "B", "C"])

    def test_default_rule_unchanged(self):
        F = {"m": [0.0], "t": [0.1]}
        feats = {n: F for n in T.FEATURES}
        rows = T.proposals(["t"], lambda t: ["m"], feats, self.obj, {"m": set(self.pool)}, self.pool,
                           n_cluster=0, n_pick=0, n_control=0)
        g = next(r for r in rows if r["method"] == "cache_global")
        self.assertEqual(g["picks"], T.rank_cache(T.build_cache(["m"], self.pool, self.obj), self.obj)[:4])
        rows = T.proposals(["t"], lambda t: ["m"], feats, self.obj, {"m": set(self.pool)}, self.pool,
                           n_cluster=0, n_pick=0, n_control=0, rule="nsga")
        g = next(r for r in rows if r["method"] == "cache_global")
        self.assertEqual(g["picks"], ["A", "B", "C", "D"])
        self.assertEqual(g["cache_size"], 6)


# ------------------------------------------------------------------ Gate 2: set genome
import contextlib  # noqa: E402
import importlib.util  # noqa: E402
import io  # noqa: E402
import itertools  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import random  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
from argparse import Namespace  # noqa: E402
from unittest import mock  # noqa: E402

from common import o2list, setga  # noqa: E402
from common.results_io import read_jsonl, write_jsonl  # noqa: E402

GATES = Path(__file__).resolve().parents[1]
O2_JSON = GATES.parent / "results" / "order_results.json"
N2 = GATES / "experiments" / "n2_set_search"


def _o2():
    lst, src = o2list.load(str(O2_JSON))
    if len(lst) != 89:
        raise unittest.SkipTest(f"-O2 list: {src}")
    return lst


class Gate2SetGenome(unittest.TestCase):
    """Canonical order, the two jump-threading rules, no empty set, constrained-domination, repeated sets."""

    @classmethod
    def setUpClass(cls):
        cls.sigma = setga.load_sigma()
        cls.space = setga.Space(cls.sigma, _o2())

    def test_sigma(self):
        self.assertEqual(len(self.sigma), 37)
        self.assertEqual(self.sigma[-1], "-instcombine")
        self.assertEqual(self.sigma.count("-instcombine"), 1)    # Seed v1.1.0: Σ_final + -instcombine

    def test_jump_threading_before_instcombine_in_space(self):
        g = self.space.genome(["-instcombine", "-jump-threading", "-gvn"])
        ps = self.space.passes(g)
        self.assertLess(ps.index("-jump-threading"), ps.index("-instcombine"))

    def test_canonical_order(self):
        # -O2 first positions: sroa 1, licm 31, gvn 42; argpromotion and sink are not in -O2 -> Σ_final order after
        g = self.space.genome(["-gvn", "-sink", "-licm", "-argpromotion", "-sroa"])
        self.assertEqual(self.space.passes(g), ["-sroa", "-licm", "-gvn", "-argpromotion", "-sink"])
        self.assertFalse(self.space.repaired(g))

    def test_jump_threading_before_simplifycfg(self):
        g = self.space.genome(["-gvn", "-simplifycfg", "-jump-threading", "-sroa"])
        self.assertEqual(setga.canonical(["-gvn", "-simplifycfg", "-jump-threading", "-sroa"], self.sigma, self.space.o2),
                         ["-simplifycfg", "-sroa", "-jump-threading", "-gvn"])
        self.assertEqual(self.space.passes(g), ["-jump-threading", "-simplifycfg", "-sroa", "-gvn"])
        self.assertTrue(self.space.repaired(g))

    def test_jump_threading_before_instcombine(self):
        self.assertEqual(setga.repair(["-gvn", "-instcombine", "-licm", "-jump-threading"]),
                         (["-gvn", "-jump-threading", "-instcombine", "-licm"], True))
        # both rules: moved to just before the earliest of the two
        self.assertEqual(setga.repair(["-instcombine", "-gvn", "-simplifycfg", "-jump-threading"])[0],
                         ["-jump-threading", "-instcombine", "-gvn", "-simplifycfg"])
        self.assertEqual(setga.repair(["-jump-threading", "-simplifycfg", "-instcombine"]),
                         (["-jump-threading", "-simplifycfg", "-instcombine"], False))
        self.assertEqual(setga.repair(["-simplifycfg", "-gvn"]), (["-simplifycfg", "-gvn"], False))

    def test_every_phenotype_is_a_valid_ordering_of_its_set(self):
        r = random.Random(7)
        ga = setga.SetGA(37, r)
        full = self.space.passes((1,) * 37)
        self.assertEqual(full[0], "-jump-threading")
        self.assertEqual(len(full), 37)
        for _ in range(500):
            g = ga.draw()
            ps = self.space.passes(g)
            self.assertTrue(setga.satisfies_rules(ps))
            self.assertEqual(self.space.genome(ps), g)
            if "-simplifycfg" in ps or "-jump-threading" not in ps:
                self.assertEqual(ps, [p for p in full if p in ps])
            elif "-instcombine" in ps and ps != setga.canonical(ps, self.sigma, self.space.o2):
                # moved to just before -instcombine, the rest in -O2 order
                self.assertEqual(ps.index("-jump-threading") + 1, ps.index("-instcombine"))
                rest = [p for p in ps if p != "-jump-threading"]
                self.assertEqual(rest, [p for p in setga.canonical(ps, self.sigma, self.space.o2) if p != "-jump-threading"])
            else:                                                  # nothing to repair: plain -O2 order
                self.assertEqual(ps, setga.canonical(ps, self.sigma, self.space.o2))

    def test_empty_set_not_allowed(self):
        with self.assertRaises(AssertionError):
            self.space.passes((0,) * 37)
        ga = setga.SetGA(37, random.Random(1))
        lo, hi = setga.OPS["init_size"]
        for _ in range(300):
            self.assertTrue(lo <= sum(ga.draw()) <= hi)
        # parents that can only produce the empty set: no mutation, so the fallback draw must replace every child
        ga = setga.SetGA(37, random.Random(2), dict(setga.OPS, p_mutation=0.0, pop=6))
        kids, st = ga.offspring([(0,) * 37] * 2, [None, None])
        self.assertTrue(all(any(k) for k in kids))
        self.assertEqual(st["remutations"], 6 * setga.OPS["max_remutate"])
        self.assertGreaterEqual(st["fallbacks"], 6)

    def test_constrained_domination(self):
        objs = [(1.0, 1.0), None, (0.5, 2.0), (2.0, 2.0), None]
        rank, crowd, fronts = setga.rank_crowd(objs)
        self.assertEqual(fronts, [[0, 2], [3], [1, 4]])
        self.assertEqual((rank[1], rank[4], crowd[1], crowd[4]), (2, 2, 0.0, 0.0))
        self.assertEqual(setga.better(3, 1, rank, crowd), -1)      # any success beats any failure
        self.assertEqual(setga.better(1, 4, rank, crowd), 0)       # failures are equal
        ga = setga.SetGA(4, random.Random(0), dict(setga.OPS, pop=2))
        P, O = ga.survive([(1, 0, 0, 0), (0, 1, 0, 0)], [None, None], [(0, 0, 1, 0), (0, 0, 0, 1)], [(9.0, 9.0), None])
        self.assertEqual(P[0], (0, 0, 1, 0))                       # a dominated success survives before failures
        self.assertEqual(O, [(9.0, 9.0), None])

    def test_repeated_sets_are_mutated_again(self):
        ga = setga.SetGA(37, random.Random(3), dict(setga.OPS, pop=20))
        g = ga.draw()
        ga.seen = {g}
        kids, st = ga.offspring([g] * 20, [(1.0, 1.0)] * 20)
        self.assertEqual(len(set(kids)), 20)
        self.assertNotIn(g, kids)
        self.assertGreater(st["remutations"], 0)
        self.assertEqual(st["dup_kept"], 0)


def _load_n2():
    spec = importlib.util.spec_from_file_location("n2_run", N2 / "run.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Gate2EndToEnd(unittest.TestCase):
    """Tiny search on the mock backend: same result after an interruption, scoring and the independent verifier."""
    KS = {"hlsyn-a": ("hlsyn", "matmul", "cosim"), "hlsyn-c": ("hlsyn", "adi", "csynth"),
          "tpl_conv2d_f32_S": ("template", "conv2d", "cosim")}

    def setUp(self):
        _o2()
        self.tmp = Path(tempfile.mkdtemp(prefix="n2test_"))
        self.res = self.tmp / "res"
        self.res.mkdir()
        shutil.copy(O2_JSON, self.res / "order_results.json")
        sweep, e3, pub = [], [], {"hlsyn": {"kernels": {}, "rows": []}, "template": {"kernels": {}, "rows": []}}
        for k, (suite, fam, mode) in list(self.KS.items()) + [("hlsyn-z", ("hlsyn", "nw", "cosim"))]:
            pub[suite]["kernels"][k] = dict(family=fam, mode=mode, baseline_hvr=1.0 if k == "hlsyn-z" else 0.5)
        for k, (suite, fam, mode) in self.KS.items():
            picks = ["solo|-gvn", "solo|-licm"] if suite == "hlsyn" else ["R01", "R02"]
            pub[suite]["rows"].append(dict(target=k, method="cache_hw", rank="nearest", repeat=None, picks=picks))
            if suite == "hlsyn":
                for i, (name, ps) in enumerate([("baseline", []), ("solo", ["-gvn"]), ("solo", ["-licm"])]):
                    sweep.append(dict(kernel=k, name=name, pass_seq=ps, status="ok", LUT=1000 - 50 * i, FF=2000,
                                      DSP=2, BRAM=1, latency_est_cycles=500 + 40 * i, latency_cosim_cycles=500 + 40 * i,
                                      mode=mode, cached=False, dedup_of=None, elapsed_s=10.0))
            else:
                for i, oid in enumerate(["BASE", "R01", "R02"]):
                    lut = 1000 - 30 * i
                    e3.append(dict(id=oid, kernel=k, family=fam, order_id=oid, phase=1, passes="", status="ok",
                                   latency=900 - 100 * i, latency_source="cosim", lut=lut, ff=600, dsp=1, bram=0,
                                   area=lut / 63400 + 600 / 126800 + 1 / 240, wall_s=5.0, cached=False))
        (self.res / "hlsyn_sweep_results.json").write_text(json.dumps(sweep))
        write_jsonl(self.res / "transfer_e3_measurements.jsonl", e3)
        (self.res / "transfer_hlsyn_internal.json").write_text(json.dumps(pub["hlsyn"]))
        (self.res / "transfer_e3.json").write_text(json.dumps(pub["template"]))
        self.n2 = _load_n2()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def args(self, work, **kw):
        return Namespace(**dict(dict(results=str(self.res), work=str(work), backend="mock", workers=2,
                                     methods="nsga2,random", kernels=None, pop=6, gens=4, accept_errors=False), **kw))

    def search(self, work, **kw):
        with contextlib.redirect_stdout(io.StringIO()):
            return self.n2.cmd_search(self.args(work, **kw))

    def test_resume_and_score(self):
        a, b = self.tmp / "a", self.tmp / "b"
        self.assertEqual(self.search(a), 0)
        ind = read_jsonl(a / "results" / "individuals.jsonl")
        self.assertEqual(len(ind), 3 * 2 * 6 * 4)
        self.assertEqual(set(self.KS), {e["kernel"] for e in ind})                # hlsyn-z has no room
        for m in ("nsga2", "random"):
            for k in self.KS:
                new = [e for e in ind if e["method"] == m and e["kernel"] == k and e["new"]]
                self.assertEqual([e["eval_index"] for e in new], list(range(1, len(new) + 1)))
                self.assertEqual(len({e["bits"] for e in new}), len(new))       # a set counts once
                old = [e for e in ind if e["method"] == m and e["kernel"] == k and not e["new"]]
                self.assertTrue(all(e["bits"] in {x["bits"] for x in new} for e in old))
        self.assertTrue(all(e["label"] == "no_value" for e in ind if e["kernel"] == "hlsyn-c"))   # mock: no estimate
        # interrupted run: the second batch is not run (as with the disk floor), then resumed
        real, calls = self.n2.run_jobs, []

        def flaky(*x, **y):
            calls.append(len(x[1]))
            return real(*x, **y) if len(calls) != 2 else []
        self.n2.run_jobs = flaky
        try:
            self.assertEqual(self.search(b), 2)
        finally:
            self.n2.run_jobs = real
        self.assertEqual(json.loads((b / "results" / "search.json").read_text())["generations_done"], 1)
        n_done = len(read_jsonl(b / "results" / "results.jsonl"))
        self.assertEqual(self.search(b), 0)
        self.assertEqual(read_jsonl(b / "results" / "individuals.jsonl"), ind)
        self.assertEqual(len(read_jsonl(b / "results" / "results.jsonl")),
                         len(read_jsonl(a / "results" / "results.jsonl")))
        self.assertGreater(n_done, 0)
        n_before = len(read_jsonl(b / "results" / "results.jsonl"))
        self.assertEqual(self.search(b), 0)                                       # finished: nothing re-run
        self.assertEqual(len(read_jsonl(b / "results" / "results.jsonl")), n_before)
        # score + independent verifier
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.n2.cmd_score(self.args(b)), 0)
        out = json.loads((self.res / "nsga2_gate2.json").read_text())
        self.assertEqual(set(out["kernels"]), set(self.KS))
        kk = out["kernels"]["tpl_conv2d_f32_S"]
        self.assertEqual(kk["methods"]["nsga2"]["n_evals"], 24)
        self.assertEqual(set(kk["methods"]["nsga2"]["hvr"]), {"20", "50", "100", "200"})
        self.assertIsNone(kk["methods"]["nsga2"]["hvr"]["50"])                 # only 24 evaluations so far
        self.assertEqual(out["kernels"]["hlsyn-c"]["methods"]["random"]["failures"], {"no_value": 24})
        self.assertEqual(out["settings"]["ops"]["p_mutation"], 1 / 37)
        self.assertNotIn("Go", json.dumps(out["summary"]))
        p = subprocess.run([sys.executable, str(N2 / "verify.py"), str(self.res / "nsga2_gate2.json")],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


class Gate2Concurrent(unittest.TestCase):
    """HLSyn (phaseorder) and template (direct) jobs of one batch run at the same time and share the 24 workers."""

    def test_split_workers(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "n2run", Path(__file__).resolve().parents[1] / "experiments" / "n2_set_search" / "run.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.assertEqual(m.split_workers({"phaseorder": 260}, 24), {"phaseorder": 24})
        w = m.split_workers({"phaseorder": 260, "direct": 220}, 24)
        self.assertEqual(sum(w.values()), 24)
        self.assertEqual(w, {"direct": 11, "phaseorder": 13})
        # measured times of batch 0: 440 x 48 s (direct) vs 520 x 167 s (phaseorder) -> 5 / 19
        self.assertEqual(m.split_workers({"direct": 440 * 47.9, "phaseorder": 520 * 167.3}, 24),
                         {"direct": 5, "phaseorder": 19})
        w = m.split_workers({"phaseorder": 479, "direct": 1}, 24)
        self.assertEqual(w, {"direct": 1, "phaseorder": 23})

    def test_backends_overlap(self):
        import importlib.util, threading, time as _t
        spec = importlib.util.spec_from_file_location(
            "n2run2", Path(__file__).resolve().parents[1] / "experiments" / "n2_set_search" / "run.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        live, peak, lock = [0], [0], threading.Lock()

        class B:
            def run(self, js, w, log):
                with lock:
                    live[0] += 1; peak[0] = max(peak[0], live[0])
                _t.sleep(0.2)
                with lock:
                    live[0] -= 1
                return [dict(id=j["id"], status="ok") for j in js]
        m.get_backend = lambda name: B()
        m.route = lambda j, d: "direct" if j["kernel"].startswith("tpl_") else "phaseorder"
        m.disk_guard.check = lambda *a, **k: (True, "test")
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "results").mkdir()
            jobs = [dict(id="a", kernel="tpl_x"), dict(id="b", kernel="hlsyn-y")]
            out = m.run_concurrent(Path(d), jobs, 24, "phaseorder", lambda s: None)
            self.assertEqual(sorted(r["id"] for r in out), ["a", "b"])
            self.assertEqual(len((Path(d) / "results" / "results.jsonl").read_text().splitlines()), 2)
        self.assertEqual(peak[0], 2)



# ------------------------------------------------------------------ Gate 3: warm start
N3 = GATES / "experiments" / "n3_warm_start"


def _load(path, name):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Gate3Conversion(unittest.TestCase):
    """Cache pick -> set genome: alphabet filter, -O2 expansion, pipeline flags without a list, empty and collapsed
    picks; initial population = cache individuals + Gate 2's initial individuals in order."""

    @classmethod
    def setUpClass(cls):
        cls.o2 = _o2()
        cls.n3 = _load(N3 / "run.py", "n3_run_conv")
        cls.space = setga.Space(setga.load_sigma(), cls.o2)
        cls.levels = cls.n3.levels_from(cls.o2)
        cls.ops = dict(setga.OPS)

    def conv(self, ps):
        return self.n3.convert_pick(ps, self.space, self.levels)

    def test_alphabet_filter(self):
        r = self.conv(["-inline", "-gvn", "-loop-unroll", "-gvn", "-licm", "-inline"])
        self.assertEqual(r["status"], "kept")
        self.assertEqual(r["dropped"], ["-inline", "-loop-unroll"])
        self.assertEqual(set(self.space.passes(r["genome"])), {"-gvn", "-licm"})
        self.assertEqual(r["n_in_alphabet"], 2)

    def test_o2_expansion(self):
        r = self.conv(["-O2"])
        self.assertEqual(r["status"], "kept")
        self.assertEqual(r["expanded"], ["-O2"])
        want = set(self.o2) & set(self.space.sigma)
        self.assertEqual(set(self.space.passes(r["genome"])), want)
        self.assertEqual(set(r["dropped"]), set(self.o2) - set(self.space.sigma))
        self.assertIn("-instcombine", want)                      # the 37th pass is in -O2
        # the same set as the HLSyn 'O2-expanded' condition
        self.assertEqual(self.conv(list(self.o2))["genome"], r["genome"])

    def test_pipeline_flag_without_list_and_empty(self):
        for flag in ("-O1", "-O3"):
            r = self.conv([flag])
            self.assertEqual((r["status"], r["genome"], r["dropped"]), ("pipeline_flag_without_list", None, [flag]))
        r = self.conv(["-gvn", "-O3"])
        self.assertEqual(r["status"], "pipeline_flag_without_list")       # dropped whole, not partly kept
        r = self.conv(["-inline", "-loop-unroll"])
        self.assertEqual((r["status"], r["genome"]), ("empty", None))

    def initial(self, picks, k="hlsyn-x"):
        cond = {("hlsyn", c): ps for c, ps in picks}
        return self.n3.warm_initial(k, [c for c, _ in picks], cond, "hlsyn", self.space, self.ops, self.levels)

    def test_initial_population(self):
        g2 = self.n3.gate2_initial("hlsyn-x", self.space, self.ops)
        n2 = _load(N2 / "run.py", "n2_run_for_n3_test")
        ga = setga.SetGA(self.space.n, n2.rng(n2.SEED, "n2", "nsga2", "hlsyn-x"), self.ops)
        self.assertEqual(g2, ga.initial()[0])                      # Gate 2's own call
        picks = [("a", ["-gvn"]), ("b", ["-inline", "-licm"]), ("c", ["-licm", "-sroa"]), ("d", ["-O3"])]
        P, origin, rec = self.initial(picks)
        self.assertEqual(rec["n_cache"], 3)
        self.assertEqual(len(P), 20)
        self.assertEqual(P[3:], g2[:17])                            # Gate 2's first individuals, same order
        self.assertEqual(origin[:3], ["cache:a", "cache:b", "cache:c"])
        self.assertEqual(origin[3:], [f"gate2_init:{i}" for i in range(17)])
        self.assertEqual([p["status"] for p in rec["picks"]], ["kept"] * 3 + ["pipeline_flag_without_list"])
        # all four kept -> Gate 2's first 16
        P, origin, rec = self.initial(picks[:3] + [("e", ["-sroa"])])
        self.assertEqual((rec["n_cache"], P[4:]), (4, g2[:16]))

    def test_collapsed_and_empty_picks(self):
        picks = [("a", ["-gvn", "-licm"]), ("b", ["-licm", "-gvn", "-gvn"]), ("c", ["-inline"]), ("d", ["-licm", "-inline", "-gvn"])]
        P, origin, rec = self.initial(picks)
        self.assertEqual([p["status"] for p in rec["picks"]],
                         ["kept", "duplicate_of_pick_0", "empty", "duplicate_of_pick_0"])
        self.assertEqual(rec["n_cache"], 1)
        self.assertEqual(len(P), 20)
        self.assertEqual(len(set(P)), 20)

    def test_pick_equal_to_a_gate2_individual(self):
        g2 = self.n3.gate2_initial("hlsyn-x", self.space, self.ops)
        same = self.space.passes(g2[1])
        P, origin, rec = self.initial([("a", same)])
        self.assertEqual(rec["gate2_init_skipped_same_as_cache"], [1])
        self.assertTrue(rec["picks"][0]["in_gate2_initial"])
        self.assertEqual(P, [g2[1], g2[0]] + g2[2:])
        self.assertEqual(len(set(P)), 20)


class Gate3EndToEnd(unittest.TestCase):
    """Tiny warm-start search on the mock backend: generation 0 = cache + Gate 2's first individuals, same result after
    an interruption, scoring alone and with Gate 2, the independent verifier, and the two report sections."""
    KS = Gate2EndToEnd.KS

    def setUp(self):
        Gate2EndToEnd.setUp(self)                           # same fixture as Gate 2 (temporary results dir)
        sweep = json.loads((self.res / "hlsyn_sweep_results.json").read_text())
        for k in ("hlsyn-a", "hlsyn-c"):
            mode = self.KS[k][2]
            for i, ps in enumerate([["-inline", "-gvn"], ["-gvn", "-licm"]]):
                sweep.append(dict(kernel=k, name="pair", pass_seq=ps, status="ok", LUT=900 - 20 * i, FF=2000, DSP=2,
                                  BRAM=1, latency_est_cycles=560 + 10 * i, latency_cosim_cycles=560 + 10 * i, mode=mode,
                                  cached=False, dedup_of=None, elapsed_s=10.0))
        (self.res / "hlsyn_sweep_results.json").write_text(json.dumps(sweep))
        e3 = read_jsonl(self.res / "transfer_e3_measurements.jsonl")
        for r in e3:
            r["passes"] = {"BASE": "", "R01": "-inline -gvn -gvn -licm", "R02": "-O2"}[r["order_id"]]
        k = "tpl_conv2d_f32_S"
        for oid, ps in (("O1", "-O1"), ("R03", "-inline -loop-unroll")):
            e3.append(dict(id=oid, kernel=k, family="conv2d", order_id=oid, phase=1, passes=ps, status="ok",
                           latency=850, latency_source="cosim", lut=990, ff=600, dsp=1, bram=0,
                           area=990 / 63400 + 600 / 126800 + 1 / 240, wall_s=5.0, cached=False))
        write_jsonl(self.res / "transfer_e3_measurements.jsonl", e3)
        g1 = {"hlsyn": {"rows": [], "rows_v140": []}, "template": {"rows": [], "rows_v140": []}}
        for t, (suite, fam, mode) in self.KS.items():
            picks = (["pair|-inline|-gvn", "solo|-gvn", "solo|-licm", "pair|-gvn|-licm"] if suite == "hlsyn"
                     else ["R01", "O1", "R02", "R03"])
            row = dict(target=t, method="cache_hw", rank="nearest", repeat=None, rule="nsga", picks=picks)
            g1[suite]["rows"].append(row)
            g1[suite]["rows"].append(dict(row, rank="mean", picks=picks[::-1]))            # other rows: not used
            g1[suite]["rows_v140"].append(dict(row, rule="v140", picks=picks[1:]))
        (self.res / "nsga2_gate1_hlsyn_internal.json").write_text(json.dumps(g1["hlsyn"]))
        (self.res / "nsga2_gate1_e3.json").write_text(json.dumps(g1["template"]))
        self.n3 = _load(N3 / "run.py", "n3_run_e2e")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def args(self, work, **kw):
        return Namespace(**dict(dict(results=str(self.res), work=str(work), backend="mock", workers=2, n2_work=None,
                                     methods="nsga2,random", kernels=None, pop=6, gens=4, accept_errors=False), **kw))

    def quiet(self, f, *a):
        with contextlib.redirect_stdout(io.StringIO()):
            return f(*a)

    def verify(self, gate):
        d = N3 if gate == 3 else N2
        p = subprocess.run([sys.executable, str(d / "verify.py"), str(self.res / f"nsga2_gate{gate}.json")],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_warm_start_resume_score_report(self):
        a, b, w2 = self.tmp / "a", self.tmp / "b", self.tmp / "n2"
        self.assertEqual(self.quiet(self.n3.cmd_search, self.args(a)), 0)
        ind = read_jsonl(a / "results" / "individuals.jsonl")
        self.assertEqual(len(ind), 3 * 6 * 4)
        conv = json.loads((a / "results" / "search.json").read_text())["warm_start"]
        self.assertEqual({k: v["n_cache"] for k, v in conv.items()},
                         {"hlsyn-a": 3, "hlsyn-c": 3, "tpl_conv2d_f32_S": 2})
        # hlsyn picks: {gvn} (-inline dropped), {gvn} (same set), {licm}, {gvn, licm}
        self.assertEqual([p["status"] for p in conv["hlsyn-a"]["picks"]],
                         ["kept", "duplicate_of_pick_0", "kept", "kept"])
        self.assertEqual([p["status"] for p in conv["tpl_conv2d_f32_S"]["picks"]],
                         ["kept", "pipeline_flag_without_list", "kept", "empty"])
        self.assertEqual(conv["tpl_conv2d_f32_S"]["picks"][0]["dropped"], ["-inline"])
        self.assertEqual(conv["tpl_conv2d_f32_S"]["picks"][2]["expanded"], ["-O2"])
        # Gate 2 run on the same fixture: generation 0 differs only in the cache slots
        self.assertEqual(self.quiet(self.n2.cmd_search, Gate2EndToEnd.args(self, w2)), 0)
        ind2 = read_jsonl(w2 / "results" / "individuals.jsonl")
        for k in self.KS:
            g0 = [e for e in ind if e["kernel"] == k and e["generation"] == 0]
            c = conv[k]["n_cache"]
            self.assertTrue(all(e["origin"].startswith("cache:") for e in g0[:c]))
            self.assertEqual([e["bits"] for e in g0[c:]],
                             [e["bits"] for e in ind2 if e["kernel"] == k and e["method"] == "nsga2"
                              and e["generation"] == 0][:6 - c])
            self.assertEqual([e["eval_index"] for e in g0[:c]], list(range(1, c + 1)))
            new = [e for e in ind if e["kernel"] == k and e["new"]]
            self.assertEqual(len({e["bits"] for e in new}), len(new))
        # interrupted at the second batch, then resumed: same individuals
        real, calls = self.n3.N2.run_jobs, []

        def flaky(*x, **y):
            calls.append(1)
            return real(*x, **y) if len(calls) != 2 else []
        self.n3.N2.run_jobs = flaky
        try:
            self.assertEqual(self.quiet(self.n3.cmd_search, self.args(b)), 2)
        finally:
            self.n3.N2.run_jobs = real
        self.assertEqual(json.loads((b / "results" / "search.json").read_text())["generations_done"], 1)
        self.assertEqual(self.quiet(self.n3.cmd_search, self.args(b)), 0)
        self.assertEqual(read_jsonl(b / "results" / "individuals.jsonl"), ind)
        n_res = len(read_jsonl(b / "results" / "results.jsonl"))
        self.assertEqual(self.quiet(self.n3.cmd_search, self.args(b)), 0)          # finished: nothing re-run
        self.assertEqual(len(read_jsonl(b / "results" / "results.jsonl")), n_res)
        # scoring without Gate 2's measurements
        self.assertEqual(self.quiet(self.n3.cmd_score, self.args(b)), 0)
        out = json.loads((self.res / "nsga2_gate3.json").read_text())
        self.assertFalse(out["gate2_present"])
        self.assertEqual(out["settings"]["methods"], ["warm"])
        self.verify(3)
        # Gate 2 scored, then Gate 3 rescored: warm vs cold vs random on one denominator
        self.assertEqual(self.quiet(self.n2.cmd_score, Gate2EndToEnd.args(self, w2)), 0)
        self.assertEqual(self.quiet(self.n3.cmd_score, self.args(b)), 0)
        out = json.loads((self.res / "nsga2_gate3.json").read_text())
        self.assertTrue(out["gate2_present"])
        self.assertEqual(out["settings"]["methods"], ["warm", "cold", "random"])
        kk = out["kernels"]["tpl_conv2d_f32_S"]
        self.assertEqual({m: kk["methods"][m]["n_evals"] for m in ("warm", "cold", "random")},
                         {"warm": 24, "cold": 24, "random": 24})
        self.assertEqual(set(kk["diff"]["hvr@20"]), {"warm-cold", "warm-random", "cold-random", "warm-cache",
                                                       "cold-cache", "random-cache"})
        self.assertEqual(kk["warm_start"]["n_cache"], 2)
        self.assertIsNone(kk["methods"]["warm"]["hvr"]["50"])
        self.assertEqual(out["settings"]["ops"]["p_mutation"], 1 / 37)
        self.assertIn("n3|nsga2", out["settings"]["seed_salts"]["search"])
        meas = read_jsonl(self.res / "nsga2_gate3_measurements.jsonl")
        self.assertTrue({"method", "generation", "eval_index", "bits", "origin", "status", "area"} <= set(meas[0]))
        self.verify(3)
        self.assertEqual(self.quiet(self.n2.cmd_score, Gate2EndToEnd.args(self, w2)), 0)   # Gate 3 in its denominator
        self.verify(2)
        # report sections: gate1 kept, gate3 written first, gate2 put before it, rewriting is idempotent
        rep = self.res / "NSGA2_REPORT.md"
        g1 = "<!-- gate1:begin -->\n## Gate 1\nkeep me\n<!-- gate1:end -->"
        rep.write_text("# head\n\n" + g1 + "\n")
        r2, r3 = _load(N2 / "report.py", "n2_report"), _load(N3 / "report.py", "n3_report")
        from common import report_sections as RS
        RS.write_section(rep, 3, r3.section(self.res))
        RS.write_section(rep, 2, r2.section(self.res))
        txt = rep.read_text()
        self.assertIn(g1, txt)
        pos = [txt.index(f"<!-- gate{g}:begin -->") for g in (1, 2, 3)]
        self.assertEqual(pos, sorted(pos))
        RS.write_section(rep, 2, r2.section(self.res))
        RS.write_section(rep, 3, r3.section(self.res))
        self.assertEqual(rep.read_text(), txt)
        for word in ("Go", "Pivot", "Stop", "합격", "판정:"):
            self.assertNotIn(word, txt.replace("합격 여부를 판정하지 않는다", ""))
        self.assertIn("1,250~1,500초", txt)
        self.assertIn("433,093", txt)
        self.assertIn("Loop Vectorization", txt)
        self.assertIn("pipeline", json.dumps(out["kernels"]["tpl_conv2d_f32_S"]["warm_start"]))
        self.assertIn("펼친 목록이 없는 파이프라인 플래그", txt)
        self.assertIn("pair\\|-inline\\|-gvn", txt)                               # '|' escaped in table cells


# ------------------------------------------------------------------ Gate 4: five objectives
N4 = GATES / "experiments" / "n4_objectives"


class Gate4Hypervolume(unittest.TestCase):
    """hv_exact (exclusive contributions) against two unrelated methods, and the incremental gain."""

    @staticmethod
    def inclusion_exclusion(P, ref):
        P = [p for p in P if all(x < r for x, r in zip(p, ref))]
        tot = 0.0
        for m in range(1, len(P) + 1):
            for c in itertools.combinations(P, m):
                tot += (-1) ** (m + 1) * math.prod(r - max(p[i] for p in c) for i, r in enumerate(ref))
        return tot

    def points(self, r, n, d, grid=None):
        return [tuple(r.randint(0, grid) / grid * 1.3 if grid else r.random() * 1.3 for _ in range(d)) for _ in range(n)]

    def test_against_inclusion_exclusion(self):
        from common.pareto import hv_exact, hypervolume
        r = random.Random(4)
        for d in (1, 2, 3, 4, 5):
            for grid in (None, 4):                                  # grid: ties and duplicates
                for _ in range(12):
                    P, ref = self.points(r, 9, d, grid), (1.1,) * d
                    want = self.inclusion_exclusion(P, ref)
                    self.assertAlmostEqual(hv_exact(P, ref), want, delta=1e-10)
                    self.assertAlmostEqual(hypervolume(P, ref), want, delta=1e-10)

    def test_against_unit_cells(self):
        from common.pareto import hv_exact
        r = random.Random(5)
        for d in (3, 4, 5):
            P = [tuple(r.randint(0, 4) for _ in range(d)) for _ in range(12)]
            cells = sum(any(all(x <= c for x, c in zip(p, cell)) for p in P) for cell in itertools.product(range(4), repeat=d))
            self.assertEqual(hv_exact(P, (4,) * d), cells)

    def test_gain_and_large_set(self):
        from common.pareto import hv_exact, hv_gain, pareto_front
        r = random.Random(6)
        P = [(0.5, 0.6, 0.7, 0.2, 1.1)] + [tuple(x / sum(v) for x in v) for v in
                                           ([r.random() + 0.01 for _ in range(5)] for _ in range(60))]
        front, hv = [(1.0,) * 5], hv_exact([(1.0,) * 5], (1.1,) * 5)
        for p in P:
            hv += hv_gain(p, front, (1.1,) * 5)
            front = pareto_front(front + [p])
        self.assertAlmostEqual(hv, hv_exact([*P, (1.0,) * 5], (1.1,) * 5), delta=1e-10)
        self.assertEqual(hv_gain(P[0], [(1.0,) * 5], (1.1,) * 5), 0.0)            # on the reference plane
        self.assertEqual(hv_gain(P[1], [P[1]], (1.1,) * 5), 0.0)                  # already there
        self.assertEqual(hv_exact([], (1.1,) * 5), 0.0)


class Gate4Objectives(unittest.TestCase):
    """Normalisation (zero baseline), dropped objectives, variation ratios, the pilot choice."""

    @classmethod
    def setUpClass(cls):
        cls.n4 = _load(N4 / "run.py", "n4_run_unit")

    def test_normalisation(self):
        b = (1000, 2000, 0, 0, 500)
        act = list(range(5))
        self.assertEqual(self.n4.vec(b, b, act), (1.0,) * 5)                      # the baseline is 1 everywhere
        v = self.n4.vec((500, 3000, 12, 27, 400), b, act)
        for got, want in zip(v, (0.5, 1.5, 1 + 100 * 12 / 240, 1 + 100 * 27 / 270, 0.8)):
            self.assertAlmostEqual(got, want, delta=1e-12)
        self.assertEqual(self.n4.vec((500, 3000, 0, 0, 400), (1000, 2000, 5, 30, 500), act)[2:4], (0.0, 0.0))
        self.assertIsNone(self.n4.vec(None, b, act))

    def test_dropped_objectives(self):
        b = (1000, 2000, 5, 0, 500)
        pts = [(900, 2000, 5, 0, 450), (800, 2000, 5, 0, 520)]
        self.assertEqual(self.n4.active(pts, b), [0, 4])
        self.assertEqual(self.n4.active([(900, 2000, 5, 3, 500)] * 2, b), [0, 3])  # differs from the baseline only
        # dropping a constant objective does not change the HVR
        from common.pareto import hv_exact
        for act in ([0, 4], [0, 1, 2, 3, 4]):
            ref, one = (1.1,) * len(act), (1.0,) * len(act)
            h = [hv_exact([self.n4.vec(p, b, act) for p in ps] + [one], ref) for ps in (pts[:1], pts)]
            self.assertAlmostEqual(h[0] / h[1], 0.2 * 0.2 / (0.2 * 0.2 + 0.1 * 0.06), delta=1e-9)

    def test_variation(self):
        v = self.n4.variation([(900, 2000, 5, 0, 450), (1800, 2000, 5, 30, 450)], (900, 2000, 5, 30, 450))
        self.assertEqual((v["lut"]["ratio"], v["ff"]["ratio"], v["bram"]["ratio"], v["bram"]["min_zero"]), (2.0, 1.0, None, True))
        z = self.n4.variation([(1, 1, 0, 0, 1), (1, 1, 0, 27, 1)], (1, 1, 0, 0, 1))          # baseline 0: 1 -> 1 + 10 %
        self.assertAlmostEqual(z["bram"]["ratio"], 11.0)
        self.assertEqual((z["bram"]["min_zero"], z["dsp"]["ratio"]), (False, 1.0))

    def test_kernel_choice(self):
        b = (100, 100, 10, 10, 100)

        def var(lut=1, ff=1, dsp=1, bram=1, lat=1):
            return self.n4.variation([b, tuple(x * y for x, y in zip(b, (lut, ff, dsp, bram, lat)))], b)
        hl = {"hlsyn-a": var(dsp=2, bram=2), "hlsyn-b": var(dsp=3, bram=2), "hlsyn-c": var(dsp=2, bram=0),
              "hlsyn-d": var(dsp=2, bram=1.5), "hlsyn-e": var(dsp=99, lut=99)}
        tp = {"tpl_a": var(lut=2), "tpl_b": var(dsp=2), "tpl_c": var(lut=3), "tpl_d": var(dsp=2, ff=2), "tpl_e": var(lut=2)}
        tg = {k: dict(suite="hlsyn" if k[0] == "h" else "template", family="f") for k in [*hl, *tp]}
        sel = self.n4.choose({**hl, **tp}, tg)
        self.assertEqual(sel["qualified"], {"hlsyn": ["hlsyn-c", "hlsyn-b", "hlsyn-a"], "template": []})   # min 0 first
        self.assertEqual(sel["filled"]["template"], ["tpl_d", "tpl_b", "tpl_c"])
        self.assertEqual(sel["rankings"]["template"][3:], ["tpl_a", "tpl_e"])                              # tie: name
        self.assertEqual(sel["alternatives"]["either (DSP or BRAM varies, one tier)"]["hlsyn"], ["hlsyn-c", "hlsyn-e", "hlsyn-b"])
        rev = self.n4.choose(dict(reversed({**hl, **tp}.items())), tg)
        self.assertEqual(sel, rev)                                                                         # input order
        ask = lambda **kw: self.n4.pilot_kernels(Namespace(**{"fill": "none", "pilot_kernels": None, **kw}), sel, tg)
        self.assertIsNone(ask()[0])                                                # too few: not filled silently
        self.assertEqual(ask(fill="ratio"), (["hlsyn-c", "hlsyn-b", "hlsyn-a", "tpl_d", "tpl_b", "tpl_c"], "seed+fill"))
        self.assertEqual(ask(pilot_kernels="tpl_e,hlsyn-a"), (["tpl_e", "hlsyn-a"], "explicit"))


def _varied(kernel, passes, impl=False, rep=0):
    """Mock evaluation in which every objective depends on the set (the stock mock keeps DSP and BRAM fixed)."""
    from common import mock_backend as M
    h = lambda tag: sum(M._h(kernel, tag, p) % 5 for p in passes)
    if M._h(kernel, *sorted(passes)) % 11 == 0:
        return dict(status="csynth_fail")
    lat = 600 - 9 * h("t")
    return dict(status="ok", latency=lat, latency_est_cycles=lat, lut=900 + 12 * h("l"), ff=2100 - 15 * h("f"),
                dsp=h("d") % 4, bram=h("b") % 3, wall_s=1.0, cached=False)


class Gate4EndToEnd(unittest.TestCase):
    """Gates 2 and 3 on the mock backend, then Gate 4: rescoring alone, the pilot with an interruption, scoring, the
    independent verifier (and that it notices changed values), and Gates 2 and 3 rescored with Gate 4's measurements."""
    KS = Gate2EndToEnd.KS
    quiet, verify = Gate3EndToEnd.quiet, Gate3EndToEnd.verify

    def setUp(self):
        Gate3EndToEnd.setUp(self)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        p = mock.patch("common.mock_backend.evaluate", _varied)
        p.start()
        self.addCleanup(p.stop)
        self.n4 = _load(N4 / "run.py", "n4_run_e2e")
        self.w2, self.w3, self.w4 = (self.tmp / x for x in ("w2", "w3", "w4"))
        for f, a in ((self.n2, self.a2()), (self.n3, self.a3())):
            self.assertEqual(self.quiet(f.cmd_search, a), 0)
            self.assertEqual(self.quiet(f.cmd_score, a), 0)

    def a2(self):
        return Gate2EndToEnd.args(self, self.w2)

    def a3(self):
        return Gate3EndToEnd.args(self, self.w3)

    def a4(self, work=None, **kw):
        return Namespace(**dict(dict(results=str(self.res), work=str(work or self.w4), backend="mock", workers=2, pop=6,
                                     gens=4, accept_errors=False, fill="ratio", pilot_kernels=None), **kw))

    def verify4(self, path=None):
        p = subprocess.run([sys.executable, str(N4 / "verify.py"), str(path or self.res / "nsga2_gate4.json")],
                           capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def test_rescoring_pilot_resume_verify(self):
        out_f = self.res / "nsga2_gate4.json"
        # (a) alone
        self.assertEqual(self.quiet(self.n4.cmd_score, self.a4()), 0)
        out = json.loads(out_f.read_text())
        self.assertIsNone(out["pilot"])
        self.assertEqual(out["rescoring"]["methods"], ["warm", "cold", "random"])
        self.assertEqual(set(out["rescoring"]["kernels"]), set(self.KS))
        self.assertFalse((self.res / "nsga2_gate4_measurements.jsonl").exists())
        self.assertEqual(self.verify4()[0], 0, self.verify4()[1])
        # plan is read-only; search without --fill stops because the fixture has fewer than 3 kernels per suite
        before = sorted(p for p in self.tmp.rglob("*"))
        self.assertEqual(self.quiet(self.n4.cmd_plan, self.a4()), 0)
        self.assertEqual(self.quiet(self.n4.cmd_search, self.a4(fill="none")), 3)
        self.assertEqual(sorted(p for p in self.tmp.rglob("*")), before)
        # the pilot, uninterrupted and interrupted
        a = self.tmp / "a4"
        self.assertEqual(self.quiet(self.n4.cmd_search, self.a4(a)), 0)
        ind = read_jsonl(a / "results" / "individuals.jsonl")
        self.assertEqual(len(ind), 3 * 6 * 4)
        real, calls = self.n4.N2.run_jobs, []

        def flaky(*x, **y):
            calls.append(1)
            return real(*x, **y) if len(calls) != 2 else []
        with mock.patch.object(self.n4.N2, "run_jobs", flaky):
            self.assertEqual(self.quiet(self.n4.cmd_search, self.a4()), 2)
        s = json.loads((self.w4 / "results" / "search.json").read_text())
        self.assertEqual(s["generations_done"], 1)
        self.assertTrue(all(len(v) == 5 for v in s["search_objectives"].values()))
        self.assertEqual(self.quiet(self.n4.cmd_search, self.a4()), 0)
        self.assertEqual(read_jsonl(self.w4 / "results" / "individuals.jsonl"), ind)
        # generation 0 is Gate 2's; later generations follow five objectives
        pick = lambda rows, g: [(e["kernel"], e["bits"]) for e in sorted(rows, key=lambda e: e["kernel"])
                                if e["method"] in ("nsga2", "obj5") and (e["generation"] == 0) == g]
        i2 = read_jsonl(self.w2 / "results" / "individuals.jsonl")
        self.assertEqual(pick(ind, True), pick(i2, True))
        self.assertNotEqual(pick(ind, False), pick(i2, False))
        # score, verify, and a rerun of the search after scoring (Gate 4's file now exists) replays the same search
        self.assertEqual(self.quiet(self.n4.cmd_score, self.a4()), 0)
        out = json.loads(out_f.read_text())
        self.assertEqual(self.verify4()[0], 0, self.verify4()[1])
        n_res = len(read_jsonl(self.w4 / "results" / "results.jsonl"))
        self.assertEqual(self.quiet(self.n4.cmd_search, self.a4()), 0)
        self.assertEqual(read_jsonl(self.w4 / "results" / "individuals.jsonl"), ind)
        self.assertEqual(len(read_jsonl(self.w4 / "results" / "results.jsonl")), n_res)
        self.assertEqual(self.quiet(self.n4.cmd_search, self.a4(pilot_kernels="hlsyn-a")), 3)      # other options: refused
        P = out["pilot"]
        self.assertEqual((P["methods"], P["rule"]), (["obj5", "cold"], "seed+fill"))
        for k in self.KS:
            p, r = P["kernels"][k], out["rescoring"]["kernels"][k]
            for f in ("objectives", "dropped", "n_denominator", "baseline_hvr", "cache"):              # one denominator
                self.assertEqual(p[f], r[f])
            self.assertEqual(p["methods"]["cold"], r["methods"]["cold"])
            self.assertEqual(p["methods"]["obj5"]["n_evals"], 24)
            self.assertIsNotNone(p["methods"]["obj5"]["hvr"]["20"])
            self.assertIsNone(p["methods"]["obj5"]["hvr"]["50"])
        # Gates 2 and 3 rescored: their searches unchanged, Gate 4's measurements in the denominators, all verify
        keep = {p: p.read_bytes() for w in (self.w2, self.w3) for p in (w / "results").iterdir()}
        keep.update({self.res / f"nsga2_gate{g}_measurements.jsonl": (self.res / f"nsga2_gate{g}_measurements.jsonl").read_bytes()
                     for g in (2, 3)})
        for g, f, args in ((2, self.n2, self.a2()), (3, self.n3, self.a3())):
            self.assertEqual(self.quiet(f.cmd_score, args), 0)
            d = json.loads((self.res / f"nsga2_gate{g}.json").read_text())
            self.assertGreater(d["source"]["nsga2_gate4_measurements.jsonl"]["points_used"], 0)
            self.assertEqual({k: v["n_denominator"] for k, v in d["kernels"].items()},
                             {k: v["n_denominator"] for k, v in out["rescoring"]["kernels"].items()})
            self.verify(g)
        self.assertEqual({p: p.read_bytes() for p in keep}, keep)
        self.assertEqual(self.verify4()[0], 0)
        # the verifier notices a changed value anywhere
        bad = self.tmp / "bad.json"
        k = "tpl_conv2d_f32_S"

        def bump(d, *path):
            for x in path[:-1]:
                d = d[x]
            d[path[-1]] = d[path[-1]] + 1e-6 if isinstance(d[path[-1]], float) else d[path[-1]] + 1
        for path in (("rescoring", "kernels", k, "methods", "warm", "hvr", "20"),
                     ("rescoring", "kernels", k, "variation", "lut", "ratio"),
                     ("rescoring", "kernels", k, "n_denominator"), ("rescoring", "summary", 3, "all", "mean"),
                     ("pilot", "kernels", k, "methods", "obj5", "final", "hvr"),
                     ("pilot", "kernels", k, "cache", "hvr"), ("selection", "table", k, "variation", "ff", "ratio")):
            d = json.loads(out_f.read_text())
            bump(d, *path)
            bad.write_text(json.dumps(d))
            self.assertNotEqual(self.verify4(bad)[0], 0, path)
        for edit in (lambda d: d["pilot"]["kernels"][k]["objectives"].pop(), lambda d: d["selection"]["filled"]["hlsyn"].reverse()):
            d = json.loads(out_f.read_text())
            edit(d)
            bad.write_text(json.dumps(d))
            self.assertNotEqual(self.verify4(bad)[0], 0)
        # report section
        r4 = _load(N4 / "report.py", "n4_report")
        txt = r4.section(self.res)
        for want in ("재채점일", "Gate 2 결과를 본 뒤에 골랐다", "최악 추정치", "시드가 하나라", "5목적 NSGA-II (Gate 4)"):
            self.assertIn(want, txt)
        for word in ("Go", "Pivot", "Stop", "합격", "판정"):
            self.assertNotIn(word, txt)
        # raw measurements changed after scoring
        f = self.res / "nsga2_gate4_measurements.jsonl"
        f.write_text(f.read_text().replace('"lut": ', '"lut": 1', 1))
        self.assertNotEqual(self.verify4()[0], 0)


class ReportSplice(unittest.TestCase):
    def test_splice(self):
        from common import report_sections as RS
        sec = lambda g, body: f"{RS.begin(g)}\n{body}\n{RS.end(g)}"
        t = RS.splice("# h\n", 3, sec(3, "three"))
        t = RS.splice(t, 1, sec(1, "one"))
        t = RS.splice(t, 2, sec(2, "two"))
        self.assertLess(t.index("one"), t.index("two"))
        self.assertLess(t.index("two"), t.index("three"))
        t2 = RS.splice(t, 2, sec(2, "TWO"))
        self.assertEqual(t2, t.replace("two", "TWO"))
        self.assertTrue(t.startswith("# h\n"))


if __name__ == "__main__":
    unittest.main()
