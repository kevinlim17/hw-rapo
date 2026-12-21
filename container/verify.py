#!/usr/bin/env python3
"""Checks of the worker container against real Vitis. Run in the development container.

  verify.py baseline      local Vitis: write results/vitis_container_baseline.json (before the move)
  verify.py gate          worker: isolation, 10 conditions, baseline -> results/vitis_container_gate.json
  verify.py faults        worker: failures of the environment are reported as such and never cached
  verify.py limits        worker: slots, cores, memory, disk floor, live config
  verify.py kill          worker: nothing survives a timeout or a killed client
  verify.py death         worker: it dies during csynth (the container restarts it)
  verify.py cache         worker off or idle: existing cache entries still hit
  verify.py no-local      after the move: local mode stops and names VITIS_EXEC

faults and limits change worker.json for a moment and put it back. Do not run other jobs meanwhile.
Results are added to results/vitis_container_verification.json.
"""
import concurrent.futures as cf
import contextlib
import hashlib
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
for k, v in dict(VITIS_QUEUE=ROOT / "logs/vitis-queue", PHASEORDER_ROOT=ROOT / "code/phaseorder",
                 VITIS_RESULTS=ROOT / "results").items():
    os.environ.setdefault(k, str(v))
sys.path[:0] = [str(HERE), str(ROOT / "code/phaseorder"), str(ROOT / "gates")]
import vitis_exec as X  # noqa: E402
from common import config, irsrc, phaseorder_adapter as A, vitis_direct as V  # noqa: E402
from phaseorder import core, evaluate  # noqa: E402

BASELINE = ROOT / "results/vitis_container_baseline.json"
GATE = ROOT / "results/vitis_container_gate.json"
REPORT = ROOT / "results/vitis_container_verification.json"
CONFIG = HERE / "worker.json"
QUEUE = X.queue_dir()
PY = "python3"
SWEEP = pathlib.Path("/root/vitis")         # the checkout that holds the existing caches
checks = []


def check(name, ok, seen=""):
    checks.append(dict(check=name, ok=bool(ok), seen=seen))
    print(f"  {'ok      ' if ok else 'MISMATCH'} {name}" + (f": {seen}" if seen != "" else ""), flush=True)


def events(name, since=0.0):
    f = QUEUE / "worker.log"
    out = []
    for line in f.read_text().splitlines() if f.exists() else []:
        with contextlib.suppress(ValueError):
            e = json.loads(line)
            if e["event"] == name and e["t"] >= since:
                out.append(e)
    return out


def job(code, *args, **kw):
    return X.run([PY, "-c", code, *args], **{"timeout": 60, **kw})


def pids(jid):
    return json.loads(X.run([PY, HERE / "worker.py", "--pids", jid], timeout=60).stdout)


@contextlib.contextmanager
def data_dir():
    (QUEUE / "tmp").mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=QUEUE / "tmp", prefix="verify-", ignore_cleanup_errors=True) as t:
        yield pathlib.Path(t)


@contextlib.contextmanager
def worker_config(**changes):
    old = CONFIG.read_text()
    try:
        X.write_json(CONFIG, {**json.loads(old), **changes})
        yield
    finally:
        CONFIG.write_text(old)


def cached(d):
    return sorted(str(p.relative_to(d)) for n in ("cache", "by_ir") for p in d.rglob(f"{n}/*.json"))


# ------------------------------------------------------------ baseline, gate

