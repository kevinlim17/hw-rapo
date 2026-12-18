# Gate A — RAPO-style · DAPO-SR baseline 재현 수준

## 판정

| 기준 | 관측 | 판정 |
|---|---|---|
| 표현 계산 + backend 연결 | features=['hw', 'hw_nobw', 'ir_opcode', 'struct_lite'], QoR=없음 | **미실행(build_features.py, 그리고 g2 또는 e3 결과 필요)** |
| DAPO-SR 재현 수준 명시 (L1 공개 코드 / L2 HARP / L3 IR2Vec / L4 structure-lite). L1이 아니면 'DAPO reproduction'이라 부르지 않는다 | DAPO-SR L4 (structure-lite, not DAPO) | **기록됨** |

## 표현과 재현 수준

- `hw`: HW-RAPO
- `hw_nobw`: ablation
- `ir_opcode`: RAPO-style L4 (opcode histogram)
- `struct_lite`: DAPO-SR L4 (structure-lite, not DAPO)

## 스모크 HVR (개발용, 결론 아님 — 판정은 E3)

_(no rows)_

반례: 모든 표현이 비슷한 HVR을 낸다면 backend가 표현을 거의 쓰지 않는 것(예: 캐시가 군집과 무관하게 같은 순서)일 수 있다 → `cache_size`와 `picks` 열(smoke_hvr_by_kernel.csv)이 표현마다 달라지는지 본다.
