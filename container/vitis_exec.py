"""The only place that starts Vitis tools.  Python 3.10+, standard library only.

VITIS_EXEC=local (default)  run the command here
VITIS_EXEC=queue            hand it to the worker container through a shared directory (container/README.md)

run() has the same interface in both modes and returns an Outcome. Outcome.reason says why the command ended:
  exit         it ended by itself (rc tells how)
  timeout      time limit reached; the queue wait does not count
  memory, disk, rejected, worker_lost, unavailable, cancelled
               the environment failed: this says nothing about the passes or the design (Outcome.env_problem)
Local runs only ever report exit or timeout, as before the queue existed.
"""
from __future__ import annotations

import contextlib
import dataclasses
import fcntl
import functools
import hashlib
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid

HERE = pathlib.Path(__file__).resolve().parent
IDENTITY = json.loads((HERE / "tool_identity.json").read_text())
MAX_JOB_BYTES = 1_000_000
READY_WAIT_S = 20       # a starting worker checks the opt hash before it takes jobs
KINDS = ("synth", "tool")
LIBUDEV = "/lib/x86_64-linux-gnu/libudev.so.1"


class ExecError(Exception):
    """Wrong setup: the message tells the user what to change."""


def mode() -> str:
    m = os.environ.get("VITIS_EXEC") or "local"
    if m not in ("local", "queue"):
        raise ExecError(f"VITIS_EXEC must be local or queue, not {m!r}")
    return m


def is_queue() -> bool:
    return mode() == "queue"


def queue_dir() -> pathlib.Path:
    return pathlib.Path(os.environ.get("VITIS_QUEUE", "/root/vitis/logs/vitis-queue"))


@dataclasses.dataclass
class Outcome:
    rc: int | None = None         # negative: killed by that signal
    reason: str = "exit"
    detail: str = ""
    stdout: bytes = b""           # empty when the output went to a log file
    stderr: bytes = b""           # only with split=True
    vmpeak_kb: int = 0            # largest VmPeak seen in the job's processes (queue mode)
    queued_s: float = 0.0

    @property
    def env_problem(self) -> bool:
        return self.reason not in ("exit", "timeout")

    @property
    def text(self) -> str:
        return self.stdout.decode(errors="replace")

    def problem(self) -> str:
        return f"{self.reason}: {self.detail}" if self.detail else self.reason


# ------------------------------------------------------------ tool identity

def hash_phaseorder(data: bytes) -> str:
    return hashlib.sha256(len(data).to_bytes(8, "little") + data).hexdigest()[:24]


def hash_direct(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:24]


HASHES = {"phaseorder": hash_phaseorder, "direct": hash_direct}


@functools.lru_cache(maxsize=None)
def _file_hash(style, path, mtime_ns, size):
    return HASHES[style](pathlib.Path(path).read_bytes())


def file_hash(path, style) -> str:
    st = os.stat(path)
    return _file_hash(style, str(path), st.st_mtime_ns, st.st_size)


def missing(path) -> ExecError:
    if is_queue():
        return ExecError(f"{path} does not exist here, and the worker only has {IDENTITY['vitis']}: unset the variable "
                         "that names another place (PHASEORDER_VITIS, XILINX_ROOT, VITIS_OPT, VG_SETTINGS)")
    return ExecError(f"Vitis not found: {path} does not exist here. If Vitis runs in the worker container, "
                     "set VITIS_EXEC=queue (see container/README.md)")


def opt_hash(path, style) -> str:
    """Hash of an opt binary for cache keys. In queue mode the bundled opt is not visible: use the pinned value."""
    if is_queue() and str(path) == IDENTITY["opt"]:
        return IDENTITY[f"opt_hash_{style}"]
    if not os.path.isfile(path):
        raise missing(path)
    return file_hash(path, style)


def check_install(settings, *tools) -> None:
    """Local: the files must exist. Queue: the bundled ones must be those the worker was checked against."""
    root = IDENTITY["vitis"] + "/"
    for p in map(str, (settings, *tools)):
        if is_queue() and p.startswith(root):
            continue
        if not os.path.isfile(p):
            raise missing(p)


# ------------------------------------------------------------------- places

def tmp_root():
    """Parent directory for temporary files a tool must see; None means the system default."""
    if not is_queue():
        return None
    d = queue_dir() / "tmp"
    d.mkdir(parents=True, exist_ok=True)
    return str(d)


# ---------------------------------------------------------------------- run

def run(cmd, *, timeout, cwd=None, env=None, log=None, split=False, kind="tool", paths=(), scan=()) -> Outcome:
    """Run cmd (list). env: {name: value}, None unsets; everything else keeps the executing side's value.
    log: file for stdout+stderr. split: keep stdout and stderr apart. kind: which slots it uses in queue mode.
    paths: files or directories the command needs, so that the worker can refuse what it does not see.
    scan: more log files to search for memory errors when the command fails."""
    cmd = [str(c) for c in cmd]
    if is_queue():
        return _run_queue(cmd, timeout, cwd, env or {}, log, split, kind, paths, scan)
    return _run_local(cmd, timeout, cwd, env or {}, log, split)


def merged_env(changes) -> dict:
    e = dict(os.environ)
    for k, v in changes.items():
        if v is None:
            e.pop(k, None)
        else:
            e[k] = str(v)
    return e


