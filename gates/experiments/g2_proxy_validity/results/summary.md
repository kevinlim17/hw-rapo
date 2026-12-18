# G-proxy — 대리 평가기 순위 vs Vitis 합성 순위

사전 등록 기준은 결과를 보기 전에 README에 고정했다. 5%·결과 3개 기준은 중간보고서에서 가져온 임의값이며, G-noise(g3_noise_floor) 결과가 있으면 그 잡음 하한으로 대체한다.

## 사전 등록 판정

| 기준 | 관측 | 판정 |
|---|---|---|
| 커널별 Spearman 중앙값: latency와 area 모두 ≥ 0.6, 그리고 ρ>0 계열 ≥ 6/8 → Go; 둘 중 작은 값 0.3–0.6 → Pivot; < 0.3 → Stop | ρ_cycles=0.14, ρ_area=-0.27, 양의 계열 1/8 | **Stop(대리 평가기 폐기, 전부 F1)** |

- 실패 0건 (상태별: {})
- 패스 매핑과 근사 항목: `mapping_table.md`

## 계열별

| family | rho_cycles | rho_area |
|---|---|---|
| clip | nan | -0.48 |
| conv2d | 0.0797 | 0.0898 |
| dotnorm | nan | -0.31 |
| fir | nan | -0.301 |
| gemm | -0.6 | -0.0416 |
| gemv | nan | -0.313 |
| jacobi1d | 0.137 | -0.282 |
| syrk | 0.647 | -0.0361 |

## 커널별

| kernel | n | rho_cycles | rho_area | tau_cycles | rho_lut | rho_cycles_no_sel | vitis_unique |
|---|---|---|---|---|---|---|---|
| tpl_clip_u16_M | 20 | nan | -0.719 | nan | -0.565 | nan | 3 |
| tpl_clip_u16_S | 20 | nan | -0.379 | nan | nan | nan | 2 |
| tpl_clip_u8_M | 20 | nan | -0.582 | nan | -0.501 | nan | 3 |
| tpl_clip_u8_S | 20 | nan | -0.379 | nan | nan | nan | 2 |
| tpl_conv2d_f32_M | 20 | -0.172 | 0.0446 | -0.149 | -0.103 | -0.17 | 5 |
| tpl_conv2d_f32_S | 20 | -0.172 | 0.193 | -0.149 | 0.127 | -0.17 | 4 |
| tpl_conv2d_f64_M | 20 | 0.331 | 0.1 | 0.276 | -0.103 | 0.558 | 5 |
| tpl_conv2d_f64_S | 20 | 0.331 | 0.0795 | 0.276 | 0.127 | 0.558 | 4 |
| tpl_dotnorm_f32_M | 20 | nan | nan | nan | nan | nan | 1 |
| tpl_dotnorm_f32_S | 20 | nan | -0.228 | nan | -0.266 | nan | 2 |
| tpl_dotnorm_f64_M | 20 | nan | nan | nan | nan | nan | 1 |
| tpl_dotnorm_f64_S | 20 | nan | -0.392 | nan | -0.266 | nan | 2 |
| tpl_fir_u16_M | 20 | nan | nan | nan | nan | nan | 1 |
| tpl_fir_u16_S | 20 | nan | -0.301 | nan | -0.247 | nan | 2 |
| tpl_fir_u32_M | 20 | nan | -0.203 | nan | -0.204 | nan | 2 |
| tpl_fir_u32_S | 20 | nan | -0.424 | nan | -0.442 | nan | 3 |
| tpl_gemm_u16_M | 20 | -0.599 | -0.355 | -0.521 | 0.246 | -0.871 | 2 |
| tpl_gemm_u16_S | 20 | -0.599 | 0.355 | -0.521 | 0.246 | -0.871 | 2 |
| tpl_gemm_u32_M | 20 | -0.601 | -0.337 | -0.527 | 0.247 | -0.889 | 2 |
| tpl_gemm_u32_S | 20 | -0.601 | 0.254 | -0.527 | 0.174 | -0.889 | 3 |
| tpl_gemv_u16_M | 20 | nan | nan | nan | nan | nan | 1 |
| tpl_gemv_u16_S | 20 | nan | -0.228 | nan | -0.156 | nan | 2 |
| tpl_gemv_u32_M | 20 | nan | nan | nan | nan | nan | 1 |
| tpl_gemv_u32_S | 20 | nan | -0.397 | nan | -0.473 | nan | 5 |
| tpl_jacobi1d_f32_M | 20 | 0.137 | -0.294 | 0.119 | -0.135 | 0.085 | 2 |
| tpl_jacobi1d_f32_S | 20 | 0.137 | -0.294 | 0.119 | -0.135 | 0.085 | 2 |
| tpl_jacobi1d_f64_M | 20 | 0.137 | -0.269 | 0.119 | -0.135 | 0.085 | 2 |
| tpl_jacobi1d_f64_S | 20 | 0.137 | -0.269 | 0.119 | -0.135 | 0.085 | 2 |
| tpl_syrk_u16_M | 20 | 0.643 | -0.21 | 0.567 | -0.155 | 0.871 | 2 |
| tpl_syrk_u16_S | 20 | 0.643 | 0.21 | 0.567 | 0.155 | 0.871 | 2 |
| tpl_syrk_u32_M | 20 | 0.651 | -0.137 | 0.581 | nan | 0.889 | 2 |
| tpl_syrk_u32_S | 20 | 0.651 | 0.0644 | 0.581 | 0.0644 | 0.889 | 3 |

반례: 높은 ρ가 `-inline`·`-loop-unroll`처럼 효과가 큰 소수 순서에서만 나올 수 있다 → `rho_cycles_no_sel`(선택 효과가 큰 패스를 포함한 순서 제외)로 확인한다. Vitis 쪽 결과가 거의 하나로 수렴하면(`vitis_unique` 작음) ρ는 정의상 불안정하다.
