#!/usr/bin/env bash
# usage: ./run.sh [WORKERS=24]   synthesise the proposed pairs, then score, verify and rebuild the report
# One chunk for all jobs (phaseorder itself checks the 3 GB floor before every run and caches finished ones).
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../../common/run_common.sh"
export VG_BACKEND=phaseorder VG_CHUNK="${VG_CHUNK:-1000}"
python3 "$HERE/run.py" propose || exit 1
vg_run "$HERE" "${1:-24}" --no-analyze || exit $?
python3 "$HERE/run.py" score && python3 "$HERE/verify.py" && python3 -m common.transfer_report
