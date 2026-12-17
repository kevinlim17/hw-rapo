# G-noise — 합성 반복 잡음 하한

> 이 파일 전체를 서버의 Claude Code에 붙여 넣어 실행한다. 사람이 읽고 손으로 따라 해도 된다.

- 실험 디렉터리: `/root/vitis/vitis-gates/experiments/g3_noise_floor`
- 상세 설계: `/root/vitis/vitis-gates/experiments/g3_noise_floor/README.md` — 이 프롬프트와 README가 다르면 README가 우선한다. 다른 점을 발견하면 보고한다.

## 목적

같은 (커널, 순서)를 캐시 없이 5회 반복해 csynth와 cosim 수치가 흔들리는지 잰다. 결과 τ(`noise.json`)가 G1, G-motif, G-impl의 '의미 있는 차이' 기준을 대신한다.

## 시작 전 확인

- G0 완료(같은 도구 체인 확인).
- direct backend가 벤치 소스를 찾을 수 있는지: `echo $VG_BENCH_SRC` 또는 00번에서 정한 경로. 찾지 못하면 `python3 experiments/g3_noise_floor/gen_jobs.py --no-bench`로 템플릿 커널 4개만 돈다(이 경우 보고에 명시).
- `df -h /root` (여유 3 GB 이상), 다른 합성 작업 여부(공통 규칙 5).

## 예상 규모

120 run, 약 0.3시간, 디스크 약 0.2 MB/run(direct).

실행 전에 `./run_gate.sh g3 <workers> --dry-run`으로 건수·시간·디스크 추정을 출력해 위 값과 비교한다. 두 배 이상 차이 나면 시작하지 말고 보고한다.

## 실행 단계

1. `cd /root/vitis/vitis-gates`
2. `mkdir -p experiments/g3_noise_floor/logs && nohup ./run_gate.sh g3 16 > experiments/g3_noise_floor/logs/nohup_$(date +%Y%m%d-%H%M).log 2>&1 &`
3. 끝나면 `results.jsonl`에 `cached=True`가 하나라도 있는지 확인한다: `grep -c '"cached": true' experiments/g3_noise_floor/results/results.jsonl`. 있으면 측정 무효이므로 캐시 우회 설정을 점검한 뒤 보고한다.
4. 반례 점검으로 worker 수를 바꿔 한 번 더 돈다. runner는 `results/results.jsonl`에 있는 job을 건너뛰므로, 먼저 `results/`를 `results_w16_$(date +%Y%m%d-%H%M)/`로 **이동**한다(삭제하지 않는다). 그다음 `./run_gate.sh g3 4`를 돌리고 두 실행의 수치를 비교한 결과를 보고에 적는다. 첫 실행의 `noise.json`이 판정 기준이며, 두 실행이 다르면 더 큰 편차로 τ를 다시 계산한 값도 함께 적는다. 이 재실행이 1시간을 넘을 것 같으면 건너뛰고 그렇게 적는다.

## 사전 등록 판정 기준

- 가설: csynth 추정치와 cosim latency는 결정적이다.
- 모든 (커널, 순서)에서 5회가 같으면 "결정적" → τ = 1% 실용 하한.
- 차이가 있으면 τ = 3 × 최대 상대 편차.
- 1%는 임의값이다.

## 반례 점검

"잡음 0"은 같은 날·같은 병렬도에서만 맞을 수 있다. 4단계의 worker 변경 실행과, 다른 날 실행한 G0 repro 결과(`g0_e0a_injection/results/repro.csv`)를 비교한다.

## 확인할 산출물

`/root/vitis/vitis-gates/experiments/g3_noise_floor/results/` 아래: **`noise.json`**(τ_rel), `noise_by_case.csv`, `fig_noise.csv`, `summary.md`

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
