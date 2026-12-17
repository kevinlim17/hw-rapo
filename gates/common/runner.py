"""Resumable, disk-guarded job runner shared by every experiment.

python3 -m common.runner --exp experiments/<id> [--workers 24] [--backend phaseorder|direct|mock]
                         [--chunk 240] [--jobs FILE] [--dry-run]
  * reads <exp>/jobs.jsonl (or --jobs), skips ids that already have a non-error result
  * estimates hours (REPORT throughput) and disk (measured MB/run or VG_EST_MB_PER_RUN)
  * runs chunk by chunk; re-checks the >=3 GB floor before every chunk; appends to
    <exp>/results/results.jsonl; logs to <exp>/logs/run_<timestamp>.log
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from . import config, disk_guard
from .phaseorder_adapter import get_backend, route
from .results_io import read_jsonl, write_jsonl


class Logger:
    def __init__(self, path: Path | None):
        self.path = path
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, msg: str):
        if not msg:
            return
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        print(line, flush=True)
        if self.path:
            with open(self.path, "a") as f:
                f.write(line + "\n")


def pending_jobs(exp: Path, jobs_file: Path | None = None, retry_status=("error",)) -> tuple[list, list]:
    jobs = read_jsonl(jobs_file or exp / "jobs.jsonl")
    done = {r["id"] for r in read_jsonl(exp / "results" / "results.jsonl") if r.get("status") not in retry_status}
    return jobs, [j for j in jobs if j["id"] not in done]


def run_jobs(exp: Path, jobs: list[dict], workers: int, backend: str, chunk: int, log, dry=False,
             disk_path=None) -> list[dict]:
    if backend == "mock":
        mb = 0.0
    elif all(route(j, backend) == "direct" for j in jobs[:200]):
        mb = config.DIRECT_MB_PER_RUN          # direct backend keeps csynth.xml + tcl + log tail only
    else:
        mb = disk_guard.measured_mb_per_run()
        mb = config.EST_MB_PER_RUN if mb is None else mb
    log(f"pending={len(jobs)}  est≈{config.hours_for(len(jobs), workers):.2f} h at {workers} workers "
        f"(no cache hits assumed), disk≈{len(jobs) * mb / 1024:.2f} GB ({mb:.1f} MB/run)")
    if dry or not jobs:
        return []
    out = []
    res_file = exp / "results" / "results.jsonl"
    for i in range(0, len(jobs), chunk):
        part = jobs[i:i + chunk]
        if backend != "mock":
            ok, msg = disk_guard.check(disk_path, need_mb=len(part) * mb)
            log(("disk OK: " if ok else "disk STOP: ") + msg)
            if not ok:
                log("stopping before chunk %d; rerun later — finished jobs are kept" % (i // chunk))
                break
        by_backend = {}
        for j in part:
            by_backend.setdefault(route(j, backend), []).append(j)
        for bname, js in by_backend.items():
            t0 = time.time()
            res = get_backend(bname).run(js, workers, log)
            write_jsonl(res_file, res, mode="a")
            out += res
            st = {}
            for r in res:
                st[r["status"]] = st.get(r["status"], 0) + 1
            log(f"chunk {i // chunk}: backend={bname} n={len(js)} {st} in {time.time() - t0:.0f}s")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", required=True)
    ap.add_argument("--workers", type=int, default=24)
    ap.add_argument("--backend", default="phaseorder", choices=["phaseorder", "direct", "mock"])
    ap.add_argument("--chunk", type=int, default=int(os.environ.get("VG_CHUNK", "240")))
    ap.add_argument("--jobs", default=None)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    exp = Path(a.exp).resolve()
    log = Logger(exp / "logs" / f"run_{time.strftime('%Y%m%d_%H%M%S')}.log")
    all_jobs, todo = pending_jobs(exp, Path(a.jobs) if a.jobs else None)
    log(f"exp={exp.name} jobs={len(all_jobs)} done={len(all_jobs) - len(todo)} backend={a.backend}")
    run_jobs(exp, todo, a.workers, a.backend, a.chunk, log, a.dry_run)
    _, left = pending_jobs(exp, Path(a.jobs) if a.jobs else None)
    log(f"remaining={len(left)}")
    return 0 if not left or a.dry_run else 2


if __name__ == "__main__":
    sys.exit(main())
