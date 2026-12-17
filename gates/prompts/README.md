# Gate별 서버 실행 프롬프트

2026-12-17 · 대상 패키지: `vitis-gates` (서버 경로 `/root/vitis/vitis-gates`)

각 파일은 서버의 Claude Code에 그대로 붙여 넣는 실행 지시문이다. 번호 순서대로 돌린다. 각 Gate가 끝나면 `experiments/<id>/results/RUN_REPORT.md`가 남으므로, 다음 Gate를 시작하기 전에 그 판정을 확인한다.

## 배포

이 `prompts/` 디렉터리는 `vitis-gates/` 안에 들어 있다. `vitis-gates/` 디렉터리를 통째로 SFTP로 `/root/vitis/`에 올리면 프롬프트와 코드가 함께 간다.

```
sftp <server>
put -r vitis-gates /root/vitis/
```

올린 뒤 서버에서 `chmod +x /root/vitis/vitis-gates/run_gate.sh /root/vitis/vitis-gates/probe/*.sh /root/vitis/vitis-gates/experiments/*/*.sh`(00번 프롬프트에도 들어 있음).

## 순서와 의존

| 순서 | 파일 | Gate | 선행 | 예상 시간 | 비고 |
|---|---|---|---|---|---|
| 0 | `00-setup-probe.md` | 준비 | — | 30분 | 가정 수정. 합성 없음 |
| 1 | `01-g0-e0a-injection.md` | G0 · E-0a | 0 | 0.7 h | `alphabet.json` 생성 |
| 2 | `02-g3-noise-floor.md` | G-noise | 1 | 0.3 h | `noise.json`(τ) 생성 |
| 3 | `03-g1-e1-survival.md` | G1 · E-1 | 1 (2 권장) | 1.5 h (24w) | 선택 vs 순서 순열 대조 |
| 4 | `04-g4-order-motifs.md` | G-motif | 1 (2 권장) | 0.6 h (+B 2.7 h) | Part B는 사용자 확인 후 |
| 5 | `05-g5-adpcm-crash-min.md` | G-crash | 1 | 0.5–1 h | |
| 6 | `06-g2-proxy-validity.md` | G-proxy | 1 | 1.4 h | 대리 평가기 타당성 |
| 7 | `07-g6-impl-check.md` | G-impl | 3, 4 권장 | 0.5 h | Vivado 메모리 주의 |
| 8 | `08-ga-gate-a-baselines.md` | Gate A | 6 | 수 분 | 합성 없음 |
| 9 | `09-e3-transfer.md` | E3 · E-3 | 6 (8 권장) | 4.9 h | **집합 캐시 vs 순서 캐시** |
| 10 | `10-gb-gate-b-oracle.md` | Gate B | 1, 6, 8 | 9.8 h (24w) | 20시간 넘으면 사용자 확인 |
| 11 | `11-gc-full-hvr.md` | Gate C | 1, 3, 8, 9, 10 | — | stub. 선행 조건 점검만 |
| 12 | `12-gd-break-even.md` | Gate D | 11 | — | stub. 호출 수 집계만 |
| 13 | `13-h2-sched-boundary.md` | H2 | 11 | — | stub. 후보 커널 목록만 |

핵심 경로(0–9)는 약 11.5시간, Gate B와 G-motif B까지 약 28시간이다(16 worker, 시간당 약 450건 기준).

## 사용자 확인이 필요한 지점

프롬프트는 다음 경우에 실행을 멈추고 보고하도록 되어 있다.

- 00: 가정 대조에서 하나라도 어긋날 때, 전체 디스크 예산이 여유를 넘을 때
- 모든 Gate: dry-run 추정이 예상의 두 배 이상일 때, 판정 기준을 바꿔야 할 것 같을 때
- 04: Part B 시작 전(디스크 약 6 GB)
- 06: 이식 커널이 초반에 연달아 실패할 때
- 10: 전체 추정이 20시간을 넘을 때
- 11: `freeze.json` 동결은 사람이 결정

## 결과 회수

모든 결과는 `experiments/*/results/`에 있다. 회수할 때는 다음처럼 받는다.

```
sftp <server>
get -r /root/vitis/vitis-gates/experiments ./vitis-gates-results/
get /root/vitis/vitis-gates/probe/probe_report.txt ./vitis-gates-results/
get /root/vitis/vitis-gates/probe/ASSUMPTIONS_RESOLVED.md ./vitis-gates-results/
```