def _run_local(cmd, timeout, cwd, env, log, split) -> Outcome:
    """In its own session, so that a timeout kills the whole process tree."""
    out = open(log, "wb") if log else subprocess.PIPE
    try:
        p = subprocess.Popen(cmd, cwd=cwd, env=merged_env(env), stdin=subprocess.DEVNULL, stdout=out,
                             stderr=subprocess.PIPE if split else subprocess.STDOUT, start_new_session=True)
        try:
            data, err = p.communicate(timeout=timeout)
        except BaseException as e:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            if isinstance(e, subprocess.TimeoutExpired):
                return Outcome(p.returncode, "timeout", f"no result within {timeout:g} s")
            raise
        return Outcome(p.returncode, stdout=data or b"", stderr=err or b"")
    finally:
        if log:
            out.close()


# -------------------------------------------------------------- queue client
# <queue>/worker.lock          held (flock) by the worker while it lives
# <queue>/worker.state.json    written when the worker is ready
# <queue>/staging/<id>/        being written by a client
# <queue>/jobs/<id>/           job.json, client.lock (held by the client), started, cancel, out, err, result.json
# <queue>/tmp/                 temporary files of clients

def lock_is_held(path) -> bool:
    """True if another process holds the flock. Works across containers on the same file system."""
    try:
        with open(path, "rb") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            return False
    except FileNotFoundError:
        return False


def write_json(path, obj) -> None:
    path = pathlib.Path(path)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}")
    tmp.write_text(json.dumps(obj))
    os.replace(tmp, path)


def worker_state(wait_s=READY_WAIT_S):
    """State of the running worker, or None."""
    q, end = queue_dir(), time.monotonic() + wait_s
    while lock_is_held(q / "worker.lock"):
        try:
            return json.loads((q / "worker.state.json").read_text())
        except (OSError, ValueError):
            if time.monotonic() > end:
                return None
            time.sleep(0.1)
    return None


def _run_queue(cmd, timeout, cwd, env, log, split, kind, paths, scan) -> Outcome:
    q = queue_dir()
    state = worker_state()
    if not state:
        return Outcome(reason="unavailable", detail=f"no Vitis worker is running on {q} (see container/README.md)")
    jid = uuid.uuid4().hex
    stage, d = q / "staging" / jid, q / "jobs" / jid
    stage.mkdir(parents=True)
    absolute = lambda p: os.path.abspath(p) if p is not None else None
    try:
        with open(stage / "client.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            body = json.dumps(dict(id=jid, worker=state["instance"], cmd=cmd, cwd=absolute(cwd),
                                   env={k: v if v is None else str(v) for k, v in env.items()}, timeout_s=timeout,
                                   kind=kind, log=absolute(log), split=split, paths=[absolute(p) for p in paths],
                                   scan=[absolute(p) for p in scan]))
            (stage / "job.json").write_text(body)
            os.rename(stage, d)
            try:
                r = _wait(d, q / "worker.lock")
            except BaseException:
                with contextlib.suppress(OSError):
                    (d / "cancel").touch()
                raise
            read = lambda n: (d / n).read_bytes() if (d / n).exists() else b""
            return Outcome(r["rc"], r["reason"], r["detail"], b"" if log else read("out"), read("err"),
                           r["vmpeak_kb"], r["queued_s"])
    finally:
        for x in (stage, d):
            # after an interrupted wait the worker still needs the directory; it removes it itself
            if (x / "result.json").exists() or x is stage:
                shutil.rmtree(x, ignore_errors=True)


def _wait(d, worker_lock) -> dict:
    """Wait for result.json as long as the worker lives. The worker counts the time limit, not we."""
    pause, check = 0.01, time.monotonic() + 1
    lost = dict(rc=None, reason="worker_lost", detail="the Vitis worker stopped during the job", vmpeak_kb=0, queued_s=0.0)
    while True:
        with contextlib.suppress(FileNotFoundError):
            return json.loads((d / "result.json").read_text())
        if time.monotonic() > check:
            if not d.exists():
                return lost
            if not lock_is_held(worker_lock):
                with contextlib.suppress(FileNotFoundError):    # written just before the worker ended
                    return json.loads((d / "result.json").read_text())
                write_json(d / "result.json", lost)
                return lost
            check = time.monotonic() + 1
        time.sleep(pause)
        pause = min(pause * 1.3, 0.2)


# ---------------------------------------------------------------------- CLI

def main(argv) -> int:
    """python3 vitis_exec.py status | run [--timeout S] [--synth] CMD ...   (honours VITIS_EXEC)"""
    if argv[:1] == ["status"]:
        s = worker_state(1)
        print(json.dumps(s, indent=1) if s else f"no worker on {queue_dir()}")
        return 0 if s else 1
    if argv[:1] != ["run"] or len(argv) < 2:
        print(main.__doc__)
        return 2
    a, timeout, kind = argv[1:], 600.0, "tool"
    while a and a[0] in ("--timeout", "--synth"):
        if a[0] == "--synth":
            kind, a = "synth", a[1:]
        else:
            timeout, a = float(a[1]), a[2:]
    o = run(a, timeout=timeout, split=True, kind=kind, env={"LD_LIBRARY_PATH": IDENTITY["vitis"] + "/lib/lnx64.o"})
    sys.stdout.buffer.write(o.stdout)
    sys.stderr.buffer.write(o.stderr)
    if o.reason != "exit":
        print(o.problem(), file=sys.stderr)
        return 125
    return o.rc if o.rc >= 0 else 128 - o.rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
