"""pragma_sweep.seed.yaml: the reduced set A, pilot reuse, nohook and the memory rule. No synthesis."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common import config, r3kit as K  # noqa: E402
from common.phaseorder_adapter import PhaseorderBackend  # noqa: E402

_spec = importlib.util.spec_from_file_location("r3_pragma_sweep_run", ROOT / "experiments" / "r3_pragma_sweep" / "run.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)
RES = ROOT.parent / "results"


class SetA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.info, cls.jobs = S.sweep_jobs(RES)

    def test_counts(self):
        self.assertEqual(len(self.jobs), 14848)
        n = {}
        for j in self.jobs:
            key = (self.info[j["meta"]["base_kernel"]]["suite"], j["meta"]["level"])
            n[key] = n.get(key, 0) + 1
        self.assertEqual(n, {("template", "L-1"): 2176, ("template", "L1"): 2176, ("template", "L2"): 2176,
                             ("hlsyn", "L-1"): 4160, ("hlsyn", "L1"): 4160})

    def test_no_hlsyn_l2(self):
        self.assertFalse([j for j in self.jobs if j["kernel"].startswith("hlsyn-") and j["meta"]["level"] == "L2"])

    def test_pilot_runs_have_the_pilot_ids(self):
        _, pilot = S.P.pilot_jobs(RES)
        mine = {j["id"] for j in self.jobs}
        inside = [j for j in pilot if not (j["kernel"].startswith("hlsyn-") and j["meta"]["level"] == "L2")]
        self.assertEqual(len(inside), 1450)
        self.assertTrue({j["id"] for j in inside} <= mine)
        self.assertEqual(len(set(S.pilot_final()) & mine), 1450)

    def test_nohook_jobs(self):
        nh = [j for j in self.jobs if j["meta"]["kind"] == "nohook"]
        self.assertEqual(len(nh), 64)
        base = {(j["kernel"], j["meta"]["level"]): j for j in self.jobs if j["meta"]["kind"] == "baseline"}
        for j in nh:
            self.assertIs(j["use_hook"], False)
            self.assertEqual(j["passes"], [])
            self.assertNotEqual(j["id"], base[j["kernel"], j["meta"]["level"]]["id"])
            self.assertEqual(j.get("pipeline_loops"), 0 if j["meta"]["level"] == "L-1" else None)


class NoHookCommand(unittest.TestCase):
    def test_flag_only_for_nohook(self):
        j = dict(kernel="hlsyn-2mm", passes=[], cosim=True)
        self.assertNotIn("--no-hook", PhaseorderBackend.batch_cmd([j], 2))
        self.assertIn("--no-hook", PhaseorderBackend.batch_cmd([dict(j, use_hook=False)], 2))

    def test_backend_splits_nohook_from_hook(self):
        seen = []
        b = PhaseorderBackend()
        with mock.patch.object(PhaseorderBackend, "_batch",
                               lambda self, js, w, log: seen.append(js) or [dict(id=x["id"]) for x in js]):
            b.run([dict(id="a", kernel="k", passes=[]), dict(id="b", kernel="k", passes=[], use_hook=False)], 2, print)
        self.assertEqual(sorted(len(x) for x in seen), [1, 1])


class MemoryRule(unittest.TestCase):
    def test_two_attempts_at_9_3(self):
        info, jobs = S.sweep_jobs(RES)
        pf = S.pilot_final()
        j = next(x for x in jobs if x["kernel"].startswith("tpl_") and x["meta"]["level"] == "L1"
                 and x["meta"]["condition"] == "O2" and x["id"] not in pf)
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            log = Path(d) / "worker.log"
            ev = []
            for n in range(2):
                ev.append(dict(event="running", id=f"q{n}", t=float(n), kind="synth",
                               cmd=f"x /proj/{j['id']}_1_{n}/ y"))
                ev.append(dict(event="finished", id=f"q{n}", reason="memory", vmpeak_kb=9 * 2**20,
                               detail="vm limit 9.3 GB"))
            log.write_text("".join(json.dumps(e) + "\n" for e in ev[:2]))
            mem = Path(d) / "memory.jsonl"
            a = type("A", (), dict(results=RES))
            with mock.patch.object(S.P, "QUEUE_LOG", log), mock.patch.object(S, "MEMORY", mem), \
                    mock.patch.object(S, "HERE", Path(d)):
                S.cmd_record_memory(a)                  # one attempt: not recorded
                self.assertEqual(S.memory_rows(), {})
                log.write_text("".join(json.dumps(e) + "\n" for e in ev))
                S.cmd_record_memory(a)
                rows = S.memory_rows()
        self.assertEqual(list(rows), [j["id"]])
        self.assertEqual(rows[j["id"]]["limits_gb"], [9.3])


_sc = importlib.util.spec_from_file_location("r3_pragma_sweep_score", ROOT / "experiments" / "r3_pragma_sweep" / "score.py")
SC = importlib.util.module_from_spec(_sc)
_sc.loader.exec_module(SC)


def pt(lat, lut=100):
    return dict(lut=lut, ff=100, dsp=0, bram=0, latency=lat)


class H2Numbers(unittest.TestCase):
    def test_spearman_with_ties(self):
        self.assertAlmostEqual(SC.spearman([1, 2, 3, 4], [10, 20, 30, 40]), 1.0)
        self.assertAlmostEqual(SC.spearman([1, 2, 3, 4], [4, 3, 2, 1]), -1.0)
        self.assertAlmostEqual(SC.spearman([1, 1, 2, 3], [1, 1, 2, 3]), 1.0)
        self.assertIsNone(SC.spearman([1, 1, 1], [1, 2, 3]))

    def test_kernel_stats(self):
        pts = {"BASE": pt(100), "O1": pt(80, 90), "O2": pt(80, 90), "R01": pt(120), "R02": pt(60), "O3": "timeout"}
        l0 = {"BASE": pt(10), "O1": pt(9), "O2": pt(8), "R01": pt(12), "R02": pt(5), "O3": pt(7)}
        h = SC.h2_kernel("template", pts, l0)
        self.assertEqual((h["n_ok"], h["distinct"], h["failures"]), (5, 4, {"timeout": 1}))
        self.assertAlmostEqual(h["order_range"], 2.0)
        self.assertAlmostEqual(h["best_latency_gain"], 40.0)
        self.assertAlmostEqual(h["best_area_gain"], 100 * (1 - (90 / 63400 + 100 / 126800) / (100 / 63400 + 100 / 126800)))
        self.assertTrue(h["any_lower_latency"])
        self.assertEqual(h["n_common"], 5)
        self.assertGreater(h["spearman_l0"], 0.8)

    def test_no_baseline(self):
        h = SC.h2_kernel("hlsyn", {"baseline": "csynth_fail", "solo|-gvn": pt(5)}, None)
        self.assertFalse(h["baseline_ok"])
        self.assertIsNone(h["best_latency_gain"])


if __name__ == "__main__":
    unittest.main()
