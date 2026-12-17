# E3 — 값싼 전이 게이트: HW 군집 캐시가 처음 보는 계열에서 더 잘 회복하는가

## 상태
- **이미 함**: 중간보고서 E2(대리 평가기, LLVM 18). b=3에서 HW 0.95, IR 0.93, 무작위 군집 0.91, 무작위 선택 0.73, `-O` 수준 0.67. HW와 IR은 구분되지 않았다. 대리 자원 모델이 비트폭에 의존해 HW 특징에 유리했다.
- **남은 것**: 같은 설계를 Vitis F1(csynth + cosim)으로 다시 재고, 중간보고서 §7-Q4의 두 절제를 더한다. ① 비트폭 특징을 뺀 HW 캐시 ② **순서 없이 패스 집합만 저장한 캐시**.

## 질문
1. (H1 사전 신호) leave-one-family-out에서 HW 군집 캐시의 HVR이 IR(opcode) 군집 캐시보다 높은가?
2. HW 우위가 비트폭 특징에서 오는가?
3. 이득이 순서를 재사용해서 생기는가, 패스 선택을 재사용해서 생기는가?
4. (H1-M) 군집이 의미가 있는가(무작위 군집, 전역 k=1 대비)?

## 가설과 사전 판정 기준 (개발 데이터, 확증 아님)
| 기준 | 결과 해석 |
|---|---|
| b=4에서 HW > IR인 계열 ≥ 6/8 **그리고** 평균 ΔHVR ≥ 0.02 | **Go**(Full H1로). 아니면 **Negative path**: 표현을 다시 생각하거나 전이 경계를 결과로 보고 |
| HW − HW(비트폭 제외) 평균 ≥ 0.02 | HW 우위의 출처는 비트폭 특징 |
| \|ordered − set-only\| ≤ 0.02인 계열 ≥ 6/8 | 이득은 **패스 선택**에서 온다 → 캐시를 집합으로 재정의하거나 연구 질문을 바꾼다 |
| HW 캐시 > 무작위 군집, > 전역(k=1)인 계열이 각각 ≥ 6/8 | H1-M 지지 |

6/8, 0.02는 임의값이다(0.02는 중간보고서 E2 차이 크기). 계열 단위 nAUC 차이의 sign-flip p값은 기술 통계로만 보고한다(계열 8개, 개발 데이터).

**반례**: HW 캐시 우위가 특징 때문이 아니라 군집 크기 차이(큰 군집 = 큰 캐시) 때문일 수 있다 → `cache_size`를 방법별로 비교하고 크기를 보존한 무작위 군집과 비교한다. 이득이 순서가 아니라 패스 선택에서 올 수 있다 → set-only 절제(phase 2).

## 설계
- 풀(phase 1): 32커널 × (BASE + 중간보고서 순서 R01–R64를 LLVM 7로 매핑 + `-O1/-O2/-O3`) = 2,176 run. 목적은 2차원 (면적, latency), 커널 BASE 대비 비율.
- 방법: `cache_hw`, `cache_hw_nobw`, `cache_ir_opcode`, `cache_struct_lite`(k=1, 3), `cache_random`(크기 보존 무작위 군집), `random_pick`, `default`(빈 목록), `O_levels`(b=1이면 -O2).
- set-only(phase 2): 학습 계열 데이터와 특징만으로(target QoR 없이) 어떤 캐시든 b≤4 안에 제안할 (target, 순서) 쌍을 먼저 정한다. 각 쌍마다 같은 다중집합의 다른 순열 3개를 측정하고, HVR을 순열 추첨 3회의 평균으로 계산한다.
- 특징은 Gate A CSV가 있으면 그것을, 없으면 `e3_features.py`가 `common`으로 직접 계산한다(실험 간 import 없음).

## 선행 조건 · 입력
G-proxy(이식 커널 검증, 같은 direct 캐시로 640건 재사용). 가능하면 Gate A.

## 건수 · 시간 · 디스크
phase 1: 2,176 run 중 G-proxy와 겹치는 640건은 캐시 적중 → 신규 약 1,536건, **약 3.4 h**. phase 2: 약 600–800 run, **약 1.5 h**. direct backend라 디스크는 약 0.5 GB.

## 실행
```bash
./run_gate.sh e3 16                 # phase 1 → phase 2 → analyze
./run_gate.sh e3 16 --phase1-only   # 절제 없이
```

## 산출물
`hvr_by_kernel.csv`, `hvr_by_family.csv`, `hvr_summary.csv`, `fig_e3_hvr_curve.csv`(방법 × b의 HVR 곡선), `summary.md`.

## 분석 방법
`common/retrieval.lofo`(중간보고서 `e2_retrieval.py`를 순수 Python으로 옮긴 것). 계열 하나를 빼고 나머지로 군집·캐시를 만든다. 빠진 계열 커널에서 가장 가까운 군집 → 그 안의 최근접 학습 커널 기준 목적합으로 순위를 매기고, 상위 b개의 HV / oracle HV를 계산한다.
