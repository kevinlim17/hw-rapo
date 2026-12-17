# G-motif — 길이 3 순서의 가산성/묻힘, 단독·쌍 확대

> 이 파일 전체를 서버의 Claude Code에 붙여 넣어 실행한다. 사람이 읽고 손으로 따라 해도 된다.

- 실험 디렉터리: `/root/vitis/vitis-gates/experiments/g4_order_motifs`
- 상세 설계: `/root/vitis/vitis-gates/experiments/g4_order_motifs/README.md` — 이 프롬프트와 README가 다르면 README가 우선한다. 다른 점을 발견하면 보고한다.

## 목적

A: 6개 패스 {`-inline -jump-threading -simplifycfg -gvn -instcombine -loop-rotate`}의 길이 3 순열 120개로, 쌍에서 얻은 이득이 길이 3에서 더해지는지 묻히는지, 그리고 차이가 `-inline` 하나로 설명되는지 본다. B(선택): 단독·쌍 실험을 나머지 6개 커널로 넓혀 "`-simplifycfg`를 나중에" 규칙이 일반화되는지 본다.

## 시작 전 확인

- G0 완료. 가능하면 `noise.json`.
- Part B를 돌리려면 `/root/vitis/results/solo_results.json` 존재(읽기만).
- `df -h /root` (여유 3 GB 이상), 다른 합성 작업 여부(공통 규칙 5).

## 예상 규모

Part A 신규 약 250건, 24 worker로 약 0.6시간. Part B 약 2.7시간, 5 MB/run이면 약 6 GB.

실행 전에 `./run_gate.sh g4 <workers> --dry-run`으로 건수·시간·디스크 추정을 출력해 위 값과 비교한다. 두 배 이상 차이 나면 시작하지 말고 보고한다.

## 실행 단계

1. `cd /root/vitis/vitis-gates`
2. **Part A(기본):** `mkdir -p experiments/g4_order_motifs/logs && nohup ./run_gate.sh g4 24 > experiments/g4_order_motifs/logs/nohup_$(date +%Y%m%d-%H%M).log 2>&1 &`
3. Part A가 끝나면 `a_per_kernel.csv`, `a_triples.csv`, `fig_motif_triples.csv`, `summary.md`를 확인하고 중간 보고를 쓴다.
4. **Part B는 바로 돌리지 않는다.** 예상 디스크(신규 약 1,100–1,300건 × 실측 MB/run)를 계산해 여유 공간 − 3 GB와 비교하고, 그 값을 보고에 적은 뒤 사용자 확인을 기다린다. 확인을 받으면: `python3 experiments/g4_order_motifs/gen_jobs.py --part b && nohup ./run_gate.sh g4 24 > experiments/g4_order_motifs/logs/nohup_b_$(date +%Y%m%d-%H%M).log 2>&1 &`

## 사전 등록 판정 기준

τ = `noise.json`의 τ, 없으면 5%(임의).

- **A-1 (탐색기 근거):** `-inline`을 뺀 3-집합 10개 중 순열 6개가 결과 2개 이상을 내는 집합이 ≥ 5개이고, 집합 내 분산 비율(1−η²) ≥ 10%인 커널이 하나라도 있으면 Go. 모든 커널에서 η² ≥ 0.9이면 Pivot(패스 선택 문제). 그 사이는 보류.
- **A-2 (가산/묻힘):** 이로운 쌍(adpcm `-jump-threading`→`-simplifycfg`, dfadd `-gvn`→`-simplifycfg`)을 부분열로 포함하고 `-inline`이 없는 길이 3 순서 중, 쌍의 latency를 유지하는 비율이 ≥ 70%면 "가산적 유지", ≤ 30%면 "묻힘".
- **B:** 6커널 중 `-simplifycfg`를 나중에 둔 쪽이 (latency, LUT) 사전식으로 더 좋은 경우가 더 많은 커널이 ≥ 4/6이면 "일반화".
- 수치(5개, 10%, 70%/30%, 4/6)는 모두 임의값이다.

## 반례 점검

순서 민감 집합이 많아도 `-inline` 유무로 설명될 수 있다 → `-inline` 제외 열과 η²를 따로 보고한다. "묻힘" 분류는 부분열과 수치가 우연히 같을 때도 나온다 → 백엔드 IR 해시가 같은지 다시 확인한다.

## 확인할 산출물

`/root/vitis/vitis-gates/experiments/g4_order_motifs/results/` 아래: `a_per_kernel.csv`, `a_triples.csv`, `fig_motif_triples.csv`, (B) `b_per_kernel.csv`, `summary.md`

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
