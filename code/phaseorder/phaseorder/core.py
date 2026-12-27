"""evaluate(kernel, pass_seq) -> Result, through the Vitis HLS custom-opt hook.

Flow of one evaluation
  1. cache lookup
  2. pre-check: run opt on the kernel's cached front-end IR. Rejects bad pass
     lists without starting Vitis, and reuses a finished result when the
     optimised IR is identical to one already measured.
  3. Vitis: csynth_design (our opt runs in the hook), cosim_design, optionally
     export_design -flow syn
  4. parse reports, hash IR, keep reports/logs, delete the project directory
"""
from __future__ import annotations

import contextlib
import dataclasses
import fcntl
import hashlib
import json
import os
import pathlib
import re
import shutil
import sys
import tempfile
import time
import traceback
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

PKG = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PKG.parent.parent / "container"))
import vitis_exec  # noqa: E402

VITIS = pathlib.Path(os.environ.get("PHASEORDER_VITIS", "/root/Xilinx/Vitis/2024.2"))
BUNDLED_OPT = VITIS / "lnx64/tools/clang-3.9-csynth/bin/opt"
OPT_LIBS = VITIS / "lib/lnx64.o"
LIBUDEV = pathlib.Path(vitis_exec.LIBUDEV)
BENCH = PKG / "benchmarks"
# cache, run logs and reports; PHASEORDER_DATA points a checkout (e.g. a worktree) at another cache
DATA = pathlib.Path(os.environ.get("PHASEORDER_DATA") or PKG.parent.parent / "logs" / PKG.name)
RESULTS = PKG.parent.parent / "results"         # experiment_*.py read and write *_results.json here
STATUSES = ("ok", "opt_fail", "csynth_fail", "cosim_mismatch", "cosim_fail", "timeout", "env_fail")
# Outcomes determined by the inputs. timeout/cosim_fail/env_fail may be transient: never cached.
CACHEABLE = ("ok", "opt_fail", "csynth_fail", "cosim_mismatch")
# In queue mode a failure could still be the worker's resource limits: such new entries are not written.
CACHEABLE_QUEUE = ("ok", "cosim_mismatch")
MIN_FREE_GB = 3.0
SCHEMA = 2  # bump when Result or the flow changes, to invalidate old cache entries

PASS_RE = re.compile(r"-[A-Za-z0-9][A-Za-z0-9_-]*(=[A-Za-z0-9_.-]+)?")
NOT_PASSES = {"o", "f", "S", "load", "help", "help-hidden", "help-list", "help-list-hidden", "version",
              "analyze", "disable-output", "disable-verify", "print-options", "print-all-options"}


@dataclasses.dataclass
class Options:
    clock_ns: float = 10.0
    part: str = "xc7a100tcsg324-1"
    timeout_s: float = 1800
    cosim: bool = True
    impl: bool = False            # export_design -flow syn: resources from Vivado synthesis
    use_hook: bool = True         # False: plain Vitis flow (only valid with an empty pass_seq)
    use_cache: bool = True        # False: ignore and do not write cached results
    keep_project: bool = False
    pipeline_loops: int | None = None  # config_compile -pipeline_loops N (round3 L-1 uses 0); None: Vitis default
    min_free_gb: float | None = None  # None: 3 GB locally; in queue mode the worker's config decides
    opt_binary: str = str(BUNDLED_OPT)
    data_dir: str = str(DATA)


@dataclasses.dataclass
class Result:
    status: str = "env_fail"
    message: str = ""
    kernel: str = ""
    pass_seq: list = dataclasses.field(default_factory=list)
    LUT: int | None = None
    FF: int | None = None
    DSP: int | None = None
    BRAM: int | None = None       # BRAM_18K for csynth_estimate
    latency_est_cycles: int | None = None    # worst case; None if loop bounds are data dependent
    latency_cosim_cycles: int | None = None  # measured in RTL simulation
    ii: int | None = None         # initiation interval of the top function (worst case)
    clock_ns: float | None = None
    achieved_clock_ns: float | None = None
    pre_opt_ir_hash: str | None = None
    post_opt_ir_hash: str | None = None
    post_backend_ir_hash: str | None = None
    resource_source: str | None = None
    synth_resources: dict | None = None      # Vivado synthesis numbers when impl=True
    log_dir: str = ""
    tool_versions: dict = dataclasses.field(default_factory=dict)
    elapsed_s: float = 0.0
    cached: bool = False
    dedup_of: str | None = None   # key of the run whose optimised IR was identical

    def to_dict(self):
        return dataclasses.asdict(self)


