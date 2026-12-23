# C1 — 유전자 범위 탐침

## 상태
끝남(2026-12-23). 템플릿 4커널 × 22집합 = 88회(direct backend, cosim). 탐색적이며 수치만 낸다(`results/round3.seed.yaml` v1.0.0).

## 질문
Gate 2 유전자(37패스) 밖의 패스가 -O2와 유전자 탐색 결과의 면적 차이를 설명하는가? 대상은 `tpl_gemv_u32_S`, `tpl_fir_u32_M`,
`tpl_fir_u32_S`, `tpl_syrk_u32_S`다.

## 규칙
- (1) O2-expanded: -O2를 펼친 평면 목록(89개). (2) S33: 그중 유전자 안의 33패스를 -O2 순서로 둔 집합과, 빠진 20패스를 하나씩 더한
  S33+<패스> 20개.
- explained: (1)이나 (2)의 어떤 집합이 E3의 -O2 점(`transfer_e3_measurements.jsonl`의 order_id O2 ok 측정)보다 면적과 latency가
  모두 크지 않다. witness는 집합 순서(O2-expanded, S33, S33+…)에서 첫 집합이다.
- (3) ddmin은 explained가 거짓인 커널에만 빠진 20패스 위에서 돈다.

## 실행
```bash
cd gates
python3 experiments/r3_c1_genome/run.py plan      # 작업 수와 캐시 적중
python3 experiments/r3_c1_genome/run.py measure   # 재개 가능, 끝난 작업은 다시 내지 않는다
python3 experiments/r3_c1_genome/run.py score     # -> results/genome_probe.json
python3 experiments/r3_c1_genome/verify.py
python3 experiments/r3_c1_genome/report.py        # results/ROUND3_REPORT.md의 C1 절
```

## 결과
네 커널 모두 O2-expanded가 E3 -O2 점과 같은 LUT·latency에 닿아 explained이고 ddmin은 돌지 않았다. S33만으로는 닿지 않았고,
`tpl_gemv_u32_S`와 `tpl_syrk_u32_S`에서는 S33에 `-loop-vectorize` 하나를 더하면 닿았다. 수치는 `results/ROUND3_REPORT.md`의 C1 절에 있다.
