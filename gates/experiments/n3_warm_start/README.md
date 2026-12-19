# Gate 3 — 전이 캐시로 시작하는 NSGA-II (warm-start)

## 상태
- **이미 함**: 없음. 코드와 mock backend 테스트만 있다.
- **남은 것**: Gate 2가 끝난 뒤 24커널 × warm-start NSGA-II 200 평가를 Vitis HLS 2024.2로 재고, 채점과 검산을 돌린다.

## 질문
Gate 2와 같은 탐색에서 초기 개체군 20개 가운데 4개를 전이 캐시 후보로 바꾸면, 평가 수 20, 50, 100, 200에서 HVR이 얼마인가? 같은 분모로 다시 채점한 Gate 2의 cold-start NSGA-II, 무작위 대조와 비교하면 어떤가? v1.4.0 HW 특징 캐시 b=4의 HVR에는 몇 번째 평가에서 처음 도달하는가?

이 문서는 수치만 낸다. 합격선이나 다음 단계 판정은 두지 않는다(`nsga2.seed.yaml` v1.1.0).

## 대상과 Gate 2와 같은 것
대상 24커널(HLSyn 13, 템플릿 11), 37개 패스 집합 유전자(Σ_final 36 + `-instcombine`), `-O2` 순서와 `-jump-threading` 수리, 연산자(이항 토너먼트, 균등 교차, 비트당 1/37 변이, (μ+λ) 생존), 예산(개체 20 × 세대 10 = 커널당 200 평가), constrained-domination 실패 처리, 중복 집합 처리, HLSyn(phaseorder)과 템플릿(direct) 작업의 동시 실행, 24 worker, 조건당 3,600초, 이어서 실행, batch마다 건수·캐시 적중·예상 시간 출력이 모두 Gate 2와 같다. 코드는 복사하지 않고 `n2_set_search/run.py`를 불러 쓴다(`importlib`). 작업 묶음은 `group = "n3"`이지만 작업 id는 커널과 패스 목록만으로 정해지므로 Gate 2와 같은 집합이면 id도 같다.

## 초기 개체군
- **캐시 개체(최대 4개)**: Gate 1 규칙(`rule = "nsga"`)의 HW 특징 캐시(k=3, 최근접 정렬, `repeat = null`, 본 표 `rows`) 행의 `picks[:4]`. HLSyn 대상은 `nsga2_gate1_hlsyn_internal.json`, 템플릿 대상은 `nsga2_gate1_e3.json`을 쓴다(둘 다 대상 계열을 이미 뺐다). 조건 id의 패스 목록은 HLSyn이면 `hlsyn_sweep_results.json`의 `pass_seq`(id = `name|pass|…`), E3면 `transfer_e3_measurements.jsonl` phase 1의 `passes`에서 찾는다.
- **집합으로 바꾸는 기본 규칙**(`run.py convert_pick`, 결정적):
  1. 파이프라인 플래그(`-O1`/`-O2`/`-O3`/`-Os`/`-Oz`)는 저장소에 펼친 목록이 있으면 그 목록으로 바꾼다. 있는 것은 LLVM 7 `-O2`(89개, `common/o2list.py`)뿐이다. 펼친 목록이 없는 플래그가 든 후보는 통째로 뺀다.
  2. 37개 밖의 패스(`-inline`, `-loop-unroll`, `-loop-instsimplify`, `-O2` 목록의 20개 등)는 뺀다. 순서와 반복은 사라지고, 잴 때는 Gate 2의 기준 순서와 수리를 거친다.
  3. 남은 패스가 없으면 후보를 뺀다. 앞 후보와 같은 집합이 되면 뒤 후보를 뺀다.