class Fail(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


# ------------------------------------------------------------------ helpers

def _sha(*parts):
    h = hashlib.sha256()
    for p in parts:
        b = p if isinstance(p, bytes) else str(p).encode()
        h.update(len(b).to_bytes(8, "little") + b)
    return h.hexdigest()[:24]


def file_hash(path):
    """Hash of an opt binary, for cache keys (the pinned value for the bundled opt in queue mode)."""
    return vitis_exec.opt_hash(path, "phaseorder")


def _write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


@contextlib.contextmanager
def _lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def _run(cmd, timeout, **kw):
    """Run a Vitis tool here or in the worker container (container/vitis_exec.py)."""
    try:
        p = vitis_exec.run(cmd, timeout=timeout, **kw)
    except vitis_exec.ExecError as e:
        raise Fail("env_fail", str(e))
    if p.env_problem:  # decided before any log is read: a run cut short looks like a failing design
        raise Fail("env_fail", p.problem())
    return p


OPT_ENV = {"LD_LIBRARY_PATH": OPT_LIBS}


def ir_hash(bc, opt=BUNDLED_OPT, code_only=False):
    """Hash of the IR without debug info, value names and embedded file paths.

    The raw .bc differs between identical designs because it stores the project path.
    code_only also drops metadata. Needed after the back end, whose old-style debug
    metadata (with paths and line numbers) survives -strip; pragmas are ordinary
    _ssdm_op_* calls by then, so they still count.
    """
    with tempfile.TemporaryDirectory(dir=vitis_exec.tmp_root()) as t:
        out = pathlib.Path(t) / "x.ll"
        p = _run([opt, "-strip", "-S", bc, "-o", out], 300, env=OPT_ENV, paths=[bc])
        if p.rc or not out.exists():
            raise Fail("env_fail", f"cannot hash {bc}: {p.text[-500:] or p.problem()}")
        lines = out.read_text(errors="replace").splitlines()
    lines = [l for l in lines if not l.startswith(("; ModuleID", "source_filename"))]
    if code_only:
        lines = [re.sub(r",? ![A-Za-z_][\w.]* !\d+", "", l) for l in lines
                 if not l.startswith("!") and "@llvm.dbg." not in l]
    return _sha("\n".join(lines))


def normalize_passes(pass_seq):
    if isinstance(pass_seq, str):
        pass_seq = pass_seq.split()
    seq = []
    for p in pass_seq:
        p = str(p)
        p = p if p.startswith("-") else "-" + p
        if not PASS_RE.fullmatch(p) or p[1:].split("=")[0] in NOT_PASSES:
            raise Fail("opt_fail", f"not an allowed opt pass or parameter: {p!r}")
        seq.append(p)
    return seq


def load_kernel(kernel):
    d = pathlib.Path(kernel)
    if not (d / "kernel.json").is_file():
        d = BENCH / str(kernel)
    if not (d / "kernel.json").is_file():
        raise Fail("env_fail", f"unknown kernel: {kernel}")
    d = d.resolve()
    meta = json.loads((d / "kernel.json").read_text())
    files = sorted(p for p in d.iterdir() if p.is_file())
    digest = _sha(*[x for p in files for x in (p.name, p.read_bytes())])
    return d, meta, digest


def list_kernels():
    return sorted(p.parent.name for p in BENCH.glob("*/kernel.json"))


# -------------------------------------------------------------------- Vitis

def _tcl(kdir, meta, o, hook):
    q = lambda s: "{" + str(s) + "}"
    flags = q(f"-I{kdir}")
    t = []
    if hook:
        t.append(f"set ::LLVM_CUSTOM_CMD {{{hook} $LLVM_CUSTOM_OPT $LLVM_CUSTOM_INPUT $LLVM_CUSTOM_OUTPUT}}")
    t += ["open_project -reset prj", f"set_top {meta['top']}"]
    t += [f"add_files {q(kdir / s)} -cflags {flags}" for s in meta["sources"]]
    t += [f"add_files -tb {q(kdir / s)} -cflags {flags}" for s in meta["testbench"]]
    t += ["open_solution -reset sol -flow_target vivado", f"set_part {o.part}",
          f"create_clock -period {o.clock_ns}"]
    if o.pipeline_loops is not None:
        t.append(f"config_compile -pipeline_loops {int(o.pipeline_loops)}")
    t += ["csynth_design", 'puts "PHASEORDER csynth done"']
    if o.cosim:
        t += ["cosim_design -rtl verilog", 'puts "PHASEORDER cosim done"']
    if o.impl:
        t += ["export_design -flow syn -rtl verilog", 'puts "PHASEORDER impl done"']
    return "\n".join(t + ["exit", ""])


HOOK = """#!/bin/bash
# args: <vitis opt> <in.bc> <out.bc>; the opt binary and pass list are fixed per run
export LD_LIBRARY_PATH={libs}
{opt} {passes} "$2" -o "$3" > {run}/opt.log 2>&1
rc=$?
echo $rc > {run}/opt.rc
exit $rc
"""


def _int(node, path):
    v = node.findtext(path) if node is not None else None
    return int(v) if v and v.strip().lstrip("-").isdigit() else None


def _parse_csynth(xml, r):
    root = ET.parse(xml).getroot()
    res = root.find("AreaEstimates/Resources")
    r.LUT, r.FF, r.DSP, r.BRAM = (_int(res, k) for k in ("LUT", "FF", "DSP", "BRAM_18K"))
    lat = root.find("PerformanceEstimates/SummaryOfOverallLatency")
    r.latency_est_cycles = _int(lat, "Worst-caseLatency")
    r.ii = _int(lat, "Interval-max")
    clk = root.findtext("PerformanceEstimates/SummaryOfTimingAnalysis/EstimatedClockPeriod")
    r.achieved_clock_ns = float(clk) if clk else None
    r.resource_source = "csynth_estimate"
    if None in (r.LUT, r.FF, r.DSP, r.BRAM):
        raise Fail("env_fail", f"no resource numbers in {xml}")


def _parse_cosim(rpt):
    """Return (status text, max latency) of the Verilog row."""
    for line in rpt.read_text(errors="replace").splitlines():
        c = [x.strip() for x in line.split("|")]
        if len(c) > 5 and c[1] == "Verilog":
            return c[2], int(c[5]) if c[5].isdigit() else None
    return None, None


def _parse_impl(sol, r):
    xml = sol / "impl/report/verilog/export_syn.xml"
    if not xml.exists():
        raise Fail("env_fail", "export_design produced no synthesis report")
    root = ET.parse(xml).getroot()
    res = root.find(".//AreaReport/Resources")
    r.synth_resources = {c.tag: int(c.text) for c in (res if res is not None else [])
                         if (c.text or "").strip().isdigit()}
    if not {"LUT", "FF", "DSP", "BRAM"} <= r.synth_resources.keys():
        raise Fail("env_fail", f"unexpected synthesis report format: {xml}")
    r.LUT, r.FF, r.DSP, r.BRAM = (r.synth_resources[k] for k in ("LUT", "FF", "DSP", "BRAM"))
    r.resource_source = "vivado_synth"


def _tail_errors(log):
    lines = log.read_text(errors="replace").splitlines() if log.exists() else []
    errs = [l for l in lines if "ERROR" in l]
    return "\n".join((errs or lines)[-5:])[-1500:]


def _vitis(kdir, meta, passes, o, run, r, frontend_cache):
    work = run / "work"
    work.mkdir()
    hook = None
    if o.use_hook:
        hook = run / "hook.sh"
        hook.write_text(HOOK.format(libs=OPT_LIBS, opt=o.opt_binary, passes=" ".join(passes), run=run))
        hook.chmod(0o755)
    (run / "run.tcl").write_text(_tcl(kdir, meta, o, hook))
    log, sol = run / "vitis.log", work / "prj/sol"
    db = sol / ".autopilot/db"
    cmd = f"source '{VITIS}/settings64.sh' && exec vitis-run --mode hls --tcl '{run}/run.tcl'"
    env = {"LD_LIBRARY_PATH": None}
    if o.impl and (vitis_exec.is_queue() or LIBUDEV.exists()):
        env["LD_PRELOAD"] = LIBUDEV  # Vivado aborts with "realloc(): invalid pointer" in containers otherwise
    try:
        p = _run(["bash", "-c", cmd], o.timeout_s, cwd=work, env=env, log=log, kind="synth",
                 paths=[kdir, run, o.opt_binary], scan=[run / "opt.log"])
        timed_out = p.reason == "timeout"
        text = log.read_text(errors="replace")

        # Keep what is worth keeping, whatever happened.
        for src in (sol / "syn/report/csynth.rpt", sol / "syn/report/csynth.xml",
                    sol / f"sim/report/{meta['top']}_cosim.rpt", sol / "impl/report/verilog/export_syn.rpt"):
            if src.exists():
                shutil.copy(src, run)
        pre, post, back = (db / f for f in ("a.g.ld.5.gdce.bc", "a.g.ld.6.user.bc", "a.o.3.bc"))
        if pre.exists():
            r.pre_opt_ir_hash = ir_hash(pre)
            if not frontend_cache.exists():
                frontend_cache.parent.mkdir(parents=True, exist_ok=True)
                tmp = frontend_cache.with_suffix(f".{os.getpid()}.{run.name}.tmp")
                shutil.copy(pre, tmp)
                os.replace(tmp, frontend_cache)

        if timed_out:
            # A slow cosim must not cost us the finished csynth numbers.
            done = "PHASEORDER csynth done" in text
            if done:
                r.post_opt_ir_hash = ir_hash(post) if post.exists() else None
                r.post_backend_ir_hash = ir_hash(back, code_only=True)
                _parse_csynth(sol / "syn/report/csynth.xml", r)
            raise Fail("timeout", f"no result within {o.timeout_s:g} s"
                       + (" (csynth finished, later steps did not)" if done else ""))
        if "No space left on device" in text:
            raise Fail("env_fail", "disk full during the run")
        rc = run / "opt.rc"
        if rc.exists() and rc.read_text().strip() != "0":
            raise Fail("opt_fail", (run / "opt.log").read_text(errors="replace")[:1500])
        if post.exists():
            r.post_opt_ir_hash = ir_hash(post)
        if "PHASEORDER csynth done" not in text:
            if "HLS 200-" not in text:
                raise Fail("env_fail", "Vitis HLS did not start: " + _tail_errors(log))
            if post.exists():
                shutil.copy(post, run / "failing_input.bc")
            raise Fail("csynth_fail", _tail_errors(log))
        if o.use_hook and not (rc.exists() and post.exists()):
            raise Fail("env_fail", "csynth finished but the custom opt hook never ran")
        r.post_backend_ir_hash = ir_hash(back, code_only=True)
        _parse_csynth(sol / "syn/report/csynth.xml", r)
        if o.cosim:
            rpt = sol / f"sim/report/{meta['top']}_cosim.rpt"
            verdict, cycles = _parse_cosim(rpt) if rpt.exists() else (None, None)
            if verdict != "Pass":
                wrong = "COSIM 212-361" in text or "COSIM 212-359" in text or verdict == "Fail"
                raise Fail("cosim_mismatch" if wrong else "cosim_fail", _tail_errors(log))
            r.latency_cosim_cycles = cycles
        if o.impl:
            _parse_impl(sol, r)
        r.status = "ok"
    finally:
        if not o.keep_project:
            shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------- evaluate

def _evaluate(kernel, pass_seq, o, r, log_root):
    kdir, meta, khash = load_kernel(kernel)
    r.kernel = kdir.name
    passes = r.pass_seq = normalize_passes(pass_seq)
    if passes and not o.use_hook:
        raise Fail("env_fail", "use_hook=False only makes sense with an empty pass_seq")
    try:
        vitis_exec.check_install(VITIS / "settings64.sh", o.opt_binary)
        opt_hash = file_hash(o.opt_binary)
    except vitis_exec.ExecError as e:
        raise Fail("env_fail", str(e))
    r.clock_ns = o.clock_ns
    r.tool_versions = {"vitis": VITIS.name, "opt": opt_hash}

    data = pathlib.Path(o.data_dir).resolve()
    front = _sha(SCHEMA, khash, VITIS, VITIS.name, o.part, o.clock_ns)
    if o.pipeline_loops is not None:   # only then: every key without the option stays as it was
        front = _sha(front, f"pipeline_loops={int(o.pipeline_loops)}")
    base = _sha(front, opt_hash, o.cosim, o.impl, o.use_hook)
    key = _sha(base, json.dumps(passes))
    entry = data / "cache" / f"{key}.json"
    frontend_cache = data / "frontend" / f"{front}.bc"

    with _lock(data / "locks" / key) if o.use_cache else contextlib.nullcontext():
        if o.use_cache and entry.exists():
            for k, v in json.loads(entry.read_text()).items():
                setattr(r, k, v)
            r.cached = True
            return
        run = pathlib.Path(tempfile.mkdtemp(prefix=f"{r.kernel}-{key[:10]}-", dir=log_root))
        r.log_dir = str(run)
        dedup = None
        try:
            floor = o.min_free_gb if o.min_free_gb is not None else 0 if vitis_exec.is_queue() else MIN_FREE_GB
            free = shutil.disk_usage(data).free / 1e9
            if free < floor:
                raise Fail("env_fail", f"only {free:.1f} GB free, need {floor:g} GB to start a run")
            if o.use_hook and frontend_cache.exists():
                out = run / "pre.bc"
                p = _run([o.opt_binary, *passes, frontend_cache, "-o", out], o.timeout_s, cwd=run, env=OPT_ENV,
                         paths=[o.opt_binary, frontend_cache])
                if p.reason == "timeout":
                    raise Fail("timeout", f"opt did not finish within {o.timeout_s:g} s")
                rc, msg = p.rc, p.text
                (run / "opt.log").write_text(msg)
                if rc in (-9, -15):  # killed from outside (or out of memory): says nothing about the passes
                    raise Fail("env_fail", f"opt was killed by signal {-rc}")
                if rc or not out.exists():
                    raise Fail("opt_fail", msg[:1500] or f"opt exited with {rc} and wrote no output")
                r.pre_opt_ir_hash, r.post_opt_ir_hash = ir_hash(frontend_cache), ir_hash(out)
                out.unlink()
                dedup = data / "by_ir" / f"{_sha(base, r.post_opt_ir_hash)}.json"
                if o.use_cache and dedup.exists():
                    old = json.loads(dedup.read_text())
                    keep = ("pass_seq", "log_dir")
                    for k, v in old["result"].items():
                        if k not in keep:
                            setattr(r, k, v)
                    r.dedup_of = old["key"]
                    return
            _vitis(kdir, meta, passes, o, run, r, frontend_cache)
        except Fail as e:
            r.status, r.message = e.status, e.message
        finally:
            (run / "result.json").write_text(json.dumps(r.to_dict(), indent=2))
            if o.use_cache and r.status in (CACHEABLE_QUEUE if vitis_exec.is_queue() else CACHEABLE):
                _write_atomic(entry, json.dumps(r.to_dict(), indent=2))
                if r.post_opt_ir_hash and not r.dedup_of and r.status != "opt_fail":
                    p = data / "by_ir" / f"{_sha(base, r.post_opt_ir_hash)}.json"
                    _write_atomic(p, json.dumps({"key": key, "result": r.to_dict()}))


def evaluate(kernel, pass_seq=(), **opts) -> Result:
    """Measure one pass order. Never raises: problems are reported in Result.status."""
    start, r = time.time(), Result(kernel=str(kernel))
    try:
        r.pass_seq = list(pass_seq.split() if isinstance(pass_seq, str) else pass_seq)
        o = Options(**opts)
        log_root = pathlib.Path(o.data_dir).resolve() / "runs"
        log_root.mkdir(parents=True, exist_ok=True)
        r.log_dir = str(log_root)
        try:
            _evaluate(kernel, pass_seq, o, r, log_root)
        except Fail as e:
            r.status, r.message = e.status, e.message
            run = pathlib.Path(tempfile.mkdtemp(prefix="rejected-", dir=log_root))
            r.log_dir = str(run)
            (run / "result.json").write_text(json.dumps(r.to_dict(), indent=2))
    except Exception:
        r.status, r.message = "env_fail", traceback.format_exc()[-2000:]
    r.elapsed_s = round(time.time() - start, 2)
    return r


def evaluate_many(jobs, workers=8, **opts):
    """jobs: iterable of (kernel, pass_seq). Results come back in the same order."""
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(lambda j: evaluate(j[0], j[1], **opts), jobs))


def convergence(data_dir=None):
    """Per kernel: how many distinct optimised IRs survive Vitis's own back end (risk R1)."""
    out = {}
    for f in (pathlib.Path(data_dir or Options.data_dir) / "cache").glob("*.json"):
        d = json.loads(f.read_text())
        k = out.setdefault(d["kernel"], {"sequences": 0, "failed": 0, "a": set(), "b": set(), "q": set()})
        k["sequences"] += 1
        if d["status"] != "ok" or not d["post_opt_ir_hash"]:
            k["failed"] += d["status"] != "ok"
            continue
        k["a"].add(d["post_opt_ir_hash"])
        k["b"].add(d["post_backend_ir_hash"])
        k["q"].add((d["LUT"], d["FF"], d["DSP"], d["BRAM"], d["latency_cosim_cycles"]))
    return {k: {"sequences": v["sequences"], "failed": v["failed"], "distinct_after_opt": len(v["a"]),
                "distinct_after_backend": len(v["b"]), "distinct_results": len(v["q"])}
            for k, v in sorted(out.items())}
