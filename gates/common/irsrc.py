"""Obtain -O0 textual IR for a kernel (features are extracted before any intervention, method plan §1.4)."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import config, hls_kernels
from .config import vitis_exec


def clang_bin() -> str | None:
    c = os.environ.get("VG_CLANG")
    if c:
        return c
    v = Path(config.VITIS_OPT).with_name("clang")
    if v.exists() or (vitis_exec.is_queue() and config.VITIS_OPT == vitis_exec.IDENTITY["opt"]):
        return str(v)
    return None if vitis_exec.is_queue() else shutil.which("clang")     # queue: no silent switch to another clang


def bench_dir(kernel: str) -> Path:
    return config.bench_dir(kernel)


def o0_ir(kernel: str, work: Path) -> str | None:
    clang = clang_bin()
    if not clang:
        return None
    work.mkdir(parents=True, exist_ok=True)
    if kernel.startswith("tpl_"):
        d = hls_kernels.write_kernel(kernel, work / "src")
        srcs = [d / "kernel.c"]
    else:
        d = bench_dir(kernel)
        if not d.is_dir():
            return None
        srcs = [p for p in d.iterdir() if p.suffix in (".c", ".cpp") and "tb" not in p.stem.lower()]
    bundled = Path(clang) == Path(config.VITIS_OPT).with_name("clang")
    texts = []
    # the worker sees the sources read-only, so the output goes through a temporary directory
    with tempfile.TemporaryDirectory(dir=vitis_exec.tmp_root()) as t:
        for s in srcs:
            o = Path(t) / f"{kernel}_{s.stem}.ll"
            flags = ["-O0", "-emit-llvm", "-S", "-I", str(d)]
            for extra in (["-Xclang", "-disable-O0-optnone"], []):  # clang 3.9 has no such flag (and no optnone at -O0)
                if bundled:
                    rc = config.run_tool([clang, *flags, *extra, s, "-o", o], paths=[d]).rc
                else:
                    rc = subprocess.run([clang, *flags, *extra, str(s), "-o", str(o)], capture_output=True).returncode
                if rc == 0:
                    texts.append(o.read_text())
                    shutil.copy(o, work / o.name)
                    break
    return "\n".join(texts) if texts else None
