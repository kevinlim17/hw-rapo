# Gate 2 — 커널별 패스 집합 탐색 (NSGA-II, 무작위 대조)

## 상태
- **이미 함**: 없음. 코드와 mock backend 테스트만 있다.
- **남은 것**: 24커널 × (NSGA-II 200 평가 + 무작위 200 평가)를 Vitis HLS 2024.2로 재고, 채점과 검산을 돌린다.

## 질문
v1.4.0 주 지표에서 개선 여지가 있는 커널에서, 패스 집합을 NSGA-II로 커널마다 탐색하면 평가 수 20, 50, 100, 200에서 HVR이 얼마인가? 같은 분포의 무작위 집합 200개, v1.4.0 HW 특징 캐시(k=3, 최근접 정렬)의 b=4 후보와 비교하면 어떤가? 캐시의 HVR에는 몇 번째 평가에서 처음 도달하는가?

이 문서는 수치만 낸다. 합격선이나 다음 단계 판정은 두지 않는다(`nsga2.seed.yaml` v1.1.0).

## 대상
`transfer_hlsyn_internal.json`과 `transfer_e3.json`에서 baseline HVR ≤ 0.999인 커널: HLSyn 13개, 템플릿 11개, 모두 24개. 목록은 두 파일에서 읽고 코드에 적지 않는다. 측정 방식(cosim 또는 csynth만)은 v1.4.0 결과의 `mode`를 따른다. 템플릿은 모두 cosim이다.

## 설계
- **유전자**: G0 Σ_final 36개 패스(`g0_e0a_injection/results/alphabet.json`)에 `-instcombine`을 더한 37개에 대한 이진 벡터(Seed v1.1.0). G0는 `sha`에서 csynth 실패 1건으로 `-instcombine`을 뺐지만, HLSyn에서 효과가 큰 패스라 다시 넣었다. 빈 집합은 허용하지 않는다.
- **패스 목록**: 고른 패스를 LLVM 7 `-O2` 펼친 목록(89개, `common/o2list.py`로 `order_results.json`에서 읽음)에서 처음 나오는 위치 순으로 나열한다. 목록에 없는 패스(`-argpromotion`, `-callsite-splitting`, `-loop-simplifycfg`, `-sink`)는 Σ_final 순서로 뒤에 붙인다.
- **순서 규칙**: `-jump-threading`은 `-simplifycfg`와 `-instcombine`보다 앞에 둔다. 어기면 `-jump-threading`을 둘 가운데 더 앞에 있는 패스 바로 앞으로 옮기고, 나머지 순서는 그대로 둔다(`common/setga.repair`). `-O2` 목록에서 `-simplifycfg`가 맨 앞이라 둘을 함께 고르면 `-jump-threading`이 항상 맨 앞에 온다. `-instcombine`은 Σ_final에 없어서 이 gate에서는 두 번째 규칙이 쓰이지 않는다.
- **목적**: (면적비, latency비), 커널 baseline 대비. 면적 = LUT+FF+DSP+BRAM 사용률 합. latency는 cosim 커널이면 cosim 최댓값, csynth만 잰 커널이면 최악 추정치.
- **NSGA-II**: 개체 20, 세대 10(초기 포함, 커널당 200 평가), 시드 1개(`config.SEED` = 20260930, 커널마다 `20260930|n2|nsga2|<커널>`로 난수열을 나눈다). 이항 토너먼트(등급, crowding 순, 완전 동점은 동전), 균등 교차(교차 확률 1.0, 비트마다 0.5), 비트 반전 변이(비트당 1/37), 부모+자식에서 등급과 crowding 순으로 20개를 남긴다. 비지배 정렬과 crowding은 `common/nsga2.py`를 그대로 쓴다.
- **초기화**: 집합 크기를 1~12에서 균등하게 뽑고, 그 수만큼 서로 다른 패스를 균등하게 뽑는다. 기존 조건의 길이(HLSyn solo 1, pair 2, shuffle 10, E3 무작위 순서 10~12개에 서로 다른 패스 7~11개)를 덮는 범위다.
- **실패**: 시간 초과, opt/csynth 실패, cosim 불일치, 값 없음(상태는 ok인데 면적이나 latency가 없거나 latency 출처가 커널의 측정 방식과 다름)은 constrained-domination으로 다룬다. 실패는 성공한 개체 모두에게 지배당하는 마지막 등급이며 crowding은 0이고, 실패끼리는 동등하다.
- **중복**: 같은 집합이 다시 나오면 측정을 재사용하고 평가 수에는 처음 한 번만 센다. 세대마다 새 평가 20개를 채우려고, 빈 집합이거나 이미 잰 집합이 된 자식은 최대 50번 다시 변이시키고, 그래도 겹치면 초기 분포에서 최대 1,000번 새로 뽑는다. 그래도 겹치면 그대로 두고 측정을 재사용한다. 세대마다 다시 변이시킨 횟수, 새로 뽑은 횟수, 그대로 둔 수를 `search.json`과 결과 JSON의 `settings.nsga2_stats`에 남긴다.
- **무작위 대조**: 커널마다 초기 분포에서 서로 다른 집합 200개를 고정 시드(`20260930|n2|random|<커널>`)로 뽑는다.
- **실행 단위**: 세대 g 하나가 batch 하나다. 24커널의 NSGA-II 자식 20개와 무작위 대조의 g번째 20개(20g~20g+19번)를 함께 낸다. 두 방법이 같은 집합을 뽑으면 한 번만 잰다. 느린 커널부터 낸다.
- **이어서 실행**: `search`는 `results/results.jsonl`의 측정으로 탐색을 처음부터 다시 따라가고, 결과가 없는 작업만 낸다. 디스크 하한(3 GB)이나 도구 오류로 결과가 빠지면 멈추고, 다시 실행하면 그 세대부터 잇는다. 오류가 계속되는 작업은 `--accept-errors`로 실패로 셀 수 있다.
- 조건당 제한 시간 3,600초, worker 24개. HLSyn 커널은 phaseorder, 템플릿(`tpl_*`)은 direct backend로 간다. 측정 재사용은 두 backend의 캐시가 v1.4.0 조건으로 처리한다.

