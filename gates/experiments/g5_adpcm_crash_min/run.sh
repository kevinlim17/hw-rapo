#!/usr/bin/env bash
# usage: ./run.sh [WORKERS=16] [--backend phaseorder|direct|mock]
# step1 reproduce (runner) -> step2 ddmin (sequential rounds, each round parallel) -> analyze
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../../common/run_common.sh"
W="${1:-16}"; [[ "${1:-}" =~ ^[0-9]+$ ]] && shift || W=16
B=phaseorder; [ "${1:-}" = "--backend" ] && B="$2"
export VG_BACKEND="$B"
vg_run "$HERE" "$W" --backend "$B" --no-analyze || exit $?
python3 "$HERE/ddmin_driver.py" --workers "$W" --backend "$B"
python3 "$HERE/analyze.py"
