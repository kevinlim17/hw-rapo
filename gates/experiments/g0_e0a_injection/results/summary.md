# G0 / E-0a — Vitis 주입 호환성 재검증

사전 등록 기준은 결과를 보기 전에 README에 고정했다. 5%·결과 3개 기준은 중간보고서에서 가져온 임의값이며, G-noise(g3_noise_floor) 결과가 있으면 그 잡음 하한으로 대체한다.

## 사전 등록 판정

| 기준 | 관측 | 판정 |
|---|---|---|
| Σ_cand 중 opt 수용 + 8개 커널 csynth/cosim 통과 ≥ 30/38 → Go, 미만 → Pivot(alphabet 축소) | 36/38 | **Go** |
| 재현성: 캐시 우회 2회 실행의 수치·백엔드 IR 해시 100% 일치 (하나라도 불일치 → Stop) | 9/9 | **Go** |
| 성공한 실행은 cosim 통과 (불일치 0) | cosim_fail 없음 | **Go** |
| version manifest 존재 | True | **Go** |

## Σ_final (36)

`adce dse early-cse globalopt gvn indvars jump-threading lcssa licm loop-deletion loop-idiom loop-rotate loop-simplify mem2reg memcpyopt reassociate sccp simplifycfg sroa argpromotion bdce callsite-splitting float2int instsimplify loop-load-elim loop-simplifycfg loop-sink mldst-motion speculative-execution correlated-propagation functionattrs globaldce ipsccp loop-unswitch sink tailcallelim`

## 패스별 표 (pass_table.csv)

| pass_name | tier | opt_accepted | opt_ir_changed | ok | fail | n_effect | effect_kernels |
|---|---|---|---|---|---|---|---|
| adce | A | 41/41 | 1/41 | 8 | 0 | 0 |  |
| dse | A | 41/41 | 4/41 | 8 | 0 | 0 |  |
| early-cse | A | 41/41 | 41/41 | 8 | 0 | 0 |  |
| globalopt | A | 41/41 | 41/41 | 8 | 0 | 0 |  |
| gvn | A | 41/41 | 41/41 | 8 | 0 | 3 | bicg k2mm mvt |
| indvars | A | 41/41 | 1/41 | 8 | 0 | 0 |  |
| instcombine | A | 41/41 | 41/41 | 7 | 1 | 1 | dfadd |
| jump-threading | A | 41/41 | 41/41 | 8 | 0 | 7 | adpcm atax bicg dfadd k2mm mvt sha |
| lcssa | A | 41/41 | 0/41 | 8 | 0 | 0 |  |
| licm | A | 41/41 | 41/41 | 8 | 0 | 0 |  |
| loop-deletion | A | 41/41 | 1/41 | 8 | 0 | 0 |  |
| loop-idiom | A | 41/41 | 1/41 | 8 | 0 | 0 |  |
| loop-rotate | A | 41/41 | 41/41 | 8 | 0 | 7 | adpcm atax bicg gemm k2mm mvt sha |
| loop-simplify | A | 41/41 | 1/41 | 8 | 0 | 0 |  |
| mem2reg | A | 41/41 | 41/41 | 8 | 0 | 0 |  |
| memcpyopt | A | 41/41 | 1/41 | 8 | 0 | 0 |  |
| reassociate | A | 41/41 | 33/41 | 8 | 0 | 1 | sha |
| sccp | A | 41/41 | 1/41 | 8 | 0 | 0 |  |
| simplifycfg | A | 41/41 | 41/41 | 8 | 0 | 0 |  |
| sroa | A | 41/41 | 1/41 | 8 | 0 | 0 |  |
| argpromotion | B | 41/41 | 0/41 | 8 | 0 | 0 |  |
| bdce | B | 41/41 | 1/41 | 8 | 0 | 0 |  |
| callsite-splitting | B | 41/41 | 0/41 | 8 | 0 | 0 |  |
| float2int | B | 41/41 | 0/41 | 8 | 0 | 0 |  |
| instsimplify | B | 41/41 | 7/41 | 8 | 0 | 0 |  |
| loop-load-elim | B | 41/41 | 1/41 | 8 | 0 | 0 |  |
| loop-simplifycfg | B | 41/41 | 41/41 | 8 | 0 | 0 |  |
| loop-sink | B | 41/41 | 1/41 | 8 | 0 | 0 |  |
| mldst-motion | B | 41/41 | 0/41 | 8 | 0 | 0 |  |
| speculative-execution | B | 41/41 | 1/41 | 8 | 0 | 0 |  |
| correlated-propagation | C | 41/41 | 41/41 | 8 | 0 | 0 |  |
| functionattrs | C | 41/41 | 41/41 | 8 | 0 | 0 |  |
| globaldce | C | 41/41 | 0/41 | 8 | 0 | 0 |  |
| ipsccp | C | 41/41 | 1/41 | 8 | 0 | 0 |  |
| loop-unswitch | C | 41/41 | 1/41 | 8 | 0 | 0 |  |
| sink | C | 41/41 | 1/41 | 8 | 0 | 0 |  |
| tailcallelim | C | 41/41 | 5/41 | 8 | 0 | 0 |  |
| break-crit-edges | xG | 41/41 | 10/41 | 8 | 0 | 0 |  |
| inline | xP | 41/41 | 5/41 | 8 | 0 | 2 | dfadd sha |
| loop-unroll | xP | 41/41 | 1/41 | 8 | 0 | 0 |  |
| partial-inliner | xP | 41/41 | 0/41 | 8 | 0 | 0 |  |

## 재현성 (repro.csv)

| kernel | order | n | identical | backends | latency |
|---|---|---|---|---|---|
| adpcm | baseline | 2 | True | phaseorder | 3683 / 3683 |
| adpcm | shuffle1 | 2 | True | phaseorder | 3381 / 3381 |
| adpcm | shuffle4 | 2 | True | phaseorder | 3682 / 3682 |
| dfadd | baseline | 2 | True | phaseorder | 554 / 554 |
| dfadd | shuffle1 | 2 | True | phaseorder | 556 / 556 |
| dfadd | shuffle4 | 2 | True | phaseorder | 556 / 556 |
| gemm | baseline | 2 | True | phaseorder | 4785 / 4785 |
| gemm | shuffle1 | 2 | True | phaseorder | 9584 / 9584 |
| gemm | shuffle4 | 2 | True | phaseorder | 9584 / 9584 |

반례 점검: 재현 100%가 캐시 재사용 때문일 수 있다 → repro 그룹은 no_cache(기본: direct 백엔드)로 돌렸는지 `backends` 열로 확인한다.
