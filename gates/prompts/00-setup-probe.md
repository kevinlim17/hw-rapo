# SETUP — 배포 확인, probe, 가정 수정, 테스트

> 이 파일 전체를 서버의 Claude Code에 붙여 넣어 실행한다. 사람이 읽고 손으로 따라 해도 된다.

## 목적

패키지가 서버에서 돌아갈 준비가 됐는지 확인한다. probe로 phaseorder의 실제 job 형식, 결과 키, 경로를 읽고, `# ASSUMPTION` 부분을 실제 값으로 고친다. 이 단계에서는 합성을 돌리지 않는다.

## 시작 전 확인

- `/root/vitis/vitis-gates`에 패키지가 있다(SFTP로 받은 디렉터리). 없으면 `ls /root/vitis`로 위치를 찾아 보고하고 멈춘다.
- `ls /root/vitis/vitis-gates/run_gate.sh /root/vitis/vitis-gates/probe/probe.sh`
- `df -h /root` (여유 3 GB 이상), 다른 합성 작업 여부(공통 규칙 5).

## 실행 단계

1. `cd /root/vitis/vitis-gates && chmod +x run_gate.sh probe/*.sh experiments/*/*.sh`
2. `./run_gate.sh probe`를 실행하고 `probe/probe_report.txt`를 끝까지 읽는다.
3. 최상위 `README.md` 4절의 "아직 확인하지 못한 가정" 표를 한 줄씩 대조한다. 각 가정에 대해 [가정 / 실제 / 수정 여부]를 정리한다.
4. 가정과 실제가 다르면 표에 적힌 위치의 `# ASSUMPTION` 부분만 고친다. 고친 줄의 주석은 `# VERIFIED <날짜>: <근거 파일:줄>`로 바꾼다.
5. 캐시 우회 방법을 정한다. phaseorder에 캐시를 끄는 옵션이나 환경변수가 있으면 `VG_NOCACHE_MODE=flag|env`, 없으면 기본값인 direct backend를 쓴다. 결정과 근거를 적는다.
6. `./run_gate.sh test`를 돌려 30개 테스트가 모두 통과하는지 확인한다.
7. 결과 하나로 끝까지 맞는지 확인한다. `./run_gate.sh probe --with-eval`로 dfadd 기준 1건만 돌리고(캐시 적중 예상), adapter가 정규화한 latency·LUT·FF·DSP·BRAM·백엔드 IR 해시가 REPORT.md의 dfadd 기준값(latency 554, LUT 10557, FF 8602, DSP 0)과 같은지 본다.
8. direct backend를 쓴다면 `./run_gate.sh g3 1 --dry-run`으로 job 목록을 보고, `common/vitis_direct.py`에 단일 job을 실행하는 진입점이 있으면 `tpl_` job 하나만 돌려 csynth·cosim 리포트 경로와 백엔드 IR 파일이 실제로 생기는지 확인한다. 단일 실행 방법이 분명하지 않으면 시도하지 말고 보고한다.
9. 모든 실험의 예상 규모를 본다: `for g in g0 g3 g1 g4 g5 g2 g6 ga e3 gb; do ./run_gate.sh $g 16 --dry-run; done`. 출력된 건수·시간·디스크 추정을 표로 정리한다.
10. probe의 "MB per run" 값으로 전체 디스크 예산을 다시 계산한다. 핵심 경로(G0~E3) 합계가 (여유 공간 − 3 GB)를 넘으면 어느 실험을 줄이거나 미룰지 제안한다. 직접 지우지는 않는다.

## 사전 등록 판정 기준

- 테스트 30/30 통과, dfadd 기준값 일치, 모든 `# ASSUMPTION`이 VERIFIED이거나 이유가 적힌 미확인 상태 → 01번으로 진행.
- 하나라도 어긋나면 진행하지 않고 보고한다.

## 반례 점검

probe가 읽은 코드 경로와 실제로 돌아가는 경로가 다를 수 있다(예: 오래된 모듈 사본). 7단계의 실제 1건 결과로 확인한다.

## 확인할 산출물

`probe/probe_report.txt`, 수정한 파일의 diff(`git diff` 또는 `diff -u` 결과를 `probe/ASSUMPTIONS_RESOLVED.md`에 저장), dry-run 예산 표.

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
