# G-proxy — 대리 평가기와 Vitis의 순위 상관

> 이 파일 전체를 서버의 Claude Code에 붙여 넣어 실행한다. 사람이 읽고 손으로 따라 해도 된다.

- 실험 디렉터리: `/root/vitis/vitis-gates/experiments/g2_proxy_validity`
- 상세 설계: `/root/vitis/vitis-gates/experiments/g2_proxy_validity/README.md` — 이 프롬프트와 README가 다르면 README가 우선한다. 다른 점을 발견하면 보고한다.

## 목적

중간보고서의 대리 평가기(LLVM 18) 순위가 Vitis csynth/cosim 순위와 맞는지 잰다. 8개 템플릿 계열 32개 커널을 Vitis로 옮겨 대표 순서 16개와 `-O1/-O2/-O3`를 돌리고 Spearman ρ를 구한다. 이 결과에 따라 중간보고서 E1·E2의 해석이 바뀐다.

## 시작 전 확인

- G0 완료(`opt_sweep.json`이 있으면 거부된 패스를 빼고 매핑한다).
- direct backend가 `vitis_hls`와 `VITIS_OPT`를 찾는다: `which vitis_hls` (settings64.sh를 source한 셸에서).
- `df -h /root` (여유 3 GB 이상), 다른 합성 작업 여부(공통 규칙 5).

## 예상 규모

640 run, 16 worker로 약 1.4시간. 디스크 약 0.2 MB/run(direct). 이 640건은 E3가 같은 캐시로 재사용한다.

실행 전에 `./run_gate.sh g2 <workers> --dry-run`으로 건수·시간·디스크 추정을 출력해 위 값과 비교한다. 두 배 이상 차이 나면 시작하지 말고 보고한다.

## 실행 단계

1. `cd /root/vitis/vitis-gates`
2. `mkdir -p experiments/g2_proxy_validity/logs && nohup ./run_gate.sh g2 16 > experiments/g2_proxy_validity/logs/nohup_$(date +%Y%m%d-%H%M).log 2>&1 &`
3. 시작 직후 처음 몇 건의 상태를 본다. 템플릿 커널이 csynth나 cosim에서 연달아 실패하면(예: 처음 16건 중 절반 이상) 실행을 멈추고(`kill <PID>`) 첫 실패 로그를 보고한다. 이식 문제일 가능성이 크다.
4. 끝나면 `mapping_table.md`(LLVM 18 → 7 패스 매핑, 근사 항목), `joined.csv`, `per_kernel.csv`, `per_family.csv`, `summary.md`를 확인한다.

## 사전 등록 판정 기준

| 기준 | Go | Pivot | Stop |
|---|---|---|---|
| 커널별 Spearman ρ 중앙값(latency, area 중 작은 값) | ≥ 0.6, 그리고 두 ρ가 모두 양수인 계열 ≥ 6/8 → F0 사전 선별로 사용 | 0.3–0.6 → 하위 분위를 버리는 거친 필터로만 사용 | < 0.3 → 대리 평가기 폐기, 전부 F1 |

0.6/0.3/6/8은 임의값이다. Kendall τ_b와 LUT 단독 ρ도 함께 보고한다.

## 반례 점검

높은 ρ가 `-inline`·`-loop-unroll`처럼 효과가 큰 소수 순서에서만 나올 수 있다 → `rho_cycles_no_sel`을 따로 보고한다. Vitis 결과가 거의 하나로 수렴하면(`vitis_unique`가 작으면) ρ는 불안정하다 → 커널별 `vitis_unique`를 함께 적는다. 이식 차이 → `n_approx`(근사 매핑 수)별로 나눠 본다.

## 확인할 산출물

`/root/vitis/vitis-gates/experiments/g2_proxy_validity/results/` 아래: `joined.csv`, `per_kernel.csv`, `per_family.csv`, `fig_proxy_vs_vitis.csv`, `mapping_table.md`, `summary.md`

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
