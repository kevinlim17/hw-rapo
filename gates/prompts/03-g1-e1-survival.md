# G1 · E-1 — Vitis 백엔드 뒤 순서 효과 생존과 순열 대조

> 이 파일 전체를 서버의 Claude Code에 붙여 넣어 실행한다. 사람이 읽고 손으로 따라 해도 된다.

- 실험 디렉터리: `/root/vitis/vitis-gates/experiments/g1_e1_survival`
- 상세 설계: `/root/vitis/vitis-gates/experiments/g1_e1_survival/README.md` — 이 프롬프트와 README가 다르면 README가 우선한다. 다른 점을 발견하면 보고한다.

## 목적

(1) 패스 선택과 순서가 함께 바뀔 때 QoR이 τ 이상 움직이는지, (2) 패스 구성을 고정하고 순서만 바꿔도 차이가 남는지(중간보고서 H2b와 같은 순열 대조)를 Σ_final 위에서 잰다. 선택 효과와 순서 효과를 가르는 핵심 실험이다.

## 시작 전 확인

- `experiments/g0_e0a_injection/results/alphabet.json` 존재. 없으면 Tier A 20개로 대신 돌게 되므로, 그 경우 진행 전에 보고한다.
- 가능하면 `experiments/g3_noise_floor/results/noise.json` 존재(없으면 5% 기준을 쓰고 summary에 적힌다).
- `df -h /root` (여유 3 GB 이상), 다른 합성 작업 여부(공통 규칙 5).

## 예상 규모

1,016 job 중 신규 약 970건, 24 worker로 약 1.5시간(16 worker 약 2.2시간). 디스크 약 970 × (실측 MB/run)이므로 시작 전에 계산해 여유와 비교한다.

실행 전에 `./run_gate.sh g1 <workers> --dry-run`으로 건수·시간·디스크 추정을 출력해 위 값과 비교한다. 두 배 이상 차이 나면 시작하지 말고 보고한다.

## 실행 단계

1. `cd /root/vitis/vitis-gates`
2. G0 이후 처음 실행이면 `--regen`으로 job을 만든다: `mkdir -p experiments/g1_e1_survival/logs && nohup ./run_gate.sh g1 24 --regen > experiments/g1_e1_survival/logs/nohup_$(date +%Y%m%d-%H%M).log 2>&1 &`. 이미 job이 있고 이어서 도는 경우에는 `--regen` 없이 실행한다.
3. 끝나면 `per_kernel.csv`, `collapse.csv`, `fig_e1_ranges.csv`, `summary.md`를 확인한다.
4. 기존 결과와 겹치는 섞은 순서 48건(shuffle0~5 × 8커널)의 수치를 `/root/vitis/results/order_results.json`(읽기만)의 같은 항목과 대조한다. 하나라도 다르면 보고한다.

## 사전 등록 판정 기준

τ = `noise.json`의 τ, 없으면 5%(임의).

| 기준 | Go | Pivot | Stop |
|---|---|---|---|
| 결합: max(latency, area) 상대 범위 ≥ τ 이고 서로 다른 결과 ≥ 3개인 커널 수 | ≥ 3/8 | 1–2 → 제어 흐름 커널(adpcm, dfadd)로 축소 | 0 |
| 순수: 순열 그룹의 ≥ 50%가 범위 ≥ τ인 커널 수 | ≥ 2 | 1 | 0 → "순서가 아니라 선택" 문제로 전환 |

보조 지표: η²(다중집합 간 분산 비율 = 선택 몫), IR 차이 비율, opt IR → 백엔드 IR → 결과 붕괴.

## 반례 점검

결합 효과의 양성은 `-loop-rotate`·`-inline` 같은 선택으로 설명될 수 있다. η²(선택 몫)를 커널별로 보고하고, 순수 기준 판정과 나란히 적는다. 비결정성 가능성은 G-noise의 τ로 가른다.

## 확인할 산출물

`/root/vitis/vitis-gates/experiments/g1_e1_survival/results/` 아래: `per_kernel.csv`, `collapse.csv`, `fig_e1_ranges.csv`, `fig_e1_collapse.csv`, `summary.md`

## 공통 규칙 (모든 Gate에 적용)

1. **작업 위치는 `/root/vitis/vitis-gates`뿐이다.** `/root/vitis/code/phaseorder`, `/root/vitis/results`, `logs/phaseorder/runs`, `/root/Xilinx`는 읽기만 한다. 그 아래 파일을 고치거나 지우지 않는다.
2. **판정 기준은 이 실험 README의 사전 등록 값을 그대로 쓴다.** 결과를 본 뒤 기준, 시드, 건수를 바꾸지 않는다. 바꿔야 할 이유가 보이면 실행을 멈추고 이유를 보고한다.
3. **결과를 지우거나 덮어쓰지 않는다.** runner는 중단된 곳부터 이어서 돈다. `results/`가 이미 있으면 그대로 두고 다시 실행한다. `--regen`은 이 프롬프트가 지시할 때만 쓴다.
4. **디스크.** 시작 전에 `df -h /root`를 확인한다. 여유가 3 GB 미만이면 시작하지 않는다. runner가 하한 때문에 멈추면 아무것도 지우지 말고 그 상태를 보고한다.
5. **동시 실행.** `ps aux | grep -E "vitis_hls|phaseorder" | grep -v grep`으로 다른 합성 작업을 확인한다. 이미 돌고 있으면 worker 합이 24를 넘지 않게 줄인다.
6. **긴 실행은 백그라운드로 돌린다.** `nohup ... > <실험>/logs/nohup_$(date +%Y%m%d-%H%M).log 2>&1 &`로 띄운다. 약 10분마다 `./run_gate.sh list`와 `tail -n 30 <로그>`로 진행을 확인한다. 같은 실행을 두 번 띄우지 않는다.
7. **mock backend 결과는 보고하지 않는다.** `--backend mock`은 점검용으로만 쓴다.
8. **숫자는 새로 만들지 않는다.** 보고하는 수치는 모두 `results/summary.md`와 CSV에서 인용하고, 어느 파일의 어느 열인지 적는다. 실패와 불일치는 1건이라도 숨기지 않는다.
9. **고치는 코드는 `common/phaseorder_adapter.py`, `common/config.py`, `common/vitis_direct.py`의 `# ASSUMPTION` 부분뿐이다(00번 프롬프트에서).** 그 밖의 코드에서 버그를 찾으면 고치지 말고 재현 방법과 함께 보고한다. 꼭 고쳐야 진행된다면, 고친 diff를 `<실험>/results/PATCHES.md`에 남기고 그 실험을 "탐색적"으로 표시한다.

## 보고 형식

끝나면 아래 내용을 `<실험 디렉터리>/results/RUN_REPORT.md`에 쓰고, 같은 내용을 대화에도 출력한다.

```
## <ID> 실행 보고 (<날짜>)
- 실행: 시작–종료 시각, worker 수, backend, git/패키지 상태(수정한 파일 목록)
- 건수: job 수 / 신규 실행 / 캐시 적중 / 상태별 실패(opt_fail, csynth_fail, cosim_fail, timeout, crash)
- 판정: 사전 기준별 [측정값 → Go / Pivot / Stop], 근거 파일과 열
- 반례 점검: README의 "반례" 줄에 대해 확인한 것과 결과
- 이상 징후: 예상과 다른 것, 중단·재시작 이력, 디스크 사용량(시작/끝)
- 산출물: 생성된 파일 경로
- 다음 단계: 의존하는 다음 Gate를 진행해도 되는지, 안 된다면 이유
```
