#!/usr/bin/env bash
# usage: ./run.sh [WORKERS=16] [--backend phaseorder|direct|mock] [--dry-run] [--regen] [--no-analyze]
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=../../common/run_common.sh
source "$HERE/../../common/run_common.sh"
export VG_BACKEND="${VG_BACKEND:-phaseorder}"
vg_run "$HERE" "$@"