def measure() -> dict:
    """The four baseline items; kernels and passes are part of the record."""
    def impl():
        r = evaluate("atax", [], impl=True, use_cache=False)
        return dict(kernel="atax", passes=[], status=r.status, message=r.message, **{k: getattr(r, k) for k in ("LUT", "FF", "DSP", "BRAM")})

    def direct():
        jobs = [A.make_job(k, p, no_cache=True) for k, p in (("tpl_clip_u8_S", []), ("tpl_clip_u8_S", ["-gvn", "-licm"]), ("adpcm", ["-gvn"]))]
        work = ROOT / "logs/verify-direct"      # always the same: the IR of tpl_ kernels holds the path of their source
        shutil.rmtree(work, ignore_errors=True)
        rs = V.DirectBackend(work).run(jobs, 3, lambda *_: None)
        shutil.rmtree(work, ignore_errors=True)
        return [dict(kernel=j["kernel"], passes=j["passes"], error=r["raw"].get("error"),
                     **{k: r.get(k) for k in ("status", "latency", "lut", "ff", "dsp", "bram", "backend_ir_hash")}) for j, r in zip(jobs, rs)]

    def clang():
        out = {}
        for k in ("adpcm", "atax", "hlsyn-nw"):
            with tempfile.TemporaryDirectory() as t:
                text = (irsrc.o0_ir(k, pathlib.Path(t)) or "").replace(str(ROOT), "")     # same hash in every checkout
                out[k] = hashlib.sha256(text.encode()).hexdigest()
        return out

    def dis():      # fixed inputs: front-end IR stored by earlier phaseorder runs
        with data_dir() as t:
            out = {}
            for f in sorted((SWEEP / "logs/phaseorder/frontend").glob("*.bc"))[:3]:
                shutil.copy(f, t)
                out[f.name] = V.ir_text_hash(t / f.name, t)
            return out
    with cf.ThreadPoolExecutor() as ex:
        fs = {f.__name__: ex.submit(f) for f in (impl, direct, clang, dis)}
        return {k: f.result() for k, f in fs.items()}


def valid(m) -> bool:
    return (m["impl"]["status"] == "ok" and all(d["status"] == "ok" and d["backend_ir_hash"] for d in m["direct"])
            and hashlib.sha256(b"").hexdigest() not in m["clang"].values() and len(m["dis"]) == 3 and None not in m["dis"].values())


def baseline():
    with mock.patch.dict(os.environ, VITIS_EXEC="local"):
        m = measure()
    check("local Vitis gave all four baseline items", valid(m), "" if valid(m) else m)
    if valid(m):
        BASELINE.write_text(json.dumps(m, indent=1) + "\n")


def isolation() -> bool:
    ro = [ROOT / "code", ROOT / "gates", ROOT / "container"]
    r = X.run([PY, HERE / "isolation_probe.py", *ro], timeout=60)
    seen = json.loads(r.stdout) if r.rc == 0 else {}
    home = seen.pop("home", None)
    for k, v in seen.items():
        check(f"isolation: {k}", v)
    check("isolation: the probe ran", r.rc == 0, f"/root in the worker holds {home}" if home else r.problem() + r.text[-300:])
    return r.rc == 0 and all(seen.values())


def gate():
    state = X.worker_state()
    if not BASELINE.exists() or not state:
        sys.exit("[stop] need the baseline file and a running worker")
    check("the worker runs in its container", state["container"])
    isolation()
    base = json.loads(BASELINE.read_text())
    with cf.ThreadPoolExecutor() as ex:
        m = ex.submit(measure)
        p = subprocess.run([sys.executable, str(ROOT / "reproduce.py"), "--vitis", "10"], capture_output=True, text=True)
        m = m.result()
    print(p.stdout)
    n = len(re.findall(r"^  ok ", p.stdout, re.M))
    check("10 conditions equal", p.returncode == 0 and n == 10 and "MISMATCH" not in p.stdout, f"{n} of 10")
    for k in ("impl", "direct", "clang", "dis"):
        check(f"baseline: {k}", m[k] == base[k], m[k] if m[k] != base[k] else "equal")
    GATE.write_text(json.dumps(dict(passed=all(c["ok"] for c in checks), baseline_sha256=hashlib.sha256(BASELINE.read_bytes()).hexdigest(),
                                    worker_config=json.loads(CONFIG.read_text()), checks=checks), indent=1) + "\n")


# --------------------------------------------------------------------- cache

