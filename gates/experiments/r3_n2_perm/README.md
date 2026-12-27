# N2 — 순서 순열 대조

## 상태
끝남(2026-12-23). Gate 2 전면 집합 42개 × 순열 5개 = 210회(서로 다른 작업 197개). 탐색적이며 수치만 낸다
(`results/round3.seed.yaml` v1.0.0).

## 질문
Gate 2의 유전자는 -O2 순서를 고정한다. 같은 패스 집합의 순서를 섞으면 결과가 얼마나 자주 바뀌고 HVR은 얼마나 달라지는가?

## 규칙
- 전면 집합: excluded(`hlsyn-aes`)를 뺀 Gate 2 커널마다 `nsga2_gate2_measurements.jsonl`의 ok 측정에서 (area, latency)
  비지배인 점을 구하고, 점마다 그 점에 닿은 패스 집합 중 id 정렬 첫 집합 하나를 고른다.
- 순열: `rng(20260930, "r3n2", kernel, row id, i)`로 i = 0..4. 원래 순서와 같은 순열도 그대로 잰다(캐시가 답한다).
- 바뀜: 순열 측정의 LUT, FF, DSP, BRAM, latency 중 하나라도 원래 순서 측정과 다르거나 상태가 ok가 아니다.
- HVR: 장치 제약 본(C3), 분모 = round3 이전 측정의 들어가는 점 + 이 실험의 새 점, 참조점 (1.1, 1.1).

## 실행
```bash
cd gates
python3 experiments/r3_n2_perm/run.py plan
python3 experiments/r3_n2_perm/run.py measure   # 재개 가능
python3 experiments/r3_n2_perm/run.py score     # -> results/perm_control.json
python3 experiments/r3_n2_perm/verify.py
python3 experiments/r3_n2_perm/report.py        # results/ROUND3_REPORT.md의 N2 절
```

## 결과
42개 집합 중 17개(HLSyn 24개 중 13개, 템플릿 18개 중 4개)에서 순열 하나 이상이 결과를 바꿨다. 수치는
`results/ROUND3_REPORT.md`의 N2 절에 있다.
