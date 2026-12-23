"""Direct Vitis HLS backend: our own tcl project per job with the LLVM_CUSTOM_CMD hook.

Used when phaseorder cannot be used as-is:
  * kernels not registered in phaseorder (tpl_* template families, G-proxy / E3 / GB),
  * no_cache jobs when VG_NOCACHE_MODE=direct (default: phaseorder --no-cache).

Checked against phaseorder on 2026-12-18: same start command (vitis-run --mode hls), same hook,
same report paths, latency = cosim maximum.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config, hls_kernels
from .config import vitis_exec
from .phaseorder_adapter import Backend, normalize

SYN_TIMEOUT = config.TIMEOUT_S
IMPL_TIMEOUT = int(os.environ.get("VG_IMPL_TIMEOUT_S", "5400"))


def tcl_script(top: str, srcs: list[str], tbs: list[str], passes: list[str], impl: bool,
               part: str = config.PART, clock: float = config.CLOCK_NS, opt: str = config.VITIS_OPT,
               cosim: bool = True, pipeline_loops: int | None = None) -> str:
    L = ["open_project -reset proj", f"set_top {top}"]
    L += [f"add_files {{{s}}}" for s in srcs]
    L += [f"add_files -tb {{{t}}}" for t in tbs]
    L += ["open_solution -reset sol -flow_target vivado", f"set_part {{{part}}}",
          f"create_clock -period {clock:g} -name default"]
    if pipeline_loops is not None:      # round3 L-1 (config_compile -pipeline_loops 0)
        L.append(f"config_compile -pipeline_loops {int(pipeline_loops)}")
    if passes:  # empty list == no hook (REPORT AC6: identical numbers and backend IR hash)
        L.append(f"set ::LLVM_CUSTOM_OPT {{{opt}}}")
        L.append("set ::LLVM_CUSTOM_CMD {$LLVM_CUSTOM_OPT " + " ".join(passes) +
                 " $LLVM_CUSTOM_INPUT -o $LLVM_CUSTOM_OUTPUT}")
    L.append("csynth_design")
    if cosim:
        L.append("cosim_design")
    if impl:
        L.append("export_design -flow impl -rtl verilog -format ip_catalog")
    L.append("exit")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------ report parsers
def parse_csynth_xml(path: Path) -> dict:
    root = ET.parse(path).getroot()
    out = {}
    res = root.find(".//AreaEstimates/Resources")
    if res is not None:
        for tag, key in (("LUT", "lut"), ("FF", "ff"), ("DSP", "dsp"), ("DSP48E", "dsp"), ("BRAM_18K", "bram")):
            e = res.find(tag)
            if e is not None and e.text and key not in out:
                out[key] = e.text.strip()
    for tag, key in (("Best-caseLatency", "csynth_latency_best"), ("Worst-caseLatency", "csynth_latency_worst")):
        e = root.find(f".//SummaryOfOverallLatency/{tag}")
        if e is not None and e.text:
            out[key] = e.text.strip()
    e = root.find(".//SummaryOfTimingAnalysis/EstimatedClockPeriod")
    if e is not None and e.text:
        out["est_clock_ns"] = e.text.strip()
    return out


COSIM_ROW = re.compile(r"^\|\s*Verilog\s*\|\s*(\w+)\s*\|\s*([\w.]+)\s*\|\s*([\w.]+)\s*\|\s*([\w.]+)\s*\|", re.M)


def parse_cosim_rpt(text: str) -> dict:
    m = COSIM_ROW.search(text)
    if not m:
        return {}
    st, mn, avg, mx = m.groups()
    return {"cosim_status": st, "latency_min": mn, "latency_avg": avg, "latency": mx}   # max, as phaseorder


def parse_impl(text: str) -> dict:
    out = {}
    for key, pat in (("impl_lut", r"^\s*LUT:\s*(\d+)"), ("impl_ff", r"^\s*FF:\s*(\d+)"),
                     ("impl_dsp", r"^\s*DSP:\s*(\d+)"), ("impl_bram", r"^\s*BRAM:\s*(\d+)"),
                     ("impl_cp_ns", r"CP achieved post-implementation:\s*([\d.]+)")):
        m = re.search(pat, text, re.M)
        if m:
            out[key] = m.group(1)
    return out


def classify_log(log: str) -> str | None:
    if re.search(r"Segmentation fault|signal 11|SIGSEGV|Abnormal program termination", log):
        return "crash"
    return None


def ir_text_hash(bc: Path, projdir: Path) -> str | None:
    """Hash a backend bitcode file with the project path normalised away."""
    if not bc or not bc.exists():
        return None
    dis = Path(config.VITIS_OPT).with_name("llvm-dis")
    data = None
    if vitis_exec.is_queue() or dis.exists():
        p = config.run_tool([dis, bc, "-o", "-"], paths=[bc])
        if p.rc and vitis_exec.is_queue():      # no silent switch to hashing the raw file
            raise vitis_exec.ExecError(f"llvm-dis failed on {bc}: {p.stderr[-300:]}")
        if p.rc == 0:
            lines = [l for l in p.stdout.split(b"\n")
                     if not l.startswith(b"; ModuleID") and not l.startswith(b"source_filename")]
            data = b"\n".join(lines)
    if data is None:
        data = bc.read_bytes()
    data = data.replace(str(projdir).encode(), b"<P>")
    return hashlib.sha1(data).hexdigest()[:16]


def backend_bc(projdir: Path) -> Path | None:
    """The IR handed to scheduling is .autopilot/db/a.o.3.bc (else newest a.o.*.bc)."""
    db = projdir / "proj" / "sol" / ".autopilot" / "db"
    if not db.is_dir():
        return None
    c = db / "a.o.3.bc"
    if c.exists():
        return c
    cands = sorted(db.glob("a.o.*.bc"), key=lambda p: p.stat().st_mtime)
    return cands[-1] if cands else None


OPT_WRAPPER = """#!/bin/bash
# the bundled opt needs its own libraries; opt.rc tells an opt failure from a synthesis failure
export LD_LIBRARY_PATH={libs}
{opt} "$@" > {proj}/opt.log 2>&1
rc=$?
echo $rc > {proj}/opt.rc
exit $rc
"""


def run_vitis(projdir: Path, timeout: int, paths=(), impl: bool = False) -> tuple[str, bool]:
    """Run run.tcl like phaseorder does. Returns (log, timed_out); a timeout kills the whole process tree.
    An environment problem raises, before any log is interpreted."""
    vitis_exec.check_install(config.VITIS_SETTINGS)
    cmd = f"source '{config.VITIS_SETTINGS}' && exec vitis-run --mode hls --tcl '{projdir}/run.tcl'"
    logf = projdir / "vitis.log"
    env = {"LD_LIBRARY_PATH": None}
    if impl and (vitis_exec.is_queue() or Path(vitis_exec.LIBUDEV).exists()):
        env["LD_PRELOAD"] = vitis_exec.LIBUDEV   # Vivado aborts in containers otherwise (as phaseorder --impl)
    p = vitis_exec.run(["bash", "-c", cmd], timeout=timeout, cwd=projdir, env=env, log=logf,
                       kind="synth", paths=[projdir, *paths], scan=[projdir / "opt.log"])
    if p.env_problem:
        raise vitis_exec.ExecError(p.problem())
    return logf.read_text(errors="replace"), p.reason == "timeout"


def key_tags(job) -> list[str]:
    """Extra cache-key parts of a round3 job: the L-1 option and free tags (e.g. 'repeat=2'); [] for every other job."""
    tags = [f"pipeline_loops={int(job['pipeline_loops'])}"] if job.get("pipeline_loops") is not None else []
    return tags + [str(t) for t in job.get("key_tags") or ()]


def file_hash(path) -> str:
    return vitis_exec.opt_hash(path, "direct")


# ------------------------------------------------------------------ backend
class DirectBackend(Backend):
    name = "direct"

    def __init__(self, work: Path = config.DIRECT_WORK):
        self.work = Path(work)

    def kernel_dir(self, kernel: str) -> tuple[Path, str]:
        if kernel.startswith("tpl_"):
            d = self.work / "kernels" / kernel
            if not (d / "kernel.c").exists():
                hls_kernels.write_kernel(kernel, self.work / "kernels")
            return d, hls_kernels.TOP
        d = config.bench_dir(kernel)
        return d, json.loads((d / "kernel.json").read_text())["top"]

    def _files(self, d: Path):
        if (d / "kernel.json").exists():
            m = json.loads((d / "kernel.json").read_text())
            return [str(d / s) for s in m["sources"]], [str(d / s) for s in m["testbench"]]
        srcs = sorted(str(p) for p in d.iterdir() if p.suffix in (".c", ".cpp") and "tb" not in p.stem.lower())
        tbs = sorted(str(p) for p in d.iterdir() if p.suffix in (".c", ".cpp") and "tb" in p.stem.lower())
        return srcs, tbs

    def cache_key(self, job, d: Path) -> str:
        h = hashlib.sha1()
        for f in sorted(d.iterdir()):
            if f.is_file():
                h.update(f.name.encode()); h.update(f.read_bytes())
        key = [job["passes"], bool(job.get("impl")), bool(job.get("cosim", True)), config.PART,
               config.CLOCK_NS, config.VITIS_VERSION, file_hash(config.VITIS_OPT)]
        tags = key_tags(job)
        if tags:            # round3 only (L-1, impl repeats): a job without tags keeps its earlier key
            key.append(tags)
        h.update(json.dumps(key).encode())
        return h.hexdigest()[:20]

    def _run_one(self, job):
        d, top = self.kernel_dir(job["kernel"])
        key = self.cache_key(job, d)
        cache = self.work / "cache" / f"{key}.json"
        if cache.exists() and not job.get("no_cache"):
            raw = json.loads(cache.read_text()); raw["cached"] = True
            return normalize(raw, job, self.name)
        srcs, tbs = self._files(d)
        projdir = self.work / "proj" / f"{job['id']}_{os.getpid()}_{int(time.time()*1000)%100000}"
        projdir.mkdir(parents=True, exist_ok=True)
        wrapper = projdir / "opt.sh"
        wrapper.write_text(OPT_WRAPPER.format(libs=config.TOOL_LIBS, opt=config.VITIS_OPT, proj=projdir))
        wrapper.chmod(0o755)
        (projdir / "run.tcl").write_text(tcl_script(top, srcs, tbs, job["passes"], bool(job.get("impl")),
                                                    opt=str(wrapper), cosim=job.get("cosim", True),
                                                    pipeline_loops=job.get("pipeline_loops")))
        try:
            return self._measure(job, d, top, projdir, cache)
        finally:
            shutil.rmtree(projdir, ignore_errors=True)

    def _measure(self, job, d, top, projdir, cache):
        t0 = time.time()
        raw = {"status": "ok", "cached": False}
        log, timed_out = run_vitis(projdir, IMPL_TIMEOUT if job.get("impl") else SYN_TIMEOUT, paths=[d],
                                   impl=bool(job.get("impl")))
        if timed_out:
            raw["status"] = "timeout"
        sol = projdir / "proj" / "sol"
        xml = sol / "syn" / "report" / "csynth.xml"
        rc = projdir / "opt.rc"
        opt_rc = rc.read_text().strip() if rc.exists() else None
        if raw["status"] == "ok":
            if opt_rc not in (None, "0"):
                raw["status"] = "opt_fail"
                raw["error"] = (projdir / "opt.log").read_text(errors="replace")[:1500]
            elif xml.exists() and job["passes"] and opt_rc is None:
                raw["status"], raw["error"] = "error", "csynth finished but the custom opt hook never ran"
            elif xml.exists():
                raw.update(parse_csynth_xml(xml))
                rpt = sol / "sim" / "report" / f"{top}_cosim.rpt"
                cs = parse_cosim_rpt(rpt.read_text()) if rpt.exists() else {}
                raw.update(cs)
                if job.get("cosim", True) and cs.get("cosim_status", "").lower() != "pass":
                    wrong = re.search(r"COSIM 212-(361|359)", log) or cs.get("cosim_status", "").lower() == "fail"
                    raw["status"] = "cosim_mismatch" if wrong else "cosim_fail"
                if job.get("impl"):
                    txt = "".join(f.read_text(errors="ignore") for f in sol.glob("impl/**/*.rpt"))
                    im = parse_impl(txt)
                    raw.update(im)
                    if not im and raw["status"] == "ok":
                        raw["status"] = "impl_fail"
            else:
                # no "HLS 200-" message at all means the tool never started: an environment error, retried
                raw["status"] = (classify_log(log) or "csynth_fail") if "HLS 200-" in log else "error"
        raw["backend_ir_hash"] = ir_text_hash(backend_bc(projdir), projdir)
        raw["wall_s"] = round(time.time() - t0, 1)
        raw["log_tail"] = log[-1500:]
        # keep small artefacts, drop the project (REPORT §2 does the same)
        keep = self.work / "runs" / job["id"]
        keep.mkdir(parents=True, exist_ok=True)
        for f in (xml, projdir / "run.tcl"):
            if f.exists():
                shutil.copy(f, keep / f.name)
        (keep / "log_tail.txt").write_text(log[-20000:])
        cacheable = ("ok", "cosim_mismatch")
        if not vitis_exec.is_queue():   # in queue mode a failure could still be the worker's resource limits
            cacheable += ("csynth_fail", "opt_fail", "crash")
        if raw["status"] in cacheable and not job.get("no_cache"):
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(raw))
        return normalize(raw, job, self.name)

    def run(self, jobs, workers, log):
        log(f"[direct] {len(jobs)} jobs, {workers} workers, work={self.work}")
        def safe(job):
            try:
                return self._run_one(job)
            except Exception as e:      # missing sources, vitis_hls not found, ...
                return normalize({"status": "error", "error": f"{type(e).__name__}: {e}"}, job, self.name)
        for k in sorted({j["kernel"] for j in jobs if j["kernel"].startswith("tpl_")}):
            self.kernel_dir(k)          # write sources before the threads start, so none sees half a kernel
        with ThreadPoolExecutor(max_workers=workers) as ex:
            res = list(ex.map(safe, jobs))
        errs = [r["raw"].get("error") for r in res if r["status"] == "error"]
        if errs:
            log(f"[direct] {len(errs)} errors, first: {errs[0]}")
        return res