def cache():
    """Entries that exist already must hit without any job, with this queue and with one that has no worker."""
    data = SWEEP / "logs/phaseorder"
    po = [("adpcm", ["-jump-threading", "-simplifycfg"]), ("dfadd", ["-inline"]), ("hlsyn-nw", ["-gvn"]), ("gemm", ["-loop-rotate"])]
    b, dj = V.DirectBackend(SWEEP / "results/vitis-gates/direct"), []
    for f in sorted((SWEEP / "gates/experiments").glob("*/results/results.jsonl")):
        for line in open(f):
            r = json.loads(line)
            if r["kernel"].startswith("tpl_") and len(dj) < 4 and (b.work / "kernels" / r["kernel"]).is_dir():
                j = A.make_job(r["kernel"], r["passes"].split() if isinstance(r["passes"], str) else r["passes"])
                if (b.work / "cache" / f"{b.cache_key(j, b.work / 'kernels' / j['kernel'])}.json").exists():
                    dj.append(j)
    since = time.time()
    with tempfile.TemporaryDirectory() as nobody:
        for where, q in (("queue", str(QUEUE)), ("queue without a worker", nobody)):
            with mock.patch.dict(os.environ, VITIS_QUEUE=q):
                rs = [evaluate(core.PKG / "benchmarks_hlsyn" / k if k.startswith("hlsyn") else k, p, data_dir=str(data), timeout_s=3600) for k, p in po]
                check(f"phaseorder cache hits, {where}", all(r.cached and r.status == "ok" for r in rs), f"{sum(r.cached for r in rs)} of {len(po)}")
                ds = b.run(dj, 1, lambda *_: None)
                check(f"direct cache hits, {where}", len(dj) >= 3 and all(r["cached"] and r["status"] == "ok" for r in ds), f"{sum(bool(r['cached']) for r in ds)} of {len(dj)}")
    check("no job reached the worker", not events("running", since))


# -------------------------------------------------------------------- faults

def expect(name, call, status, d, since=None):
    """status, reported within 30 s of the failure, and nothing new in the caches."""
    before, t = cached(d), time.time()
    got, msg = call()
    end = time.time()
    done = [e["t"] for e in events("finished", t)]
    late = end - (since or (done[-1] if done else t))
    check(name, got == status and late < 30 and cached(d) == before, f"{got} after {late:.1f} s: {msg.strip()[:140]}")


def po_call(*a, **kw):
    def f():
        r = evaluate(*a, **kw)
        return r.status, r.message
    return f


def direct_call(d, passes=()):
    def f():
        r = V.DirectBackend(d).run([A.make_job("tpl_clip_u8_S", list(passes))], 1, lambda *_: None)[0]
        return r["status"], str(r["raw"].get("error"))
    return f


