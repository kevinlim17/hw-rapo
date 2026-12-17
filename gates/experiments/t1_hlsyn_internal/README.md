# HLSyn 내부 전이 (transfer.seed.yaml 1단계)

기존 `results/hlsyn_sweep_results.json`(32커널 x 130조건)만으로 계열 단위 전이를 평가한다. 새로 합성하지 않는다.

- `run.py`: 특징 추출, 후보 제안, 채점. `results/transfer_hlsyn_internal.json`을 쓴다.
- `verify.py`: `common/`을 쓰지 않는 검산. 모든 HVR과 캐시의 제안 목록을 정확 산술로 다시 계산하고 계열 누출을 검사한다.
- 규칙은 `common/transfer.py`에 있고 E3와 교차 전이도 같은 모듈을 쓴다.
