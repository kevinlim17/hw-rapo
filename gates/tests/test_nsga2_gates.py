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
import json  # noqa: E402
import random  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
from argparse import Namespace  # noqa: E402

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
