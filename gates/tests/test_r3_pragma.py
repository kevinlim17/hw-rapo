"""Round3 pragma levels: L1/L2 placement rules, no nested PIPELINE, P0 unchanged, and the L-1 cache separation in
phaseorder (L0 cache, by_ir reuse and frontend .bc never answer an L-1 run) and in vitis_direct. No Vitis."""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))
from common import config, hls_kernels, pragma, transfer, vitis_direct as V  # noqa: E402


def placed(src, level="L1", macros=None):
    return pragma.apply(src, level, macros)[1]


class Placement(unittest.TestCase):
    def test_parent_when_all_children_constant_innermost(self):
        src = "void f(int A[8][4], int B[8]) {\n for (int i = 0; i < 8; i++) {\n  B[i] = 0;\n" \
              "  for (int j = 0; j < 4; j++) B[i] += A[i][j];\n  for (int k = 0; k < 2; k++) B[i] += k;\n }\n}\n"
        pl = placed(src, "L2")
        self.assertEqual([(e["line"], e["branch"], [u["trip"] for u in e["unrolled"]]) for e in pl["loops"]],
                         [(2, "parent", [4, 2])])
        self.assertEqual([(p["array"], p["dim"], p["factor"]) for p in pl["partitions"]], [("A", 2, 4)])

    def test_each_innermost_when_a_child_is_not_constant(self):
        src = "void f(int n, int A[8]) {\n for (int i = 0; i < 8; i++) {\n  for (int j = 0; j < n; j++) A[i] += j;\n" \
              "  for (int k = 0; k < 3; k++) A[i] += k;\n }\n}\n"
        self.assertEqual([(e["line"], e["branch"]) for e in placed(src)["loops"]], [(3, "innermost"), (4, "innermost")])

    def test_each_innermost_when_a_child_has_loops(self):
        src = "void f(int A[8][8]) {\n for (int i = 0; i < 8; i++) {\n  for (int j = 0; j < 8; j++) A[i][j] = 0;\n" \
              "  for (int k = 0; k < 8; k++) { for (int m = 0; m < 8; m++) A[k][m]++; }\n }\n}\n"
        got = [(e["line"], e["branch"]) for e in placed(src)["loops"]]
        self.assertEqual(sorted(got), [(3, "innermost"), (4, "parent")])

    def test_top_level_innermost_and_macros_and_casts(self):
        src = "#define N 6\nvoid f(unsigned char x[16]) {\n for (i = ((unsigned char )4); ((int )i) < 16; i += 4) x[i] = 0;\n" \
              " for (int j = 0; j <= N - 1; ++j) x[j]++;\n while (x[0]--) x[1]++;\n}\n"
        pl = placed(src)
        self.assertEqual([(e["branch"], e["trip"]) for e in pl["loops"]],
                         [("innermost_top", 3), ("innermost_top", 6), ("innermost_top", None)])

    def test_pointer_is_skipped_and_factor_capped(self):
        src = "void f(int *p, int A[64]) {\n for (int i = 0; i < 4; i++) {\n  for (int j = 0; j < 40; j++) { p[j] = A[j]; }\n }\n}\n"
        pl = placed(src, "L2")
        self.assertEqual([(p["array"], p["factor"]) for p in pl["partitions"]], [("A", 16)])
        self.assertEqual([(s["array"], s["reason"]) for s in pl["skipped"]], [("p", "pointer")])

    def test_single_statement_body_gets_braces(self):
        src = "void f(int A[4][4]) {\n for (int i = 0; i < 4; i++)\n  for (int j = 0; j < 4; j++) A[i][j] = 0;\n}\n"
        out, pl = pragma.apply(src, "L1")
        self.assertIn("{\n#pragma HLS PIPELINE II=1\n", out)
        self.assertEqual(pl["loops"][0]["variant_line"], 2)
        self.assertEqual(pragma.nested_pipelines(out), [])

    def test_no_nested_pipeline_in_any_variant(self):
        for k, src, mac in all_sources():
            for lv in ("L1", "L2"):
                out, pl = pragma.apply(src, lv, mac)
                self.assertEqual(pragma.nested_pipelines(out, mac), [], (k, lv))
                n = sum(1 for _, h in pragma.pipelined_loops(out, mac)[1] if h)
                self.assertEqual(n, len(pl["loops"]), (k, lv))


