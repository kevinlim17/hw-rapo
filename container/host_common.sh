# shellcheck shell=bash
# Paths on the Host, derived from where this script lies. DEV_ROOT is the Host directory that the development
# container sees as /root. Set DEV_ROOT, VITIS_STORE or VITIS_HOST_DIR to override.
die() { echo "[stop] $*" >&2; exit 1; }
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_HOST="$(dirname "$HERE")"
if [ -z "${DEV_ROOT:-}" ]; then
  case "$REPO_HOST" in
    */vitis-worktrees/*) DEV_ROOT="${REPO_HOST%/vitis-worktrees/*}" ;;
    */vitis) DEV_ROOT="${REPO_HOST%/vitis}" ;;
    *) die "cannot tell which Host directory is /root of the development container: set DEV_ROOT" ;;
  esac
fi
[ "$DEV_ROOT" != /root ] || [ "${ALLOW_ROOT_HOME:-}" = 1 ] || die "run this on the Host, not in the development container"
in_container() { echo "/root/${1#"$DEV_ROOT"/}"; }      # Host path -> path in both containers
NAME="${WORKER_NAME:-vitis-worker}"
IMAGE="${WORKER_IMAGE:-vitis-worker:2024.2}"
INSTALL_DEV="$DEV_ROOT/Xilinx"                           # original place, visible in the development container
VITIS_STORE="${VITIS_STORE:-$(dirname "$DEV_ROOT")/vitis-install}"
INSTALL_STORE="$VITIS_STORE/Xilinx"                      # after the move
