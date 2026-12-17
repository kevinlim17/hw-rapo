#!/usr/bin/env bash
# usage: ./run.sh [--no-bench]    (no synthesis; seconds)
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(cd "$HERE/../.." && pwd)"
export PYTHONPATH="$ROOT"
source "$ROOT/common/run_common.sh"; vg_source_vitis
python3 "$HERE/gen_jobs.py"
python3 "$HERE/build_features.py" "$@"
python3 "$HERE/analyze.py"
