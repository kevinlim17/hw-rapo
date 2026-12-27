"""Count cache hits of jobs before running them, without starting Vitis (read-only).

phaseorder jobs: recompute phaseorder's own cache key (phaseorder/core.py _evaluate: schema, kernel files, Vitis
version, part, clock, opt hash, cosim, impl, hook, pass list) and look for logs/phaseorder/cache/<key>.json.
direct jobs (tpl_*): DirectBackend.cache_key, only when the kernel source already exists (nothing is written).
phaseorder's second-level reuse by post-opt IR (by_ir/) needs opt to run and is not counted, so the hit count is a
lower bound. timeout results are never cached by phaseorder.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from . import config
from .phaseorder_adapter import route


def _core():
    sys.dont_write_bytecode = True          # do not leave __pycache__ in the phaseorder checkout
    root = str(config.PHASEORDER_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    from phaseorder import core
    return core


def phaseorder_key(job, core=None, _memo={}):
    core = core or _core()
    o = core.Options()
    d = config.bench_dir(job["kernel"])
    kid = str(d) if (d / "kernel.json").is_file() else job["kernel"]
    if kid not in _memo:
        _, _, kh = core.load_kernel(kid)
        _memo[kid] = kh
    if "opt" not in _memo:
        _memo["opt"] = core.file_hash(o.opt_binary)
    front = core._sha(core.SCHEMA, _memo[kid], core.VITIS, core.VITIS.name, o.part, o.clock_ns)
    if job.get("pipeline_loops") is not None:      # as phaseorder/core.py _evaluate
        front = core._sha(front, f"pipeline_loops={int(job['pipeline_loops'])}")
    base = core._sha(front, _memo["opt"], bool(job.get("cosim", True)), bool(job.get("impl")), True)
    key = core._sha(base, json.dumps(core.normalize_passes(job["passes"])))
    return Path(o.data_dir) / "cache" / f"{key}.json"


def cached_ids(jobs, backend: str = "phaseorder") -> tuple[set, str]:
    """Ids of jobs whose result is already in the backend's cache, and a note on how they were counted."""
    if backend == "mock":
        return set(), "mock backend: no cache"
    hit, notes = set(), set()
    core = direct = None
    for j in jobs:
        if j.get("no_cache"):
            continue
        b = route(j, backend)
        try:
            if b == "phaseorder":
                core = core or _core()
                if phaseorder_key(j, core).exists():
                    hit.add(j["id"])
            elif b == "direct":
                if direct is None:
                    from .vitis_direct import DirectBackend
                    direct = DirectBackend()
                d = direct.work / "kernels" / j["kernel"]
                if d.is_dir() and (direct.work / "cache" / f"{direct.cache_key(j, d)}.json").exists():
                    hit.add(j["id"])
        except Exception as e:          # phaseorder or Vitis missing: count as misses
            notes.add(f"{b}: {type(e).__name__}: {e}"[:200])
    return hit, "; ".join(sorted(notes)) or "phaseorder cache key / direct cache key (by_ir reuse not counted)"
