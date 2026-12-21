#!/usr/bin/env bash
# usage: ./run.sh [WORKERS=24] [--backend phaseorder|mock] [--fill ratio | --pilot-kernels K1,K2,...]
# Gate 4 (nsga2.seed.yaml): plan, the 5-objective pilot search one generation batch at a time (resumable: rerun to
# continue), then score (rescoring of Gates 2 and 3 + pilot) and verify. Without --fill / --pilot-kernels the search
# stops when fewer than 3 kernels per suite meet the Seed's rule; `run.py score` alone gives part (a).
# Results go to $VITIS_RESULTS (default /root/vitis/results). Disk floor 3 GB is checked before every batch.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../../common/run_common.sh"
W=24; B=phaseorder; P=()
while [ $# -gt 0 ]; do case "$1" in --backend) B="$2"; shift 2;; --fill|--pilot-kernels) P+=("$1" "$2"); shift 2;;
  [0-9]*) W="$1"; shift;; *) echo "unknown $1"; exit 2;; esac; done
R="${VITIS_RESULTS:-/root/vitis/results}"
ROOT="$(cd "$HERE/../.." && pwd)"
cd "$ROOT" || exit 1
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
WORK="$HERE"
if [ "$B" = "mock" ]; then
  # fake numbers: never into the real results. Inputs are copied to a temporary directory.
  T="$(mktemp -d)"; mkdir -p "$T/res"; WORK="$T/work"
  for f in hlsyn_sweep_results.json transfer_e3_measurements.jsonl transfer_cross_measurements.jsonl \
           transfer_hlsyn_internal.json transfer_e3.json order_results.json nsga2_gate1_measurements.jsonl \
           nsga2_gate2_measurements.jsonl nsga2_gate3_measurements.jsonl; do
    [ -f "$R/$f" ] && cp "$R/$f" "$T/res/"
  done
  R="$T/res"; echo "[mock] results -> $R, work -> $WORK"
else
  vg_source_vitis
  python3 -m common.disk_guard || { echo "[stop] free disk below floor — no new runs"; exit 3; }
fi
A=(--results "$R" --work "$WORK")
python3 "$HERE/run.py" plan "${A[@]}" --workers "$W" --backend "$B" ${P[@]+"${P[@]}"} || exit 1
python3 "$HERE/run.py" search "${A[@]}" --workers "$W" --backend "$B" ${P[@]+"${P[@]}"} || exit $?
python3 "$HERE/run.py" score "${A[@]}" && python3 "$HERE/verify.py" "$R/nsga2_gate4.json"
