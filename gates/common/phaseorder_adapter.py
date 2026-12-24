"""Thin adapter between experiment job files and the server's `phaseorder` tool.

This is the ONLY place that knows how phaseorder is invoked and what it prints.
Checked against phaseorder/__main__.py and core.py on 2026-12-18: batch reads {kernel, pass_seq},
prints one JSON result per job in input order, and takes --no-cache / --no-cosim / --timeout-s
for the whole call (so a batch is split when its jobs differ in them).

Experiment-side job schema (written by every gen_jobs.py, one JSON per line):
    {"id": str, "kernel": str, "passes": ["-gvn", ...], "variant": str,
     "impl": bool, "no_cache": bool, "cosim": bool, "backend": null|"phaseorder"|"direct",
     "group": str, "meta": {...}}
Normalised result schema (appended to <exp>/results/results.jsonl):
    {"id", "kernel", "passes", "variant", "status", "latency", "lut", "ff", "dsp", "bram",
     "area", "opt_ir_hash", "backend_ir_hash", "cached", "wall_s",
     "impl_lut", "impl_ff", "impl_dsp", "impl_bram", "impl_cp_ns", "backend", "raw"}
latency is the cosim maximum when cosim ran, else the csynth worst-case estimate (latency_source).
status ∈ {ok, opt_fail, csynth_fail, cosim_mismatch, cosim_fail, impl_fail, timeout, crash, error}
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config
from .config import vitis_exec
from .seqgen import job_id

STATUSES = {"ok", "opt_fail", "csynth_fail", "cosim_mismatch", "cosim_fail", "impl_fail", "timeout", "crash", "error"}

# How no_cache jobs bypass the cache.
#   "flag"  : `python3 -m phaseorder batch --no-cache` (ignores and does not write the cache or IR reuse)
#   "direct": route them to the direct Vitis backend
NOCACHE_MODE = os.environ.get("VG_NOCACHE_MODE", "flag")
# "batch" (stdin jobs.jsonl) or "eval" (one
#   `python3 -m phaseorder eval` per job, parallel). eval's CLI is documented in REPORT §2.
PHASEORDER_MODE = os.environ.get("VG_PHASEORDER_MODE", "batch")


# ------------------------------------------------------------------ job helpers
def make_job(kernel, passes, group="", variant="", impl=False, no_cache=False, backend=None, cosim=True, **meta):
    passes = list(passes)
    v = variant or ("impl" if impl else "")
    return {"id": job_id(kernel, passes, v), "kernel": kernel, "passes": passes, "variant": v,
            "impl": bool(impl), "no_cache": bool(no_cache), "cosim": bool(cosim), "backend": backend, "group": group,
            "meta": meta}


def to_phaseorder_job(job: dict) -> dict:
    """Experiment job -> one line of phaseorder's jobs.jsonl.

    phaseorder looks names up in benchmarks/ only; kernels elsewhere (hlsyn-*) go in as a path.
    The cache key uses file contents, so the path does not change it.
    """
    d = config.bench_dir(job["kernel"])
    known = (d / "kernel.json").is_file() and d.parent != config.PHASEORDER_ROOT / "benchmarks"
    return {"kernel": str(d) if known else job["kernel"], "pass_seq": list(job["passes"])}


# ------------------------------------------------------------------ result normalisation
ALIASES = {  # first match wins; phaseorder's own keys first where they differ
    "status": ["status", "state", "result", "outcome"],
    "latency": ["latency_cosim_cycles", "latency", "cycles", "cosim_latency", "latency_cycles", "cosim_cycles", "lat"],
    "lut": ["lut", "LUT", "luts"],
    "ff": ["ff", "FF", "ffs"],
    "dsp": ["dsp", "DSP", "dsp48e", "DSP48E"],
    "bram": ["bram", "BRAM", "bram_18k", "BRAM_18K"],
    "opt_ir_hash": ["post_opt_ir_hash", "opt_ir_hash", "opt_hash", "post_opt_hash", "ir_hash", "opt_ir"],
    "backend_ir_hash": ["post_backend_ir_hash", "backend_ir_hash", "backend_hash", "be_hash", "backend_ir", "final_ir_hash"],
    "cached": ["cached", "cache_hit", "reused", "from_cache"],
    "wall_s": ["wall_s", "elapsed_s", "elapsed", "seconds", "duration", "time_s"],
    "impl_lut": ["impl_lut", "impl_LUT"], "impl_ff": ["impl_ff", "impl_FF"],
    "impl_dsp": ["impl_dsp", "impl_DSP"], "impl_bram": ["impl_bram", "impl_BRAM"],
    "impl_cp_ns": ["impl_cp_ns", "cp_achieved", "impl_cp", "achieved_clock_ns"],
    "kernel": ["kernel", "bench", "benchmark", "name"],
    "passes": ["pass_seq", "passes", "sequence", "order", "pass_list"],
}


def _flatten(d, prefix="", out=None):
    out = {} if out is None else out
    for k, v in d.items():
        if isinstance(v, dict):
            _flatten(v, f"{prefix}{k}_" if prefix else f"{k}_", out)
            _flatten(v, prefix, out)         # also expose leaf keys unprefixed
        else:
            out.setdefault(f"{prefix}{k}", v)
    return out


def _status(v, d) -> str:
    s = str(v if v is not None else "").lower()
    if s in STATUSES:
        return s
    if any(t in s for t in ("timeout", "time_out", "timed")):
        return "timeout"
    if any(t in s for t in ("segfault", "segmentation", "crash", "signal 11", "sigsegv")):
        return "crash"
    if "opt" in s and ("fail" in s or "err" in s or "invalid" in s):
        return "opt_fail"
    if "csynth" in s or "synth" in s:
        return "csynth_fail" if ("fail" in s or "err" in s) else "ok"
    if "cosim" in s:
        return "cosim_mismatch" if "mismatch" in s else "cosim_fail" if "fail" in s else "ok"
    if "impl" in s:
        return "impl_fail"
    if s in ("pass", "passed", "success", "succeeded", "done", "0", "true"):
        return "ok"
    if s == "" and d.get("latency") not in (None, ""):
        return "ok"
    return "error" if s else "error"


def _num(v):
    if v is None or v == "" or str(v).upper() in ("NA", "N/A", "NONE", "NULL"):
        return None
    try:
        f = float(v)
        return int(f) if f.is_integer() else f
    except (TypeError, ValueError):
        return None


def area_of(r) -> float | None:
    if any(r.get(k) is None for k in ("lut", "ff", "dsp", "bram")):
        return None
    c = config.CAP
    return r["lut"] / c["lut"] + r["ff"] / c["ff"] + r["dsp"] / c["dsp"] + r["bram"] / c["bram"]


def normalize(raw: dict, job: dict | None = None, backend: str = "phaseorder") -> dict:
    flat = _flatten(raw) if isinstance(raw, dict) else {}
    out = {}
    for canon, names in ALIASES.items():
        for n in names:
            if n in flat and flat[n] is not None:
                out[canon] = flat[n]
                break
    for k in ("latency", "lut", "ff", "dsp", "bram", "wall_s", "impl_lut", "impl_ff", "impl_dsp",
              "impl_bram", "impl_cp_ns"):
        out[k] = _num(out.get(k))
    cosim = (job or {}).get("cosim", True)
    out["latency_source"] = "cosim" if out["latency"] is not None else None
    if not cosim:      # csynth-only kernels: worst-case estimate, never mixed with cosim values
        out["latency"] = _num(flat.get("latency_est_cycles", flat.get("csynth_latency_worst")))
        out["latency_source"] = "csynth" if out["latency"] is not None else None
    out["status"] = _status(out.get("status"), out)
    out["cached"] = bool(out.get("cached")) if out.get("cached") is not None else None
    if job:
        out.update(id=job["id"], kernel=job["kernel"], passes=" ".join(job["passes"]),
                   variant=job.get("variant", ""))
    else:
        p = out.get("passes")
        out["passes"] = " ".join(p) if isinstance(p, list) else (p or "")
    out["area"] = area_of(out)
    out["backend"] = backend
    out["raw"] = raw
    return out


def parse_stdout_json(text: str) -> list[dict]:
    """JSON objects printed one per line (or pretty-printed blocks) -> list."""
    objs = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                objs.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    if objs:
        return objs
    # pretty-printed: scan balanced braces
    depth, start = 0, None
    for i, ch in enumerate(text):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}" and depth:
            depth -= 1
            if depth == 0 and start is not None:
                try:
                    objs.append(json.loads(text[start:i + 1]))
                except json.JSONDecodeError:
                    pass
    return objs


def parse_kv_text(text: str) -> dict:
    """Fallback for human-readable output: 'latency: 3683', 'LUT = 19308' ..."""
    d = {}
    for m in re.finditer(r"([A-Za-z_][\w ]*?)\s*[:=]\s*([\w.\-]+)", text):
        d.setdefault(m.group(1).strip().replace(" ", "_"), m.group(2))
    return d


# ------------------------------------------------------------------ backends
class Backend:
    name = "base"

    def run(self, jobs: list[dict], workers: int, log) -> list[dict]:
        raise NotImplementedError


class PhaseorderBackend(Backend):
    name = "phaseorder"

    def __init__(self, root: Path = config.PHASEORDER_ROOT, timeout_s: int = 24 * 3600):
        self.root = Path(root)
        # in queue mode these outer limits would count the queue wait; the worker enforces the inner ones
        self.timeout_s = None if vitis_exec.is_queue() else timeout_s
        self.eval_timeout_s = None if vitis_exec.is_queue() else 7200

    def _match(self, jobs, objs):
        if len(objs) == len(jobs) and all(
                list(o.get("pass_seq", [])) == list(j["passes"]) for o, j in zip(objs, jobs)):
            return [normalize(o, j, self.name) for o, j in zip(objs, jobs)]   # batch keeps input order
        by_key = {}
        for o in objs:
            n = normalize(o)
            by_key.setdefault((n.get("kernel"), n.get("passes")), []).append(o)
        res = []
        for j in jobs:
            cand = by_key.get((j["kernel"], " ".join(j["passes"])))
            if cand:
                res.append(normalize(cand.pop(0), j, self.name))
            else:
                res.append(normalize({"status": "error", "error": "no result matched"}, j, self.name))
        return res

    @staticmethod
    def batch_cmd(jobs, workers) -> list[str]:
        cmd = [sys.executable, "-m", "phaseorder", "batch", "--workers", str(workers),
               "--timeout-s", str(config.TIMEOUT_S)]
        if jobs[0].get("no_cache"):
            cmd.append("--no-cache")
        if not jobs[0].get("cosim", True):
            cmd.append("--no-cosim")
        if jobs[0].get("pipeline_loops") is not None:      # round3 L-1; absent in every earlier job
            cmd += ["--pipeline-loops", str(int(jobs[0]["pipeline_loops"]))]
        if jobs[0].get("use_hook", True) is False:          # pragma sweep nohook: plain Vitis flow, empty pass list
            cmd.append("--no-hook")
        return cmd

    def _batch(self, jobs, workers, log):
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
            for j in jobs:
                f.write(json.dumps(to_phaseorder_job(j)) + "\n")
            path = f.name
        cmd = self.batch_cmd(jobs, workers)
        env = dict(os.environ)
        log(f"$ (cd {self.root} && {' '.join(cmd)} < {path})  [{len(jobs)} jobs]")
        t0 = time.time()
        with open(path) as fin:
            p = subprocess.run(cmd, cwd=self.root, stdin=fin, capture_output=True, text=True,
                               env=env, timeout=self.timeout_s)
        log(p.stderr[-4000:])
        objs = parse_stdout_json(p.stdout)
        if not objs:
            objs = self._scan_run_dirs(t0)           # stdout lost: read the run directories
        os.unlink(path)
        return self._match(jobs, objs)

    def _scan_run_dirs(self, since: float) -> list[dict]:
        """Each run dir under logs/phaseorder/runs/ holds a result.json with the eval output's keys."""
        objs = []
        d = config.RUNS_LOG_DIR
        if not d.is_dir():
            return objs
        for run in d.iterdir():
            if run.is_dir() and run.stat().st_mtime >= since - 1:
                for f in sorted(run.glob("*.json")):
                    try:
                        objs.append(json.loads(f.read_text()))
                        break
                    except (json.JSONDecodeError, OSError):
                        continue
        return objs

    def _eval_one(self, j):
        cmd = [sys.executable, "-m", "phaseorder", "eval"]
        if j.get("impl"):
            cmd.append("--impl")
        if j.get("no_cache"):
            cmd.append("--no-cache")
        if not j.get("cosim", True):
            cmd.append("--no-cosim")
        cmd += ["--timeout-s", str(config.TIMEOUT_S), to_phaseorder_job(j)["kernel"], "--", *j["passes"]]
        t0 = time.time()
        try:
            p = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, timeout=self.eval_timeout_s)
        except subprocess.TimeoutExpired:
            return normalize({"status": "timeout"}, j, self.name)
        except OSError as e:
            return normalize({"status": "error", "error": str(e)}, j, self.name)
        objs = parse_stdout_json(p.stdout)
        raw = objs[-1] if objs else parse_kv_text(p.stdout)
        if p.returncode != 0 and not objs:
            raw = {"status": "error", "rc": p.returncode, "stderr": p.stderr[-2000:]}
        raw.setdefault("wall_s", time.time() - t0)
        return normalize(raw, j, self.name)

    def run(self, jobs, workers, log):
        impl_jobs = [j for j in jobs if j.get("impl")]
        if PHASEORDER_MODE == "eval" or impl_jobs:
            # impl through batch is unverified -> use the documented `eval --impl` path
            with ThreadPoolExecutor(max_workers=workers) as ex:
                return list(ex.map(self._eval_one, jobs))
        try:
            groups = {}                 # one call per (no_cache, cosim, pipeline_loops, use_hook): options of the batch
            for j in jobs:
                groups.setdefault((bool(j.get("no_cache")), j.get("cosim", True), j.get("pipeline_loops"),
                                   j.get("use_hook", True)), []).append(j)
            done = {r["id"]: r for js in groups.values() for r in self._batch(js, workers, log)}
            return [done[j["id"]] for j in jobs]
        except Exception as e:          # phaseorder missing, timeout, ...
            log(f"[phaseorder] batch failed: {type(e).__name__}: {e}")
            return [normalize({"status": "error", "error": str(e)}, j, self.name) for j in jobs]


def get_backend(name: str) -> Backend:
    if name == "phaseorder":
        return PhaseorderBackend()
    if name == "direct":
        from .vitis_direct import DirectBackend
        return DirectBackend()
    if name == "mock":
        from .mock_backend import MockBackend
        return MockBackend()
    raise ValueError(name)


def route(job: dict, default: str) -> str:
    """Which backend a job goes to."""
    if default == "mock":
        return "mock"
    if job.get("backend"):
        return job["backend"]
    if job["kernel"].startswith("tpl_"):      # not registered in phaseorder
        return "direct"
    if job.get("no_cache") and NOCACHE_MODE == "direct":
        return "direct"
    return default
