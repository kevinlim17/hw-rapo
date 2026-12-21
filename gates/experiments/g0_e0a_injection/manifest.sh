#!/usr/bin/env bash
# Version manifest generator (E-0a deliverable). Writes results/version_manifest.json. Read-only.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(cd "$HERE/../.." && pwd)"
mkdir -p "$HERE/results"
export PYTHONPATH="$ROOT"
source "$ROOT/common/run_common.sh"; vg_source_vitis
python3 - "$HERE/results/version_manifest.json" <<'PY'
import json, os, platform, subprocess, sys, hashlib, time
from common import config
def sh(c):
    try: return subprocess.run(c, shell=True, capture_output=True, text=True, timeout=120).stdout.strip()
    except Exception as e: return f"ERR {e}"
def sha(p):
    try: return hashlib.sha256(open(p,'rb').read()).hexdigest()
    except Exception: return None
X = config.vitis_exec
def tool(*c):
    try: return config.run_tool(c, timeout=120).text.strip()
    except Exception as e: return f"ERR {e}"
def opt_sha(p): return X.IDENTITY["opt_sha256"] if X.is_queue() and p == X.IDENTITY["opt"] else sha(p)
m = {
 "date": time.strftime("%Y-%m-%d %H:%M:%S"), "host": platform.node(),
 "os": sh("cat /etc/os-release | head -2"), "kernel": platform.release(), "python": sys.version.split()[0],
 "cpu": sh("lscpu | grep 'Model name'"), "nproc": os.cpu_count(), "mem": sh("free -g | head -2"),
 "vitis_hls_version": "\n".join(tool("bash", "-c", f"unset LD_LIBRARY_PATH; source '{config.VITIS_SETTINGS}' && vitis_hls -version 2>&1").splitlines()[:3]),
 "opt_path": config.VITIS_OPT, "opt_version": tool(config.VITIS_OPT, "--version"), "opt_sha256": opt_sha(config.VITIS_OPT),
 "pass_manager": "legacy (-name flags)", "part": config.PART, "clock_ns": config.CLOCK_NS,
 "pragma_preset": "P0 (benchmarks without HLS pragmas, REPORT §6)",
 "phaseorder_rev": sh(f"cd {config.PHASEORDER_ROOT} && (git rev-parse HEAD 2>/dev/null || echo no-git)"),
 "hook": "::LLVM_CUSTOM_CMD (official), REPORT §2",
 "cache_key_K": {"T": "vitis_hls", "V": config.VITIS_VERSION, "D": config.PART, "C": config.CLOCK_NS, "P": "P0",
                 "A": "see results/alphabet.json"},
 "done_in_REPORT": ["AC1 baseline csynth+cosim 8/8", "AC3 all successful runs pass cosim", "AC4 failure status codes",
                     "AC5 cache", "AC6 empty hook == no hook (numbers + backend IR hash, 8/8)"],
}
json.dump(m, open(sys.argv[1], "w"), indent=1, ensure_ascii=False); print(json.dumps(m, indent=1, ensure_ascii=False))
PY