def faults():
    with data_dir() as d:
        real = X.IDENTITY["opt"]
        small = d / "small_opt"             # the real opt, but with too little memory for its work
        small.write_text(f'#!/bin/bash\nulimit -v {SMALL_KB}\nexec {real} "$@"\n')
        small.chmod(0o755)
        warm = d / "warm"
        big = core.PKG / "benchmarks_hlsyn/hlsyn-correlation"
        r = evaluate(big, [], cosim=False, data_dir=str(warm), opt_binary=real)
        check("front-end IR stored", r.status == "ok", r.message[:200])
        P = ["-inline", "-loop-unroll", "-gvn"]
        expect("1 opt alone runs out of memory", po_call(big, P, data_dir=str(warm), opt_binary=str(small)), "env_fail", warm)
        expect("2 opt in the hook runs out of memory", po_call(big, P, data_dir=str(d / "cold"), opt_binary=str(small)), "env_fail", d)
        with worker_config(vm_limit_gb=VITIS_TOO_SMALL_GB):
            expect("3 csynth runs out of memory", po_call("atax", [], data_dir=str(d / "c3")), "env_fail", d)
            expect("3 the same, direct backend", direct_call(d / "d3"), "error", d)
        with worker_config(min_free_gb=100000):
            expect("4 disk floor", po_call("atax", [], data_dir=str(d / "c4")), "env_fail", d)
            expect("4 the same, direct backend", direct_call(d / "d4"), "error", d)
        with tempfile.TemporaryDirectory() as nobody, mock.patch.dict(os.environ, VITIS_QUEUE=nobody):
            expect("5 no worker", po_call("atax", [], data_dir=str(d / "c5")), "env_fail", d)
            expect("5 the same, direct backend", direct_call(d / "d5"), "error", d)
        real_run = X._run_queue
        broken = lambda *a: real_run(*a[:6], "broken", *a[7:])
        with mock.patch.object(X, "_run_queue", broken):
            expect("7 malformed job", po_call("atax", [], data_dir=str(d / "c7")), "env_fail", d)
            expect("7 the same, direct backend", direct_call(d / "d7"), "error", d)
        expect("contrast: unknown pass, opt alone", po_call("adpcm", ["-no-such-pass"], data_dir=str(warm)), "opt_fail", warm)
        expect("contrast: unknown pass, in the hook", po_call("atax", ["-no-such-pass"], data_dir=str(d / "c8")), "opt_fail", d)


def running_csynth(log_glob, d, limit=120):
    """Wait until Vitis has printed 'HLS 200-' and its csynth report does not exist yet."""
    end = time.time() + limit
    while time.time() < end:
        for log in d.glob(log_glob):
            if "HLS 200-" in log.read_text(errors="replace"):
                return log
        time.sleep(0.05)
    raise SystemExit("[stop] csynth did not start")


def death():
    with data_dir() as d, cf.ThreadPoolExecutor() as ex:
        for name, call, glob, want in (("phaseorder", po_call("adpcm", [], data_dir=str(d / "c6")), "c6/runs/*/vitis.log", "env_fail"),
                                       ("direct", direct_call(d / "d6"), "d6/proj/*/vitis.log", "error")):
            f = ex.submit(call)
            log = running_csynth(glob, d)
            no_report = not list(log.parent.rglob("csynth.xml"))
            old, t = X.worker_state()["instance"], time.time()
            with contextlib.suppress(Exception):    # the job's parent is the worker
                X.run(["bash", "-c", "kill -9 $PPID"], timeout=20)
            got, msg = f.result()
            check(f"6 worker dies after 'HLS 200-', {name}", got == want and no_report and time.time() - t < 30 and not cached(d),
                  f"{got} after {time.time() - t:.1f} s: {msg[:120]}")
            end = time.time() + 60
            while time.time() < end and (X.worker_state(1) or {"instance": old})["instance"] == old:
                time.sleep(0.5)
            check("the container restarted the worker", (X.worker_state(1) or {"instance": old})["instance"] != old)


# ------------------------------------------------------------- limits, kill

def load(n, kinds=X.KINDS):
    code = "import os,resource,time;print(len(os.sched_getaffinity(0)),resource.getrlimit(resource.RLIMIT_AS)[0]);time.sleep(1.5)"
    since = time.time()
    with cf.ThreadPoolExecutor(len(kinds) * n) as ex:
        rs = list(ex.map(lambda i: job(code, kind=kinds[i % len(kinds)]), range(len(kinds) * n)))
    start = {e["id"]: e for e in events("running", since)}
    end = {e["id"]: e["t"] for e in events("finished", since)}
    top = {}
    for k in kinds:
        span = [(e["t"], end[i]) for i, e in start.items() if e["kind"] == k]
        top[k] = max(sum(a <= t < b for a, b in span) for t, _ in span)
    return top, sorted({r.text.strip() for r in rs})


