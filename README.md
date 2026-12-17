# hw-rapo

**English** | [한국어](README.ko.md)

Does the order and choice of LLVM passes change the hardware that Vitis HLS produces, and can kernel features tell us which passes to reuse on a kernel we have never seen? This repository holds the code, raw measurements and checks behind each answer so far. This README is a guide to **reproducing those answers**.

| | Question | Answer so far | Evidence |
|---|---|---|---|
| Q1 | Does the order alone change the hardware? | Yes, for some kernels | 2 kernels, all pairs and triples |
| Q2 | Does the difference survive the Vitis back end? | Partly: 48 distinct IRs become 19 distinct results | 8 kernels, 6 shuffles |
| Q3 | Does order matter more than which passes are used? | No, the choice of passes matters more | 8 + 32 kernels |
| Q4 | Does one pass list fit every kernel? | No, not for latency | 32 kernels, 130 conditions |
| Q5 | Do kernel features pick a useful pass cache for an unseen kernel? | Not distinguishable from shuffled features | HLSyn only, exploratory |

Still open: run-to-run noise over repeated runs, transfer between 32 template kernels, and transfer from templates to HLSyn. See [Status](#status).

## 1. Reproduce

There are three levels. Start with A.

### A. Recompute every number from the raw data (no Vitis, about 20 seconds)

Needs only Python 3.10 or later, with no packages.

```bash
git clone https://github.com/kevinlim17/hw-rapo.git && cd hw-rapo
python3 reproduce.py
```

This recomputes each number quoted in section 2 from `results/*.json` and prints `ok` or `MISMATCH` per line. For Q5 it also runs an independent verifier that shares no code with the experiment: it rebuilds all 115,200 scores and the cache proposals with exact arithmetic, and checks that no kernel of the target's family was used for training.

### B. Re-synthesise ten key conditions (Vitis, about 3 minutes with 10 workers)

```bash
python3 reproduce.py --vitis 10
```

Caches are bypassed, so every run is a fresh synthesis and RTL simulation. The script compares latency, LUT, FF, DSP and BRAM with the stored values, which should match exactly. On 2026-12-18 all ten matched on the original machine. So did all 72 runs of `experiment_order.py`, repeated from an empty cache. Neither has been tried on another machine.

If Vitis is not in `/root/Xilinx/Vitis/2024.2`, set `PHASEORDER_VITIS` to its directory.

### C. Repeat the full measurements

The experiment scripts **write over `results/*.json`**, and the HLSyn script skips runs already stored there. Work in a separate clone and move the old files aside first.

```bash
mkdir -p old && cp results/*_results.json old/
rm results/hlsyn_baseline_results.json results/hlsyn_sweep_results.json
cd code/phaseorder

python3 experiment_order.py 24            # Q1, Q2: 72 runs. Run first; the others read its pass lists
python3 experiment_causes.py              # why the results differ: 56 runs
python3 experiment_pairs.py solo          # Q3: 212 runs
python3 experiment_pairs.py pairs -inline # Q1: 220 runs
python3 experiment_pairs.py triples       # Q1, Q3: 240 runs
python3 experiment_hlsyn.py baseline 24   # Q3, Q4: 33 runs, decides how each kernel is measured
python3 experiment_hlsyn.py sweep 24      # Q3, Q4, Q5: 4,160 runs; interrupt and rerun freely
python3 hlsyn_metrics.py                  # per-kernel metrics

cd ../..
for n in order cause solo pair triple hlsyn_sweep; do
  python3 reproduce.py --compare old/${n}_results.json results/${n}_results.json
done
```

| Step | Time on the original machine |
|---|---|
| order | 14 min (24 workers, from an empty cache) |
| solo / pairs / triples | 2.6 / 5 / 8.5 min (24 workers, part of the runs reused) |
| HLSyn sweep | 8.3 h (24 workers; 2,583 of 4,160 runs reused an identical IR) |

**Q5** adds no synthesis. It needs the clang bundled with Vitis to extract features, and its default paths expect the repository at `/root/vitis`:

```bash
git clone https://github.com/kevinlim17/hw-rapo.git /root/vitis
bash /root/vitis/gates/experiments/t1_hlsyn_internal/run.sh       # about 1 min: evaluate, verify, write the report
cd /root/vitis/gates && python3 -m unittest discover -s tests     # 42 tests, about 1 min, no synthesis
```

## 2. Questions, tests and results

"Order" means the same passes in a different sequence. "Choice" means a different set of passes.

### Q1. The order alone changes the hardware for some kernels

- **Test:** run A→B and B→A for all 55 pairs of 11 passes, and all 6 orders of each of the 20 sets of three from 6 effective passes, on `adpcm` and `dfadd`. Any difference between orders of the same set is an order effect.
- **Result:**

| Kernel | Example | Cycles | Order-sensitive pairs | Order-sensitive sets of three |
|---|---|---|---|---|
| adpcm | `-jump-threading -simplifycfg` / reversed | 3382 / 3683 | 3 of 55 | 10 of 20 |
| dfadd | `-gvn -simplifycfg` / reversed | 510 / 554 | 5 of 55 | 14 of 20 |

### Q2. The Vitis back end removes part of the difference

- **Test:** apply 6 random shuffles of the same 10 passes to 8 kernels, and count distinct IRs after `opt`, distinct IRs after the back end, and distinct results.
- **Result:** 48 → 27 → 19. Equal IR after the back end always gave equal numbers.

### Q3. The choice of passes matters more than their order

- **Test:** compare single passes with pairs and triples, then count on 32 HLSyn kernels how often reversing a pair changes latency, LUT or FF by at least 1% of the baseline.
- **Result:**
  - `-inline` alone takes `dfadd` from 554 to 239 cycles.
  - Three passes did not beat the best two in cycles: 3381 for `adpcm` and 239 for `dfadd` in both cases.
  - On HLSyn, order mattered by 1% or more in 25 of the 1,750 pairs that could be judged (1.4%).

### Q4. No single pass list improves latency across kernels

- **Test:** for each of 130 conditions, take the geometric mean of latency / baseline over 32 kernels. Compare the best common condition with the best condition per kernel. Failed runs count as 1.
- **Result:** the best common condition gives 1.000 (no gain); choosing per kernel gives 0.956. Latency improves by at least 1% on 7 of 32 kernels. `-loop-rotate` alone changes latency by −59% on `gemm-blocked` and +83% on `heat-3d` (the latter is an estimate).

### Q5. Kernel features were not distinguishable from shuffled features

- **Test:** hold out the target's whole kernel family, build a cache of good pass lists from the remaining kernels, propose b = 1, 2 or 4 of them, and score the proposals with the existing measurements. The **control** gives each kernel another kernel's feature vector, with everything else unchanged. If features carry useful information, the real ones should beat the control.
- **Score:** HVR, the hypervolume covered by the proposals plus the baseline, divided by that covered by all 130 measured conditions. 1 means the best measured gain was fully recovered.
- **Result:** family averages over the 13 kernels that have room to improve. Parentheses show min~max over repeats.

| Method | b = 1 | b = 2 | b = 4 |
|---|---|---|---|
| Plain Vitis (baseline) | 0.721 | 0.721 | 0.721 |
| Random pick (200 repeats) | 0.778 (0.721~0.901) | 0.826 (0.731~0.957) | 0.886 (0.778~0.977) |
| One global cache, no features | 0.726 | 0.858 | 0.879 |
| HW-feature cache, nearest ranking | 0.824 | 0.837 | 0.841 |
| Control: shuffled HW features (30 repeats) | 0.784 (0.730~0.869) | 0.807 (0.743~0.882) | 0.816 (0.743~0.888) |

Averaged over all 32 kernels, 8, 10 and 11 of the 30 control runs scored at least as high as the HW-feature cache at b = 1, 2 and 4. Merging conditions with equal results raises the cache to 0.906 at b = 4, but raises the control to 0.890 as well.

This analysis is **exploratory**: it was designed after the HLSyn measurements had been seen. It sets no pass/fail threshold. All methods, both ranking rules, per-family values and a second reference point are in [TRANSFER_REPORT.md](results/TRANSFER_REPORT.md) (Korean).

## 3. Environment

| Item | Value |
|---|---|
| HLS tool | Vitis HLS 2024.2, started with `vitis-run --mode hls` |
| `opt` | LLVM 7.0.0svn bundled with Vitis (`lnx64/tools/clang-3.9-csynth/bin/opt`), SHA-256 prefix `d797b76377acc1d7352f87e8` |
| Pass syntax | legacy pass manager (`-gvn`, not `-passes=gvn`) |
| FPGA and clock | Arty A7-100, `xc7a100tcsg324-1`, 10 ns |
| Capacity used for area | LUT 63,400; FF 126,800; DSP 240; BRAM_18K 270 |
| OS | Ubuntu 22.04.5 in a Docker container (host kernel 5.4) |
| Machine | Xeon Gold 6240R, 96 logical cores, 251 GB RAM |
| Python | 3.14.6; the code targets 3.10 or later, standard library only |

- Only Artix-7 device support is needed. The original install was trimmed to fit the disk; a normal install should behave the same, but this has not been tested.
- The bundled `opt` and `clang` need `LD_LIBRARY_PATH=<Vitis>/lib/lnx64.o`. The tools here set it themselves.
- New runs do not start when less than 3 GB of disk is free. Each run keeps about 0.1 MB of logs and deletes its project.

## 4. Experimental conditions

### Flow of one measurement

```
C source → Vitis front end → IR → [opt with the given passes] → Vitis back end → RTL → co-simulation
                                   ↑ official hook ::LLVM_CUSTOM_CMD
```

Only the passes at the hook can be changed. Vitis's own optimisations after it are fixed. An empty list is the normal flow: on 8 kernels it gave the same numbers and back-end IR as not using the hook at all.

### Measured values

| Value | Definition |
|---|---|
| LUT, FF, DSP, BRAM | csynth estimates, not post-synthesis |
| Latency | maximum cycles in RTL co-simulation. For 7 HLSyn kernels, the csynth worst-case estimate |
| Area | LUT/63400 + FF/126800 + DSP/240 + BRAM/270 |
| Correctness | co-simulation must match the same source run on x86 (CHStone: the expected outputs in the source) |
| Time limit | 1,800 s per run; 3,600 s in the HLSyn sweep |

- The 7 kernels measured by csynth only are adi, correlation, covariance, heat-3d, jacobi-2d, seidel-2d and trmm. Their baseline exceeded 1,800 s. Estimates and simulated values are never mixed within a kernel.
- Failed runs are recorded and never used as measurements. In the HLSyn sweep 31 of 4,160 failed: 29 timeouts (28 on symm-opt), 1 `opt` failure and 1 csynth failure. No co-simulation mismatch occurred.
- A result is reused only if the kernel files, pass list, Vitis version, `opt` binary, device, clock and co-simulation setting are equal, or if `opt` produced an identical IR.

### Kernels

| Group | Kernels | Size | Used for |
|---|---|---|---|
| PolyBench/C | gemm, k2mm, atax, bicg, mvt | float, N = 16 | Q2 |
| CHStone | adpcm, dfadd, sha | original | Q1, Q2, Q3 (Q1 and Q3: adpcm, dfadd) |
| HLSyn | 32 kernels in 13 families | original sizes and types | Q3, Q4, Q5 |

No kernel contains HLS pragmas. Each has one fixed input set. `symm` was dropped from HLSyn because its baseline synthesis did not finish within 1,800 s.

### Pass conditions

| Name | Passes |
|---|---|
| 10 base passes | `-sroa -instcombine -simplifycfg -licm -gvn -loop-rotate -indvars -loop-unroll -reassociate -jump-threading` |
| 11 passes | the 10 above and `-inline` |
| 6 passes for triples | `-inline -jump-threading -simplifycfg -gvn -instcombine -loop-rotate` |
| `shuffle0`~`shuffle5` | the 10 base passes shuffled with `random.Random(i)`, i = 0~5 |
| `O2-expanded` | `opt -O2` written out as a flat list of 89 passes. The nesting is lost, so it is not identical to `-O2` |
| 130 HLSyn conditions | baseline, no hook, 6 shuffles, O2-expanded, 11 single passes, 110 ordered pairs |

### Transfer setup (Q5)

| Item | Setting |
|---|---|
| Hold-out unit | family: matmul, matvec, stencil, cov, doitgen, spmv, syrk, trmm, adi, aes, md, nw, symm-opt |
| Features | from the `-O0` IR, before any pass. HW features: operation mix, loop count and depth, size, number of arrays, bit widths |
| Other feature sets | HW without bit widths, IR opcode shares, control-flow structure summary |
| Cache | k-means, k = 3 (global cache: k = 1). Pareto-optimal conditions by the cluster's mean (area, latency) / baseline |
| Ranking | area ratio + latency ratio, ascending, on the nearest training kernel ("nearest") or the cluster mean ("mean") |
| Candidates | 128 conditions; baseline and no-hook are excluded |
| Reference point | (1.1, 1.1) × baseline. Secondary: worst measured value × 1.1 |
| Room to improve | baseline HVR ≤ 0.999 (13 of 32 kernels) |
| Averages | over kernels in a family, then over families |
| Seeds | 20260930 for shuffling and random picks; 1 for k-means |
| Failed runs | count as 1 (no change) in training means, no gain on targets |

The exact rules are in [transfer.seed.yaml](results/transfer.seed.yaml) (Korean) and [transfer.py](gates/common/transfer.py).

## 5. Limits

- Area is a csynth estimate. Whether the differences survive Vivado synthesis is not known.
- Orders of three were tested exhaustively on two kernels only. Lengths 4~9 were not measured.
- Kernels have no pragmas, so nothing here applies to pragma-optimised designs.
- In Q5 only 13 kernels have room to improve, so one or two kernels can move the averages.
- Across the HLSyn sweep, csynth latency differed from co-simulation by up to 7.4%, so small differences on the csynth-only kernels are not confirmed.

## Status

| Stage | Content | State |
|---|---|---|
| 0 | Measurement adapter fixed and checked | done |
| 1 | Transfer within HLSyn | done (Q5) |
| 2 | Pass acceptance, reproducibility, noise, agreement with the proxy model | planned |
| 3 | Transfer between 32 template kernels; ordered vs unordered caches | planned |
| 4 | Transfer from templates to HLSyn | planned |
| 5 | Final report | planned |

## Files

| Path | Content |
|---|---|
| `reproduce.py` | checks for every number in section 2 |
| `code/phaseorder/` | measurement tool, kernels and experiment scripts ([usage](code/phaseorder/README.md)) |
| `gates/` | transfer experiments and their tests ([README](gates/README.md), [handoff](gates/HANDOFF.md); Korean) |
| `results/*_results.json` | raw measurements, one record per run |
| `results/transfer_hlsyn_internal.json` | Q5 features, proposals and scores |
| `results/*.md` | detailed reports (Korean): [pass order](results/REPORT.md), [HLSyn](results/HLSYN_REPORT.md), [transfer](results/TRANSFER_REPORT.md) |

Not included: the Vitis installation, the measurement cache and run logs, and the upstream benchmark repositories.

## Licences

Copyright 2026 kevinlim17.

| Content | Licence |
|---|---|
| Code: `reproduce.py`, `gates/`, and the tool and scripts in `code/phaseorder/` | [Apache-2.0](LICENSE) |
| Reports and data: `results/`, `gates/data/`, and the Markdown documents | [CC BY 4.0](licenses/CC-BY-4.0.txt) |
| Benchmark kernels: `code/phaseorder/benchmarks/` and `benchmarks_hlsyn/`, except the generator `make_benchmarks.py` (Apache-2.0) | the upstream licences below |

### Third-party kernels

| Content | Source | Licence and changes |
|---|---|---|
| `code/phaseorder/benchmarks_hlsyn/` | [UCLA-DM/HLSyn](https://github.com/UCLA-DM/HLSyn) (Bai et al., NeurIPS 2023) | [CC BY-SA 4.0](licenses/CC-BY-SA-4.0.txt); the adapted files here are shared under the same licence. `#pragma ACCEL` lines removed, `sol` in stencil-3d enlarged, testbenches added (`make_hlsyn.py`) |
| atax, bicg, gemm, k2mm, mvt in `code/phaseorder/benchmarks/` | [PolyBench/C 4.2.1](https://github.com/MatthiasJReisinger/PolyBenchC-4.2.1) | [Ohio State University licence](licenses/PolyBenchC-4.2.1-LICENSE.txt). Float, N = 16, testbenches added (`make_benchmarks.py`) |
| adpcm, dfadd, sha in the same directory | [CHStone](https://github.com/ferrandi/CHStone) | notices in each source file. `main()` replaced by a top function and testbench |
