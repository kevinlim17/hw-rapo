#!/usr/bin/env bash
# usage: ./run.sh    (no synthesis; about 1 minute)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; cd "$HERE/../.."
python3 "$HERE/run.py" "$@"
python3 "$HERE/verify.py"
python3 -m common.transfer_report
