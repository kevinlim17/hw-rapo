#!/usr/bin/env python3
"""Runs the jobs of container/vitis_exec.py, one worker per queue.  Python 3.10+, standard library only.

  worker.py                 serve the queue until SIGTERM
  worker.py --pids JOB      print the processes of a job (used by verify.py)

Environment: VITIS_QUEUE, VITIS_SHARED (':'-separated directories that clients and worker see under the same
path), VITIS_WORKER_CONFIG (default: worker.json next to this file; read again before every job).
"""
from __future__ import annotations

import collections
import contextlib
import dataclasses
import fcntl
import json
import locale
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
import uuid

import vitis_exec as X

MARK = "VITIS_JOB_ID"
JOB_ID = re.compile(r"[0-9a-f]{32}")
SYSTEM = ("/usr", "/bin", "/lib", "/lib64", "/etc", "/dev")
# the last one: the dynamic loader found no room for a library
MEMORY_TEXT = re.compile(rb"bad_alloc|out of memory|cannot allocate memory|failed to map segment from shared object", re.I)
DISK_TEXT = b"No space left on device"
SCAN_BYTES = 8_000_000
MAX_TIMEOUT_S = 7 * 24 * 3600


# ------------------------------------------------------------------- config

@dataclasses.dataclass(frozen=True)
class Config:
    synth_slots: int      # concurrent vitis-run / Vivado jobs
    tool_slots: int       # concurrent opt / clang / llvm-dis calls
    cpu_cores: int        # all jobs together stay on this many cores
    vm_limit_gb: float    # virtual memory per process, 1e9 bytes
    min_free_gb: float    # no new job below this, 1e9 bytes

    @classmethod
    def load(cls, path):
        d = json.loads(pathlib.Path(path).read_text())
        names = {f.name for f in dataclasses.fields(cls)}
        if not isinstance(d, dict) or set(d) != names:
            raise ValueError(f"need exactly these keys: {', '.join(sorted(names))}")
        for k, v in d.items():
            whole = k in ("synth_slots", "tool_slots", "cpu_cores")
            if isinstance(v, bool) or not isinstance(v, int if whole else (int, float)):
                raise ValueError(f"{k} must be a {'whole ' if whole else ''}number")
            if not (v >= 0 if k == "min_free_gb" else v > 0) or v > 1e6:
                raise ValueError(f"{k} is out of range: {v}")
        return cls(**d)


# ---------------------------------------------------------------- processes

def _read(path) -> bytes:
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return b""


def processes() -> dict:
    """pid -> (parent, session, job id or None); zombies are left out."""
    out = {}
    for n in os.listdir("/proc"):
        if not n.isdigit():
            continue
        stat = _read(f"/proc/{n}/stat")
        if not stat:
            continue
        f = stat[stat.rindex(b")") + 2:].split()
        if f[0] in (b"Z", b"X"):
            continue
        m = re.search(rb"(?:^|\0)" + MARK.encode() + rb"=([0-9a-f]{32})", _read(f"/proc/{n}/environ"))
        out[int(n)] = (int(f[1]), int(f[3]), m and m[1].decode())
    return out


def members(jid, session=None, procs=None) -> set:
    """Processes of a job: marked in their environment, in its session, or children of those."""
    procs = processes() if procs is None else procs
    found = {p for p, (_, s, j) in procs.items() if j == jid or (session and s == session)}
    grew = True
    while grew:
        more = {p for p, (parent, _, _) in procs.items() if parent in found} - found
        found |= more
        grew = bool(more)
    return found


def kill_job(jid, session, limit_s=9.0) -> int:
    """SIGKILL everything the job started; returns how many are left."""
    end = time.monotonic() + limit_s
    while True:
        left = members(jid, session)
        if not left or time.monotonic() > end:
            return len(left)
        for p in left:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(p, signal.SIGKILL)
        time.sleep(0.03)


def vm_peak_kb(pid) -> int:
    m = re.search(rb"VmPeak:\s*(\d+)", _read(f"/proc/{pid}/status"))
    return int(m[1]) if m else 0


# --------------------------------------------------------------------- jobs

class Rejected(Exception):
    pass


class Stale(Exception):
    pass


def inside(path, roots) -> bool:
    p = os.path.normpath(path)
    return any(p == r or p.startswith(r + "/") for r in roots)


