# phaseorder

Measures how an LLVM 7 pass order changes Vitis HLS 2024.2 results on the Arty A7-100.
Spec: `../../results/phase-ordering-infra.seed.yaml`. Needs only Python 3.10+ and Vitis in `/root/Xilinx`
(override with `PHASEORDER_VITIS`); no `settings64.sh` sourcing required.
With `VITIS_EXEC=queue` Vitis runs in a separate worker container instead: see `../../container/README.md`.

```python
from phaseorder import evaluate, evaluate_many
r = evaluate("gemm", ["-sroa", "-licm", "-gvn"])     # never raises; check r.status
rs = evaluate_many([("adpcm", seq) for seq in seqs], workers=16)
```
```bash
python3 -m phaseorder kernels
python3 -m phaseorder eval gemm -- -sroa -licm -gvn       # passes go after --
python3 -m phaseorder batch --workers 16 < jobs.jsonl     # {"kernel": "gemm", "pass_seq": ["-sroa"]}
python3 -m phaseorder convergence                         # distinct IRs/results per kernel
python3 -m unittest discover -s tests                     # about 4 minutes, real Vitis runs
python3 experiment_order.py 16                            # writes order_results.json
python3 experiment_causes.py                             # writes cause_results.json (needs order_results.json)
python3 experiment_pairs.py solo                          # writes solo_results.json
python3 experiment_pairs.py pairs -inline                 # writes pair_results.json
python3 experiment_pairs.py triples                       # writes triple_results.json
```

| status | meaning | cached |
|---|---|---|
| ok | csynth (and cosim) passed | yes |
| opt_fail | bad pass name/parameter, or opt failed | yes |
| csynth_fail | Vitis rejected the IR or crashed | yes |
| cosim_mismatch | RTL output differs from the golden output | yes |
| cosim_fail / timeout | no verdict / over `timeout_s` (1800) | no |
| env_fail | unrelated to the passes: low disk, bad option, unknown kernel | no |

Notes
- An empty `pass_seq` is the normal Vitis flow.
- `BRAM` is BRAM_18K. `latency_est_cycles` is the csynth worst case, `latency_cosim_cycles` is measured.
- `impl=True` / `--impl` replaces LUT/FF/DSP/BRAM with Vivado synthesis numbers.
- Runs whose optimised IR matches an earlier run reuse its result (`dedup_of`).
- Own kernel: a directory with `kernel.json` (see `benchmarks/*/`); pass its path as the kernel.
- `../../logs/phaseorder/` holds cache, logs and reports; delete it to start over.
- `experiment_*.py` read and write `*_results.json` in `../../results/`.
- Kernels are adapted from PolyBench/C 4.2.1 and CHStone; `benchmarks/make_benchmarks.py` lists the changes.
