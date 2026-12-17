# Gate A — 비교 표현과 검색 backend 준비

> 이 파일 전체를 서버의 Claude Code에 붙여 넣어 실행한다. 사람이 읽고 손으로 따라 해도 된다.

- 실험 디렉터리: `/root/vitis/vitis-gates/experiments/ga_gate_a_baselines`
- 상세 설계: `/root/vitis/vitis-gates/experiments/ga_gate_a_baselines/README.md` — 이 프롬프트와 README가 다르면 README가 우선한다. 다른 점을 발견하면 보고한다.

## 목적

HW 특징, 비트폭을 뺀 HW 특징, IR opcode 분포(RAPO-style, L4), structure-lite(DAPO-SR, L4) 표현을 모두 같은 검색 backend에 붙여 모든 target에 순위 목록을 내는지 확인한다. 합성은 없다.

## 시작 전 확인

- clang 경로: `VG_CLANG`(Vitis clang 3.9 또는 시스템 clang).
- 벤치 커널 특징에는 `VG_BENCH_SRC`가 필요하다. 없으면 `--no-bench`.
- 스모크 단계에는 `tpl_*` QoR이 필요하다(G-proxy 또는 E3 결과).
- `df -h /root` (여유 3 GB 이상), 다른 합성 작업 여부(공통 규칙 5).

## 예상 규모

합성 0회, 수 분.

## 실행 단계

1. `cd /root/vitis/vitis-gates`
2. `./run_gate.sh ga` (수 분이므로 포그라운드로 돌려도 된다). 벤치 소스가 없으면 `./run_gate.sh ga --no-bench`.
3. `features_info.json`에서 각 표현의 수준(L1~L4)과 clang 버전을 확인한다.
4. `smoke_hvr_by_kernel.csv`에서 `cache_size`와 `picks`가 표현마다 달라지는지 확인한다.

## 사전 등록 판정 기준

- **Go:** 모든 표현이 같은 backend(k=3, 같은 캐시·순위 규칙, b∈{1,2,4})에서 32개 target 모두에 순위 목록을 낸다.
- **Fallback:** 표현을 만들지 못하면 수준을 낮추고(L1→L4) 그 수준을 summary에 적는다. 낮춘 표현을 "DAPO 재현"이라고 부르지 않는다.
- 스모크 HVR은 판정에 쓰지 않는다(판정은 E3).

## 반례 점검

모든 표현의 HVR이 비슷하면 backend가 표현을 거의 쓰지 않는 것일 수 있다 → 4단계에서 `cache_size`·`picks`가 표현별로 달라지는지 보고한다.

## 확인할 산출물

`/root/vitis/vitis-gates/experiments/ga_gate_a_baselines/results/` 아래: `features_{hw,hw_nobw,ir_opcode,struct_lite}.csv`, `features_info.json`, `smoke_hvr_by_kernel.csv`, `fig_gate_a_smoke.csv`, `summary.md`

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
