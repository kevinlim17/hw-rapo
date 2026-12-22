"""Rules of round3 C3 (experiments/r3_c3_feasible): device fit, eps(1%) share, best improvement, strict JSONL, and
the verifier's own hypervolume against common/pareto.hv2d. Synthetic data only; no results files, no Vitis."""
import importlib.util
import random
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))
from common.pareto import hv2d  # noqa: E402


def load(name):
    spec = importlib.util.spec_from_file_location(f"r3c3_{name}", SRC / "experiments" / "r3_c3_feasible" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


RUN, VER = load("run"), load("verify")


class Fit(unittest.TestCase):
    def test_each_resource_at_most_capacity(self):
        cap = dict(lut=63400, ff=126800, dsp=240, bram=270)
        self.assertTrue(RUN.fits(cap) and VER.fit(cap))
        for r in cap:
            over = dict(cap, **{r: cap[r] + 1})
            self.assertFalse(RUN.fits(over), r)
            self.assertFalse(VER.fit(over), r)
        # area below 1 does not make a point fit: one resource over is enough to fail
        self.assertFalse(RUN.fits(dict(lut=0, ff=0, dsp=268, bram=0)))
        self.assertAlmostEqual(RUN.utilisation(dict(lut=0, ff=0, dsp=268, bram=0)), 268 / 240)


class Eps(unittest.TestCase):
    def test_multiplicative_one_percent(self):
        denom = [(0.5, 0.9), (0.9, 0.5)]           # front = these two; the baseline (1, 1) is dominated
        self.assertEqual(RUN.eps_share([], denom), 0.0)
        self.assertEqual(RUN.eps_share([(0.505, 0.909)], denom), 0.5)      # exactly 1.01 q: covered
        self.assertEqual(RUN.eps_share([(0.5051, 0.9)], denom), 0.0)       # just over 1.01 q in area
        self.assertEqual(RUN.eps_share([(0.5, 0.9), (0.9, 0.5)], denom), 1.0)

    def test_baseline_counts_when_on_front(self):
        self.assertEqual(RUN.eps_share([], [(1.2, 0.8)]), 0.5)             # front = baseline and (1.2, 0.8)

    def test_run_and_verify_agree(self):
        rnd = random.Random(20260930)
        for _ in range(200):
            D = [(rnd.uniform(0.4, 1.3), rnd.uniform(0.4, 1.3)) for _ in range(rnd.randint(1, 30))]
            P = rnd.sample(D, min(len(D), 4))
            self.assertEqual(RUN.eps_share(P, D), VER.eps_share(P, D))
            self.assertEqual(RUN.improvement(P), VER.improvement(P))


class Improvement(unittest.TestCase):
    def test_includes_baseline(self):
        self.assertEqual(RUN.improvement([]), dict(area=0.0, latency=0.0))
        got = RUN.improvement([(0.75, 1.2), (1.1, 0.5)])
        self.assertAlmostEqual(got["area"], 25.0)
        self.assertAlmostEqual(got["latency"], 50.0)


class Hypervolume(unittest.TestCase):
    def test_verifier_hv_matches_hv2d(self):
        rnd = random.Random(1)
        for _ in range(300):
            P = [(rnd.uniform(0.3, 1.4), rnd.uniform(0.3, 1.4)) for _ in range(rnd.randint(0, 25))]
            for ref in ((1.1, 1.1), (1.5, 1.3)):
                self.assertAlmostEqual(VER.hv(P, ref), hv2d(P, ref), places=12)


class StrictJsonl(unittest.TestCase):
    def test_bad_line_stops(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "m.jsonl"
            f.write_text('{"a": 1}\n{"a": 2}\n')
            self.assertEqual(RUN.read_jsonl_strict(f), [{"a": 1}, {"a": 2}])
            f.write_text('{"a": 1}\n{"a": 2')
            with self.assertRaises(SystemExit):
                RUN.read_jsonl_strict(f)


if __name__ == "__main__":
    unittest.main()
