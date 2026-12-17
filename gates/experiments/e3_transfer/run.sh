#!/usr/bin/env bash
# usage: ./run.sh [WORKERS=24] [--backend direct|mock] [--phase1-only]
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../../common/run_common.sh"
W=24; B=direct; P1=0
while [ $# -gt 0 ]; do case "$1" in --backend) B="$2"; shift 2;; --phase1-only) P1=1; shift;; [0-9]*) W="$1"; shift;; *) echo "unknown $1"; exit 2;; esac; done
export VG_BACKEND="$B"
vg_run "$HERE" "$W" --backend "$B" --no-analyze || exit $?
if [ "$P1" = 0 ]; then
  python3 "$HERE/gen_jobs.py" --phase 2 || exit 1
  vg_run "$HERE" "$W" --backend "$B" --no-analyze || exit $?
fi
python3 "$HERE/analyze.py"
