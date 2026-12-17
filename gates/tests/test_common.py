"""Unit tests for common/ — run locally without Vitis:  python3 -m unittest discover -s tests"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FIX = Path(__file__).resolve().parent / "fixtures"

from common import (ddmin, features, hls_kernels, nsga2, o2list, pareto, passes, phaseorder_adapter as A,  # noqa: E402
                    retrieval, seqgen, stats, vitis_direct as V)
from common.mock_backend import evaluate  # noqa: E402


class TestPareto(unittest.TestCase):
    def test_front_and_hv2d(self):
        P = [(1, 4), (2, 2), (4, 1), (3, 3)]
        self.assertEqual(sorted(pareto.pareto_front(P)), [(1, 4), (2, 2), (4, 1)])
        self.assertAlmostEqual(pareto.hv2d(P, (5, 5)), 4 * 1 + 3 * 2 + 1 * 1)

    def test_hv_nd_matches_2d_and_box(self):
        P = [(1, 4), (2, 2), (4, 1)]
        self.assertAlmostEqual(pareto.hypervolume(P, (5, 5)), pareto.hv2d(P, (5, 5)))
        self.assertAlmostEqual(pareto.hypervolume([(1, 1, 1)], (2, 3, 4)), 1 * 2 * 3)
        # two boxes in 3D: union volume by inclusion-exclusion
        P3 = [(0, 0, 1), (1, 1, 0)]
        self.assertAlmostEqual(pareto.hypervolume(P3, (2, 2, 2)), 4 * 1 + 1 * 2 - 1 * 1)

    def test_nauc(self):
        self.assertAlmostEqual(pareto.nauc([1, 2, 4], [1, 1, 1]), 1.0)
        self.assertAlmostEqual(pareto.nauc([1, 4], [0, 1]), 0.5)


class TestStats(unittest.TestCase):
    def test_spearman_kendall(self):
        self.assertAlmostEqual(stats.spearman([1, 2, 3, 4], [10, 20, 30, 40]), 1.0)
        self.assertAlmostEqual(stats.spearman([1, 2, 3, 4], [4, 3, 2, 1]), -1.0)
        self.assertAlmostEqual(stats.kendall_tau_b([1, 2, 3], [1, 3, 2]), 1 / 3)

    def test_signflip_holm_eta(self):
        self.assertAlmostEqual(stats.signflip_test([1] * 8), 1 / 256)
        h = stats.holm({"a": 0.01, "b": 0.04, "c": 0.03})
        self.assertAlmostEqual(h["a"], 0.03)
        self.assertAlmostEqual(h["b"], 0.06)
        self.assertAlmostEqual(stats.eta_squared([[1, 1], [3, 3]]), 1.0)
        self.assertAlmostEqual(stats.rel_range([90, 100, 110]), 0.2)


class TestSeqgenPasses(unittest.TestCase):
    def test_determinism(self):
        a = seqgen.random_orders(passes.TIER_A, 5, 12, 20260930, "x")
        b = seqgen.random_orders(passes.TIER_A, 5, 12, 20260930, "x")
        self.assertEqual(a, b)
        p = seqgen.permutations_of(a[0], 8, 1, "p")
        self.assertEqual(len({tuple(x) for x in p}), 8)
        self.assertTrue(all(sorted(x) == sorted(a[0]) for x in p))
        self.assertEqual(p[0], a[0])

    def test_alphabet_and_mapping(self):
        self.assertEqual(len(passes.SIGMA_CAND), 38)
        self.assertEqual(len(seqgen.k_permutations(passes.MOTIF6, 3)), 120)
        interim = json.loads((ROOT / "data" / "interim_orders_llvm18.json").read_text())
        names = {n for o in interim["orders"] for n in o["passes"]}
        self.assertTrue(names <= set(passes.NEWPM_TO_LEGACY), names - set(passes.NEWPM_TO_LEGACY))
        self.assertEqual(passes.map_newpm_order(["licm", "inline"], drop={"inline"}), ["-licm"])


class TestAdapter(unittest.TestCase):
    def test_normalize_aliases(self):
        r = A.normalize({"status": "OK", "cycles": "3683", "resources": {"LUT": 19308, "FF": 18286, "DSP": 133,
                                                                           "BRAM_18K": 10}, "cache_hit": True},
                        A.make_job("adpcm", ["-gvn"]))
        self.assertEqual((r["status"], r["latency"], r["lut"], r["bram"], r["cached"]), ("ok", 3683, 19308, 10, True))
        self.assertIsNotNone(r["area"])
        self.assertEqual(A.normalize({"status": "csynth failed: Segmentation fault"})["status"], "crash")
        self.assertEqual(A.normalize({"status": "csynth_fail"})["status"], "csynth_fail")

    def test_stdout_parsers(self):
        txt = 'log line\n{"kernel": "dfadd", "passes": [], "latency": 554}\nmore\n{"kernel": "adpcm", "passes": ["-gvn"]}\n'
        self.assertEqual(len(A.parse_stdout_json(txt)), 2)
        pretty = 'x\n{\n  "kernel": "dfadd",\n  "latency": 554\n}\n'
        self.assertEqual(A.parse_stdout_json(pretty)[0]["latency"], 554)
        self.assertEqual(A.parse_kv_text("latency: 3683\nLUT = 19308")["LUT"], "19308")

    def test_job_ids_and_schema(self):
        j1, j2 = A.make_job("adpcm", ["-gvn"]), A.make_job("adpcm", ["-gvn"], variant="rep1", no_cache=True)
        self.assertNotEqual(j1["id"], j2["id"])
        self.assertEqual(A.to_phaseorder_job(j1), {"kernel": "adpcm", "pass_seq": ["-gvn"]})
        self.assertEqual(A.route(j2, "phaseorder"), "direct" if A.NOCACHE_MODE == "direct" else "phaseorder")
        self.assertEqual(A.route(j2, "mock"), "mock")


class TestVitisDirect(unittest.TestCase):
    def test_report_parsers(self):
        x = V.parse_csynth_xml(FIX / "csynth.xml")
        self.assertEqual((x["lut"], x["ff"], x["dsp"], x["bram"]), ("19308", "18286", "133", "10"))
        c = V.parse_cosim_rpt((FIX / "kernel_top_cosim.rpt").read_text())
        self.assertEqual((c["cosim_status"], c["latency"]), ("Pass", "3683"))
        i = V.parse_impl((FIX / "export_impl.rpt").read_text())
        self.assertEqual((i["impl_lut"], i["impl_ff"], i["impl_cp_ns"]), ("812", "1033", "7.104"))
        self.assertEqual(V.classify_log("... Segmentation fault (core dumped)"), "crash")

    def test_tcl(self):
        t = V.tcl_script("kernel_top", ["/k/kernel.c"], ["/k/tb.c"], ["-gvn", "-licm"], impl=True)
        self.assertIn("set ::LLVM_CUSTOM_CMD {$LLVM_CUSTOM_OPT -gvn -licm $LLVM_CUSTOM_INPUT -o $LLVM_CUSTOM_OUTPUT}", t)
        self.assertIn("export_design -flow impl", t)
        self.assertNotIn("LLVM_CUSTOM", V.tcl_script("t", [], [], [], impl=False))


class TestKernels(unittest.TestCase):
    def test_32_kernels_compile_and_selfcheck(self):
        gcc = shutil.which("gcc") or shutil.which("cc")
        if not gcc:
            self.skipTest("no C compiler")
        ks = hls_kernels.all_kernels()
        self.assertEqual(len(ks), 32)
        with tempfile.TemporaryDirectory() as td:
            for k in ks:
                d = hls_kernels.write_kernel(k["kernel"], Path(td))
                exe = d / "a.out"
                subprocess.run([gcc, "-O1", "-w", "-o", str(exe), str(d / "kernel.c"), str(d / "tb.c"), "-lm"], check=True)
                p = subprocess.run([str(exe)], capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, (k["kernel"], p.stdout))
                self.assertIn("TB PASS", p.stdout)


class TestFeatures(unittest.TestCase):
    def test_features_from_clang_ir(self):
        clang = shutil.which("clang")
        if not clang:
            self.skipTest("no clang")
        with tempfile.TemporaryDirectory() as td:
            d = hls_kernels.write_kernel("tpl_gemm_u16_S", Path(td))
            ll = Path(td) / "k.ll"
            subprocess.run([clang, "-O0", "-emit-llvm", "-S", str(d / "kernel.c"), "-o", str(ll)], check=True)
            t = ll.read_text()
        f = features.hw_features(t)
        self.assertEqual(f["loop_depth"], 3.0)
        self.assertEqual(f["n_loops"], 3.0)
        self.assertGreater(f["w_9_16"], 0)
        self.assertFalse(features.BITWIDTH_KEYS & set(features.hw_features(t, drop_bitwidth=True)))
        self.assertIn("op_mul", features.ir_semantic_features(t))
        self.assertGreater(features.structure_features(t)["n_blocks"], 3)


class TestAlgorithms(unittest.TestCase):
    def test_ddmin_finds_crash_triple(self):
        full = [f"-p{i}" for i in range(40)] + ["-licm", "-x", "-loop-unroll", "-y", "-gvn"]
        def tb(cands):
            return [evaluate("adpcm", c)["status"] == "crash" for c in cands]
        m, _ = ddmin.ddmin(full, tb, log=lambda *_: None)
        self.assertEqual(m, ["-licm", "-loop-unroll", "-gvn"])
        self.assertTrue(ddmin.one_minimal_check(m, tb))

    def test_nsga2_runs(self):
        def ev(seqs):
            return [(len(s), -len(set(s))) for s in seqs]
        P, O, H = nsga2.run(list("abcdef"), ev, pop=8, gens=3, min_len=1, max_len=6, seed=0, log=lambda *_: None)
        self.assertEqual(len(P), 8)
        self.assertEqual(len(H), 4)

    def test_retrieval_lofo(self):
        fam = {f"k{f}{i}": f"F{f}" for f in range(4) for i in range(3)}
        feats = {k: [int(k[1]), int(k[2]) * 0.1] for k in fam}
        obj = {k: {f"R{o}": (1 + (o * (int(k[1]) + 1)) % 5 / 10, 1 + (o * 7 + int(k[1])) % 4 / 10) for o in range(10)}
               for k in fam}
        for k in fam:
            obj[k]["BASE"] = (1.0, 1.0)
        rows = retrieval.lofo(sorted(fam), fam, feats, obj, [f"R{o}" for o in range(10)], budgets=(1, 2), ks=(1, 2),
                              n_rand_cluster=3, n_rand_pick=5, baselines={"default": ["BASE"]},
                              set_eval=lambda t, o: [obj[t][o]])
        meths = {r["method"] for r in rows}
        self.assertTrue({"cache_hw", "cache_random", "random_pick", "default", "cache_hw_setonly"} <= meths)
        self.assertTrue(all(0 <= r["hvr"] <= 1 + 1e-9 for r in rows))
        self.assertTrue(retrieval.candidates_for_targets(sorted(fam), fam, {"hw": feats}, obj, [f"R{o}" for o in range(10)], k=2))

    def test_o2list(self):
        d = {"O2-expanded": {"passes": [f"-p{i}" for i in range(89)], "latency": None}, "x": ["-a", "-b"]}
        self.assertEqual(len(o2list.longest_flag_list(d)), 89)


if __name__ == "__main__":
    unittest.main()


class TestBackendErrors(unittest.TestCase):
    def test_direct_missing_sources_is_error_not_crash(self):
        with tempfile.TemporaryDirectory() as td:
            b = V.DirectBackend(Path(td))
            r = b.run([A.make_job("no_such_kernel", ["-gvn"], no_cache=True)], 1, lambda *_: None)
            self.assertEqual(r[0]["status"], "error")

    def test_phaseorder_missing_is_error(self):
        with tempfile.TemporaryDirectory() as td:
            b = A.PhaseorderBackend(Path(td))
            r = b.run([A.make_job("adpcm", [])], 1, lambda *_: None)
            self.assertEqual(r[0]["status"], "error")