- **나머지 자리**: Gate 2의 같은 커널 NSGA-II 초기 개체군(난수열 `20260930|n2|nsga2|<커널>`, Gate 2와 같은 호출)을 앞에서부터 쓰고, 캐시 개체와 같은 집합은 건너뛴다. 캐시 개체가 c개면 0세대는 캐시 c개(0~c-1번 자리, 평가 번호 1~c) + Gate 2 초기 개체 앞 20−c개다. 그래서 0세대는 Gate 2와 캐시 자리만 다르다. 이후 모든 난수(토너먼트, 교차, 변이, 대체 뽑기)는 따로 둔 난수열 `20260930|n3|nsga2|<커널>`에서 뽑는다.
- 후보마다 처리 결과(넣음, 뺀 이유, 뺀 패스, 펼친 플래그, 남은 패스 수, 비트, Gate 2 초기 개체와 같은지)와 커널별 캐시 개체 수를 `search.json`의 `warm_start`와 결과 JSON의 `kernels.<k>.warm_start`에 남긴다. `run.py convert`가 같은 내용을 출력한다.
- 실제 24커널(2026-12-18, Gate 1 결과 기준): 후보 96개 가운데 86개를 넣었다. 뺀 후보는 `-O1`·`-O3` 후보 6개(템플릿)와 앞 후보와 같은 집합이 된 4개(모두 HLSyn: `adi`·`aes`·`correlation`에서는 `-inline`을 빼면 `pair|-inline|X`가 `solo|X`와 같아지고, `nw`에서는 같은 10개 패스의 두 순열 `shuffle2`·`shuffle3`이 같은 집합이 된다)이고, 비어서 뺀 후보는 없다. 캐시 개체가 4개인 커널 15개, 3개 8개, 2개 1개(`tpl_gemv_u32_S`). 넣은 후보 86개 가운데 51개는 패스 일부를 뺐고(`-inline` 36회, `-loop-unroll` 29회, `-loop-instsimplify` 18회, 뺀 후보 포함), 7개는 `-O2` 또는 `O2-expanded` 조건을 37개 안의 33개 패스 집합으로 바꾼 것이다(초기 분포의 크기 1~12보다 크다). Gate 2 초기 개체와 같은 캐시 개체는 없다.

## 지표
Gate 2와 같다. 분모 집합은 커널마다 정상으로 끝난 모든 측정(`hlsyn_sweep_results.json`, `transfer_e3_measurements.jsonl`, `transfer_cross_measurements.jsonl`, `nsga2_gate*_measurements.jsonl`)의 합집합이며 모든 방법에 같다. 주 지표 참조점 (1.1, 1.1), 보조 지표 참조점 = 분모 집합의 목적별 최악값 × 1.1. 평가 수 20, 50, 100, 200과 최종의 HVR, v1.4.0 HW 특징 캐시(최근접, b=4) HVR에 처음 도달한 평가 수, 상태별 실패 건수, 계열 평균(전체, HLSyn, 템플릿)을 낸다.

- **비교 대상**: `nsga2_gate2_measurements.jsonl`의 `nsga2`(cold)와 `random`을 이 분모로 다시 채점한다. 파일이 없으면 warm-start만 채점하고 결과 JSON에 `gate2_present: false`와 그 사유를 적는다.
- **τ 표시**: G-noise의 `tau_rel`(0.01)보다 작은 HVR 차이(warm−cold, warm−random, cold−random, 각 방법−캐시)를 `below_tau: true`로 표시한다. τ는 측정값의 상대 잡음이라 HVR 차이에 쓰는 것은 근사다.
- Gate 3 측정이 분모에 더해지므로 Gate 2의 `nsga2_gate2.json`은 `n2_set_search/run.py score`로 다시 채점해야 Gate 2의 `verify.py`가 통과한다.

