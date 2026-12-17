"""End-to-end dry runs of every experiment with the MOCK backend (no Vitis, no server).
Each test copies the package into a temp dir so the real tree stays clean."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))
from common.results_io import read_csv as _rows  # noqa: E402


class E2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.mkdtemp(prefix="vg_e2e_")
        cls.root = Path(cls.td) / "vitis-gates"
        shutil.copytree(SRC, cls.root, ignore=shutil.ignore_patterns("results", "logs", "jobs.jsonl", "jobs.info.json",
                                                                     "__pycache__", "*.tar.gz", "o2_expanded.txt"))
        cls.env = dict(os.environ, PYTHONPATH=str(cls.root), VITIS_RESULTS=str(Path(cls.td) / "no_server_results"),
                       PHASEORDER_RUNS=str(Path(cls.td) / "no_runs"), VG_CLANG=shutil.which("clang") or "",
                       VITIS_OPT=str(Path(cls.td) / "no_opt"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.td, ignore_errors=True)

    def sh(self, *args, ok=True):
        p = subprocess.run([sys.executable, *map(str, args)], cwd=self.root, env=self.env, capture_output=True, text=True)
        if ok:
            self.assertEqual(p.returncode, 0, f"{args}\nSTDOUT:{p.stdout[-3000:]}\nSTDERR:{p.stderr[-3000:]}")
        return p

    def exp(self, name):
        return self.root / "experiments" / name

    def pipeline(self, name, gen_args=()):
        e = self.exp(name)
        self.sh(e / "gen_jobs.py", *gen_args)
        self.sh("-m", "common.runner", "--exp", e, "--backend", "mock", "--workers", "4")
        self.sh(e / "analyze.py")
        s = (e / "results" / "summary.md").read_text()
        self.assertIn("|", s)
        return e, s

    def test_01_g0(self):
        e, s = self.pipeline("g0_e0a_injection")
        self.assertTrue((e / "results" / "alphabet.json").exists())
        self.assertIn("재현성", s)

    def test_02_g1(self):
        e, s = self.pipeline("g1_e1_survival")
        rows = _rows(e / "results" / "per_kernel.csv")
        self.assertEqual(len(rows), 8)
        adpcm = next(r for r in rows if r["kernel"] == "adpcm")
        self.assertGreater(float(adpcm["range_latency"]), 0.05)
        self.assertTrue((e / "results" / "fig_e1_collapse.csv").exists())

    def test_03_g3_noise(self):
        e, s = self.pipeline("g3_noise_floor")
        n = json.loads((e / "results" / "noise.json").read_text())
        self.assertEqual(n["n_nondeterministic"], 0)
        self.assertAlmostEqual(n["tau_rel"], 0.01)

    def test_04_g4(self):
        e, s = self.pipeline("g4_order_motifs", ["--part", "all"])
        a = _rows(e / "results" / "a_per_kernel.csv")
        self.assertEqual({r["kernel"] for r in a}, {"adpcm", "dfadd"})
        self.assertTrue(all(int(r["n_triples"]) == 120 for r in a))
        b = _rows(e / "results" / "b_per_kernel.csv")
        self.assertEqual(len(b), 6)

    def test_05_g2_proxy(self):
        e, s = self.pipeline("g2_proxy_validity")
        self.assertEqual(len(_rows(e / "results" / "per_kernel.csv")), 32)
        self.assertTrue((e / "mapping_table.md").exists())

    def test_06_g5_crash(self):
        e = self.exp("g5_adpcm_crash_min")
        (e / "o2_expanded.txt").write_text(" ".join([f"-p{i}" for i in range(50)] + ["-licm", "-q", "-loop-unroll", "-gvn"]))
        self.sh(e / "gen_jobs.py")
        self.sh("-m", "common.runner", "--exp", e, "--backend", "mock")
        self.sh(e / "ddmin_driver.py", "--backend", "mock", "--workers", "4")
        self.sh(e / "analyze.py")
        d = json.loads((e / "results" / "ddmin.json").read_text())
        self.assertEqual(d["minimal"], ["-licm", "-loop-unroll", "-gvn"])

    def test_07_g6_impl(self):
        e, s = self.pipeline("g6_impl_check")
        self.assertIn("rho_lut", s)

    def test_08_ga_e3_gb(self):
        if not shutil.which("clang"):
            self.skipTest("clang needed for -O0 IR features")
        ga = self.exp("ga_gate_a_baselines")
        self.sh(ga / "gen_jobs.py")
        self.sh(ga / "build_features.py", "--no-bench")
        self.assertTrue((ga / "results" / "features_hw.csv").exists())
        e3 = self.exp("e3_transfer")
        self.sh(e3 / "gen_jobs.py", "--phase", "1")
        self.sh("-m", "common.runner", "--exp", e3, "--backend", "mock")
        self.sh(e3 / "gen_jobs.py", "--phase", "2")
        self.sh("-m", "common.runner", "--exp", e3, "--backend", "mock")
        self.sh(e3 / "analyze.py")
        s = (e3 / "results" / "summary.md").read_text()
        self.assertIn("선택 vs 순서", s)
        self.sh(ga / "analyze.py")
        self.assertIn("Go", (ga / "results" / "summary.md").read_text())
        gb = self.exp("gb_gate_b_oracle")
        self.sh(gb / "gen_jobs.py")
        self.sh("-m", "common.runner", "--exp", gb, "--backend", "mock")
        self.sh(gb / "nsga2_driver.py", "--backend", "mock", "--pop", "6", "--gens", "3", "--seeds", "0,1",
                "--families", "gemm,clip")
        self.sh(gb / "analyze.py")
        self.assertEqual(len(_rows(gb / "results" / "oracle_summary.csv")), 2)

    def test_09_stubs(self):
        gc = self.exp("gc_full_hvr")
        self.assertNotEqual(self.sh(gc / "gen_jobs.py", ok=False).returncode, 0)   # refuses before freeze
        (gc / "results").mkdir(exist_ok=True)
        with open(gc / "results" / "hvr_curves.csv", "w") as f:
            f.write("family,method,b,hvr\n")
            for i in range(8):
                for m, base in (("hw_rapo", 0.8), ("rapo_style", 0.7), ("global", 0.6)):
                    for b in (1, 2, 4, 8, 16):
                        f.write(f"F{i},{m},{b},{min(1, base + 0.02 * b + 0.01 * i)}\n")
        self.sh(gc / "analyze.py")
        self.assertIn("strong positive", (gc / "results" / "summary.md").read_text())
        gd = self.exp("gd_break_even")
        (gd / "results").mkdir(exist_ok=True)
        (gd / "results" / "costs.json").write_text(json.dumps({"C_offline": 1000, "C_per_design_search": 64,
                                                               "mode_a": 1, "mode_b4": 4, "expected_queries": 100}))
        self.sh(gd / "analyze.py")
        self.assertIn("positive", (gd / "results" / "summary.md").read_text())
        self.sh(self.exp("h2_sched_boundary") / "analyze.py")

    def test_10_runner_resume_and_isolation(self):
        e = self.exp("g3_noise_floor")
        if not (e / "jobs.jsonl").exists():
            self.sh(e / "gen_jobs.py")
            self.sh("-m", "common.runner", "--exp", e, "--backend", "mock")
        p = self.sh("-m", "common.runner", "--exp", e, "--backend", "mock")
        self.assertIn("pending=0", p.stdout)
        # independence rule: no experiment imports another experiment's directory
        for f in (self.root / "experiments").rglob("*.py"):
            txt = f.read_text()
            for other in (self.root / "experiments").iterdir():
                if other.name != f.parent.name:
                    self.assertNotIn(f"from {other.name}", txt, f)
                    self.assertNotIn(f"import {other.name}", txt, f)


if __name__ == "__main__":
    unittest.main()
