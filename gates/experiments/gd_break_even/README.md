# Gate D — 상각(break-even, H1-D) · later-stage stub

## 상태
**stub.** 새 합성은 없다. Gate C의 비용 로그를 다시 쓴다. 분석기는 완성되어 있다.

## 질문
Mode A(k=1)·Mode B(k∈{2,4}) 검색이 small-budget per-design 탐색보다 적은 합성 호출로 regret 기준을 달성하는가? offline 비용은 몇 번의 질의 뒤에 회수되는가?

## 사전 판정 기준
N* = C_offline / (C_per-design-search − C_retrieval+verification). 분모 ≤ 0이면 상각 불가(negative). N*가 유한하고 예상 배포량 이하면 positive, 유한하지만 그보다 크면 conditional. 비용 단위는 unique synthesis call(논리)과 wall-clock을 따로 보고하고, memoized 중복은 새 호출로 세지 않는다(proposal §4.4).

**반례**: N*가 작아 보여도 offline 비용에 Gate B oracle 탐색을 넣지 않았기 때문일 수 있다 → C_offline에 들어간 항목을 `costs.json`에 나열한다.

## 선행 조건 · 입력
Gate C. `results/costs.json` 예: `{"C_offline": 6144, "C_per_design_search": 64, "mode_a": 1, "mode_b2": 2, "mode_b4": 4, "expected_queries": 100}`. 선택: `results/regret_curves.csv`(profile, method, calls, regret).

## 실행 · 산출물
`./run_gate.sh gd` → `summary.md`.
