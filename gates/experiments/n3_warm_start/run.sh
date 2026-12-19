#!/usr/bin/env bash
# usage: ./run.sh [WORKERS=24] [--backend phaseorder|mock]
# Gate 3 (nsga2.seed.yaml): convert the cache picks, plan, then warm-start NSGA-II one generation batch at a time
# (resumable: rerun to continue), then score and verify. HLSyn kernels go through phaseorder, tpl_* kernels through the
# direct backend, at the same time. Results go to $VITIS_RESULTS (default /root/vitis/results). Disk floor 3 GB is
# checked before every batch. Gate 2's measurements (nsga2_gate2_measurements.jsonl) are read for the comparison.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../../common/run_common.sh"
W=24; B=phaseorder
while [ $# -gt 0 ]; do case "$1" in --backend) B="$2"; shift 2;; [0-9]*) W="$1"; shift;; *) echo "unknown $1"; exit 2;; esac; done
R="${VITIS_RESULTS:-/root/vitis/results}"
ROOT="$(cd "$HERE/../.." && pwd)"
cd "$ROOT" || exit 1
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
WORK="$HERE"
N2W="$ROOT/experiments/n2_set_search"
if [ "$B" = "mock" ]; then
  # fake numbers: never into the real results. Inputs are copied to a temporary directory; Gate 2's measurements are
  # not copied (the mock run scores Gate 3 alone) and Gate 2's work directory is not read.
  T="$(mktemp -d)"; mkdir -p "$T/res"; WORK="$T/work"; N2W=""
  for f in hlsyn_sweep_results.json transfer_e3_measurements.jsonl transfer_cross_measurements.jsonl \
           transfer_hlsyn_internal.json transfer_e3.json order_results.json \
           nsga2_gate1_hlsyn_internal.json nsga2_gate1_e3.json; do
    [ -f "$R/$f" ] && cp "$R/$f" "$T/res/"
  done
  R="$T/res"; echo "[mock] results -> $R, work -> $WORK"
else
  vg_source_vitis
  python3 -m common.disk_guard || { echo "[stop] free disk below floor — no new runs"; exit 3; }
fi
A=(--results "$R" --work "$WORK")
mkdir -p "$WORK"
python3 "$HERE/run.py" convert "${A[@]}" > "$WORK/conversion.txt" || exit 1   # per-kernel cache-pick conversion
python3 "$HERE/run.py" plan "${A[@]}" --workers "$W" --backend "$B" ${N2W:+--n2-work "$N2W"} || exit 1
python3 "$HERE/run.py" search "${A[@]}" --workers "$W" --backend "$B" || exit $?
python3 "$HERE/run.py" score "${A[@]}" && python3 "$HERE/verify.py" "$R/nsga2_gate3.json"
