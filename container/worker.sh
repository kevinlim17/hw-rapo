#!/usr/bin/env bash
# Run on the Host.   worker.sh build | start [REPO ...] | stop | status | logs
#   REPO: more checkouts whose logs/ and results/vitis-gates/ the worker may write, e.g. vitis-worktrees/my-task
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/host_common.sh"

build() {
  local root free size
  root="$(docker info -f '{{.DockerRootDir}}')"
  free="$(df -B1 --output=avail "$root" | tail -1)"
  [ "$free" -ge 4000000000 ] || die "only $((free / 1000000)) MB free in $root, need 4000 MB to build"
  docker build -t "$IMAGE" "$HERE"
  size="$(docker image inspect -f '{{.Size}}' "$IMAGE")"
  echo "image $IMAGE: $((size / 1000000)) MB"
  [ "$size" -le 2000000000 ] || die "the image is larger than 2 GB"
}

start() {
  local vitis="${VITIS_HOST_DIR:-}" repo own c d s out shared="" m=()
  if [ -z "$vitis" ]; then
    [ ! -d "$INSTALL_DEV" ] || [ ! -d "$INSTALL_STORE" ] || die "Vitis is in both $INSTALL_DEV and $INSTALL_STORE"
    if [ -d "$INSTALL_STORE" ]; then vitis="$INSTALL_STORE"; else vitis="$INSTALL_DEV"; fi
  fi
  [ -f "$vitis/Vitis/2024.2/settings64.sh" ] || die "no Vitis 2024.2 in $vitis"
  own="${REPO_HOST#"$DEV_ROOT"/}"
  for repo in "$own" "$@"; do
    d="$DEV_ROOT/$repo"
    [ -d "$d/code" ] || die "$d is not a checkout"
    c="$(in_container "$d")"
    mkdir -p "$d/logs/vitis-queue" "$d/results/vitis-gates"
    for s in code gates container; do
      [ -d "$d/$s" ] || continue
      m+=(--mount "type=bind,src=$d/$s,dst=$c/$s,readonly"); shared+="$c/$s:"
    done
    for s in logs results/vitis-gates; do
      m+=(--mount "type=bind,src=$d/$s,dst=$c/$s"); shared+="$c/$s:"
    done
  done
  # the main checkout also serves the sources of every worktree, present and future (CLAUDE.md)
  if [ "$own" = vitis ]; then
    mkdir -p "$DEV_ROOT/vitis-worktrees"
    m+=(--mount "type=bind,src=$DEV_ROOT/vitis-worktrees,dst=/root/vitis-worktrees,readonly"); shared+="/root/vitis-worktrees:"
  fi
  c="$(in_container "$REPO_HOST")"
  if docker container inspect "$NAME" >/dev/null 2>&1; then
    [ "$(docker container inspect -f '{{.State.Running}}' "$NAME")" = false ] || die "$NAME is already running"
    docker rm "$NAME" >/dev/null
  fi
  docker run -d --name "$NAME" --init --restart on-failure:3 \
    --network none --cap-drop ALL --security-opt no-new-privileges --ulimit core=0 \
    --mount "type=bind,src=$vitis,dst=/root/Xilinx,readonly" "${m[@]}" \
    -e VITIS_CONTAINER=1 -e VITIS_QUEUE="$c/logs/vitis-queue" -e VITIS_SHARED="${shared%:}" \
    "$IMAGE" python3 "$c/container/worker.py" >/dev/null
  for _ in $(seq 60); do
    out="$(docker logs "$NAME" 2>&1)"
    if [[ "$out" == *'"event": "started"'* ]]; then
      echo "worker started; Vitis from $vitis (read-only), queue $c/logs/vitis-queue"; return
    fi
    if [[ "$out" == *'"event": "refused_to_start"'* ]]; then break; fi
    sleep 0.5
  done
  docker logs --tail 20 "$NAME" >&2
  docker stop "$NAME" >/dev/null 2>&1 || true
  die "the worker did not start"
}

case "${1:-}" in
  build) build ;;
  start) shift; start "$@" ;;
  stop) docker stop -t 15 "$NAME" >/dev/null; docker rm "$NAME" >/dev/null; echo "worker stopped" ;;
  status) docker ps -a --filter "name=^$NAME\$" --format '{{.Names}}  {{.Status}}' ;;
  logs) docker logs --tail "${2:-50}" "$NAME" ;;
  *) sed -n '2,3p' "${BASH_SOURCE[0]}"; exit 2 ;;
esac
