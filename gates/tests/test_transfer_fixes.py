"""Adapter fixes required by transfer.seed.yaml, and the Seed's cache/HVR rules.
The TestAdapterFixes cases fail on the original package (vitis-gates.tar.gz)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common import config, irsrc, phaseorder_adapter as A, vitis_direct as V  # noqa: E402

PO = Path(os.environ.get("PHASEORDER_ROOT", "/root/vitis/code/phaseorder"))
RPT = """|RTL|Status|min|avg|max|min|avg|max|total|
|      VHDL|        NA|             NA|             NA|             NA|             NA|             NA|             NA|                    NA|
|   Verilog|      Pass|            100|            150|            200|             NA|             NA|             NA|                   900|
"""


class TestAdapterFixes(unittest.TestCase):
    def batch_cmd(self, **job):
        """Command line and stdin of the phaseorder call made for one job."""
        seen = {}

        def fake(cmd, **kw):
            seen.update(cmd=cmd, jobs=[json.loads(l) for l in kw["stdin"].read().splitlines()])
            return subprocess.CompletedProcess(cmd, 0, "", "")
        with tempfile.TemporaryDirectory() as td, mock.patch.object(A.subprocess, "run", fake), \
                mock.patch.object(config, "RUNS_LOG_DIR", Path(td)):
            A.PhaseorderBackend(Path(td)).run([A.make_job("adpcm", ["-gvn"], **job)], 1, lambda *_: None)
        return seen

    def test_pass_seq_key(self):
        self.assertEqual(self.batch_cmd()["jobs"], [{"kernel": "adpcm", "pass_seq": ["-gvn"]}])

    def test_no_cache_flag(self):
        j = A.make_job("adpcm", ["-gvn"], no_cache=True)
        self.assertEqual(A.route(j, "phaseorder"), "phaseorder")
        self.assertIn("--no-cache", self.batch_cmd(no_cache=True)["cmd"])
        self.assertNotIn("--no-cache", self.batch_cmd()["cmd"])

    def test_phaseorder_result_keys(self):
        raw = dict(status="cosim_mismatch", kernel="adpcm", pass_seq=["-gvn"], LUT=1, FF=2, DSP=3, BRAM=4,
                   latency_est_cycles=50, latency_cosim_cycles=60, post_backend_ir_hash="abc", cached=False)
        r = A.normalize(raw, A.make_job("adpcm", ["-gvn"]))
        self.assertEqual((r["status"], r["latency"], r["backend_ir_hash"]), ("cosim_mismatch", 60, "abc"))

    def test_run_log_path(self):
        self.assertEqual(config.RUNS_LOG_DIR, Path("/root/vitis/logs/phaseorder/runs"))

    def test_bench_source_paths(self):
        self.assertEqual(irsrc.bench_dir("adpcm"), PO / "benchmarks" / "adpcm")
        self.assertEqual(irsrc.bench_dir("hlsyn-nw"), PO / "benchmarks_hlsyn" / "hlsyn-nw")
        d, top = V.DirectBackend(Path("/nonexistent")).kernel_dir("hlsyn-aes")
        self.assertEqual((d, top), (PO / "benchmarks_hlsyn" / "hlsyn-aes", "aes256_encrypt_ecb"))

    def test_direct_latency_is_cosim_max(self):
        self.assertEqual(int(V.parse_cosim_rpt(RPT)["latency"]), 200)

    def key(self, **job):
        b = V.DirectBackend(Path("/nonexistent"))
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "kernel.c").write_text("void f(){}")
            return b.cache_key(dict(passes=["-gvn"], impl=False, **job), Path(td))

    def test_direct_cache_key(self):
        k = self.key(cosim=True)
        self.assertEqual(k, self.key(cosim=True))
        self.assertNotEqual(k, self.key(cosim=False))
        with mock.patch.object(config, "VITIS_VERSION", "2099.1"):
            self.assertNotEqual(k, self.key(cosim=True))
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "opt").write_bytes(b"another opt")
            with mock.patch.object(config, "VITIS_OPT", str(Path(td) / "opt")):
                self.assertNotEqual(k, self.key(cosim=True))

    def test_direct_runs_vitis_run_and_skips_cache(self):
        """A fake vitis-run on PATH stands in for the tool."""
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "bin").mkdir()
            (td / "vitis-run").write_text(
                '#!/bin/bash\necho "$@" >> ' + str(td / "calls") + '\necho "HLS 200-10"\n'
                'mkdir -p proj/sol/syn/report proj/sol/sim/report\n'
                f'cp {ROOT}/tests/fixtures/csynth.xml proj/sol/syn/report/\n'
                f'cat > proj/sol/sim/report/kernel_top_cosim.rpt <<"X"\n{RPT}X\n')
            (td / "vitis-run").chmod(0o755)
            (td / "settings64.sh").write_text(f"export PATH={td}:$PATH\n")
            (td / "opt").write_bytes(b"fake opt")       # its hash goes into the cache key
            env = {"PATH": f"{td}:{os.environ['PATH']}", "VITIS_EXEC": "local"}     # the fake tool is only here
            with mock.patch.dict(os.environ, env), mock.patch.object(config, "VITIS_SETTINGS", td / "settings64.sh", create=True), \
                    mock.patch.object(config, "VITIS_OPT", str(td / "opt")):
                b = V.DirectBackend(td / "work")
                j = A.make_job("tpl_clip_u8_S", [])
                r = [b.run([x], 1, lambda *_: None)[0] for x in (j, j, dict(j, no_cache=True))]
            self.assertEqual([x["status"] for x in r], ["ok"] * 3)
            self.assertEqual([x["cached"] for x in r], [False, True, False])
            self.assertEqual(r[0]["latency"], 200)
            calls = (td / "calls").read_text().splitlines()
            self.assertEqual(len(calls), 2)
            self.assertTrue(all("--mode hls" in c for c in calls))


class TestSeedRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import transfer
        cls.T = transfer

    def test_hvr_by_hand(self):
        T = self.T
        # box to (1.1, 1.1): baseline 0.1*0.1; point (0.9, 1.0) 0.2*0.1 and contains it
        self.assertAlmostEqual(T.hvr([], [(0.9, 1.0)], (1.1, 1.1)), 0.5)
        self.assertAlmostEqual(T.hvr([(0.9, 1.0)], [(0.9, 1.0)], (1.1, 1.1)), 1.0)
        self.assertAlmostEqual(T.hvr([(2.0, 2.0)], [(0.9, 1.0)], (1.1, 1.1)), 0.5)      # baseline always counts
        for got, want in zip(T.ref_worst([(0.5, 2.0)]), (1.1, 2.2)):
            self.assertAlmostEqual(got, want)

    def test_cache_rules(self):
        T = self.T
        obj = {"a": {"x": (0.5, 1.0), "y": (1.0, 0.6), "z": (1.0, 1.0), "f": (0.1, 0.1)},
               "b": {"x": (0.9, 1.0), "y": (1.0, 0.8), "z": (1.0, 1.0)}}       # f failed on b: counts as (1, 1)
        c = dict(T.build_cache(["a", "b"], ["x", "y", "z", "f"], obj))
        self.assertEqual(set(c), {"f"})                                          # mean (.55, .55) dominates all
        c = T.build_cache(["a", "b"], ["x", "y", "z"], obj)
        self.assertEqual({k for k, _ in c}, {"x", "y"})
        self.assertEqual(T.rank_cache(c, obj), ["x", "y"])                       # means 1.7 and 1.7: see ids
        self.assertEqual(T.rank_cache(c, obj, "b"), ["y", "x"])                  # nearest kernel b prefers y
        tie = [("q", (1.0, 0.5)), ("p", (0.5, 1.0))]
        self.assertEqual(T.rank_cache(tie, {"b": {}}, "b"), ["p", "q"])          # full tie: condition id

    def world(self):
        fam = {f"k{i}": f"f{i % 4}" for i in range(12)}
        feats = {n: {k: [float(i % 5), float(i % 3), i / 7] for i, k in enumerate(fam)} for n in self.T.FEATURES}
        conds = [f"c{j:02d}" for j in range(12)]
        obj = {k: {"BASE": (1.0, 1.0), **{c: (0.8 + (i * j % 7) / 10, 0.7 + (i + 3 * j) % 5 / 8) for j, c in enumerate(conds)}}
               for i, k in enumerate(fam)}
        tried = {k: set(v) for k, v in obj.items()}
        return fam, feats, conds, obj, tried

    def test_no_leak_and_target_blind(self):
        T = self.T
        fam, feats, conds, obj, tried = self.world()
        run = lambda o, tr=tried: T.proposals(["k0"], lambda t: [k for k in fam if fam[k] != fam[t]], feats, o, tr, conds,
                                              n_cluster=3, n_pick=3, n_control=3)
        rows = run(obj)
        for r in rows:
            self.assertFalse([k for k in r["train"] + r["cluster"] if fam[k] == "f0"])
            self.assertNotIn("BASE", r["picks"])
        blind = {k: ({c: (9.0, 9.0) for c in v} if fam[k] == "f0" else v) for k, v in obj.items()}
        self.assertEqual(rows, run(blind))                    # held-out family's results change nothing
        self.assertEqual(rows, run(obj))                      # fixed seeds
        less = dict(tried, k1=tried["k1"] - {"c03"})
        self.assertFalse([r for r in run(obj, less) if r["method"] != "baseline" and "c03" in r["picks"]])
        hw = next(r for r in rows if r["method"] == "cache_hw")
        self.assertEqual({len(r["cluster"]) for r in rows if r["method"] == "random_cluster"}, {len(hw["cluster"])})

    def test_headroom_average(self):
        T = self.T
        rows = [dict(target=t, method="m", rank=None, repeat=None, hvr={"1": v}, hvr_worst_ref={"1": v})
                for t, v in (("a", 1.0), ("b", 0.4), ("c", 1.0))]
        s = T.summarise(rows, dict(a="F", b="F", c="G"), dict(a=1.0, b=0.2, c=1.0))[0]
        self.assertAlmostEqual(s["overall"]["mean"], (0.7 + 1.0) / 2)
        self.assertAlmostEqual(s["overall_room"]["mean"], 0.4)
        self.assertEqual(list(s["family_room"]), ["F"])


if __name__ == "__main__":
    unittest.main()
