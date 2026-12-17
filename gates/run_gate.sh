#!/usr/bin/env bash
# usage:
#   ./run_gate.sh list                      # experiments and their status
#   ./run_gate.sh probe [--with-eval]       # 00_probe (read-only schema discovery)
#   ./run_gate.sh <id|prefix> [args...]     # e.g. ./run_gate.sh g1 24   |  ./run_gate.sh e3 16 --phase1-only
#   ./run_gate.sh test                      # local unit tests (mock backend, no Vitis)
set -uo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cmd="${1:-list}"; shift || true
case "$cmd" in
  list)
    for d in "$ROOT"/experiments/*/; do
      n=$(basename "$d"); j=$( [ -f "$d/jobs.jsonl" ] && wc -l < "$d/jobs.jsonl" || echo -); r=$( [ -f "$d/results/results.jsonl" ] && wc -l < "$d/results/results.jsonl" || echo -)
      printf "%-24s jobs=%-6s results=%-6s summary=%s\n" "$n" "$j" "$r" "$( [ -f "$d/results/summary.md" ] && echo yes || echo no)"
    done ;;
  probe) exec bash "$ROOT/probe/probe.sh" "$@" ;;
  test) cd "$ROOT" && exec python3 -m unittest discover -s tests -v ;;
  *)
    m=( "$ROOT"/experiments/"$cmd"*/ )
    if [ ${#m[@]} -ne 1 ] || [ ! -d "${m[0]}" ]; then echo "no unique experiment for '$cmd': ${m[*]}"; exit 2; fi
    exec bash "${m[0]}/run.sh" "$@" ;;
esac
