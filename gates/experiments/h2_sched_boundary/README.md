# H2 — scheduling-fixity boundary · later-stage stub

## 상태
**stub.** 먼저 pragma level별 커널 변형이 있어야 한다(`common/hls_kernels.py`에 preset 추가: P0 없음 / P1 안쪽 루프 `PIPELINE II=1` / P2 + `ARRAY_PARTITION`). 분석기는 `meta.level`이 붙은 결과에서 level별 효과 범위를 계산한다.

## 질문
scheduling 제약을 강하게 할수록 순서가 만드는 QoR 변동과 검색 이득이 줄어드는가? (비단조 허용, 단조 감소를 법칙으로 가정하지 않음)

## 사전 판정 기준
level 3개 이상이면 objective별 order-induced effect range, 결과 수, best/worst 폭을 level에 대해 보고한다. 3개를 못 채우면 "dose-response" 대신 두 조건 대비로 보고한다. H2 결과는 H1 판정을 바꾸지 않는다.

**반례**: level이 바뀌면 alphabet의 일부 패스(`-loop-unroll`, `-inline`)가 pragma와 겹쳐 효과가 사라진다 → Σ에서 pragma 지배 패스를 빼 둔 설계(design-space lock §5.2 P)를 그대로 쓴다.

## 선행 조건
Gate C 이후(독립 수행). G1과 같은 순서 생성기를 level마다 같은 seed로 쓴다.

## 실행 · 산출물
`./run_gate.sh h2` → `fig_h2_levels.csv`, `summary.md`.
