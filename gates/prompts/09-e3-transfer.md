# E3 · E-3 — 값싼 전이 신호와 순서 vs 집합 캐시 절제

> 이 파일 전체를 서버의 Claude Code에 붙여 넣어 실행한다. 사람이 읽고 손으로 따라 해도 된다.

- 실험 디렉터리: `/root/vitis/vitis-gates/experiments/e3_transfer`
- 상세 설계: `/root/vitis/vitis-gates/experiments/e3_transfer/README.md` — 이 프롬프트와 README가 다르면 README가 우선한다. 다른 점을 발견하면 보고한다.

## 목적

Vitis 결과로 계열 단위 leave-one-family-out HVR을 구해, HW 캐시가 IR 캐시보다 나은 조짐이 있는지 본다. 같은 실험 안에서 (a) 비트폭 특징 절제, (b) **순서까지 저장한 캐시와 패스 집합만 저장한 캐시의 비교**를 한다. (b)는 연구 대상이 순서인지 선택인지를 가르는 핵심 대조다. 개발 데이터이므로 확증이 아니다.

## 시작 전 확인

- G-proxy 완료(이식 커널 검증, 640건 캐시 재사용).
- 가능하면 Gate A 완료(특징 CSV 재사용).
- `experiments/g2_proxy_validity/results/summary.md`의 판정이 Stop(ρ < 0.3)이어도 E3는 Vitis 수치만 쓰므로 진행할 수 있다. 다만 보고에 G-proxy 판정을 함께 적는다.
- `df -h /root` (여유 3 GB 이상), 다른 합성 작업 여부(공통 규칙 5).

## 예상 규모

phase 1 신규 약 1,536건(약 3.4시간) + phase 2 약 600–800건(약 1.5시간), 16 worker로 약 4.9시간. 디스크 약 0.5 GB(direct).

실행 전에 `./run_gate.sh e3 <workers> --dry-run`으로 건수·시간·디스크 추정을 출력해 위 값과 비교한다. 두 배 이상 차이 나면 시작하지 말고 보고한다.

## 실행 단계

1. `cd /root/vitis/vitis-gates`
2. `mkdir -p experiments/e3_transfer/logs && nohup ./run_gate.sh e3 16 > experiments/e3_transfer/logs/nohup_$(date +%Y%m%d-%H%M).log 2>&1 &` — phase 1(풀 측정) → phase 2(set-only 절제) → 분석.
3. phase 1이 끝나면(로그에서 확인) 중간 보고를 한 번 쓴다. phase 2 job 수가 README 예상(약 600–800)보다 두 배 이상 많으면 멈추고 보고한다.
4. 끝나면 `hvr_by_kernel.csv`, `hvr_by_family.csv`, `hvr_summary.csv`, `fig_e3_hvr_curve.csv`, `summary.md`를 확인한다.

## 사전 등록 판정 기준

| 기준 | 해석 |
|---|---|
| b=4에서 HW > IR인 계열 ≥ 6/8 **그리고** 평균 ΔHVR ≥ 0.02 | Go(Full H1로). 아니면 Negative path |
| HW − HW(비트폭 제외) 평균 ≥ 0.02 | HW 우위의 출처는 비트폭 특징 |
| \|ordered − set-only\| ≤ 0.02인 계열 ≥ 6/8 | 이득은 패스 선택에서 온다 → 캐시를 집합으로 재정의하거나 연구 질문을 바꾼다 |
| HW 캐시 > 무작위 군집, > 전역(k=1)인 계열이 각각 ≥ 6/8 | H1-M 지지 |

6/8, 0.02는 임의값이다. sign-flip p값은 기술 통계로만 보고한다(계열 8개, 개발 데이터).

## 반례 점검

HW 캐시 우위가 특징 때문이 아니라 군집 크기 차이(큰 군집 = 큰 캐시) 때문일 수 있다 → 방법별 `cache_size`와 크기를 보존한 무작위 군집 결과를 나란히 보고한다. 이득이 순서가 아니라 선택에서 올 수 있다 → set-only 절제 결과를 판정표 셋째 줄로 명시한다.

## 확인할 산출물

`/root/vitis/vitis-gates/experiments/e3_transfer/results/` 아래: `hvr_by_kernel.csv`, `hvr_by_family.csv`, `hvr_summary.csv`, `fig_e3_hvr_curve.csv`, `summary.md`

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
