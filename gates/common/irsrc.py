"""Obtain -O0 textual IR for a kernel (features are extracted before any intervention, method plan §1.4)."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from . import config, hls_kernels


def clang_bin() -> str | None:
    c = os.environ.get("VG_CLANG")
    if c:
        return c
    v = Path(config.VITIS_OPT).with_name("clang")
    if v.exists():
        return str(v)
    return shutil.which("clang")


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
    env = config.tool_env() if Path(clang) == Path(config.VITIS_OPT).with_name("clang") else None
    texts = []
    for s in srcs:
        o = work / f"{kernel}_{s.stem}.ll"
        flags = ["-O0", "-emit-llvm", "-S", "-I", str(d)]
        p = subprocess.run([clang, *flags, "-Xclang", "-disable-O0-optnone", str(s), "-o", str(o)],
                           capture_output=True, text=True, env=env)
        if p.returncode != 0:   # clang 3.9 has no -disable-O0-optnone (and no optnone at -O0)
            p = subprocess.run([clang, *flags, str(s), "-o", str(o)], capture_output=True, text=True, env=env)
        if p.returncode == 0:
            texts.append(o.read_text())
    return "\n".join(texts) if texts else None
