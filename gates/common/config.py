"""Server paths, throughput constants and fixed experimental context.

Every value that depends on the server is overridable by environment variable so the
package can be dry-run locally (backend=mock) without touching these defaults.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parent.parent

# ---- server layout (REPORT.md §2) -------------------------------------------------
PHASEORDER_ROOT = Path(os.environ.get("PHASEORDER_ROOT", "/root/vitis/code/phaseorder"))
# container/vitis_exec.py starts every Vitis tool; a copy of gates/ alone uses the one next to phaseorder
_EXEC_DIR = PKG_ROOT.parent / "container"
if not (_EXEC_DIR / "vitis_exec.py").is_file():
    _EXEC_DIR = PHASEORDER_ROOT.parent.parent / "container"
sys.path.insert(0, str(_EXEC_DIR))
import vitis_exec  # noqa: E402

VITIS_RESULTS = Path(os.environ.get("VITIS_RESULTS", "/root/vitis/results"))
PHASEORDER_DATA = Path(os.environ.get("PHASEORDER_DATA", "/root/vitis/logs/phaseorder"))   # cache, by_ir, frontend, runs
RUNS_LOG_DIR = Path(os.environ.get("PHASEORDER_RUNS", str(PHASEORDER_DATA / "runs")))
# kernel sources: one directory per kernel with a kernel.json (top, sources, testbench)
BENCH_SRC_DIRS = ([Path(os.environ["VG_BENCH_SRC"])] if os.environ.get("VG_BENCH_SRC")
                  else [PHASEORDER_ROOT / "benchmarks", PHASEORDER_ROOT / "benchmarks_hlsyn",
                        PHASEORDER_ROOT / "benchmarks_pragma"])     # round3 L1/L2 variants (<kernel>@L1, @L2)
XILINX_ROOT = Path(os.environ.get("XILINX_ROOT", "/root/Xilinx"))
# Vitis-bundled LLVM 7 opt (checked by probe/probe.sh). It only starts with TOOL_ENV, see below.
VITIS_OPT = os.environ.get("VITIS_OPT", str(XILINX_ROOT / "Vitis/2024.2/lnx64/tools/clang-3.9-csynth/bin/opt"))
VITIS_SETTINGS = Path(os.environ.get("VG_SETTINGS", str(XILINX_ROOT / "Vitis/2024.2/settings64.sh")))
TOOL_LIBS = os.environ.get("VG_TOOL_LIBS", str(XILINX_ROOT / "Vitis/2024.2/lib/lnx64.o"))
TIMEOUT_S = int(os.environ.get("VG_TIMEOUT_S", "3600"))        # per condition (transfer Seed)
# where the direct backend keeps its own cache / temp projects (inside results tree)
DIRECT_WORK = Path(os.environ.get("VG_DIRECT_WORK", str(VITIS_RESULTS / "vitis-gates" / "direct")))

# ---- fixed context K = (T, V, D, C, P, A) -------------------------------------------
PART = os.environ.get("VG_PART", "xc7a100tcsg324-1")
CLOCK_NS = float(os.environ.get("VG_CLOCK_NS", "10"))
VITIS_VERSION = "2024.2"
# xc7a100t capacities (DS180): used for the scalar 'area' = sum of utilisation ratios
CAP = {"lut": 63400, "ff": 126800, "dsp": 240, "bram": 270}   # bram in BRAM_18K units

# ---- kernels already registered in phaseorder (REPORT.md §3) -------------------------
BENCH_KERNELS = ["adpcm", "dfadd", "sha", "gemm", "k2mm", "atax", "bicg", "mvt"]
CONTROL_KERNELS = ["adpcm", "dfadd"]          # order-sensitive per REPORT §1

# ---- disk / throughput (REPORT.md §2) -------------------------------------------------
MIN_FREE_GB = float(os.environ.get("VG_MIN_FREE_GB", "3"))
RUNS_PER_HOUR_16W = 450.0       # measured: 72 order runs / ~10 min at 16 workers
SPEEDUP_24W = 1.4               # conservative; 24 workers worked (REPORT §2)
IMPL_SECONDS = 220.0            # one Vivado --impl run (atax), cosim excluded
EST_MB_PER_RUN = float(os.environ.get("VG_EST_MB_PER_RUN", "5"))   # ASSUMPTION — run.sh re-measures
DIRECT_MB_PER_RUN = 0.2         # our direct backend: csynth.xml + run.tcl + 20 kB log tail + cache json
SEED = 20260930                 # same seed as the interim experiment


# environment for the Vitis-bundled opt/clang/llvm-dis; without it they fail to load libraries
TOOL_ENV = {"LD_LIBRARY_PATH": TOOL_LIBS}


def run_tool(cmd, timeout: float = 600, **kw) -> "vitis_exec.Outcome":
    """Run a bundled tool here or in the worker container; an environment problem raises."""
    p = vitis_exec.run(cmd, timeout=timeout, env=TOOL_ENV, split=True, **kw)
    if p.env_problem:
        raise vitis_exec.ExecError(p.problem())
    return p


def bench_dir(kernel: str) -> Path:
    """Source directory of a phaseorder kernel (benchmarks/ or benchmarks_hlsyn/)."""
    for d in BENCH_SRC_DIRS:
        if (d / kernel / "kernel.json").is_file():
            return d / kernel
    return BENCH_SRC_DIRS[0] / kernel


def hours_for(n_runs: int, workers: int = 16, cache_hit_rate: float = 0.0) -> float:
    rate = RUNS_PER_HOUR_16W * (workers / 16.0 if workers <= 16 else SPEEDUP_24W)
    return n_runs * (1.0 - cache_hit_rate) / rate
