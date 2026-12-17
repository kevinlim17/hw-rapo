# G0 · E-0a — 주입 호환성 재검증과 alphabet 확정

> 이 파일 전체를 서버의 Claude Code에 붙여 넣어 실행한다. 사람이 읽고 손으로 따라 해도 된다.

- 실험 디렉터리: `/root/vitis/vitis-gates/experiments/g0_e0a_injection`
- 상세 설계: `/root/vitis/vitis-gates/experiments/g0_e0a_injection/README.md` — 이 프롬프트와 README가 다르면 README가 우선한다. 다른 점을 발견하면 보고한다.

## 목적

고정한 도구 체인(Vitis 2024.2, LLVM 7, xc7a100t, 10 ns)에서 외부 순서 주입이 재현 가능하고 기능을 보존하는지 확인한다. 이후 실험이 쓸 alphabet Σ_final(`alphabet.json`)을 만든다.

## 시작 전 확인

- 00번 프롬프트가 끝났다(`probe/ASSUMPTIONS_RESOLVED.md` 존재).
- `VITIS_OPT`가 실제 opt를 가리킨다: `python3 -c "from common.config import VITIS_OPT; print(VITIS_OPT)"`와 `ls -l`로 확인.
- `df -h /root` (여유 3 GB 이상), 다른 합성 작업 여부(공통 규칙 5).

## 예상 규모

신규 약 300건, 16 worker로 약 0.7시간. 디스크는 약 300 × (실측 MB/run).

실행 전에 `./run_gate.sh g0 <workers> --dry-run`으로 건수·시간·디스크 추정을 출력해 위 값과 비교한다. 두 배 이상 차이 나면 시작하지 말고 보고한다.

## 실행 단계

1. `cd /root/vitis/vitis-gates`
2. `experiments/g0_e0a_injection/manifest.sh` → `results/version_manifest.json`을 열어 Vitis, LLVM, part, clock, OS 값이 채워졌는지 본다.
3. `python3 experiments/g0_e0a_injection/opt_sweep.py` → `results/opt_sweep.json`. 합성 없이 수 분이다. opt가 거부한 패스 목록을 기록한다.
4. 합성 단계를 백그라운드로 돌린다: `mkdir -p experiments/g0_e0a_injection/logs && nohup ./run_gate.sh g0 16 --regen > experiments/g0_e0a_injection/logs/nohup_$(date +%Y%m%d-%H%M).log 2>&1 &`. `--regen`은 opt_sweep에서 거부된 패스를 빼고 job을 다시 만들기 위해서다.
5. 끝나면 `results/summary.md`, `pass_table.csv`, `repro.csv`, `alphabet.json`을 확인한다.

## 사전 등록 판정 기준

| 기준 | Go | Pivot | Stop |
|---|---|---|---|
| Σ_cand 38개 중 opt 수용 + 8개 커널 csynth/cosim 통과 | ≥ 30 | < 30 → alphabet 축소 후 진행 | — |
| 캐시 우회 2회 실행의 수치·백엔드 IR 해시 일치 | 100% | — | 하나라도 불일치 |
| 성공한 실행의 cosim 불일치 | 0 | — | ≥ 1 |

30/38은 임의값이다. 단독 효과가 없는 패스도 Σ에서 빼지 않는다.

## 반례 점검

재현 100%는 캐시가 같은 결과를 돌려준 탓일 수 있다. `repro.csv`와 summary의 `backends` 열에서 재현 job이 실제로 캐시를 우회했는지(`cached=False`) 확인하고 보고한다.

## 확인할 산출물

`/root/vitis/vitis-gates/experiments/g0_e0a_injection/results/` 아래: `version_manifest.json`, `opt_sweep.json`, `results.jsonl`, `pass_table.csv`, `repro.csv`, **`alphabet.json`**, `fig_alphabet.csv`, `summary.md`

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