def load_job(d, instance, shared) -> dict:
    """Read and check job.json. The boundary is the container; these checks catch mistakes, not attacks."""
    f = d / "job.json"
    try:
        if f.is_symlink() or not f.is_file():
            raise Rejected("no job.json")
        if f.stat().st_size > X.MAX_JOB_BYTES:
            raise Rejected(f"job.json is larger than {X.MAX_JOB_BYTES} bytes")
        j = json.loads(f.read_text())
    except (OSError, ValueError, RecursionError) as e:
        raise Rejected(f"job.json is not readable: {e}")
    text = lambda v: isinstance(v, str) and "\0" not in v
    texts = lambda v: isinstance(v, list) and all(map(text, v))
    optional = lambda v: v is None or text(v)
    checks = dict(
        id=lambda v: v == d.name, worker=text, cmd=lambda v: texts(v) and bool(v) and bool(v[0]), cwd=optional,
        env=lambda v: isinstance(v, dict) and all(text(k) and k and "=" not in k and optional(x) for k, x in v.items()),
        timeout_s=lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v <= MAX_TIMEOUT_S,
        kind=lambda v: v in X.KINDS, log=optional, split=lambda v: isinstance(v, bool), paths=texts, scan=texts)
    if not isinstance(j, dict) or set(j) != set(checks):
        raise Rejected("job.json does not have the expected fields")
    for k, ok in checks.items():
        if not ok(j[k]):
            raise Rejected(f"bad value for {k}")
    if j["worker"] != instance:
        raise Stale("the job was meant for an earlier worker")
    visible = (*shared, X.IDENTITY["vitis"].rsplit("/", 2)[0], *SYSTEM)
    for p in [*j["paths"], *(a for a in j["cmd"] if a.startswith("/"))]:
        if not inside(p, visible):
            raise Rejected(f"not shared with the worker: {p}")
    for p in filter(None, [j["cwd"], j["log"], *j["scan"]]):
        if not inside(p, shared):
            raise Rejected(f"not shared with the worker: {p}")
    for p in j["paths"]:
        if not os.path.exists(p):
            raise Rejected(f"the worker does not see {p}")
    if j["cwd"] and not os.path.isdir(j["cwd"]):
        raise Rejected(f"the worker does not see the directory {j['cwd']}")
    if j["log"] and not os.path.isdir(os.path.dirname(j["log"])):
        raise Rejected(f"the worker does not see the directory of {j['log']}")
    if not shutil.which(j["cmd"][0]):
        raise Rejected(f"no such program in the worker: {j['cmd'][0]}")
    return j


