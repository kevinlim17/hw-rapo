# r3_pragma_sweep: reduced pragma measurement (set A)

Seed: `results/pragma_sweep.seed.yaml` v1.0.0 (parent `results/round3.seed.yaml` v1.1.0). Exploratory, numbers only.

Set A is the reduced set the user chose after the pragma pilot (2026-12-24): templates 32 kernels × 68 conditions ×
L−1/L1/L2 and HLSyn 32 kernels × 130 conditions × L−1/L1 (no HLSyn L2), 14,848 runs. Level rules, variants, cache
tags, measurement mode and the pragma application record are the pilot's (`../r3_pragma_pilot`). The 1,450 runs the
pilot already measured have the same job ids; their final records are taken as they are.

```bash
cd gates
export VITIS_EXEC=queue PHASEORDER_ROOT=<worktree>/code/phaseorder TMPDIR=/root/vitis/logs/vitis-queue/tmp
python3 experiments/r3_pragma_sweep/run.py plan            # runs, pilot reuse, what is left
python3 experiments/r3_pragma_sweep/run.py measure --chunk 240                       # resumable
python3 experiments/r3_pragma_sweep/run.py measure --name sweep_t --suite template --level L2   # a second driver
python3 experiments/r3_pragma_sweep/run.py record-memory   # runs that ended on memory twice at 9.3 GB
python3 experiments/r3_pragma_sweep/score.py               # -> results/pragma_sweep.json, pragma_sweep_measurements.jsonl
python3 experiments/r3_pragma_sweep/verify.py              # no synthesis, < 600 s
python3 experiments/r3_pragma_sweep/report.py              # ## pragma 축소 측정 in results/ROUND3_REPORT.md
```

- `nohook` runs through phaseorder `--no-hook` (plain Vitis flow) with the variant tag `nohook`.
- Worker shares come from `logs/r3_workers.json` (not committed), read again before every chunk.
- A run that ends on `memory` is measured again; after two such attempts at 9.3 GB `record-memory` writes it to
  `results/memory.jsonl` and it is reported as `memory`. `worker.json` is not changed.
- `score.py --allow-missing` scores a run in progress into `results/partial_score.json` (not committed);
  `report.py --partial` prints the section from it.
- Q5 uses the published L0 features. Its HLSyn L0 columns equal `transfer_hlsyn_internal.json` (unconstrained) and
  `c3_feasible.json` (constrained); the template columns use the 68 phase-1 conditions only (no phase-2 permutations
  at the levels).