## 건수 · 시간
캐시 적중 전 4,800건(24 × 200). `plan`이 캐시 키로 센 값(2026-12-18 16:31, Gate 2 0세대가 도는 중): 0세대 480건 중 135건이 이미 backend 캐시에 있었다(캐시 개체 86건 중 38건, 모두 HLSyn의 solo/pair 조건과 같은 패스 목록; Gate 2 초기 개체 394건 중 99건). Gate 2 0세대가 끝나면 Gate 2 초기 개체 394건은 모두 Gate 2가 잰 것이라, 시간 초과(어느 backend도 캐시하지 않음)를 빼면 캐시로 돌아온다. 그때 0세대의 새 합성은 캐시 개체 가운데 캐시에 없는 48건 + Gate 2에서 시간 초과였던 Gate 2 초기 개체 수다. 1~9세대(최대 4,320건)는 앞 세대 결과가 나와야 정해지며, Gate 2의 cold 탐색과 겹치는 집합은 캐시로 돌아온다. phaseorder의 IR 기반 재사용(`by_ir`)은 세지 않았다. 처리량 상수로 잡은 예상 시간은 캐시 적중 전 최대 약 7.6 h(24w)이다.

## 실행
```bash
./run_gate.sh n3 24                                   # convert → plan → search → score → verify
python3 experiments/n3_warm_start/run.py convert      # 후보 → 집합 변환 기록만
python3 experiments/n3_warm_start/run.py plan --n2-work experiments/n2_set_search   # 합성 없이 건수, 캐시 적중, Gate 2 시간 초과 수
python3 experiments/n3_warm_start/run.py score        # 측정이 늘었을 때 다시 채점
python3 experiments/n3_warm_start/verify.py           # 독립 검산
python3 experiments/n3_warm_start/report.py           # NSGA2_REPORT.md의 Gate 3 절만 다시 씀
./run_gate.sh n3 4 --backend mock                     # Vitis 없이 흐름만 (수치는 가짜, 임시 디렉터리에만 씀)
```
결과는 `$VITIS_RESULTS`(기본 `/root/vitis/results`)에 쓴다. Gate 2의 작업 디렉터리는 `plan --n2-work`에서 읽기만 한다.

## 산출물
- `results/results.jsonl`: backend가 돌려준 측정(작업 id별).
- `results/individuals.jsonl`: 세대·자리별 개체(비트, 패스 목록, 작업 id, 새 평가 여부, 평가 번호, 상태, 순서 규칙 적용 여부, `origin` = `cache:<조건 id>` / `gate2_init:<Gate 2 초기 개체 번호>` / `offspring`).
- `results/search.json`: 연산자 설정, 시드와 난수열, 변환 기록(`warm_start`, `conversion_counts`), 세대별 중복 처리 횟수, 세대별 개체군.
- `nsga2_gate3_measurements.jsonl`: 새 평가 한 줄씩(Gate 2와 같은 필드, `method = "warm"`, 그리고 `origin`).
- `nsga2_gate3.json`: 커널별·방법별 수치, 변환 기록, 계열 평균(`summary`), 캐시 도달 요약(`reach`), 원자료의 sha256.

## 검산
`verify.py`는 `common/`과 Gate 2 코드를 쓰지 않는다. 원자료에서 baseline, 분모 집합, 참조점을 다시 만들고, 분수 산술과 x 방향 띠로 나눈 HV로 세 방법의 모든 HVR, 캐시 HVR, 도달 평가 수, 실패 건수, 계열 평균과 τ 표시를 다시 계산한다(허용 오차 1e-9). 기록된 후보가 Gate 1 결과의 후보와 같은지, 넣은 캐시 개체가 warm-start의 평가 번호 1~c인지도 확인한다.

## 단서
- 이 gate는 기존 결과를 본 뒤에 설계했다. 시드가 하나라 탐색 간 변동은 재지 않는다.
- 캐시 개체는 원래 조건을 37개 패스 집합으로 줄인 것이라 원래 조건과 같은 조건이 아니다. 변환 규칙은 기본값이며 사용자가 받아들일지 정한다.
- csynth만 잰 커널(adi, correlation, covariance, trmm)의 latency는 실측이 아니라 최악 추정치다.