## 지표
- **분모 집합**: 커널마다 그 커널에서 정상으로 끝난 모든 측정의 합집합이다. 채점할 때 있는 파일을 모두 읽는다: `hlsyn_sweep_results.json`, `transfer_e3_measurements.jsonl`(phase 1·2), `transfer_cross_measurements.jsonl`, 그리고 `nsga2_gate*_measurements.jsonl`(Gate 1, 이 gate, 뒤의 gate). 그래서 Gate 3·4가 측정을 더하면 `score`를 다시 돌린다. 모든 방법이 같은 분모를 쓴다.
- **HVR**: HV(방법이 지금까지 잰 점 + baseline) / HV(분모 집합 + baseline). 주 지표 참조점 (1.1, 1.1), 보조 지표 참조점 = 분모 집합의 목적별 최악값 × 1.1.
- 평가 수 20, 50, 100, 200에서의 주·보조 HVR과 최종 HVR(아직 그만큼 재지 않았으면 null).
- **캐시 도달 평가 수**: v1.4.0 HW 특징 캐시, 최근접 정렬, b=4 후보(발표된 `transfer_*.json`의 행)를 이 분모로 다시 채점한 HVR 이상이 처음 되는 평가 수. 0은 baseline만으로 이미 같다는 뜻이다. 끝까지 못 미치면 `not reached`.
- 실패 건수(상태별), 시드와 연산자 설정.
- 계열 평균: 계열마다 평균을 내고 그 평균을 다시 평균한다(`common/transfer.summarise`와 같은 방식). 전체, HLSyn, 템플릿 세 범위로 낸다.
- G-noise의 τ(`g3_noise_floor/results/noise.json`의 `tau_rel` = 0.01)보다 작은 HVR 차이는 `below_tau: true`로 표시한다. τ는 측정값의 상대 잡음이라 HVR 차이에 그대로 쓰는 것은 근사다.

## 건수 · 시간 · 디스크
캐시 적중 전 9,600건(NSGA-II 4,800 + 무작위 4,800). `plan`이 캐시 키로 센 값(2026-12-18): NSGA-II 0세대 480건 중 3건, 무작위 대조 4,800건 중 54건이 이미 캐시에 있고 두 방법이 겹치는 집합이 13건이라 처음 알 수 있는 batch의 합성은 5,211건이다. 1~9세대(최대 4,320건)는 앞 세대 결과가 나와야 정해진다. phaseorder의 IR 기반 재사용(`by_ir`)은 opt를 돌려야 알 수 있어 세지 않았다. 처리량 상수로 잡은 예상 시간은 약 15 h(24w)이고, 세대마다 가장 느린 조건(최대 3,600초)을 기다리므로 더 걸릴 수 있다. batch를 시작하기 전마다 캐시 적중을 뺀 건수와 예상 시간을 로그에 쓴다.

## 실행
```bash
./run_gate.sh n2 24                                   # plan → search → score → verify
python3 experiments/n2_set_search/run.py plan         # 합성 없이 건수와 캐시 적중만
python3 experiments/n2_set_search/run.py score        # 측정이 늘었을 때 다시 채점
python3 experiments/n2_set_search/verify.py           # 독립 검산
./run_gate.sh n2 4 --backend mock                     # Vitis 없이 흐름만 (수치는 가짜)
```
결과는 `$VITIS_RESULTS`(기본 `/root/vitis/results`)에 쓴다.

## 산출물
- `results/results.jsonl`: backend가 돌려준 측정(작업 id별).
- `results/individuals.jsonl`: 방법·커널·세대·자리별 개체(비트, 패스 목록, 작업 id, 새 평가 여부, 평가 번호, 상태, 순서 규칙 적용 여부).
- `results/search.json`: 연산자 설정, 시드, 세대별 중복 처리 횟수, 세대별 개체군, 무작위 대조의 중복 거절 수.
- `nsga2_gate2_measurements.jsonl`: 방법별 새 평가 한 줄씩(`t3_cross`의 측정 필드 + `method`, `generation`, `eval_index`, `bits`).
- `nsga2_gate2.json`: 커널별·방법별 수치, 계열 평균(`summary`), 캐시 도달 요약(`reach`), 원자료의 sha256.

## 검산
`verify.py`는 `common/`을 쓰지 않는다. 원자료에서 baseline, 분모 집합, 참조점을 다시 만들고, 분수 산술과 x 방향 띠로 나눈 HV(공통 코드의 sweep과 다른 구현)로 모든 HVR, 캐시 HVR, 도달 평가 수, 실패 건수, 계열 평균과 τ 표시를 다시 계산한다. 허용 오차는 1e-9다.

## 단서
- 이 gate는 기존 결과를 본 뒤에 설계했다. 대상 커널도 v1.4.0 결과로 골랐다.
- csynth만 잰 커널(HLSyn 13개 중 adi, correlation, covariance, trmm)의 latency는 실측이 아니라 최악 추정치다.
- 무작위 대조와 NSGA-II 초기 개체군은 같은 분포에서 다른 시드로 뽑는다. 시드가 하나라 탐색 간 변동은 재지 않는다.