def all_sources():
    B = config.PHASEORDER_ROOT / "benchmarks_hlsyn"
    for k in sorted(transfer.HLSYN_FAMILY):
        m = json.loads((B / k / "kernel.json").read_text())
        for s in m["sources"]:
            yield k, (B / k / s).read_text(), None
    for kk in hls_kernels.all_kernels():
        s = hls_kernels.sources(kk["kernel"])
        yield kk["kernel"], s["kernel.c"], pragma.macros_of(s["kernel.h"])


class Templates(unittest.TestCase):
    def test_suffixes(self):
        self.assertEqual(hls_kernels.split_level("tpl_fir_u16_M@L2"), ("tpl_fir_u16_M", "L2"))
        self.assertEqual(hls_kernels.family_of("tpl_fir_u16_M@L1"), "fir")
        self.assertEqual(hls_kernels.parse_id("tpl_fir_u16_M@L1")["kernel"], "tpl_fir_u16_M@L1")
        self.assertEqual(hls_kernels.family_of("hlsyn-2mm@L2"), "hlsyn-2mm")

    def test_p0_unchanged(self):
        """P0 output equals the kernels written by earlier experiments (when present) and has no pragma."""
        disk = config.DIRECT_WORK / "kernels"
        for kk in hls_kernels.all_kernels():
            s = hls_kernels.sources(kk["kernel"])
            self.assertNotIn("#pragma", "".join(s.values()))
            d = disk / kk["kernel"]
            if (d / "kernel.c").exists():
                for name, text in s.items():
                    self.assertEqual((d / name).read_text(), text, (kk["kernel"], name))

    def test_variant_changes_only_kernel_c(self):
        a, b = hls_kernels.sources("tpl_gemm_u16_S"), hls_kernels.sources("tpl_gemm_u16_S@L2")
        self.assertEqual((a["kernel.h"], a["tb.c"]), (b["kernel.h"], b["tb.c"]))
        self.assertIn("#pragma HLS PIPELINE II=1", b["kernel.c"])
        self.assertIn("ARRAY_PARTITION", b["kernel.c"])


class DirectKey(unittest.TestCase):
    def test_tags_only_when_present(self):
        d = Path(tempfile.mkdtemp(dir=os.environ.get("TMPDIR")))
        try:
            (d / "kernel.c").write_text("x")
            be = V.DirectBackend(work=d)
            job = dict(id="a", kernel="k", passes=["-gvn"], impl=False, cosim=True)
            h = hashlib.sha1()
            h.update(b"kernel.c"); h.update(b"x")
            h.update(json.dumps([["-gvn"], False, True, config.PART, config.CLOCK_NS, config.VITIS_VERSION,
                                 V.file_hash(config.VITIS_OPT)]).encode())
            self.assertEqual(be.cache_key(job, d), h.hexdigest()[:20])         # the formula before round3
            k1 = be.cache_key(dict(job, pipeline_loops=0), d)
            k2 = be.cache_key(dict(job, key_tags=["repeat=2"]), d)
            self.assertEqual(len({be.cache_key(job, d), k1, k2}), 3)
            self.assertEqual(be.cache_key(dict(job, pipeline_loops=None, key_tags=[]), d), be.cache_key(job, d))
        finally:
            shutil.rmtree(d)

    def test_tcl_line(self):
        t0 = V.tcl_script("top", ["a.c"], [], ["-gvn"], False)
        t1 = V.tcl_script("top", ["a.c"], [], ["-gvn"], False, pipeline_loops=0)
        self.assertNotIn("pipeline_loops", t0)
        self.assertEqual(t1.replace("config_compile -pipeline_loops 0\n", ""), t0)


