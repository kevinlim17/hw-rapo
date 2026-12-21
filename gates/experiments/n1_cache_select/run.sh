#!/usr/bin/env bash
# usage: ./run.sh [WORKERS=24]   Gate 1 (nsga2.seed.yaml): rescore HLSyn internal and E3, synthesise the new
# cross-transfer pairs, then score the cross transfer. Results go to $VITIS_RESULTS (default /root/vitis/results).
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../../common/run_common.sh"
export VG_BACKEND=phaseorder VG_CHUNK="${VG_CHUNK:-1000}"
R="${VITIS_RESULTS:-/root/vitis/results}"
python3 "$HERE/run.py" local --results "$R" || exit 1
python3 "$HERE/run.py" propose --results "$R" || exit 1
vg_run "$HERE" "${1:-24}" --no-analyze || exit $?
python3 "$HERE/run.py" cross --results "$R"
