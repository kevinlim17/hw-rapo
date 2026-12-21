# Gate 4 — 면적을 나눈 5목적 평가

## 상태
끝남(2026-12-21). (a) 24커널 재채점, (b) 파일럿 3커널 600회 평가(10/10세대), 검산과 보고서까지 마쳤다. 결과는 `results/NSGA2_REPORT.md`의 Gate 4 절에 있다.

## 질문
(a) Gate 2·3의 세 탐색(cold, 무작위, warm-start)을 LUT, FF, DSP, BRAM 사용률, latency의 5목적으로 다시 채점하면 HVR이 얼마인가? (b) 탐색 자체를 5목적으로 하면 같은 커널의 Gate 2 탐색을 5목적으로 재채점한 값과 얼마나 다른가? 수치만 내고 합격선은 두지 않는다(`nsga2.seed.yaml` v1.5.0).

## 목적과 지표
- 목적값 = 값 / baseline 값. baseline이 0이면 1 + 사용률(%). baseline 자신은 모든 목적에서 1이다.
- 그 커널의 모든 정상 측정과 baseline에서 값이 같은 목적은 뺀다. 분모 집합과 뺀 목적은 한 커널의 모든 방법에 같다. 상수 목적은 분자와 분모에 같은 두께로 곱해지므로 빼도 HVR은 같다(테스트로 확인).
- 참조점은 목적마다 1.1, HV는 정확히 계산한다(`common/pareto.py hv_exact`, WFG). Seed가 5목적 참조점을 하나만 정했으므로 보조 지표(최악값 × 1.1)는 내지 않는다.
- 변동 비율 = 정규화한 값의 최대/최소(baseline이 0이 아니면 원래 값의 비율과 같다). 최솟값이 0이고 최댓값이 0보다 크면 비율은 `null`, `min_zero: true`로 적고 순위에서는 무한대로 본다.
- 분모 집합, 캐시 b=4, 도달 평가 수, 계열 평균, τ 표시는 Gate 2·3과 같다. 분모에는 실행 시점에 있는 모든 `nsga2_gate*_measurements.jsonl`(Gate 4 포함)이 들어간다.

## 파일럿 커널
**Seed v1.5.0(사용자 결정)**: DSP나 BRAM이 변하는 `hlsyn-correlation`, `hlsyn-2mm`, `hlsyn-bicg` 3개로 돌린다(`--pilot-kernels`). 아래는 그 결정의 배경이다.

v1.4.0까지의 규칙은 "Gate 2 측정에서 DSP와 BRAM까지 변동이 있는 커널 가운데 변동 비율 순으로 HLSyn 3개, 템플릿 3개"다. 실제 Gate 2 측정(cold와 무작위 모두)에서 **둘 다 변하는 커널은 `hlsyn-correlation` 하나**이고, 템플릿은 DSP도 BRAM도 전혀 변하지 않는다. Seed는 모자란 자리를 채우는 법을 정하지 않았으므로 `search`는 기본값에서 시작하지 않고 종료 코드 3으로 끝난다. 둘 중 하나를 명시해야 한다.

- `--fill ratio`: 둘 다 변함 → 하나만 변함 → 둘 다 변하지 않음 순, 그 안에서는 DSP 비율 × BRAM 비율, LUT × FF × latency 비율, 이름 순으로 채운다. 결과: `hlsyn-correlation`, `hlsyn-2mm`, `hlsyn-bicg`, `tpl_conv2d_f32_S`, `tpl_conv2d_f64_S`, `tpl_conv2d_f32_M`.
- `--pilot-kernels K1,K2,...`: 직접 지정한다(개수 제한 없음).

고른 방법과 24커널의 비율, 규칙을 다르게 읽었을 때의 목록은 `search.json`과 결과 JSON의 `selection`에 남는다.

## 탐색
Gate 2의 `n2_set_search/run.py`를 불러 쓴다(`importlib`). 유전자, 연산자, 예산(20 × 10), 실패 처리, 동시 실행과 worker 배분, 디스크 확인, 이어서 실행이 같다. 난수열도 Gate 2의 `<seed>|n2|nsga2|<커널>`을 처음부터 끝까지 쓴다. 그래서 0세대가 Gate 2와 같고, 두 탐색은 선택에 쓰는 목적만 다르다. 탐색에 쓸 목적은 시작 전에 Gate 4를 뺀 모든 측정으로 한 번 정한다(채점한 뒤 다시 돌려도 같은 탐색이 재현되도록). 그때 뺀 목적이 Gate 4 측정에서 변하면 채점에는 들어가고 `scored_not_searched`에 기록된다.

## 실행
```bash
python3 experiments/n4_objectives/run.py plan          # 커널, 캐시를 뺀 건수, 예상 시간(읽기만 함)
python3 experiments/n4_objectives/run.py score         # 파일럿 없이 돌리면 (a)만
./run_gate.sh n4 24 --pilot-kernels hlsyn-correlation,hlsyn-2mm,hlsyn-bicg  # plan → search → score → verify
python3 experiments/n4_objectives/verify.py            # 독립 검산
python3 experiments/n4_objectives/report.py            # NSGA2_REPORT.md의 Gate 4 절만 다시 씀
./run_gate.sh n4 4 --backend mock --fill ratio         # Vitis 없이 흐름만(수치는 가짜, 임시 디렉터리)
```
파일럿을 채점한 뒤에는 Gate 2와 Gate 3도 `run.py score`, `verify.py`, `report.py`를 다시 돌려 분모를 Gate 1~4의 합집합으로 맞춘다. 그 전에는 두 gate의 `verify.py`가 분모에 빠진 파일이 있다고 멈춘다. 탐색 기록은 바뀌지 않는다. **세 gate의 `score`는 2 → 3 → 4 순으로 하나씩 돌린다.** `score`가 자기 측정 파일을 다시 쓰므로, 동시에 돌리면 다른 gate가 쓰다 만 파일을 읽어 분모가 틀린다(이때 `verify.py`가 오류로 멈춘다).

`plan`은 기존 측정만으로 이미 정해지는 세대(0세대와 그다음 세대)의 건수를 캐시 키로 정확히 세고, 나머지 세대는 캐시 적중 전 상한을 낸다. 시간은 Gate 2·3에서 잰 커널별 평균 시간으로 어림한다.

## 산출물
- `results/results.jsonl`, `results/individuals.jsonl`, `results/search.json`: Gate 2·3과 같은 형식.
- `nsga2_gate4_measurements.jsonl`: 새 평가 한 줄씩(`method = "obj5"`).
- `nsga2_gate4.json`: `selection`(파일럿 선택), `rescoring`((a), 24커널), `pilot`((b), 돌리지 않았으면 `null`).

## 검산
`verify.py`는 `common/`과 `run.py`를 쓰지 않는다. 원자료에서 정수로 바꾼 좌표와 재귀 절단 HV로 모든 HVR, 뺀 목적, 변동 비율, 도달 평가 수, 실패 건수, 계열 평균, τ 표시, 파일럿 선택을 다시 계산하고(허용 오차 1e-9), 파일럿의 0세대가 Gate 2와 같은지 확인한다.

## 단서
- (a)는 2목적으로 돈 탐색의 재채점일 뿐이다.
- 파일럿 커널은 Gate 2 결과를 본 뒤에 골랐다. 시드는 하나다.
- csynth만 잰 커널(adi, correlation, covariance, trmm)의 latency는 실측이 아니라 최악 추정치다.
