#!/usr/bin/env bash
# 00_probe — READ-ONLY discovery of phaseorder's job schema / output / paths on the server.
# Runs no synthesis unless --with-eval is given (then: ONE baseline eval of dfadd, normally a cache hit).
# Output: probe/probe_report.txt (assumptions checked 2026-12-18, see probe/ASSUMPTIONS_RESOLVED.md)
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
PO="${PHASEORDER_ROOT:-/root/vitis/code/phaseorder}"
DATA="${PHASEORDER_DATA:-/root/vitis/logs/phaseorder}"
export LD_LIBRARY_PATH="${VG_TOOL_LIBS:-/root/Xilinx/Vitis/2024.2/lib/lnx64.o}"
OUT="$HERE/probe_report.txt"
exec > >(tee "$OUT") 2>&1
sec(){ echo; echo "==================== $* ===================="; }
sec "host / disk"; hostname; date; df -h "$PO" /root/vitis/results 2>/dev/null
sec "python"; python3 --version; python3 -c "import numpy, sys; print('numpy', numpy.__version__)" 2>&1 | head -1
sec "tree"; (cd "$PO" && ls -la && find . -maxdepth 2 -name '*.py' | head -60)
sec "CLI help"; (cd "$PO" && python3 -m phaseorder --help; python3 -m phaseorder batch --help; python3 -m phaseorder eval --help) 2>&1 | head -80
sec "batch: how jobs are read (json keys)"; grep -rn "json.loads\|\[\"kernel\"\]\|\.get(\"\|\['passes'\]\|\[\"passes\"\]\|stdin" "$PO"/phaseorder/*.py 2>/dev/null | head -60
sec "result dict keys (dumps / return dict)"; grep -rn "json.dump\|asdict\|return {" "$PO"/phaseorder/*.py 2>/dev/null | head -40
sec "cache switches"; grep -rn -i "no.cache\|NO_CACHE\|cache_dir\|use_cache\|--force\|environ" "$PO"/phaseorder/*.py 2>/dev/null | head -40
sec "impl flag"; grep -rn -i "impl" "$PO"/phaseorder/*.py 2>/dev/null | head -20
sec "LLVM_CUSTOM hook (compare with common/vitis_direct.py tcl_script)"; grep -rn "LLVM_CUSTOM\|csynth_design\|cosim_design\|set_part\|create_clock" "$PO" 2>/dev/null | grep -v "\.log:" | head -30
sec "status values"; grep -rn -o "\"\(ok\|csynth_fail\|cosim_fail\|opt_fail\|timeout\|crash\|invalid\|error\)[a-z_]*\"" "$PO"/phaseorder/*.py 2>/dev/null | sort | uniq -c | head -30
sec "KERNELS registry / kernel sources / stored frontend IR"; grep -rn "KERNELS\s*=" "$PO" 2>/dev/null | head; find "$PO" -maxdepth 3 -type d \( -iname '*kernel*' -o -iname '*bench*' -o -iname '*frontend*' \) | head -20; find "$PO" /root/vitis -maxdepth 5 \( -name '*.bc' -o -name '*.ll' \) 2>/dev/null | head -20
sec "tests mentioning jobs/batch"; grep -rln "batch\|jobs" "$PO"/tests 2>/dev/null | head; grep -rn "kernel.*passes" "$PO"/tests 2>/dev/null | head -20
sec "seed yaml"; find /root/vitis -maxdepth 3 -name '*.seed.yaml' 2>/dev/null | head; f=$(find /root/vitis -maxdepth 3 -name '*.seed.yaml' 2>/dev/null | head -1); [ -n "$f" ] && grep -n -i "job\|schema\|passes\|kernel\|cache" "$f" | head -40
sec "one existing run dir"; d=$(ls -td "$DATA"/runs/*/ 2>/dev/null | head -1); echo "$d"; ls -la "$d" 2>/dev/null; for f in "$d"/*.json; do [ -f "$f" ] && { echo "--- $f"; head -c 1500 "$f"; echo; }; done
sec "MB per run (disk estimate)"; n=$(ls -d "$DATA"/runs/*/ 2>/dev/null | wc -l); s=$(du -sm "$DATA"/runs 2>/dev/null | cut -f1); echo "runs=$n total_MB=$s"
sec "existing result json (for g4/g5/g6 inputs)"; ls -la /root/vitis/results/*.json 2>/dev/null; python3 - <<'PY'
import json,glob
for f in sorted(glob.glob('/root/vitis/results/*.json')):
    try:
        d=json.load(open(f))
    except Exception as e:
        print(f, 'ERR', e); continue
    t=type(d).__name__; first=(d[0] if isinstance(d,list) and d else (next(iter(d.items())) if isinstance(d,dict) and d else None))
    print(f, t, len(d), str(first)[:400])
PY
sec "Vitis opt / llvm-dis / settings"; find /root/Xilinx -path '*clang-3.9-csynth/bin/*' \( -name opt -o -name llvm-dis -o -name clang \) 2>/dev/null | head; ls /root/Xilinx/Vitis/2024.2/settings64.sh 2>/dev/null; which vitis_hls
OPT=$(find /root/Xilinx -path '*clang-3.9-csynth/bin/opt' 2>/dev/null | head -1)
if [ "${VITIS_EXEC:-local}" = queue ]; then     # Vitis is only in the worker container
  X="$(cd "$PO/../.." && pwd)/container/vitis_exec.py"
  OPT="$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['opt'])" "$(dirname "$X")/tool_identity.json")"
  python3 "$X" run "$OPT" --version | head -5
elif [ -n "$OPT" ]; then "$OPT" --version | head -5; fi
if [ "${1:-}" = "--with-eval" ]; then
  sec "ONE eval (baseline dfadd, expected cache hit) — raw stdout"; (cd "$PO" && python3 -m phaseorder eval dfadd --) 2>&1 | tail -40
  sec "ONE batch line — raw stdout"; (cd "$PO" && echo '{"kernel": "dfadd", "pass_seq": []}' | python3 -m phaseorder batch --workers 1) 2>&1 | tail -40
fi
echo; echo "probe report -> $OUT"
