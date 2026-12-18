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


if __name__ == "__main__":
    unittest.main()