class Worker:
    def __init__(self):
        self.q = X.queue_dir()
        self.shared = [os.path.normpath(p) for p in os.environ.get("VITIS_SHARED", "").split(":") if p]
        self.shared.append(str(self.q))
        self.config_path = pathlib.Path(os.environ.get("VITIS_WORKER_CONFIG", X.HERE / "worker.json"))
        self.config, self.config_error = None, None
        self.instance = uuid.uuid4().hex
        self.stop = threading.Event()
        self.mutex = threading.Lock()
        self.waiting = {k: collections.OrderedDict() for k in X.KINDS}
        self.running = {k: set() for k in X.KINDS}
        self.known = set()
        self.peaks = {}           # job id -> largest VmPeak in kB
        self.cores = sorted(os.sched_getaffinity(0))

    # ---- start and stop

    def log(self, event, **kw):
        line = json.dumps(dict(t=round(time.time(), 3), event=event, **kw))
        with self.mutex:
            print(line, flush=True)
            with open(self.q / "worker.log", "a") as f:
                f.write(line + "\n")

    def serve(self) -> int:
        for n in ("jobs", "staging", "tmp"):
            (self.q / n).mkdir(parents=True, exist_ok=True)
        lock = open(self.q / "worker.lock", "a")
        end = time.monotonic() + 5              # a client may be probing the lock right now
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > end:
                    print(f"another worker already serves {self.q}", file=sys.stderr)
                    return 3
                time.sleep(0.1)
        state = self.q / "worker.state.json"
        state.unlink(missing_ok=True)
        old = self.q / "worker.log"
        if old.exists() and old.stat().st_size > 50e6:
            os.replace(old, self.q / "worker.log.1")
        try:
            self.config = Config.load(self.config_path)
            self.check_tools()
        except Exception as e:
            self.log("refused_to_start", reason=str(e))
            return 2
        self.clean_up()
        signal.signal(signal.SIGTERM, lambda *_: self.stop.set())
        signal.signal(signal.SIGINT, lambda *_: self.stop.set())
        X.write_json(state, dict(instance=self.instance, started=time.time(), shared=self.shared,
                                 container=os.environ.get("VITIS_CONTAINER") == "1"))
        self.log("started", instance=self.instance, config=dataclasses.asdict(self.config), cores=len(self.cores))
        threading.Thread(target=self.watch_memory, daemon=True).start()
        checked = 0.0
        while not self.stop.is_set():
            try:
                self.take_new()
                if time.monotonic() > checked + 0.5:
                    self.drop_abandoned()
                    checked = time.monotonic()
                self.start_waiting()
            except OSError:
                self.log("error", detail=traceback.format_exc()[-1500:])
                time.sleep(1)
            self.stop.wait(0.02)
        self.log("stopping")
        for k in X.KINDS:
            for d in self.waiting[k]:
                self.finish(d, reason="worker_lost", detail="the Vitis worker was stopped")
        end = time.monotonic() + 9
        while any(self.running.values()) and time.monotonic() < end:
            time.sleep(0.05)
        state.unlink(missing_ok=True)
        self.log("stopped")
        return 0

    def check_tools(self):
        """The clients build cache keys from tool_identity.json, so it must describe this installation."""
        ident = X.IDENTITY
        for p in (ident["vitis"] + "/settings64.sh", ident["opt"]):
            if not os.path.isfile(p):
                raise RuntimeError(f"{p} is missing: is the Vitis installation mounted?")
        try:
            locale.setlocale(locale.LC_ALL, "en_US.UTF-8")      # vitis-run aborts without it
            locale.setlocale(locale.LC_ALL, "C.UTF-8")
        except locale.Error:
            raise RuntimeError("the locale en_US.UTF-8 is missing: rebuild the image (worker.sh build)")
        data = pathlib.Path(ident["opt"]).read_bytes()
        for style, f in X.HASHES.items():
            if f(data) != ident[f"opt_hash_{style}"]:
                raise RuntimeError(f"the installed opt ({style} hash {f(data)}) is not the one in tool_identity.json "
                                   f"({ident[f'opt_hash_{style}']}): results would get wrong cache keys")

    def clean_up(self):
        """Whatever an earlier worker left is reported as failed, never run again."""
        for d in (self.q / "jobs").iterdir():
            if not (d / "result.json").exists() and d.is_dir():
                self.finish(d, reason="worker_lost", detail="left over from an earlier worker")
        for d in (self.q / "staging").iterdir():
            if not X.lock_is_held(d / "client.lock") and time.time() - d.stat().st_mtime > 60:
                shutil.rmtree(d, ignore_errors=True)

    # ---- scheduling

    def current_config(self) -> Config:
        """worker.json as it is now; a broken file keeps the last good values."""
        try:
            new, err = Config.load(self.config_path), None
        except Exception as e:
            new, err = self.config, f"{type(e).__name__}: {e}"
        if err != self.config_error:
            self.config_error = err
            if err:
                self.log("config_ignored", reason=err, still=dataclasses.asdict(self.config))
        if new != self.config:
            self.config = new
            self.log("config", config=dataclasses.asdict(new))
        return self.config

    def finish(self, d, rc=None, reason="exit", detail="", vmpeak_kb=0, queued_s=0.0):
        with contextlib.suppress(FileNotFoundError):
            X.write_json(d / "result.json", dict(rc=rc, signal=-rc if rc is not None and rc < 0 else None, reason=reason,
                                                 detail=detail, vmpeak_kb=vmpeak_kb, queued_s=round(queued_s, 3)))
        self.log("finished", id=d.name, rc=rc, reason=reason, detail=detail[:300], vmpeak_kb=vmpeak_kb)

    def take_new(self):
        names = set(os.listdir(self.q / "jobs"))
        self.known &= names
        new = []
        for n in names - self.known:
            with contextlib.suppress(FileNotFoundError):
                new.append(((self.q / "jobs" / n).stat().st_ctime, n))
        for _, n in sorted(new):
            self.known.add(n)
            d = self.q / "jobs" / n
            if not d.is_dir() or (d / "result.json").exists():
                continue
            try:
                if not JOB_ID.fullmatch(n):
                    raise Rejected("bad job id")
                job = load_job(d, self.instance, self.shared)
            except Rejected as e:
                self.finish(d, reason="rejected", detail=str(e))
            except Stale as e:
                self.finish(d, reason="worker_lost", detail=str(e))
            else:
                self.waiting[job["kind"]][d] = (job, time.monotonic())

    @staticmethod
    def abandoned(d) -> bool:
        return (d / "cancel").exists() or not X.lock_is_held(d / "client.lock")

    def drop_abandoned(self):
        for k in X.KINDS:
            for d in [d for d in self.waiting[k] if self.abandoned(d)]:
                del self.waiting[k][d]
                self.finish(d, reason="cancelled", detail="the client went away before the job started")
        for n in self.known:            # clients remove their own directories; do it for those that died
            d = self.q / "jobs" / n
            if (d / "result.json").exists() and not X.lock_is_held(d / "client.lock"):
                with contextlib.suppress(OSError):
                    if time.time() - (d / "result.json").stat().st_mtime > 10:
                        shutil.rmtree(d, ignore_errors=True)

    def start_waiting(self):
        if not any(self.waiting.values()):
            return
        cfg = self.current_config()
        for k, slots in (("synth", cfg.synth_slots), ("tool", cfg.tool_slots)):
            while self.waiting[k] and len(self.running[k]) < slots:
                d, (job, since) = self.waiting[k].popitem(last=False)
                self.running[k].add(d)
                threading.Thread(target=self.run_job, args=(d, job, cfg, time.monotonic() - since), daemon=True).start()

    def watch_memory(self):
        while True:
            busy = {d.name for k in X.KINDS for d in list(self.running[k])}
            if busy:
                procs = processes()
                for jid in busy:
                    for p in members(jid, procs=procs):
                        self.peaks[jid] = max(self.peaks.get(jid, 0), vm_peak_kb(p))
            time.sleep(0.2)

    # ---- one job

    def run_job(self, d, job, cfg, queued_s):
        result = dict(reason="worker_lost", detail="internal error in the worker")
        try:
            result = self.execute(d, job, cfg)
        except Exception:
            result["detail"] = traceback.format_exc()[-1500:]
        finally:
            self.finish(d, queued_s=queued_s, **result)
            self.peaks.pop(d.name, None)
            self.running[job["kind"]].discard(d)

    def execute(self, d, job, cfg) -> dict:
        jid, cwd = d.name, job["cwd"] or str(d)
        if self.abandoned(d):
            return dict(reason="cancelled", detail="the client went away before the job started")
        free = shutil.disk_usage(cwd).free / 1e9
        if free < cfg.min_free_gb:
            return dict(reason="disk", detail=f"only {free:.1f} GB free, the worker needs {cfg.min_free_gb:g} GB to start a job")
        limit = int(cfg.vm_limit_gb * 1e9)
        cores = ",".join(map(str, self.cores[:cfg.cpu_cores]))
        # the job's variables are set by env(1), so that they (LD_LIBRARY_PATH) do not reach prlimit and taskset
        change = [x for k, v in job["env"].items() if v is None for x in ("-u", k)]
        change += [f"{k}={v}" for k, v in job["env"].items() if v is not None]
        cmd = ["prlimit", f"--as={limit}", "taskset", "-c", cores, "env", *change, *job["cmd"]]
        out, err = pathlib.Path(job["log"] or d / "out"), d / "err"
        self.log("running", id=jid, kind=job["kind"], cmd=" ".join(job["cmd"])[:300], limits=dataclasses.asdict(cfg))
        with open(out, "wb") as fo, open(err, "wb") if job["split"] else contextlib.nullcontext(subprocess.STDOUT) as fe:
            p = subprocess.Popen(cmd, cwd=cwd, env=X.merged_env({MARK: jid}), stdin=subprocess.DEVNULL, stdout=fo,
                                 stderr=fe, start_new_session=True)
        (d / "started").touch()
        start, look = time.monotonic(), time.monotonic() + 0.5
        reason, detail, peak = "exit", "", 0
        while True:
            peak = max(peak, vm_peak_kb(p.pid))
            try:
                p.wait(timeout=min(0.05, max(0.001, start + job["timeout_s"] - time.monotonic())))
                break
            except subprocess.TimeoutExpired:
                pass
            now = time.monotonic()
            if now >= start + job["timeout_s"]:
                reason, detail = "timeout", f"no result within {job['timeout_s']:g} s"
            elif self.stop.is_set():
                reason, detail = "worker_lost", "the Vitis worker was stopped during the job"
            elif now >= look:
                look = now + 0.5
                if self.abandoned(d):
                    reason, detail = "cancelled", "the client went away"
            if reason != "exit":
                break
        left = kill_job(jid, p.pid)         # also background processes that outlived a normal end
        with contextlib.suppress(subprocess.TimeoutExpired):
            p.wait(timeout=1)
        if left:
            self.log("not_killed", id=jid, processes=left)
        peak = max(peak, self.peaks.get(jid, 0))
        if reason == "exit" and p.returncode != 0:
            text = b"\0".join(tail(f) for f in (out, err, *job["scan"]))
            m = MEMORY_TEXT.search(text)
            if m:
                reason, detail = "memory", f"'{m[0].decode()}' in the output; limit {cfg.vm_limit_gb:g} GB per process"
            elif peak * 1024 >= 0.9 * limit:
                reason, detail = "memory", f"failed with {peak * 1024 / 1e9:.1f} GB of the {cfg.vm_limit_gb:g} GB per process in use"
            elif DISK_TEXT in text:
                reason, detail = "disk", "the disk filled up during the job"
        return dict(rc=p.returncode, reason=reason, detail=detail, vmpeak_kb=peak)


def tail(path) -> bytes:
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.fstat(f.fileno()).st_size - SCAN_BYTES))
            return f.read()
    except OSError:
        return b""


if __name__ == "__main__":
    if sys.argv[1:2] == ["--pids"] and len(sys.argv) == 3:
        print(json.dumps(sorted(members(sys.argv[2]))))
    elif len(sys.argv) > 1:
        sys.exit(__doc__)
    else:
        sys.exit(Worker().serve())
