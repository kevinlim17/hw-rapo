"""Shared round3 driver rules (common/r3kit.py): resume, truncated JSONL, c3_sha256, leftovers, worker split.
No Vitis: backends are replaced by fakes."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))
from common import config, phaseorder_adapter as A, r3kit as K  # noqa: E402


def res(jid, status, msg="", backend="fake", **kw):
    return dict(id=jid, kernel="k", passes="", status=status, backend=backend, raw={"message": msg}, **kw)


class Jsonl(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(dir=os.environ.get("TMPDIR")))
        self.f = self.d / "r.jsonl"

    def tearDown(self):
        import shutil
        shutil.rmtree(self.d)

    def test_torn_last_line_without_newline(self):
        self.f.write_text('{"id": "a"}\n{"id": "b"}\n{"id": "c"')
        rows = K.load_jsonl(self.f, log=lambda m: None)
        self.assertEqual([r["id"] for r in rows], ["a", "b"])
        self.assertEqual(self.f.read_text(), '{"id": "a"}\n{"id": "b"}\n')
        self.assertEqual((self.d / "r.jsonl.torn").read_text(), '{"id": "c"\n')
        K.strict_jsonl(self.f)                      # the repaired file passes the verifier rule

    def test_torn_last_line_with_newline(self):
        self.f.write_text('{"id": "a"}\n{"id": \n')
        self.assertEqual([r["id"] for r in K.load_jsonl(self.f, log=lambda m: None)], ["a"])
        self.assertEqual((self.d / "r.jsonl.torn").read_text(), '{"id": \n')

    def test_torn_kept_when_repeated(self):
        self.f.write_text('{"id": "a"}\n{"x')
        K.load_jsonl(self.f, log=lambda m: None)
        self.f.write_text(self.f.read_text() + '{"y')
        K.load_jsonl(self.f, log=lambda m: None)
        self.assertEqual((self.d / "r.jsonl.torn").read_text(), '{"x\n{"y\n')

    def test_damage_in_the_middle_stops_without_writing(self):
        body = '{"id": "a"}\nnot json\n{"id": "c"}\n'
        self.f.write_text(body)
        with self.assertRaises(K.Stop) as cm:
            K.load_jsonl(self.f, log=lambda m: None)
        self.assertEqual(cm.exception.code, K.EXIT_CORRUPT)
        self.assertEqual(self.f.read_text(), body)
        self.assertFalse((self.d / "r.jsonl.torn").exists())

    def test_strict_fails_on_any_bad_line(self):
        self.f.write_text('{"id": "a"}\n{"id"')
        with self.assertRaises(ValueError):
            K.strict_jsonl(self.f)
        self.f.write_text('x\n{"id": "a"}\n')
        with self.assertRaises(ValueError):
            K.strict_jsonl(self.f)


class Outcomes(unittest.TestCase):
    def test_final_and_environment(self):
        for st in ("ok", "timeout", "csynth_fail", "opt_fail", "crash", "cosim_mismatch"):
            self.assertIsNone(K.env_kind(res("a", st)), st)
        # phaseorder: env_fail -> normalised 'error' with the worker's reason in the message
        self.assertEqual(K.env_kind(res("a", "error", "worker_lost: the Vitis worker stopped during the job")), "retry")
        self.assertEqual(K.env_kind(res("a", "error", "memory: failed with 9.0 GB")), "retry")
        self.assertEqual(K.env_kind(res("a", "error", "disk: only 2.9 GB free, the worker needs 3 GB")), "disk")
        # direct backend: run_vitis raises ExecError(problem) -> 'error' with 'ExecError: disk: ...'
        self.assertEqual(K.env_kind(dict(id="a", status="error", raw={"error": "ExecError: disk: the disk filled up"})),
                         "disk")
        self.assertEqual(K.env_kind(res("a", "error", "disk full during the run")), "disk")
        # the normaliser really turns phaseorder's env_fail into 'error' with that message
        n = A.normalize({"status": "env_fail", "message": "worker_lost: x"}, None)
        self.assertEqual((n["status"], K.env_kind(n)), ("error", "retry"))


class C3(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(dir=os.environ.get("TMPDIR")))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.d)

    def test_pin_and_existing_result(self):
        (self.d / "c3_feasible.json").write_text("changed")
        with self.assertRaises(K.Stop) as cm:
            K.c3_check(self.d)
        self.assertEqual(cm.exception.code, K.EXIT_C3)
        self.assertEqual(K.c3_check(self.d, rescore=True), K.sha256(self.d / "c3_feasible.json"))
        with mock.patch.object(K, "C3_SHA256", K.sha256(self.d / "c3_feasible.json")):
            out = self.d / "x.json"
            self.assertEqual(K.c3_check(self.d, out), K.C3_SHA256)
            out.write_text(json.dumps({"c3_sha256": "0" * 64}))
            with self.assertRaises(K.Stop):
                K.c3_check(self.d, out)
            out.write_text(json.dumps({"c3_sha256": K.C3_SHA256}))
            K.c3_check(self.d, out)

    def test_real_file_matches_pin(self):
        self.assertEqual(K.sha256(SRC.parent / "results" / "c3_feasible.json"), K.C3_SHA256)


class FakeBackend:
    calls = []

    def __init__(self, outcome):
        self.outcome = outcome

    def run(self, jobs, workers, log):
        FakeBackend.calls.append([j["id"] for j in jobs])
        return [self.outcome(j) for j in jobs]


class Runner(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(dir=os.environ.get("TMPDIR")))
        self.work = self.d / "direct"
        (self.work / "proj").mkdir(parents=True)
        self.p = [mock.patch.object(config, "DIRECT_WORK", self.work),
                  mock.patch.object(K, "SHARES", self.d / "shares.json")]
        for p in self.p:
            p.start()
        FakeBackend.calls = []
        self.jobs = [dict(id=f"j{i}", kernel="k", passes=[], backend="fake") for i in range(4)]

    def tearDown(self):
        for p in self.p:
            p.stop()
        import shutil
        shutil.rmtree(self.d)

    def go(self, outcome):
        with mock.patch.object(A, "get_backend", lambda b: FakeBackend(outcome)):
            return K.run(self.d, self.jobs, "t", 4, log=lambda m: None)

    def results(self):
        return K.strict_jsonl(self.d / "results" / "results.jsonl")

    def test_resume_keeps_final_and_remeasures_environment(self):
        plan = {"j0": "ok", "j1": "timeout", "j2": "worker_lost", "j3": "memory"}
        out = lambda j: res(j["id"], plan[j["id"]]) if plan[j["id"]] in K.FINAL else res(j["id"], "error",
                                                                                       f"{plan[j['id']]}: x")
        self.assertEqual(self.go(out), K.EXIT_LEFT)
        self.assertEqual(sorted(r["id"] for r in self.results()), ["j0", "j1"])
        plan.update(j2="ok", j3="csynth_fail")
        self.assertEqual(self.go(out), K.EXIT_OK)
        self.assertEqual(FakeBackend.calls[-1], ["j2", "j3"])         # timeout j1 is not submitted again
        self.assertEqual(self.go(out), K.EXIT_OK)
        self.assertEqual(len(FakeBackend.calls), 2)                    # nothing left: no new job at all
        self.assertFalse(any(r["status"] == "error" for r in self.results()))

    def test_disk_stops_and_resumes(self):
        out = lambda j: res(j["id"], "error", "disk: only 2.5 GB free") if j["id"] == "j1" else res(j["id"], "ok")
        self.assertEqual(self.go(out), K.EXIT_DISK)
        self.assertNotIn("j1", [r["id"] for r in self.results()])
        self.assertEqual(self.go(lambda j: res(j["id"], "ok")), K.EXIT_OK)
        self.assertEqual(FakeBackend.calls[-1], ["j1"])

    def test_dry_run_counts_and_touches_nothing(self):
        self.go(lambda j: res(j["id"], "ok") if j["id"] != "j2" else res(j["id"], "error", "worker_lost: x"))
        (self.work / "proj" / "j2_1_2").mkdir()
        before = (self.d / "results" / "results.jsonl").read_bytes()
        K.DRY_TODO.clear()
        with mock.patch.dict(os.environ, {"R3_DRY": "1"}):
            self.assertEqual(self.go(lambda j: res(j["id"], "ok")), K.EXIT_LEFT)
        self.assertEqual(K.DRY_TODO, ["j2"])
        self.assertEqual(len(FakeBackend.calls), 1)                   # nothing submitted
        self.assertTrue((self.work / "proj" / "j2_1_2").exists())     # leftovers stay visible to the check
        self.assertEqual((self.d / "results" / "results.jsonl").read_bytes(), before)

    def test_torn_result_is_measured_again(self):
        self.go(lambda j: res(j["id"], "ok"))
        f = self.d / "results" / "results.jsonl"
        f.write_text(f.read_text()[:-20])                            # cut the last line
        self.assertEqual(self.go(lambda j: res(j["id"], "ok")), K.EXIT_OK)
        self.assertEqual(FakeBackend.calls[-1], ["j3"])
        self.assertTrue((self.d / "results" / "results.jsonl.torn").exists())

    def test_leftovers_of_own_jobs_only(self):
        (self.work / "proj" / "j2_123_456").mkdir()
        (self.work / "proj" / "other_1_2").mkdir()
        self.go(lambda j: res(j["id"], "ok"))
        self.assertFalse((self.work / "proj" / "j2_123_456").exists())
        self.assertTrue((self.work / "proj" / "other_1_2").exists())

    def test_worker_share_file(self):
        self.assertEqual(K.workers("t", 5), 5)
        K.SHARES.write_text(json.dumps({"t": 9}))
        self.assertEqual(K.workers("t", 5), 9)
        self.assertEqual(K._split({"phaseorder": 300.0, "direct": 100.0}, 8), {"phaseorder": 6, "direct": 2})
        self.assertEqual(sum(K._split({"a": 1.0, "b": 1000.0}, 3).values()), 3)


if __name__ == "__main__":
    unittest.main()
