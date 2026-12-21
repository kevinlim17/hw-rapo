"""python3 -m unittest discover -s container/tests      (real worker processes, fake tools, no Vitis; about 40 s)"""
import concurrent.futures as cf
import fcntl
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import vitis_exec as X  # noqa: E402
import worker as W  # noqa: E402

PY = "/usr/bin/python3"
CONFIG = dict(synth_slots=3, tool_slots=2, cpu_cores=2, vm_limit_gb=1, min_free_gb=0)


class Base(unittest.TestCase):
    config = CONFIG

    def setUp(self):
        self.td = pathlib.Path(tempfile.mkdtemp(prefix="vitis-worker-test-"))
        self.addCleanup(shutil.rmtree, self.td, True)
        self.code, self.q, self.work = self.td / "code", self.td / "q", self.td / "work"
        for d in (self.code, self.q, self.work, self.td / "Xilinx/Vitis/2024.2"):
            d.mkdir(parents=True)
        for f in ("worker.py", "vitis_exec.py"):
            shutil.copy(HERE / f, self.code)
        vitis = self.td / "Xilinx/Vitis/2024.2"
        (vitis / "settings64.sh").write_text("")
        (vitis / "opt").write_text("fake opt")
        self.identity = dict(vitis=str(vitis), version="2024.2", opt=str(vitis / "opt"), opt_sha256="",
                             **{f"opt_hash_{k}": f(b"fake opt") for k, f in X.HASHES.items()})
        self.write("tool_identity.json", self.identity)
        self.write("worker.json", self.config)
        env = mock.patch.dict(os.environ, VITIS_EXEC="queue", VITIS_QUEUE=str(self.q), VITIS_SHARED=str(self.work))
        env.start()
        self.addCleanup(env.stop)
        ident = mock.patch.object(X, "IDENTITY", self.identity)
        ident.start()
        self.addCleanup(ident.stop)

    def write(self, name, obj):
        X.write_json(self.code / name, obj)

    def start(self, wait=True):
        p = subprocess.Popen([PY, str(self.code / "worker.py")], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.addCleanup(p.stderr.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        end = time.time() + 10
        while wait and not (self.q / "worker.state.json").exists() and time.time() < end:
            time.sleep(0.02)
        return p

    def py(self, code, **kw):
        return X.run([PY, "-c", code], **{"timeout": 20, "cwd": self.work, **kw})

    def events(self, name):
        f = self.q / "worker.log"
        return [e for e in map(json.loads, f.read_text().splitlines()) if e["event"] == name] if f.exists() else []

    def until(self, cond, limit=10):
        t = time.time()
        while not cond():
            self.assertLess(time.time() - t, limit, "condition not reached")
            time.sleep(0.02)
        return time.time() - t


class TestRun(Base):
    def setUp(self):
        super().setUp()
        self.w = self.start()

    def test_same_outcome_as_local(self):
        code = "import os,sys;print(os.getcwd(), os.environ.get('A'), 'HOME' in os.environ);sys.stderr.write('e');sys.exit(3)"
        for split in (False, True):
            for env in ({"A": "x y=z", "HOME": None}, {"A": 5}):
                q = self.py(code, split=split, env=env)
                with mock.patch.dict(os.environ, VITIS_EXEC="local"):
                    l = self.py(code, split=split, env=env)
                self.assertEqual((q.rc, q.reason, q.stdout, q.stderr), (l.rc, l.reason, l.stdout, l.stderr))
        log = self.work / "log"
        self.assertEqual((self.py("print(1)", log=log).stdout, log.read_text()), (b"", "1\n"))
        self.assertEqual(self.py("import os;os.kill(os.getpid(),11)").rc, -11)
        self.assertEqual(list((self.q / "jobs").iterdir()), [])

    def test_limits_and_live_config(self):
        code = "import os,resource,time;print(len(os.sched_getaffinity(0)),resource.getrlimit(resource.RLIMIT_AS)[0]);time.sleep(.4)"

        def load(n):
            seen = len(self.events("running"))
            with cf.ThreadPoolExecutor(n * 2) as ex:
                rs = list(ex.map(lambda i: self.py(code, kind=X.KINDS[i % 2]), range(n * 2)))
            ids = {e["id"]: e for e in self.events("running")[seen:]}
            ends = {e["id"]: e["t"] for e in self.events("finished")}
            top = {}
            for k in X.KINDS:
                span = [(e["t"], ends[i]) for i, e in ids.items() if e["kind"] == k]
                top[k] = max(sum(a <= t < b for a, b in span) for t, _ in span)
            self.assertEqual({r.reason for r in rs}, {"exit"})
            return top, {r.text.strip() for r in rs}
        self.assertEqual(load(8), ({"synth": 3, "tool": 2}, {"2 1000000000"}))
        (self.code / "worker.json").write_text("{broken")
        self.assertEqual(load(5), ({"synth": 3, "tool": 2}, {"2 1000000000"}))       # last good values
        self.write("worker.json", dict(CONFIG, synth_slots=-1))
        self.assertEqual(load(4)[0], {"synth": 3, "tool": 2})
        self.write("worker.json", dict(synth_slots=1, tool_slots=4, cpu_cores=1, vm_limit_gb=2, min_free_gb=0))
        self.assertEqual(load(6), ({"synth": 1, "tool": 4}, {"1 2000000000"}))
        self.write("worker.json", dict(CONFIG, min_free_gb=1e5))
        r = self.py("print(1)")
        self.assertEqual((r.reason, r.env_problem), ("disk", True))

    def test_memory(self):
        r = self.py("import sys;sys.stderr.write('std::bad_alloc');sys.exit(1)")
        self.assertEqual(r.reason, "memory")
        (self.work / "opt.log").write_text("LLVM ERROR: out of memory")
        self.assertEqual(self.py("import sys;sys.exit(1)", scan=[self.work / "opt.log"]).reason, "memory")
        self.assertEqual(self.py("x=bytearray(3*10**9)").reason, "exit")             # MemoryError, far below the limit
        r = self.py("import mmap,sys,time;m=mmap.mmap(-1,95*10**7);time.sleep(.3);sys.exit(1)")
        self.assertEqual(r.reason, "memory", r)                                      # peak within 10% of the limit
        r = self.py("import mmap,time;m=mmap.mmap(-1,95*10**7);time.sleep(.3);print('out of memory')")
        self.assertEqual((r.reason, r.rc), ("exit", 0))                              # it succeeded, so no problem
        self.assertGreater(r.vmpeak_kb * 1024, 0.9e9)
        self.assertEqual(self.py("import sys;sys.exit('No space left on device')").reason, "disk")

    HYDRA = ("import os,subprocess,sys,time\n"
             "subprocess.Popen(['setsid','sleep','300']);subprocess.Popen(['env','-i','setsid','/bin/sleep','300'])\n"
             "print(os.environ['VITIS_JOB_ID'],flush=True);time.sleep(float(sys.argv[1]))")

    def job_gone(self, jid, limit):
        return self.until(lambda: not W.members(jid), limit)

    def test_timeout_and_leftovers(self):
        t = time.time()
        r = X.run([PY, "-c", self.HYDRA, "300"], timeout=1, cwd=self.work)
        self.assertEqual(r.reason, "timeout")
        self.assertLess(time.time() - t, 5)
        self.assertEqual(W.members(r.text.strip()), set())
        r = X.run([PY, "-c", self.HYDRA, "0"], timeout=20, cwd=self.work)            # background processes of a normal end
        self.assertEqual((r.reason, W.members(r.text.strip())), ("exit", set()))

    def client(self, seconds="300"):
        code = "import signal;signal.signal(signal.SIGINT,signal.default_int_handler)\n" \
               f"import sys;sys.path.insert(0,{str(self.code)!r});import vitis_exec as X\n" \
               f"X.run([{PY!r},'-c',{self.HYDRA!r},{seconds!r}],timeout=100,cwd={str(self.work)!r},log={str(self.work / 'l')!r})"
        p = subprocess.Popen([PY, "-c", code], stderr=subprocess.DEVNULL)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        self.until(lambda: (self.work / "l").exists() and (self.work / "l").read_text().strip())
        return p, (self.work / "l").read_text().strip()

    def test_dead_or_interrupted_client(self):
        for sig in (signal.SIGKILL, signal.SIGINT):
            with self.subTest(sig=sig):
                (self.work / "l").unlink(missing_ok=True)
                p, jid = self.client()
                self.assertGreaterEqual(len(W.members(jid)), 2)
                p.send_signal(sig)
                self.job_gone(jid, 5)
                self.until(lambda: any(e["id"] == jid and e["reason"] == "cancelled" for e in self.events("finished")))

    def test_waiting_does_not_count(self):
        self.write("worker.json", dict(CONFIG, tool_slots=1))
        with cf.ThreadPoolExecutor(3) as ex:
            rs = list(ex.map(lambda _: self.py("import time;time.sleep(1)", timeout=1.8), range(3)))
        self.assertEqual([r.reason for r in rs], ["exit"] * 3)
        self.assertGreater(max(r.queued_s for r in rs), 1.8)

    def raw(self, text, name=None):
        """A job file written by hand, as a broken client would. Ids are never reused."""
        name = name or uuid.uuid4().hex
        text = text.replace("0" * 32, name)
        d = self.q / "jobs" / name
        stage = self.q / "staging" / name
        stage.mkdir()
        with open(stage / "client.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            (stage / "job.json").write_text(text)
            os.rename(stage, d)
            self.until((d / "result.json").exists, 5)
            r = json.loads((d / "result.json").read_text())
        shutil.rmtree(d)
        return r["reason"], r["detail"]

    def test_bad_jobs_are_refused(self):
        good = dict(id="0" * 32, worker=X.worker_state()["instance"], cmd=["true"], cwd=str(self.work), env={}, timeout_s=5,
                    kind="tool", log=None, split=False, paths=[], scan=[])
        self.assertEqual(self.raw(json.dumps(good))[0], "exit")
        for text in ("", "{", "[]", "{}", "[" * 100000, json.dumps(dict(good, env={"A": "x" * 1_000_001}))):
            self.assertEqual(self.raw(text)[0], "rejected", text[:50])
        for k, v in dict(id="1" * 32, cmd=[], cwd="/tmp", env={"A=B": "1"}, timeout_s=-1, kind="other", log="/etc/x", split=1,
                         paths=["/home"], scan=["/etc/passwd"]).items():
            self.assertEqual(self.raw(json.dumps({**good, k: v}))[0], "rejected", k)
        self.assertEqual(self.raw(json.dumps(good), name="x")[0], "rejected")
        self.assertEqual(self.raw(json.dumps(dict(good, worker="old")))[0], "worker_lost")
        for kw in (dict(paths=[self.work / "none"]), dict(cwd=self.work / "none"), dict(log=self.work / "none/x")):
            self.assertEqual(self.py("print(1)", **kw).reason, "rejected", kw)
        self.assertEqual(X.run(["no-such-tool"], timeout=5).reason, "rejected")
        self.assertEqual(X.run(["cat", "/home/x"], timeout=5).reason, "rejected")
        self.assertEqual(self.py("print(1)").reason, "exit")                         # still serving


class TestLifecycle(Base):
    def test_no_worker(self):
        t = time.time()
        r = self.py("print(1)")
        self.assertEqual((r.reason, r.env_problem), ("unavailable", True))
        self.assertLess(time.time() - t, 3)

    def test_worker_dies_or_stops_during_a_job(self):
        for sig in (signal.SIGKILL, signal.SIGTERM):
            with self.subTest(sig=sig), cf.ThreadPoolExecutor(1) as ex:
                n = len(self.events("running"))
                w = self.start()
                f = ex.submit(self.py, "import time;print('HLS 200-10',flush=True);time.sleep(8)")
                self.until(lambda: len(self.events("running")) > n)
                t = time.time()
                w.send_signal(sig)
                self.assertEqual(f.result().reason, "worker_lost")
                self.assertLess(time.time() - t, 5)
                w.wait()
                (self.q / "worker.state.json").unlink(missing_ok=True)

    def test_leftover_jobs_are_failed_not_run(self):
        d = self.q / "jobs" / ("a" * 32)
        d.mkdir(parents=True)
        (d / "job.json").write_text("{}")
        self.start()
        self.assertEqual(json.loads((d / "result.json").read_text())["reason"], "worker_lost")
        self.assertEqual(self.events("running"), [])
        self.until(lambda: not d.exists(), 15)                                       # nobody waits for it

    def test_one_worker_per_queue(self):
        self.start()
        p = self.start(wait=False)
        self.assertEqual(p.wait(15), 3)
        self.assertEqual(self.py("print(1)").text, "1\n")

    def test_wrong_tool_or_config_refuses_to_start(self):
        self.write("tool_identity.json", dict(self.identity, opt_hash_direct="0" * 24))
        self.assertEqual(self.start(wait=False).wait(10), 2)
        self.assertIn("tool_identity.json", self.events("refused_to_start")[-1]["reason"])
        self.write("tool_identity.json", self.identity)
        self.write("worker.json", {})
        self.assertEqual(self.start(wait=False).wait(10), 2)
        self.assertEqual(self.py("print(1)").reason, "unavailable")


class TestClient(Base):
    def test_identity(self):
        self.assertEqual(X.opt_hash(self.identity["opt"], "direct"), X.hash_direct(b"fake opt"))
        os.unlink(self.identity["opt"])
        self.assertEqual(X.opt_hash(self.identity["opt"], "direct"), X.hash_direct(b"fake opt"))    # pinned
        for f in (lambda: X.opt_hash(self.td / "other_opt", "direct"), lambda: X.check_install("/other/settings64.sh")):
            with self.assertRaisesRegex(X.ExecError, "PHASEORDER_VITIS"):
                f()
        with mock.patch.dict(os.environ, VITIS_EXEC="local"):
            for f in (lambda: X.opt_hash(self.identity["opt"], "direct"), lambda: X.check_install(self.td / "settings64.sh")):
                with self.assertRaisesRegex(X.ExecError, "VITIS_EXEC=queue"):
                    f()
        with mock.patch.dict(os.environ, VITIS_EXEC="docker"), self.assertRaises(X.ExecError):
            X.mode()


if __name__ == "__main__":
    unittest.main()
