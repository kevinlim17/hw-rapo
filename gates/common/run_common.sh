# shellcheck shell=bash
# Shared body of every experiments/<id>/run.sh.
#   ./run.sh [WORKERS] [--backend phaseorder|direct|mock] [--dry-run] [--regen] [--no-analyze]
# Resumable: finished job ids in results/results.jsonl are skipped. Disk floor: 3 GB.
vg_source_vitis() {
  [ "${VITIS_EXEC:-local}" = queue ] && return 0      # the worker container has Vitis
  if ! command -v vitis_hls >/dev/null 2>&1; then
    local s="${VG_SETTINGS:-/root/Xilinx/Vitis/2024.2/settings64.sh}"   # ASSUMPTION — probe prints it
    # shellcheck disable=SC1090
    [ -f "$s" ] && source "$s" >/dev/null 2>&1 || echo "[warn] vitis_hls not in PATH and $s missing (ok for phaseorder backend)"
  fi
}
vg_run() {
  local exp="$1"; shift
  local workers="${VG_WORKERS:-24}" backend="${VG_BACKEND:-phaseorder}" regen="" analyze=1
  local extra=()
  while [ $# -gt 0 ]; do
    case "$1" in
      --backend) backend="$2"; shift 2 ;;
      --dry-run) extra+=(--dry-run); shift ;;
      --regen) regen=1; shift ;;
      --no-analyze) analyze=0; shift ;;
      [0-9]*) workers="$1"; shift ;;
      *) echo "unknown arg: $1"; return 2 ;;
    esac
  done
  local root; root="$(cd "$exp/../.." && pwd)"
  cd "$root" || return 1
  export PYTHONPATH="$root${PYTHONPATH:+:$PYTHONPATH}"
  if [ "$backend" != "mock" ]; then
    vg_source_vitis
    python3 -m common.disk_guard || { echo "[stop] free disk below floor — no new runs"; return 3; }
  fi
  if [ -n "$regen" ] || [ ! -f "$exp/jobs.jsonl" ]; then python3 "$exp/gen_jobs.py" || return 1; fi
  local rc=0
  python3 -m common.runner --exp "$exp" --workers "$workers" --backend "$backend" "${extra[@]}" || rc=$?
  if [ "$analyze" = 1 ] && [ -f "$exp/results/results.jsonl" ]; then python3 "$exp/analyze.py" || rc=$?; fi
  return $rc
}
