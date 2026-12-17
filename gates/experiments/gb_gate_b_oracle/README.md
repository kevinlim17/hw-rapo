# Gate B — 계열별 oracle 전면 구성 (개발 계열 파일럿)

## 상태
- **이미 함**: 없음.
- **남은 것**: 계열마다 label 없이 medoid target을 고르고, 긴 예산의 NSGA-II(여러 seed)로 O_f를 만들고, 적정성을 감사한다.
- **주의**: 확증 corpus(P2, provenance-disjoint 계열)가 아직 없다. 그래서 8개 템플릿 계열로 **절차를 시험**하고, 확증 단계의 B_oracle·seed 수를 이 결과로 정해 동결한다.

## 질문
모든 계열에 유효한 target과 0이 아닌 reference HV가 있는가? 주어진 예산이 전면을 충분히 덮는가?

## 가설과 사전 판정 기준
| 기준 | Go | Pivot | Stop |
|---|---|---|---|
| 계열 target마다 서로 다른 비지배점 ≥ 2 (HV > 0) | 8/8 | 일부 → 목적·참조점 규칙 수정 후 재동결 | 절반 미만 |
| 마지막 3세대 HV 증가 < 2% (모든 계열) | 충족 | 미충족 → B_oracle 증액 | — |
| 각 seed의 HV ≥ seed 합집합 HV의 90% | 충족 | 미충족 → seed 추가 | — |

2%, 90%는 임의값이다. O_f = ND(탐색 결과 ∪ Vitis 기본(BASE)) (method plan §1.8; 다른 방법의 결과는 Gate C에서 합친다).

**반례**: 전면이 넓어 보여도 DSP·BRAM처럼 거의 상수인 목적이 있으면 HV가 사실상 축 하나로 정해진다 → `oracle_fronts.csv`에서 목적별 변동 비율을 보고, 확증 전에 목적 집합을 동결한다(proposal §4.4). medoid가 동점이면 이름순으로 정해지므로(같은 템플릿의 S/M 변형은 -O0 IR 특징이 거의 같다) target 선택이 임의적일 수 있다 → `targets.json`을 기록하고 바꾸지 않는다.

## 설계
- target: HW 특징(z-score) 거리합이 최소인 계열 구성원. QoR을 쓰지 않는다.
- 탐색: NSGA-II, 개체 16, 세대 15(초기 포함 256 평가/seed), seed 0·1·2, alphabet = G0 Σ_final, 길이 4–16, 목적 5개 (LUT, FF, DSP, BRAM, latency)/BASE, 실패는 최악값.
- 세대 하나가 runner의 병렬 batch 하나다. 끊기면 `results.jsonl`과 seed별 기록 파일로 이어서 돈다.

## 선행 조건 · 입력
G0 `alphabet.json`, G-proxy(이식 커널), Gate A(같은 특징 정의). direct backend.

## 건수 · 시간 · 디스크
8 BASE + 8계열 × 3 seed × 256 = **약 6,100 run**(중복 제거 전), **약 13.7 h(16w), 약 9.8 h(24w)**. direct backend라 디스크는 약 1.2 GB. 줄이려면 `--families`, `--seeds 0,1`, `--gens 10`.

## 실행
```bash
./run_gate.sh gb 24
./run_gate.sh gb 24 --families gemm,clip --seeds 0 --gens 5     # 시간 측정용 짧은 실행
```

## 산출물
`targets.json`, `nsga_<family>_s<seed>.json`(세대별 개체·목적), `oracle_summary.csv`, `oracle_fronts.csv`, `fig_gate_b_hv_trajectory.csv`(평가 수 대비 HV/합집합 HV), `summary.md`.

## 분석 방법
계열마다 모든 seed 평가점과 BASE로 합집합 전면을 만들고, 참조점 = 1.1 × 최악값(계열별 고정)으로 5차원 HV를 정확히 계산한다(`common/pareto.hypervolume`). seed별 HV 궤적과 마지막 3세대 증가량을 본다.
