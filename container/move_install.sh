#!/usr/bin/env bash
# Run on the Host.   move_install.sh move | restore | status
# Moves the Vitis installation out of the development container's view, and back. One rename; safe to run again.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/host_common.sh"
BASELINE="$REPO_HOST/results/vitis_container_baseline.json"
GATE="$REPO_HOST/results/vitis_container_gate.json"

gate_passed() {
  [ -f "$BASELINE" ] || die "gate 1 is missing: no local baseline ($BASELINE). Nothing was moved."
  [ -f "$GATE" ] || die "gate 2 is missing: verify.py gate has not passed yet ($GATE). Nothing was moved."
  grep -q '"passed": true' "$GATE" || die "gate 2 did not pass ($GATE). Nothing was moved."
  grep -q "\"baseline_sha256\": \"$(sha256sum "$BASELINE" | cut -d' ' -f1)\"" "$GATE" ||
    die "gate 2 was checked against another baseline: run verify.py gate again. Nothing was moved."
}

unused() {
  local p e
  if [ "$(docker container inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null)" = true ]; then
    die "$NAME is running: worker.sh stop first. Nothing was moved."
  fi
  for p in /proc/[0-9]*; do
    e="$(readlink "$p/exe" 2>/dev/null)" || continue
    case "$e" in "$1"/*) die "process ${p#/proc/} still runs $e. Nothing was moved." ;; esac
  done
}

rename() {      # FROM TO
  [ -f "$1/Vitis/2024.2/settings64.sh" ] || die "no Vitis 2024.2 in $1. Nothing was moved."
  mkdir -p "$(dirname "$2")"
  [ "$(stat -c %d "$1")" = "$(stat -c %d "$(dirname "$2")")" ] ||
    die "$1 and $(dirname "$2") are on different file systems. Nothing was moved."
  mv -T "$1" "$2"
  echo "moved $1 -> $2"
}

where() {
  if [ -e "$INSTALL_DEV" ] && [ -e "$INSTALL_STORE" ]; then echo both
  elif [ -e "$INSTALL_DEV" ]; then echo dev
  elif [ -e "$INSTALL_STORE" ]; then echo store
  else echo none; fi
}

W="$(where)"
[ "$W" != both ] || die "Vitis is in both $INSTALL_DEV and $INSTALL_STORE: decide by hand"
[ "$W" != none ] || die "Vitis is neither in $INSTALL_DEV nor in $INSTALL_STORE"
case "${1:-}:$W" in
  move:store) echo "already moved: $INSTALL_STORE" ;;
  move:dev) gate_passed; unused "$INSTALL_DEV"; rename "$INSTALL_DEV" "$INSTALL_STORE" ;;
  restore:dev) echo "already in the original place: $INSTALL_DEV" ;;
  restore:store) unused "$INSTALL_STORE"; rename "$INSTALL_STORE" "$INSTALL_DEV" ;;
  status:dev) echo "original place: $INSTALL_DEV" ;;
  status:store) echo "moved: $INSTALL_STORE" ;;
  *) sed -n '2,3p' "${BASH_SOURCE[0]}"; exit 2 ;;
esac
