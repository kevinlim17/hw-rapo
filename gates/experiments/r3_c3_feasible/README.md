# C3 — 장치 용량 제약으로 기존 결과 다시 채점하기

## 상태
끝남(2026-12-22). 합성 없이 기존 측정만 읽었다. `results/c3_feasible.json`은 한 번만 쓰며, 다시 실행하면 같은 내용인지만 확인한다.

## 질문
자원별 사용률(LUT/63400, FF/126800, DSP/240, BRAM/270)이 모두 1 이하인 점만 장치에 들어간다고 하면, HLSyn 내부 전이, E3,
교차 전이, NSGA-II Gate 2·3의 HVR은 얼마인가? 같은 결과의 커널별 최선 절대 개선폭(%)과 ε(1%, 곱셈형)-지배 비율은 얼마인가?

이 문서는 수치만 낸다. 합격선이나 판정은 두지 않으며, 모든 분석은 결과를 본 뒤 설계했으므로 탐색적이다(`round3.seed.yaml` v1.0.0).

## 규칙
- 들어가지 않는 점은 분모와 제안에서 함께 뺀다. 들어가는 점이 없는 커널은 표에서 빼고 이름을 적으며, 비게 된 계열은 빠진다.
- 제약 없는 보조 표는 발표된 채점을 다시 계산한 것이고, 발표된 값과 소수 셋째 자리까지 같아야 한다.
- 여지 커널은 baseline HVR ≤ 0.999인 24개(`nsga2_gate2.json`의 커널)이고, excluded는 그중 어떤 측정 파일에서도 들어가는 ok 측정이 없는 커널이다.
- 분모는 발표된 결과와 같다. 전이 실험은 각 결과의 `denominator`, Gate 2·3은 모든 측정 파일의 ok 측정이다.

## 실행
```bash
cd gates
python3 experiments/r3_c3_feasible/run.py      # -> results/c3_feasible.json (약 16초)
python3 experiments/r3_c3_feasible/verify.py   # 자체 로더, 자체 hypervolume으로 모든 수치를 다시 계산 (약 9초)
python3 experiments/r3_c3_feasible/report.py   # results/ROUND3_REPORT.md의 C3 절
```
`run.py`는 Gate 2 드라이버(`n2_set_search/run.py`)의 함수를 불러오므로 `VITIS_EXEC=queue`를 준다. Vitis 작업은 내지 않는다.

## 결과
64개 커널 중 장치에 들어가지 않는 측정이 있는 커널은 `hlsyn-aes`(여지 커널, 752점 모두 사용률 6.31–8.58)와 `hlsyn-md`(여지
커널 아님, 156점 모두 DSP 1.117) 두 개이고, 나머지 62개는 모든 측정이 들어간다. 그래서 장치 제약 표는 제약 없는 표에서 이 커널을 뺀
것과 같다. 수치는 `results/ROUND3_REPORT.md`의 C3 절에 있다.