def limits():
    c = json.loads(CONFIG.read_text())
    want = lambda c: ({"synth": c["synth_slots"], "tool": c["tool_slots"]}, [f"{c['cpu_cores']} {int(c['vm_limit_gb'] * 1e9)}"])
    n = max(c["synth_slots"], c["tool_slots"]) + 6
    got = load(n)
    check(f"{n} + {n} jobs, configured limits", got == want(c), got)
    new = dict(synth_slots=3, tool_slots=2, cpu_cores=4, vm_limit_gb=2)
    with worker_config(**new):
        got = load(6)
        check("changed config, same worker", got == want({**c, **new}), got)
        good = CONFIG.read_text()
        CONFIG.write_text("{broken")
        got = load(4)
        check("broken config keeps the last good one", got == want({**c, **new}), got)
        CONFIG.write_text(good)
        r = job("x = bytearray(3 * 10**9)")
        check("memory above the limit is refused", r.rc not in (0, None) and b"MemoryError" in r.stdout, r.text.strip()[-60:])
    with worker_config(min_free_gb=100000):
        r = job("print(1)")
        check("below the disk floor nothing starts", r.reason == "disk", r.detail)
    check("back to the configured limits", job("print(1)").rc == 0)


def kill():
    with data_dir() as d:
        t = time.time()
        r = evaluate("mvt", [], timeout_s=10, data_dir=str(d / "t"))
        ids = {e["id"]: e["t"] for e in events("running", t) if e["kind"] == "synth"}
        jid, began = next(iter(ids.items()))
        late = next(e["t"] for e in events("finished", t) if e["id"] == jid) - began - 10
        left = pids(jid)
        check("timeout: all processes gone within 10 s", r.status == "timeout" and not left and late < 10, f"{r.status}, {late:.1f} s, {len(left)} left")
        t = time.time()
        p = subprocess.Popen([sys.executable, "-m", "phaseorder", "eval", "atax", "--no-cache", "--"], cwd=core.PKG,
                             env=dict(os.environ, VITIS_EXEC="queue"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while not (ids := [e["id"] for e in events("running", t) if e["kind"] == "synth"]):
            time.sleep(0.1)
        time.sleep(8)
        before = len(pids(ids[0]))
        p.send_signal(signal.SIGKILL)
        p.wait()
        t = time.time()
        while (left := pids(ids[0])) and time.time() - t < 20:
            time.sleep(0.1)
        check("killed client: all processes gone within 10 s", before > 1 and not left and time.time() - t < 10,
              f"{before} processes before, {len(left)} left after {time.time() - t:.1f} s")


def no_local():
    with data_dir() as d, mock.patch.dict(os.environ, VITIS_EXEC=""):
        r = evaluate("atax", [], data_dir=str(d))
        check("local mode without Vitis names the variable", r.status == "env_fail" and "VITIS_EXEC=queue" in r.message, r.message[:200])


SMALL_KB = 80_000               # opt starts with this, but throws std::bad_alloc on a real kernel
VITIS_TOO_SMALL_GB = 0.6        # vitis_hls needs about 0.8 GB

COMMANDS = {"baseline": baseline, "gate": gate, "faults": faults, "limits": limits, "kill": kill, "death": death, "cache": cache, "no-local": no_local}


def main(names):
    if not names or set(names) - set(COMMANDS):
        sys.exit(__doc__)
    ok = True
    for n in names:
        checks.clear()
        if n != "baseline":
            os.environ["VITIS_EXEC"] = "queue"
        print(n, flush=True)
        COMMANDS[n]()
        ok &= all(c["ok"] for c in checks)
        old = json.loads(REPORT.read_text()) if REPORT.exists() else {}
        state = X.worker_state(1)
        old[n] = dict(time=time.strftime("%Y-%m-%d %H:%M:%S"), container=bool(state and state["container"]),
                      vitis_visible_here=os.path.isdir(X.IDENTITY["vitis"]), passed=all(c["ok"] for c in checks), checks=list(checks))
        REPORT.write_text(json.dumps(old, indent=1) + "\n")
    print("all checks passed" if ok else "some checks FAILED")
    return not ok


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
