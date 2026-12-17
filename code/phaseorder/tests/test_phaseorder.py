"""python3 -m unittest discover -s tests -v      (real Vitis runs, a few minutes)"""
import json, pathlib, shutil, subprocess, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from phaseorder import evaluate, evaluate_many

NUM = ("LUT", "FF", "DSP", "BRAM", "latency_est_cycles", "latency_cosim_cycles", "ii")
nums = lambda r: [getattr(r, k) for k in NUM]


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = tempfile.mkdtemp(prefix="phaseorder-test-")
        cls.base = evaluate("atax", [], data_dir=cls.data)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.data)

    def ev(self, k, p, **o):
        r = evaluate(k, p, **{"data_dir": self.data, **o})
        self.assertTrue(r.log_dir and pathlib.Path(r.log_dir).is_dir(), r)
        return r

    def variant(self, edit, file="tb.c"):
        d = pathlib.Path(tempfile.mkdtemp(dir=self.data)) / "atax"
        shutil.copytree(ROOT / "benchmarks/atax", d)
        (d / file).write_text(edit((d / file).read_text()))
        return d

    def test_baseline_ok_and_project_removed(self):
        self.assertEqual(self.base.status, "ok", self.base.message)
        self.assertNotIn(None, nums(self.base))
        self.assertFalse((pathlib.Path(self.base.log_dir) / "work").exists())

    def test_second_call_is_cached_and_equal(self):           # AC5
        r = self.ev("atax", [])
        self.assertTrue(r.cached)
        self.assertEqual(nums(r), nums(self.base))
        self.assertLess(r.elapsed_s, 2)

    def test_passthrough_hook_equals_no_hook(self):           # AC6
        r = self.ev("atax", [], use_hook=False)
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(nums(r), nums(self.base))
        self.assertEqual(r.post_backend_ir_hash, self.base.post_backend_ir_hash)

    def test_identical_ir_is_reused(self):
        r = self.ev("atax", ["-strip-dead-prototypes", "-verify"])
        if r.post_opt_ir_hash == self.base.post_opt_ir_hash:
            self.assertIsNotNone(r.dedup_of)
        self.assertEqual(nums(r), nums(self.base))

    def test_bad_passes(self):                                # AC4
        for p in (["-no-such-pass"], ["-o=x"], ["-load=x"], ["-mem2reg; touch /tmp/x"], ["$(id)"], ["[exit]"], ["-help"]):
            with self.subTest(p=p):
                self.assertEqual(self.ev("atax", p).status, "opt_fail")

    def test_unknown_pass_without_frontend_cache(self):       # AC4, through the hook
        with tempfile.TemporaryDirectory() as t:
            r = self.ev("atax", ["-no-such-pass"], data_dir=t)
            self.assertEqual(r.status, "opt_fail", r.message)
            self.assertIn("no-such-pass", r.message)

    def test_opt_crash(self):                                 # AC4
        fake = pathlib.Path(self.data) / "crash_opt"
        fake.write_text("#!/bin/bash\nkill -SEGV $$\n"); fake.chmod(0o755)
        self.assertEqual(self.ev("atax", ["-mem2reg"], opt_binary=str(fake)).status, "opt_fail")

    def test_csynth_fail(self):                               # AC4
        d = self.variant(lambda s: s.replace("int i, j;", "int i, j; syntax error", 1), "atax.c")
        self.assertEqual(self.ev(d, []).status, "csynth_fail")

    def test_timeout_kills_everything(self):                  # AC4
        r = self.ev("mvt", [], timeout_s=8)
        self.assertEqual(r.status, "timeout", r.message)
        left = subprocess.run(["pgrep", "-f", r.log_dir], capture_output=True, text=True).stdout
        self.assertEqual(left, "")

    def test_timeout_in_cosim_keeps_csynth_numbers(self):
        # a testbench that never returns: csynth finishes, cosim cannot
        d = self.variant(lambda s: s.replace("int i, j, bad = 0;", "int i, j, bad = 0; for (volatile int w = 1; w;);", 1))
        r = self.ev(d, [], timeout_s=60)
        self.assertEqual(r.status, "timeout", r.message)
        self.assertEqual([r.LUT, r.FF, r.DSP, r.BRAM, r.latency_est_cycles],
                         [self.base.LUT, self.base.FF, self.base.DSP, self.base.BRAM, self.base.latency_est_cycles])
        self.assertIsNone(r.latency_cosim_cycles)
        self.assertEqual(r.post_backend_ir_hash, self.base.post_backend_ir_hash)

    def test_miscompiled_design_is_reported(self):            # AC3 has teeth: opt drops a kernel's result
        fake = pathlib.Path(self.data) / "bad_opt"
        donor = self.variant(lambda s: s.replace("y[j] + A[i][j]", "y[j] - A[i][j]"), "atax.c")
        self.assertEqual(self.ev(donor, [], cosim=False).status, "ok")
        evaluate(donor, [], cosim=False, use_cache=False, data_dir=self.data + "/donor")
        bc = next(pathlib.Path(self.data + "/donor/frontend").glob("*.bc"))
        fake.write_text(f'#!/bin/bash\nwhile [ "$1" != -o ]; do shift; done\ncp {bc} "$2"\n'); fake.chmod(0o755)
        r = self.ev("atax", [], opt_binary=str(fake))
        self.assertEqual(r.status, "cosim_mismatch", r.message)

    def test_never_raises(self):                              # AC4
        self.assertEqual(self.ev("nope", []).status, "env_fail")
        self.assertEqual(self.ev("atax", [], min_free_gb=1e9, use_cache=False).status, "env_fail")
        self.assertEqual(evaluate("atax", [], bogus=1).status, "env_fail")
        self.assertEqual(evaluate("atax", None).status, "env_fail")

    def test_cli(self):
        p = subprocess.run([sys.executable, "-m", "phaseorder", "eval", "atax", "--", "-bogus-pass"],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(json.loads(p.stdout)["status"], "opt_fail")


if __name__ == "__main__":
    unittest.main()
