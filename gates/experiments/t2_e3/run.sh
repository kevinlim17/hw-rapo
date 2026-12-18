#!/usr/bin/env bash
# usage: ./run.sh    (no synthesis; needs finished e3_transfer phase 1 and 2 results)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; cd "$HERE/../.."
python3 "$HERE/run.py" "$@"
python3 "$HERE/verify.py"
python3 -m common.transfer_report
