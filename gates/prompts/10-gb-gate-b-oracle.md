# Gate B — 계열별 oracle 전면 구성(개발 계열 파일럿)

> 이 파일 전체를 서버의 Claude Code에 붙여 넣어 실행한다. 사람이 읽고 손으로 따라 해도 된다.

- 실험 디렉터리: `/root/vitis/vitis-gates/experiments/gb_gate_b_oracle`
- 상세 설계: `/root/vitis/vitis-gates/experiments/gb_gate_b_oracle/README.md` — 이 프롬프트와 README가 다르면 README가 우선한다. 다른 점을 발견하면 보고한다.

## 목적

계열마다 HW 특징 medoid를 target으로 정하고 NSGA-II(3 seed)로 긴 예산 탐색을 해서, 모든 계열에 0이 아닌 기준 하이퍼볼륨을 갖는 oracle 전면 O_f를 만들 수 있는지 확인한다. 확증 corpus가 아직 없으므로 개발 계열 파일럿이다.

## 시작 전 확인

- G0 `alphabet.json`, G-proxy(이식 커널), Gate A(같은 특징 정의) 완료.
- 가장 긴 실험(약 10–14시간)이다. 먼저 짧은 시간 측정 실행을 한다(2단계).
- `df -h /root` (여유 3 GB 이상), 다른 합성 작업 여부(공통 규칙 5).

## 예상 규모

약 6,100 run(중복 제거 전), 24 worker로 약 9.8시간(16 worker 약 13.7시간). 디스크 약 1.2 GB(direct).

실행 전에 `./run_gate.sh gb <workers> --dry-run`으로 건수·시간·디스크 추정을 출력해 위 값과 비교한다. 두 배 이상 차이 나면 시작하지 말고 보고한다.

## 실행 단계

1. `cd /root/vitis/vitis-gates`
2. 시간 측정용 짧은 실행: `./run_gate.sh gb 24 --families gemm,clip --seeds 0 --gens 5`. 걸린 시간으로 전체 실행 시간을 다시 추정해 보고한다. 이 짧은 실행의 결과도 지우지 않는다(본 실행이 이어서 쓴다).
3. 추정 시간이 20시간을 넘으면 본 실행 전에 사용자 확인을 기다린다. 넘지 않으면 본 실행을 띄운다: `mkdir -p experiments/gb_gate_b_oracle/logs && nohup ./run_gate.sh gb 24 > experiments/gb_gate_b_oracle/logs/nohup_$(date +%Y%m%d-%H%M).log 2>&1 &`
4. 실행 중 약 1시간마다 세대 진행(`nsga_<family>_s<seed>.json`)과 디스크를 확인한다.
5. 끝나면 `targets.json`, `oracle_summary.csv`, `oracle_fronts.csv`, `fig_gate_b_hv_trajectory.csv`, `summary.md`를 확인한다.

## 사전 등록 판정 기준

| 기준 | Go | Pivot | Stop |
|---|---|---|---|
| 계열 target마다 서로 다른 비지배점 ≥ 2 (HV > 0) | 8/8 | 일부 → 목적·참조점 규칙 수정 후 재동결 | 절반 미만 |
| 마지막 3세대 HV 증가 < 2% (모든 계열) | 충족 | 미충족 → B_oracle 증액 | — |
| 각 seed의 HV ≥ seed 합집합 HV의 90% | 충족 | 미충족 → seed 추가 | — |

2%, 90%는 임의값이다.

## 반례 점검

DSP·BRAM처럼 거의 상수인 목적이 있으면 HV가 사실상 축 하나로 정해진다 → `oracle_fronts.csv`에서 목적별 변동 비율을 보고한다. medoid 동점은 이름순으로 정해진다 → `targets.json`을 기록하고 바꾸지 않는다.

## 확인할 산출물

`/root/vitis/vitis-gates/experiments/gb_gate_b_oracle/results/` 아래: `targets.json`, `nsga_<family>_s<seed>.json`, `oracle_summary.csv`, `oracle_fronts.csv`, `fig_gate_b_hv_trajectory.csv`, `summary.md`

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
