"""Disk guard: refuse to start (or continue) when free space is below the floor.

REPORT.md §2: the host has ~17 GB free and no new run may start under 3 GB.
CLI:  python3 -m common.disk_guard [--path P] [--need-mb N]
exit 0 = ok, 3 = not enough space.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from . import config


def free_gb(path: str | os.PathLike) -> float:
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(str(p)).free / 1024 ** 3


def measured_mb_per_run(runs_dir: Path = config.RUNS_LOG_DIR, sample: int = 200) -> float | None:
    """Average size of existing per-run log directories (None if none exist)."""
    if not runs_dir.is_dir():
        return None
    dirs = sorted((d for d in runs_dir.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime)[-sample:]
    if not dirs:
        return None
    tot = 0
    for d in dirs:
        for root, _, files in os.walk(d):
            for f in files:
                try:
                    tot += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
    return tot / len(dirs) / 1024 ** 2


def check(path=None, need_mb: float = 0.0, floor_gb: float | None = None) -> tuple[bool, str]:
    path = path or config.VITIS_RESULTS
    if floor_gb is None:        # queue mode: the worker's config decides, unless VG_MIN_FREE_GB is set
        skip = config.vitis_exec.is_queue() and not os.environ.get("VG_MIN_FREE_GB")
        floor_gb = 0.0 if skip else config.MIN_FREE_GB
    fg = free_gb(path)
    ok = fg - need_mb / 1024 >= floor_gb
    msg = f"free={fg:.2f} GB, need≈{need_mb/1024:.2f} GB, floor={floor_gb:.1f} GB at {path}"
    return ok, msg


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--path", default=None)
    ap.add_argument("--need-mb", type=float, default=0.0)
    a = ap.parse_args(argv)
    ok, msg = check(a.path, a.need_mb)
    print(("OK   " if ok else "STOP ") + msg)
    return 0 if ok else 3


if __name__ == "__main__":
    sys.exit(main())