def phaseorder_core():
    sys.dont_write_bytecode = True
    root = str(config.PHASEORDER_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    from phaseorder import core
    return core


class Out:
    def __init__(self):
        self.rc, self.reason, self.text = 0, "exit", ""


class PhaseorderLminus1(unittest.TestCase):
    """L-1 on a kernel already measured at L0: no answer from the L0 cache, from by_ir, or from the frontend .bc."""

    def setUp(self):
        self.core = core = phaseorder_core()
        self.d = Path(tempfile.mkdtemp(dir=os.environ.get("TMPDIR")))
        k = self.d / "kern"
        k.mkdir()
        (k / "kernel.json").write_text(json.dumps(dict(top="t", sources=["a.c"], testbench=[])))
        (k / "a.c").write_text("void t(){}\n")
        self.kernel, self.data = str(k), self.d / "data"
        self.vitis_calls, self.opt_inputs = [], []

        def fake_vitis(kdir, meta, passes, o, run, r, frontend_cache):
            self.vitis_calls.append((o.pipeline_loops, frontend_cache.name))
            frontend_cache.parent.mkdir(parents=True, exist_ok=True)
            frontend_cache.write_bytes(b"bc")
            r.post_opt_ir_hash = "same-ir"            # identical optimised IR at every level
            r.LUT = r.FF = r.DSP = r.BRAM = 1
            r.status = "ok"

        def fake_run(cmd, timeout, **kw):
            self.opt_inputs.append(Path(str(cmd[-3])).name)
            Path(str(cmd[-1])).write_bytes(b"out")
            return Out()
        self.p = [mock.patch.object(core, "_vitis", fake_vitis), mock.patch.object(core, "_run", fake_run),
                  mock.patch.object(core, "ir_hash", lambda bc, *a, **k: "same-ir"),
                  mock.patch.object(core, "file_hash", lambda p: "opt"),
                  mock.patch.object(core.vitis_exec, "check_install", lambda *a: None)]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()
        shutil.rmtree(self.d)

    def ev(self, passes, **o):
        return self.core.evaluate(self.kernel, passes, data_dir=str(self.data), **o)

    def test_separation(self):
        r0 = self.ev(["-gvn"])
        self.assertEqual((r0.status, r0.cached), ("ok", False))
        self.assertTrue(self.ev(["-gvn"]).cached)                          # L0 cache works
        r = self.ev(["-licm"])                                             # L0 by_ir reuse works
        self.assertIsNotNone(r.dedup_of)
        self.assertEqual(len(self.vitis_calls), 1)
        # L-1, same passes: not the L0 cache entry, not the L0 frontend .bc, not by_ir
        r1 = self.ev(["-gvn"], pipeline_loops=0)
        self.assertEqual((r1.status, r1.cached, r1.dedup_of), ("ok", False, None))
        self.assertEqual(len(self.vitis_calls), 2)
        self.assertNotEqual(self.vitis_calls[0][1], self.vitis_calls[1][1])  # another frontend .bc
        self.assertEqual(self.vitis_calls[1][0], 0)
        # L-1, other passes: reuse only from L-1 results
        r2 = self.ev(["-licm"], pipeline_loops=0)
        self.assertIsNotNone(r2.dedup_of)
        self.assertNotEqual(r2.dedup_of, r.dedup_of)
        self.assertEqual(self.opt_inputs[-1], self.vitis_calls[1][1])      # opt pre-check ran on the L-1 .bc
        self.assertEqual(len(list((self.data / "frontend").glob("*.bc"))), 2)

    def test_existing_keys_unchanged(self):
        """Without the option the cache key is the pre-round3 formula."""
        core = self.core
        self.ev(["-gvn"])
        _, _, kh = core.load_kernel(self.kernel)
        o = core.Options()
        front = core._sha(core.SCHEMA, kh, core.VITIS, core.VITIS.name, o.part, o.clock_ns)
        base = core._sha(front, "opt", True, False, True)
        key = core._sha(base, json.dumps(["-gvn"]))
        self.assertTrue((self.data / "cache" / f"{key}.json").exists())
        self.assertEqual(core.SCHEMA, 2)


if __name__ == "__main__":
    unittest.main()


class C4Repeats(unittest.TestCase):
    def test_repeats_have_their_own_direct_cache_key(self):
        import importlib.util
        from common import vitis_direct as VD
        spec = importlib.util.spec_from_file_location("c4run", SRC / "experiments" / "r3_c4_impl" / "run.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        js = m.jobs_of("tpl_fir_u32_S", dict(passes="-O2", roles=["O2"]))
        b = VD.DirectBackend()
        d, _ = b.kernel_dir("tpl_fir_u32_S")
        keys = [b.cache_key(j, d) for j in js]
        self.assertEqual(len(set(keys)), 2)
        self.assertEqual([j["key_tags"] for j in js], [["repeat=1"], ["repeat=2"]])
        untagged = dict(js[0], key_tags=None)
        self.assertNotIn(b.cache_key(untagged, d), keys)       # and neither equals an earlier impl key


class LoopNames(unittest.TestCase):
    def load(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("pilotrun", SRC / "experiments" / "r3_pragma_pilot" / "run.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    def test_labelled_and_unlabelled_loops(self):
        m = self.load()
        self.assertEqual(m.label_of("hlsyn-md", "L1", "md_kernel.c", 27), "loop_i")      # label on the line before
        self.assertIsNone(m.label_of("hlsyn-2mm", "L1", "2mm_kernel.c", 16))            # Vitis: VITIS_LOOP_16_<n>

    def test_flattened_names_match_any_level(self, tmp=None):
        import re
        pat = lambda lab: rf"(?:^|_){re.escape(lab)}(?:_|$)"
        self.assertTrue(re.search(pat("fill_out"), "fill_out"))
        self.assertTrue(re.search(pat("ecb1"), "ecb1_ecb2"))
        self.assertFalse(re.search(pat("ecb1"), "ecb10"))
        self.assertTrue(re.search(r"VITIS_LOOP_16_\d+(?!\d)", "VITIS_LOOP_12_1_VITIS_LOOP_16_2"))
        self.assertFalse(re.search(r"VITIS_LOOP_16_\d+(?!\d)", "VITIS_LOOP_160_2"))


class MemoryRecord(unittest.TestCase):
    """record-memory: a run's attempts come from worker.log, matched by its direct project dir or phaseorder run dir."""
    def load(self):
        return LoopNames.load(self)

    def test_direct_attempts(self):
        m = self.load()
        j = dict(id="abc123", kernel="tpl_x", backend=None, passes=["-O2"])
        ev = [dict(id="q1", event="running", kind="synth", t=1.0, cmd="vitis-run ... /direct/proj/abc123_11_22/run.tcl"),
              dict(id="q2", event="running", kind="synth", t=2.0, cmd="vitis-run ... /direct/proj/abc123_33_44/run.tcl"),
              dict(id="q3", event="running", kind="synth", t=3.0, cmd="vitis-run ... /direct/proj/zzz999_1_2/run.tcl")]
        fin = {"q1": dict(reason="memory", detail="'bad_alloc' in the output; limit 9.3 GB per process", vmpeak_kb=8.4 * 2**20),
               "q2": dict(reason="memory", detail="'bad_alloc' in the output; limit 24 GB per process", vmpeak_kb=21.8 * 2**20),
               "q3": dict(reason="memory", detail="'bad_alloc'; limit 24 GB per process", vmpeak_kb=1)}
        att = m.memory_attempts(j, ev, fin)
        self.assertEqual([(a["limit_gb"], a["vmpeak_gb"]) for a in att], [(9.3, 8.4), (24.0, 21.8)])

    def test_phaseorder_attempts_need_same_passes(self):
        m = self.load()
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            runs = Path(t)
            for name, seq in (("k@L2-aa-1", ["-gvn"]), ("k@L2-bb-2", ["-gvn", "-licm"])):
                (runs / name).mkdir()
                (runs / name / "result.json").write_text(json.dumps(dict(
                    status="env_fail", message="memory: 'Out of Memory' in the output; limit 24 GB", pass_seq=seq)))
            ev = [dict(id="q1", event="running", kind="synth", t=1.0, cmd=f"x {runs}/k@L2-aa-1/run.tcl"),
                  dict(id="q2", event="running", kind="synth", t=2.0, cmd=f"x {runs}/k@L2-bb-2/run.tcl")]
            fin = {q: dict(reason="memory", detail="'Out of Memory' in the output; limit 24 GB per process",
                           vmpeak_kb=2**20) for q in ("q1", "q2")}
            with mock.patch.object(m.config, "RUNS_LOG_DIR", runs):
                att = m.memory_attempts(dict(id="x", kernel="k@L2", backend=None, passes=["-gvn"]), ev, fin)
        self.assertEqual(len(att), 1)
        self.assertEqual(att[0]["t"], 1.0)
