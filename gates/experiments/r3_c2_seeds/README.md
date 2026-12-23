# C2 — stencil 다중 시드

## 상태
끝남(2026-12-23). `hlsyn-stencil-2d`, `hlsyn-stencil-3d` × cold NSGA-II와 무작위 대조 × 새 시드 4개 × 200 평가 = 새 평가
3,200개(같은 IR은 phaseorder의 by_ir가 답한다). 시드 20260930은 Gate 2 측정을 그대로 쓴다. 탐색적이며 수치만 낸다
(`results/round3.seed.yaml` v1.0.0).

## 질문
Gate 2에서 본 (NSGA-II − 무작위) HVR 차이가 시드를 바꿔도 같은 부호인가?

## 규칙
- 탐색 규칙(37비트 유전자, -O2 순서, 수선, 20개체 × 10세대, 무작위 200집합)은 Gate 2(`n2_set_search`)와 같고, 난수열만
  `rng(seed, "n2", "nsga2"|"random", kernel)`의 seed를 20260931~20260934로 바꾼다.
- 한 세대씩 모든 시드·커널·방법의 작업을 한 batch로 낸다. 중단되면 끝난 평가를 다시 내지 않고 이어 간다.
- HVR: 장치 제약 본(C3), 분모 = round3 이전 측정의 들어가는 점 + C2의 새 점(작업마다 한 점), 참조점 (1.1, 1.1). 평가 20/50/100/200에서 잰다.

## 실행
```bash
cd gates
python3 experiments/r3_c2_seeds/run.py plan
python3 experiments/r3_c2_seeds/run.py search   # 재개 가능
python3 experiments/r3_c2_seeds/run.py score    # -> results/seeds_stencil.json
python3 experiments/r3_c2_seeds/verify.py
python3 experiments/r3_c2_seeds/report.py       # results/ROUND3_REPORT.md의 C2 절
```

## 결과
200 평가에서 (NSGA-II − 무작위)는 stencil-2d에서 0 또는 +0.165(5시드 중 2개가 시드 20260930과 같은 양수, 3개는 0)이고,
stencil-3d에서 5시드 모두 양수(+0.005~+0.021)다. 수치는 `results/ROUND3_REPORT.md`의 C2 절에 있다.
