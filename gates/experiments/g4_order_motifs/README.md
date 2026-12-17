# G-motif — 길이 3 순서의 가산성/묻힘 (REPORT §7 #1) + 단독·쌍 확대 (#3)

## 상태
- **이미 함(REPORT §5.3–5.4)**: 53개 패스 단독, 11개 패스 쌍 양방향(adpcm, dfadd). 순서가 중요한 쌍은 각각 3개, 5개였다. `-gvn -simplifycfg`(dfadd)는 그 순서로 함께 있을 때만 효과가 났다.
- **남은 것**: ① 6개 패스 {`-inline -jump-threading -simplifycfg -gvn -instcombine -loop-rotate`}의 길이 3 순열 120개(adpcm, dfadd; 선택적으로 8커널 전부) ② 단독·쌍 실험을 나머지 6커널로 확대.

## 질문
A. 쌍에서 얻은 이득이 길이 3에서도 더해지는가, 묻히는가? 차이가 `-inline` 하나로 설명되는가?
B. "`-simplifycfg`를 나중에 두면 유리하다"는 규칙이 다른 커널에도 일반화되는가?

## 가설과 사전 판정 기준
τ = `noise.json`의 τ, 없으면 5%(임의).
- **A-1 (탐색기 근거)**: `-inline`을 뺀 3-집합 10개 중 순열 6개가 결과 2개 이상을 내는 집합이 ≥ 5개이고, 집합 내 분산 비율(1−η²) ≥ 10%인 커널이 하나라도 있으면 **Go**(탐색기를 만들 근거). 모든 커널에서 η² ≥ 0.9이면 **Pivot**(패스 선택 문제). 그 사이는 보류.
- **A-2 (가산/묻힘)**: 알려진 이로운 쌍(adpcm `-jump-threading`→`-simplifycfg`, dfadd `-gvn`→`-simplifycfg`)을 부분열로 포함하고 `-inline`이 없는 길이 3 순서 중, 쌍의 latency를 유지하는 비율이 ≥ 70%면 "가산적 유지", ≤ 30%면 "묻힘".
- **B**: 6커널 중 `-simplifycfg`를 나중에 둔 쪽이 (latency, LUT) 사전식으로 더 좋은 경우가 더 많은 커널이 ≥ 4/6이면 "일반화".
- 각 길이 3 순서를 "가산"(|실측 − 단독 효과 합 예측| ≤ τ × 기준), "묻힘"(부분열 결과와 같음), "새로움"으로 분류한다.
- 10개 중 5개, 10%, 70%/30%, 4/6은 모두 임의값이다.

**반례**: 순서 민감 집합이 많아도 차이가 `-inline` 유무로 설명될 수 있다 → `-inline` 제외 열과 η²로 가른다. "묻힘" 분류는 부분열과 수치가 우연히 같을 때도 나온다 → 백엔드 IR 해시로 다시 확인한다.

## 선행 조건 · 입력
G0(같은 도구 체인). Part B 단독 패스 목록은 서버의 `/root/vitis/results/solo_results.json`에서 읽는다(없으면 Σ_cand + P 45개).

## 건수 · 시간 · 디스크
- Part A(adpcm, dfadd): 커널당 기준 1 + 단독 6 + 쌍 30 + 길이 3 120 = 157 → 314 job. 쌍·단독은 REPORT와 겹쳐 캐시 적중 → 신규 약 250건, **약 0.6 h**. `--all-kernels`: 1,256 job, 약 2.8 h.
- Part B(6커널): 커널당 기준 2 + 단독 약 53 × 2(그대로 / `-sroa` 앞) + 쌍 110 ≈ 217 → 약 1,100–1,300 job, **약 2.7 h**(PolyBench는 IR 해시 재사용이 많아 더 짧을 것).
- 디스크: 신규 run 수 × 실측 MB/run. Part B는 5 MB/run이면 약 6 GB이므로 디스크를 먼저 확인한다.

## 실행
```bash
./run_gate.sh g4 24                                                  # Part A (기본)
python3 experiments/g4_order_motifs/gen_jobs.py --part a --all-kernels && ./run_gate.sh g4 24
python3 experiments/g4_order_motifs/gen_jobs.py --part all && ./run_gate.sh g4 24   # A + B
```

## 산출물
`a_per_kernel.csv`, `a_triples.csv`, `fig_motif_triples.csv`(순서별 상대 latency/LUT와 분류), `b_per_kernel.csv`, `summary.md`.

## 분석 방법
3-집합(정렬한 패스 이름)으로 묶어 순열 6개의 결과 수를 센다. 집합별 latency의 η²를 구한다(전체 / `-inline` 제외). 단독 효과 합으로 길이 3의 latency를 예측해 분류한다. Part B는 (A, B)와 (B, A)의 결과가 다른 쌍을 세고, `-simplifycfg`가 든 쌍의 방향을 비교한다.
