#!/usr/bin/env bash
# usage: ./run.sh [WORKERS=16] [--backend direct|mock] [--pop 16 --gens 15 --seeds 0,1,2 --families a,b]
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../../common/run_common.sh"
W=16; B=direct; EXTRA=()
while [ $# -gt 0 ]; do case "$1" in --backend) B="$2"; shift 2;; --pop|--gens|--seeds|--families) EXTRA+=("$1" "$2"); shift 2;; [0-9]*) W="$1"; shift;; *) echo "unknown $1"; exit 2;; esac; done
export VG_BACKEND="$B"
vg_run "$HERE" "$W" --backend "$B" --no-analyze || exit $?
python3 "$HERE/nsga2_driver.py" --workers "$W" --backend "$B" "${EXTRA[@]}" || exit $?
python3 "$HERE/analyze.py"
