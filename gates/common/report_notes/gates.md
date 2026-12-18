## 선행 게이트 (실제 Vitis 실행)

원자료: `gates/experiments/{g0_e0a_injection,g3_noise_floor,g2_proxy_validity}/results/results.jsonl`. 실패는 G0의 csynth 실패 1건뿐이고,
G-noise와 G-proxy에는 없다.

### 쓸 수 있는 패스 (G0, 354건)

후보 38개와 배제 확인용 7개, 모두 45개를 검사했다. 번들 `opt`는 41개를 받고 `aggressive-instcombine`, `chr`, `typepromotion`,
`vector-combine`을 거부한다. 받은 패스를 하나씩 넣어 기존 8커널에서 csynth와 cosim까지 실행했다.

- 후보 38개 중 8커널 모두에서 정상으로 끝난 것은 36개이다: `adce`, `dse`, `early-cse`, `globalopt`, `gvn`, `indvars`, `jump-threading`, `lcssa`, `licm`, `loop-deletion`, `loop-idiom`, `loop-rotate`, `loop-simplify`, `mem2reg`, `memcpyopt`, `reassociate`, `sccp`, `simplifycfg`, `sroa`, `argpromotion`, `bdce`, `callsite-splitting`, `float2int`, `instsimplify`, `loop-load-elim`, `loop-simplifycfg`, `loop-sink`, `mldst-motion`, `speculative-execution`, `correlated-propagation`, `functionattrs`, `globaldce`, `ipsccp`, `loop-unswitch`, `sink`, `tailcallelim`.
- 빠진 2개: `aggressive-instcombine`(opt가 거부), `instcombine`(`sha`에서만 csynth 실패 `HLS 200-1715`, 나머지 7커널은 정상).
  `instcombine`은 opt가 받으므로 E3의 순서에는 그대로 들어 있다.
- 배제 확인용 중 opt가 받은 `break-crit-edges`, `inline`, `loop-unroll`, `partial-inliner`도 8커널에서 모두 정상으로 끝났다.

### 재현성 (G0, 캐시 우회 18건)

adpcm, dfadd, gemm에서 순서 3개를 두 번씩 실행했다. 9개 조합 모두 latency, LUT, FF, DSP, BRAM과 백엔드 IR 해시가 같았다.
`cached=true`인 행은 없다.

### 반복 측정 잡음 (G-noise, 캐시 우회 120건)

12커널 x 2순서 x 5회이다. 24개 조합 모두 다섯 번의 수치와 백엔드 IR 해시가 같아 잡음은 0이었다. `cached=true`인 행은 없다.
같은 서버, 같은 시간대, 24 worker에서 잰 값이므로 다른 환경에서의 잡음은 알 수 없다.

### 대리 평가기와 Vitis의 순위 상관 (G-proxy, 32커널 x 20조건 = 640건)

| 값 | 커널별 Spearman의 중앙값 | 최소~최대 | 계산할 수 있는 커널 |
| --- | --- | --- | --- |
| latency | 0.137 | -0.601~0.651 | 16/32 |
| 면적 | -0.269 | -0.719~0.355 | 27/32 |

- 20조건의 Vitis 값이 모두 같은 커널은 순위가 없어 중앙값에서 뺐다. latency는 gemv, fir, clip, dotnorm의 16커널에서 한 값뿐이었다.
- 나머지 커널도 latency는 2~3가지, 면적은 2~5가지 값만 나왔다. 같은 조건에서 대리 평가기의 사이클은 7~13가지였다. 동점이 많아
  위의 상관은 조건 한두 개에 크게 좌우될 수 있다.
- 대리 평가기는 LLVM 18 기반이라 순서를 LLVM 7 패스로 옮겨 비교했다. 근사로 옮긴 항목은 `g2_proxy_validity/mapping_table.md`에 있다.
