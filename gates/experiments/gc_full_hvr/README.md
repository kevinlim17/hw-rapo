# Gate C — Full budgeted HVR (H1 flagship, H1-S, H1-M) · later-stage stub

## 상태
**stub.** `gen_jobs.py`는 `freeze.json`이 없거나 항목이 빠져 있으면 job을 만들지 않는다. 확증 job 생성은 동결 전에 일부러 쓰지 않았다(결과를 보고 설계를 바꾸지 않기 위해). 분석기 `analyze.py`는 완성되어 있다.

## 질문 (RQ1/H1)
처음 보는 provenance-disjoint 계열의 oracle target에서, 같은 예산 K={1,2,4,8,M} 아래 HW-RAPO의 nAUC가 RAPO-style보다 높은가?

## 사전 판정 기준 (proposal §4.4 그대로)
- primary: 계열 단위 Δ_f = nAUC(HW-RAPO) − nAUC(RAPO-style), H0: E[Δ_f] ≤ 0, one-sided paired sign-flip(계열 ≤ 16이면 정확 검정), bootstrap CI.
- key secondary: DAPO-SR 대비 superiority(one-sided). 그 밖의 비교(global, random cluster, small-budget per-design)는 Holm 보정.
- 판정: strong positive(p<α 그리고 b=1이나 b=4에서 우위) / bounded-only / full-cache-only / negative.

**반례**: 차이가 생성 변형 누수나 군집 크기 artifact로 생길 수 있다 → 계열 단위 분리, 크기 보존 무작위 군집 비교, 변형을 독립 표본으로 세지 않음.

## 선행 조건 (`freeze.json` 필수 항목)
`confirmatory_families, oracle_targets, M, K, ranking, objectives, reference_point_rule, B_oracle, alpha, searcher, alphabet` — G0, G1, Gate A, Gate B, E3가 Go여야 한다. 확증 계열 수는 sign-flip이 α를 표현할 수 있어야 한다(α=0.05 one-sided면 최소 5계열, 최소 p = 2^-n).

## 분석기 입력
`results/hvr_curves.csv` (family, method, b, hvr). method 이름: `hw_rapo, rapo_style, dapo_sr, global, random_cluster, per_design_small`.

## 실행 · 산출물
`./run_gate.sh gc` → `nauc_by_family.csv`, `tests.csv`, `summary.md`.
