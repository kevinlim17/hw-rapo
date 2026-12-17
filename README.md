# /root/vitis

Vitis HLS 2024.2에서 LLVM 패스 순서의 영향을 측정하는 실험 디렉터리.

| 분류 | 위치 | 내용 |
|---|---|---|
| 시도·결과 정리 | `results/REPORT.md` | 실험 과정, 결과, 원인 분석, 확장 방안 |
| | `results/phase-ordering-infra.seed.yaml` | 실험 명세와 완료 기준 |
| | `results/*_results.json` | 실험별 측정값 원본 |
| 실험 코드 | `code/phaseorder/` | 측정 도구, 실험 스크립트(`experiment_*.py`), 커널, 테스트. 사용법은 그 안의 `README.md` |
| | `code/third_party/` | PolyBench, CHStone 원본. `make_benchmarks.py`가 사용 |
| 실험 로그 | `logs/phaseorder/runs/` | 실행별 로그와 리포트 |
| | `logs/phaseorder/`의 나머지 | 결과 캐시. 지우면 모든 측정을 다시 해야 함 |
| 벤치마크 | `benchmark/HLSyn/` | HLSyn 데이터셋 |
| 설치 파일 | `install/` | AMD 설치 파일, 설정, 스크립트, 목록(`state/`), 설치 로그. 설치된 프로그램은 `/root/Xilinx` |

- `code/`, `logs/`, `results/`의 상대 위치는 `code/phaseorder/phaseorder/core.py`의 `DATA`, `RESULTS`가 정한다.
- `logs/` 안의 `run.tcl`, `hook.sh`, `*.log`에는 2026-12-17 이동 전 경로(`/root/vitis/phaseorder/...`)가 기록으로 남아 있다.
