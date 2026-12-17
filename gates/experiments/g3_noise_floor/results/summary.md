# G-noise — 합성 반복 잡음 하한

## 판정

| 기준 | 관측 | 판정 |
|---|---|---|
| 모든 (커널, 순서)에서 반복 5회 결과·백엔드 IR 해시 동일 → '결정적', τ = 1% 실용 하한 | 비결정 0/24 | **결정적** |
| 캐시를 실제로 우회했는가 (cached=True 0건) | 0건 | **OK** |

- τ_rel = **0.01** (최대 상대 편차 0) → `results/noise.json`, G1/G2/G4/G6 analyze가 읽는다.

| kernel | order | reps | statuses | distinct_outcomes | distinct_backend_ir | spread_latency | spread_lut | spread_ff | wall_s_median |
|---|---|---|---|---|---|---|---|---|---|
| adpcm | baseline | 5 | ok | 1 | 1 | 0 | 0 | 0 | 69.9 |
| adpcm | shuffle1 | 5 | ok | 1 | 1 | 0 | 0 | 0 | 69.5 |
| atax | baseline | 5 | ok | 1 | 1 | 0 | 0 | 0 | 69.1 |
| atax | shuffle1 | 5 | ok | 1 | 1 | 0 | 0 | 0 | 70.8 |
| bicg | baseline | 5 | ok | 1 | 1 | 0 | 0 | 0 | 74.9 |
| bicg | shuffle1 | 5 | ok | 1 | 1 | 0 | 0 | 0 | 73.8 |
| dfadd | baseline | 5 | ok | 1 | 1 | 0 | 0 | 0 | 45 |
| dfadd | shuffle1 | 5 | ok | 1 | 1 | 0 | 0 | 0 | 45.6 |
| gemm | baseline | 5 | ok | 1 | 1 | 0 | 0 | 0 | 70.3 |
| gemm | shuffle1 | 5 | ok | 1 | 1 | 0 | 0 | 0 | 71.4 |
| k2mm | baseline | 5 | ok | 1 | 1 | 0 | 0 | 0 | 77.8 |
| k2mm | shuffle1 | 5 | ok | 1 | 1 | 0 | 0 | 0 | 77.6 |
| mvt | baseline | 5 | ok | 1 | 1 | 0 | 0 | 0 | 68.6 |
| mvt | shuffle1 | 5 | ok | 1 | 1 | 0 | 0 | 0 | 64.2 |
| sha | baseline | 5 | ok | 1 | 1 | 0 | 0 | 0 | 89.9 |
| sha | shuffle1 | 5 | ok | 1 | 1 | 0 | 0 | 0 | 104 |
| tpl_clip_u8_S | baseline | 5 | ok | 1 | 1 | 0 | 0 | 0 | 37.7 |
| tpl_clip_u8_S | shuffle1 | 5 | ok | 1 | 1 | 0 | 0 | 0 | 36.9 |
| tpl_dotnorm_f64_S | baseline | 5 | ok | 1 | 1 | 0 | 0 | 0 | 77 |
| tpl_dotnorm_f64_S | shuffle1 | 5 | ok | 1 | 1 | 0 | 0 | 0 | 77.6 |
| tpl_gemm_u32_S | baseline | 5 | ok | 1 | 1 | 0 | 0 | 0 | 39.8 |
| tpl_gemm_u32_S | shuffle1 | 5 | ok | 1 | 1 | 0 | 0 | 0 | 39.9 |
| tpl_jacobi1d_f32_S | baseline | 5 | ok | 1 | 1 | 0 | 0 | 0 | 68.6 |
| tpl_jacobi1d_f32_S | shuffle1 | 5 | ok | 1 | 1 | 0 | 0 | 0 | 74.2 |

반례: '잡음 0'은 같은 서버·같은 시점·같은 병렬도에서만의 결론일 수 있다 → 병렬도(--workers)를 바꿔 한 번 더 돌리고, 서로 다른 날의 G0 repro와 비교한다.
