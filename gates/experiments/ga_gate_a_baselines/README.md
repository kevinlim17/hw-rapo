# Gate A — RAPO-style · DAPO-SR baseline을 같은 backend에 연결

## 상태
- **이미 함**: 중간보고서 E2에서 HW 특징·IR opcode 특징을 대리 평가기 위에서 비교했다.
- **남은 것**: Vitis 실험용 표현을 만들고, 모든 표현이 **같은** retrieval backend(같은 k, 캐시 규칙, 순위 규칙, 예산)에 끼워지는지 확인한다. 재현 수준(level)을 기록한다.

## 질문 (H1-S 공정성)
표현만 다르고 나머지는 같은 조건에서 baseline이 동작하는가? DAPO-SR은 어느 수준까지 재현했는가?

## 표현과 재현 수준
| 이름 | 역할 | 수준 |
|---|---|---|
| `hw` | HW-RAPO: 비트폭 분포, 루프 수·깊이, 메모리 비율, 연산 구성 | — |
| `hw_nobw` | 비트폭 특징을 뺀 절제(중간보고서 §7-Q4) | — |
| `ir_opcode` | RAPO-style. IR-BERT 대신 opcode 분포 | **L4** |
| `ir2vec` | RAPO-style. `VG_IR2VEC=<ir2vec 바이너리>`가 있을 때만 | L3 |
| `struct_lite` | DAPO-SR 대체: CFG·def-use 구조 요약 | **L4 — "DAPO reproduction"이라 부르지 않는다** |

DAPO 공개 코드(L1)나 HARP(L2)를 연결하면 `build_features.py`에 표현을 하나 더 추가하면 된다. 특징은 개입 전 `-O0` IR에서 뽑는다(method plan §1.4). 정규화는 retrieval 안에서 train 계열로만 맞춘다.

## 가설과 사전 판정 기준
- **Go**: 모든 표현이 같은 backend(k=3, 같은 캐시·순위 규칙, b∈{1,2,4})에서 모든 target(32커널)에 순위 목록을 낸다.
- **Fallback**: 표현을 만들지 못하면 수준을 낮추고(L1→L2→L3→L4) 그 수준을 summary에 적는다.
- 스모크 HVR은 개발용이며 판정에 쓰지 않는다(판정은 E3).

**반례**: 모든 표현이 비슷한 HVR을 낸다면 backend가 표현을 거의 쓰지 않는 것일 수 있다(예: 군집과 무관하게 캐시가 같음). → `smoke_hvr_by_kernel.csv`의 `cache_size`와 `picks`가 표현마다 달라지는지 본다.

## 선행 조건 · 입력
clang(Vitis clang 3.9 또는 시스템 clang, `VG_CLANG`). 벤치 커널 특징은 `VG_BENCH_SRC`가 필요하다(없으면 `--no-bench`). 스모크 단계에는 `tpl_*` QoR이 필요하다(E3 결과, 없으면 G-proxy 결과).

## 건수 · 시간 · 디스크
합성 0회. 수 분.

## 실행
```bash
./run_gate.sh ga              # 또는 ./run_gate.sh ga --no-bench
```

## 산출물
`features_{hw,hw_nobw,ir_opcode,struct_lite[,ir2vec]}.csv`, `features_info.json`(clang, 수준), `smoke_hvr_by_kernel.csv`, `fig_gate_a_smoke.csv`, `summary.md`.

## 분석 방법
`common/retrieval.lofo`를 표현만 바꿔 같은 인자로 부르고, 각 표현이 모든 target에 결과를 냈는지 센다.
