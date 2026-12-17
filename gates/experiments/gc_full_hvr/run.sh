#!/usr/bin/env bash
# later-stage stub: gen_jobs.py checks prerequisites; analyze.py works on the documented input files.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; export PYTHONPATH="$(cd "$HERE/../.." && pwd)"
python3 "$HERE/gen_jobs.py" || echo "[stub] prerequisites not met — see README.md"
python3 "$HERE/analyze.py"
