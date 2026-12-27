# hw-rapo

[English](README.md) | **한국어**

LLVM 패스의 순서와 선택이 Vitis HLS가 만드는 하드웨어를 바꾸는지, 그리고 처음 보는 커널에 어떤 패스를 다시 쓸지 커널 특징으로 알 수 있는지를 묻는 저장소입니다. 지금까지 나온 답마다 코드, 측정 원자료, 검증 방법을 함께 두었습니다. 이 README는 **그 답을 재현하는 방법**을 안내합니다.

| | 질문 | 지금까지의 답 | 근거 |
|---|---|---|---|
| Q1 | 순서만 바꿔도 하드웨어가 달라지는가? | 일부 커널에서 그렇다 | 2커널, 모든 쌍과 길이 3 순서 |
| Q2 | 그 차이가 Vitis 백엔드를 지나도 남는가? | 일부만 남는다. 서로 다른 IR 48개가 결과 19개로 줄었다 | 8커널, 섞은 순서 6개 |
| Q3 | 어떤 패스를 쓰는지보다 순서가 더 중요한가? | 아니다. 패스 선택이 더 중요하다 | 8 + 32커널 |
| Q4 | 모든 커널에 맞는 패스 목록이 있는가? | latency에서는 없다 | 32커널, 130조건 |
| Q5 | 커널 특징으로 처음 보는 커널에 쓸모 있는 패스 캐시를 고를 수 있는가? | 분명하지 않다. 세 설정 모두 섞은 특징의 평균보다는 높았지만, HLSyn 안에서는 섞은 특징이 더 높은 경우가 있었고, 템플릿에서의 이득은 한 커널에서 나왔으며, 템플릿에서 HLSyn으로 옮기면 b = 2, 4에서 무작위 선택이 더 높았다 | HLSyn, 템플릿, 템플릿 → HLSyn. 탐색적 분석 |
| Q6 | 커널마다 탐색하면 옮겨 온 캐시보다 나은가? | HLSyn에서는 그렇고 템플릿에서는 아니다. NSGA-II가 같은 예산의 무작위 집합보다 나은지는 한 커널에 달렸다 | 24커널, 커널당 평가 200회, 시드 1개. 탐색적 분석 |
| Q2 · 3차 | csynth 면적 차이가 Vivado 구현 뒤에도 남는가? | 대체로 남는다. csynth 면적이 다른 점 쌍 26개 중 21개는 부호가 유지되고 4개는 뒤집혔으며 1개는 동점이다. 모든 점에서 두 번의 구현 결과가 같았다 | 27점, 9커널. 탐색적 분석 |
| Q3 · 3차 | Gate 2 전면 집합의 순서를 섞으면 결과가 바뀌는가? | 42개 집합 중 17개에서 바뀐다(HLSyn 24개 중 13개, 템플릿 18개 중 4개) | 집합마다 5번 섞음, 210회. 탐색적 분석 |
| Q3 · 3차 | 루프에 pragma를 넣어도 패스 효과가 남는가? | 이득을 보는 커널이 줄어든다. 어떤 조건이 baseline latency보다 낮은 커널이 L−1(자동 파이프라인 끔)에서 19개 중 18개, L1(PIPELINE)에서 19개 중 7개, L2(PIPELINE + ARRAY_PARTITION)에서 17개 중 6개다 | 파일럿, 21커널 × 3 level × 29조건. 탐색적 분석 |
| Q5 · 3차 | 장치에 들어가는 점만 세어도 Q5 점수가 유지되는가? | 낮아진다. HLSyn 내부에서 baseline 0.721 → 0.686, HW 특징(최근접, b = 1) 0.824 → 0.804. `hlsyn-aes`와 `hlsyn-md`에는 들어가는 점이 없다 | 다시 채점만 함. 탐색적 분석 |
| Q6 · 3차 | NSGA-II와 무작위의 비교가 시드에 따라 달라지는가? | 장치 제약에서 평가 200회의 HLSyn HVR은 0.989 대 0.975다. 시드 5개에서 첫 시드의 (NSGA-II − 무작위) 부호가 stencil-2d에서는 2개, stencil-3d에서는 5개 시드에서 같다 | 2커널 × 시드 5개 × 평가 200회. 탐색적 분석 |
| Q6 · 3차 | 유전자 밖의 패스가 템플릿의 -O2 차이를 설명하는가? | 4커널 모두 그렇다. 펼친 -O2 패스 목록이 커널마다 -O2 점에 닿는다 | 4커널, 커널당 집합 22개. 탐색적 분석 |

같은 서버에서 반복 측정한 값은 모두 같았습니다(120건, 잡음 없음). 3차에서 Vivado 구현, 탐색 시드, pragma 파일럿을 확인했고(3차 표시 행), 축소 pragma 측정이 다음입니다. [진행 상황](#진행-상황)을 보세요.

## 1. 재현 방법

세 단계가 있습니다. A부터 해 보세요.

### A. 원자료에서 모든 수치 다시 계산하기 (Vitis 불필요, 약 20초)

Python 3.10 이상만 있으면 되고, 설치할 패키지는 없습니다.

```bash
git clone https://github.com/kevinlim17/hw-rapo.git && cd hw-rapo
python3 reproduce.py
```

2절의 Q1~Q5(HLSyn 내부) 수치를 `results/*.json`에서 다시 계산해 한 줄마다 `ok` 또는 `MISMATCH`를 출력합니다. Q5는 실험 코드를 전혀 쓰지 않는 별도 검산기도 돌립니다. 점수 115,200개와 캐시의 제안 목록을 정확 산술로 다시 만들고, 대상과 같은 계열의 커널이 학습에 쓰이지 않았는지 확인합니다.

템플릿 전이, 교차 전이, NSGA-II gate의 결과에는 각각 검산기가 있습니다. 이 검산기들도 채점 코드를 쓰지 않습니다. 결과 파일에 원자료의 절대 경로가 적혀 있으므로 저장소가 `/root/vitis`에 있어야 합니다.

```bash
cd /root/vitis/gates
python3 experiments/acceptance/check.py --skip-slow       # transfer.seed.yaml의 완료 조건 8개
for v in t2_e3 t3_cross n1_cache_select n2_set_search n3_warm_start n4_objectives; do
  python3 experiments/$v/verify.py                        # 각각 10초 이내
done
```

2026-12-22에 완료 조건 8개가 모두 만족되었고, 검산기도 모두 종료 코드 0으로 끝났습니다(최대 오차 6e-15).

### B. 핵심 조건 10개 다시 합성하기 (Vitis 필요, 10 worker로 약 3분)

```bash
python3 reproduce.py --vitis 10
```

캐시를 쓰지 않으므로 모두 새로 합성하고 RTL 시뮬레이션합니다. latency, LUT, FF, DSP, BRAM을 저장된 값과 비교하며, 정확히 일치해야 합니다. 2026-12-18에 원래 서버에서 10개가 모두 일치했습니다. 빈 캐시에서 다시 잰 `experiment_order.py`의 72건도 모두 일치했습니다. 2026-12-21에는 Vitis를 별도 worker 컨테이너로 옮긴 뒤(아래) 10개가 다시 모두 일치했습니다. 다른 컴퓨터에서는 해 보지 않았습니다.

Vitis를 실행하는 방법은 두 가지입니다.

- **로컬**(기본값): 같은 컨테이너에 Vitis가 있습니다. `/root/Xilinx/Vitis/2024.2`에 없으면 `PHASEORDER_VITIS`에 설치 경로를 지정하세요.
- **worker 컨테이너**: 네트워크가 없는 컨테이너에서 Vitis를 실행하고, 작업은 공유 디렉터리로 주고받습니다. 합성하는 모든 셸에서 `VITIS_EXEC=queue`를 지정하고 Host에서 worker를 띄우세요. `python3 container/vitis_exec.py status`로 worker가 떠 있는지 볼 수 있습니다. 설정, 자원 상한, 검증 결과는 [container/README.md](container/README.md)에 있습니다. 원래 서버는 2026-12-21부터 이 방식을 씁니다.

### C. 전체 측정 반복하기

실험 스크립트는 **`results/*.json`을 덮어쓰고**, HLSyn 스크립트는 이미 저장된 실행을 건너뜁니다. 별도로 clone한 곳에서 기존 파일을 먼저 옮겨 두세요.

```bash
mkdir -p old && cp results/*_results.json old/
rm results/hlsyn_baseline_results.json results/hlsyn_sweep_results.json
cd code/phaseorder

python3 experiment_order.py 24            # Q1, Q2: 72건. 다른 스크립트가 이 결과의 패스 목록을 읽으므로 먼저 실행
python3 experiment_causes.py              # 결과가 달라지는 원인: 56건
python3 experiment_pairs.py solo          # Q3: 212건
python3 experiment_pairs.py pairs -inline # Q1: 220건
python3 experiment_pairs.py triples       # Q1, Q3: 240건
python3 experiment_hlsyn.py baseline 24   # Q3, Q4: 33건. 커널별 측정 방식을 정함
python3 experiment_hlsyn.py sweep 24      # Q3, Q4, Q5: 4,160건. 중단 후 다시 실행 가능
python3 hlsyn_metrics.py                  # 커널별 지표

cd ../..
for n in order cause solo pair triple hlsyn_sweep; do
  python3 reproduce.py --compare old/${n}_results.json results/${n}_results.json
done
```

| 단계 | 원래 서버에서 걸린 시간 |
|---|---|
| order | 14분 (24 worker, 빈 캐시에서 시작) |
| solo / pairs / triples | 2.6 / 5 / 8.5분 (24 worker, 일부는 이전 결과 재사용) |
| HLSyn sweep | 8.3시간 (24 worker, 4,160건 중 2,583건은 IR이 같은 결과를 재사용) |

**Q5**는 새로 합성하지 않습니다. 다만 특징을 뽑을 때 Vitis에 포함된 clang이 필요하고, 기본 경로가 `/root/vitis`입니다.

```bash
git clone https://github.com/kevinlim17/hw-rapo.git /root/vitis
bash /root/vitis/gates/experiments/t1_hlsyn_internal/run.sh       # 약 1분: 평가, 검산, 보고서 생성
cd /root/vitis/gates && python3 -m unittest discover -s tests     # 테스트 75개, 약 1분, 합성 없음. worker를 쓰면 VITIS_EXEC=queue 지정
```

템플릿 전이와 교차 전이(Q5), NSGA-II gate(Q6)는 다시 합성합니다. 아래 스크립트는 모두 중단했다가 다시 실행할 수 있고, 끝난 작업은 건너뛰며, 결과를 `/root/vitis/results`에 씁니다. 전이 단계의 순서와 명령은 [gates/HANDOFF.md](gates/HANDOFF.md)에 있습니다.

| 단계 | 명령 (`/root/vitis/gates`에서) | 새 실행 |
|---|---|---|
| 선행 gate G0, G-noise, G-proxy | `./run_gate.sh g0 24`, `g3 24`, `g2 24` | 354, 120, 640건 |
| 템플릿 사이의 전이 (E3) | `./run_gate.sh e3 24` 다음 `experiments/t2_e3/run.sh` | 2,386건 |
| 템플릿 → HLSyn | `experiments/t3_cross/run.sh 24` | 565건 |
| NSGA-II Gate 1~4 | `experiments/n1_cache_select/run.sh 24` 다음 `n2_set_search`, `n3_warm_start`, `n4_objectives` | Gate 2 평가 9,600회, Gate 3 4,800회, Gate 4 600회 |

## 2. 질문별 검증 방법과 결과

"순서"는 같은 패스를 다른 차례로 쓰는 것이고, "선택"은 다른 패스를 쓰는 것입니다.

### Q1. 일부 커널에서는 순서만으로 하드웨어가 달라진다

- **검증:** `adpcm`과 `dfadd`에서 패스 11개의 55개 쌍을 A→B와 B→A로 모두 쟀습니다. 효과가 있는 패스 6개에서 3개를 고르는 20개 조합도 순서 6가지를 모두 쟀습니다. 같은 조합의 순서끼리 결과가 다르면 순서의 효과입니다.
- **결과:**

| 커널 | 예 | 사이클 | 순서에 민감한 쌍 | 순서에 민감한 3개 조합 |
|---|---|---|---|---|
| adpcm | `-jump-threading -simplifycfg` / 뒤집은 순서 | 3382 / 3683 | 55개 중 3개 | 20개 중 10개 |
| dfadd | `-gvn -simplifycfg` / 뒤집은 순서 | 510 / 554 | 55개 중 5개 | 20개 중 14개 |

### Q2. Vitis 백엔드가 차이의 일부를 없앤다

- **검증:** 같은 패스 10개를 무작위로 섞은 순서 6개를 8커널에 적용하고, `opt` 직후의 서로 다른 IR, 백엔드를 지난 뒤의 서로 다른 IR, 서로 다른 결과의 수를 셌습니다.
- **결과:** 48 → 27 → 19로 줄었습니다. 백엔드 뒤의 IR이 같으면 수치도 항상 같았습니다.

### Q3. 순서보다 패스 선택이 더 중요하다

- **검증:** 단독 패스를 2개, 3개짜리 순서와 비교했습니다. 이어서 HLSyn 32커널에서 쌍을 뒤집었을 때 latency, LUT, FF 중 하나라도 기준값의 1% 이상 달라지는 경우를 셌습니다.
- **결과:**
  - `-inline` 하나로 `dfadd`가 554에서 239사이클로 줄었습니다.
  - 패스 3개의 최소 사이클은 2개일 때와 같았습니다. `adpcm`은 3381, `dfadd`는 239입니다.
  - HLSyn에서 판정할 수 있는 쌍 1,750개 중 순서에 따라 1% 이상 달라진 것은 25개(1.4%)입니다.

### Q4. 모든 커널의 latency를 함께 줄이는 패스 목록은 없었다

- **검증:** 130개 조건마다 32커널의 latency / 기준값을 기하평균했습니다. 모든 커널에 같은 조건을 쓸 때의 최선과 커널마다 고를 때의 최선을 비교했습니다. 실패한 실행은 1로 셌습니다.
- **결과:** 같은 조건을 쓰면 최선이 1.000으로 이득이 없고, 커널마다 고르면 0.956입니다. latency가 1% 이상 줄어든 커널은 32개 중 7개입니다. `-loop-rotate` 하나의 latency 변화는 `gemm-blocked`에서 −59%, `heat-3d`에서 +83%입니다(`heat-3d`는 추정치).

### Q5. 커널 특징이 섞은 특징보다 분명히 낫지는 않았다

- **검증:** 대상 커널의 계열을 통째로 빼고, 나머지 커널에서 좋았던 패스 목록으로 캐시를 만듭니다. 거기서 b = 1, 2, 4개를 제안하고 이미 잰 값으로 채점합니다. **대조 실행**은 커널마다 다른 커널의 특징 벡터를 주고 나머지는 똑같이 합니다. 특징에 쓸모 있는 정보가 있다면 실제 특징이 대조 실행보다 높아야 합니다.
- **점수:** HVR. 제안한 후보와 baseline이 덮는 넓이(hypervolume)를, 잰 조건 130개 전체가 덮는 넓이로 나눈 값입니다. 1이면 잰 조건 중 최선의 이득을 모두 회복한 것입니다.
- **결과:** 개선 여지가 있는 13커널의 계열 평균이며, 괄호는 반복 실행의 최소~최대입니다.

| 방법 | b = 1 | b = 2 | b = 4 |
|---|---|---|---|
| 기본 Vitis (baseline) | 0.721 | 0.721 | 0.721 |
| 무작위 선택 (200회) | 0.778 (0.721~0.901) | 0.826 (0.731~0.957) | 0.886 (0.778~0.977) |
| 특징 없는 공통 캐시 | 0.726 | 0.858 | 0.879 |
| HW 특징 캐시, 최근접 정렬 | 0.824 | 0.837 | 0.841 |
| 대조: 섞은 HW 특징 (30회) | 0.784 (0.730~0.869) | 0.807 (0.743~0.882) | 0.816 (0.743~0.888) |

32커널 전체 평균에서는 b = 1, 2, 4일 때 대조 실행 30회 중 8, 10, 11회가 HW 특징 캐시와 같거나 더 높았습니다. 결과가 같은 조건을 하나로 합치면 b = 4에서 HW 특징 캐시가 0.906으로 오르지만, 대조 실행도 0.890으로 함께 오릅니다.

같은 검증을 새로 합성해 두 설정에서 더 했습니다. 하나는 8계열 템플릿 32커널 사이의 전이(E3, 2,386건. 개선 여지가 있는 커널은 4계열 11개)이고, 다른 하나는 템플릿에서 HLSyn으로의 전이(새 실행 565건. 캐시는 템플릿으로 만들고 대상은 HLSyn 커널)입니다. 개선 여지가 있는 커널의 계열 평균입니다.

| 설정 | 방법 | b = 1 | b = 4 |
|---|---|---|---|
| 템플릿 (E3) | 무작위 선택 | 0.756 (0.721~0.877) | 0.826 (0.734~0.992) |
| | 특징 없는 공통 캐시 | 0.908 | 0.911 |
| | HW 특징 캐시, 최근접 정렬 | 0.965 | 0.968 |
| | 대조: 섞은 HW 특징 | 0.863 (0.724~0.919) | 0.884 (0.725~0.968) |
| 템플릿 → HLSyn | 무작위 선택 | 0.818 (0.785~0.855) | 0.949 (0.941~0.964) |
| | 특징 없는 공통 캐시 | 0.806 | 0.806 |
| | HW 특징 캐시, 최근접 정렬 | 0.822 | 0.829 |
| | 대조: 섞은 HW 특징 | 0.772 (0.752~0.806) | 0.788 (0.753~0.829) |

- 템플릿 안에서는 HW 특징 캐시가 가장 높지만, 공통 캐시와의 차이는 한 커널(`tpl_gemv_u32_S`)에서만 나옵니다.
- 템플릿에서 HLSyn으로 옮기면 캐시가 대부분 조건 하나만 제안하므로 b = 2, 4에서 무작위 선택이 더 높습니다.

이 분석은 **탐색적**입니다. HLSyn 측정값을 본 뒤에 설계했기 때문입니다. 합격선은 두지 않았습니다. 모든 방법, 두 정렬 규칙, 계열별 값, 순서를 저장한 캐시와 집합만 저장한 캐시의 비교, 두 번째 참조점의 결과는 [TRANSFER_REPORT.md](results/TRANSFER_REPORT.md)에 있습니다.

### Q6. 커널별 탐색은 HLSyn에서는 캐시보다 낫고 템플릿에서는 아니다

- **검증:** 개선 여지가 있는 24커널(HLSyn 13, 템플릿 11)에서 커널마다 평가 200회로 패스 집합을 찾고, HW 특징 캐시(b = 4) 및 무작위 집합 200개와 비교합니다.
  - 유전자는 패스 37개 각각을 넣는지 여부입니다. 36개는 기준 8커널에서 모두 정상으로 끝났고, `-instcombine`은 `sha`에서 csynth가 실패하지만 더했습니다. 순서는 `-O2`를 따릅니다.
  - 탐색은 개체 20, 세대 10의 NSGA-II입니다. 무작위로 시작하거나(cold) 캐시의 제안으로 시작합니다(warm).
  - 점수는 그 커널에서 잰 모든 측정에 대한 HVR입니다.
- **결과:** 평가 200회 뒤의 계열 평균입니다.

| 커널 | 캐시, b = 4 | 무작위 집합 | NSGA-II, cold | NSGA-II, warm |
|---|---|---|---|---|
| HLSyn (13) | 0.770 | 0.978 | 0.934 | 0.934 |
| 템플릿 (11) | 0.968 | 0.935 | 0.935 | 0.935 |

- 두 줄 모두 한 커널이 결과를 가릅니다.
  - HLSyn에서 무작위 집합이 앞서는 것은 `hlsyn-aes` 때문입니다(무작위 0.997, NSGA-II 0.549). 이 커널을 빼면 NSGA-II가 0.989 대 0.975로 앞섭니다.
  - 템플릿에서 캐시가 앞서는 것은 `tpl_gemv_u32_S` 때문입니다. 캐시는 여기서 `-O2`/`-O3`를 제안하는데, 37개 패스 유전자로는 이를 표현할 수 없습니다.
- warm start는 처음 평가에서만 차이를 냈고(평가 20회 뒤 HLSyn 0.916 대 0.911) 최종 결과는 바꾸지 않았습니다.
- 면적을 LUT, FF, DSP, BRAM과 latency로 나눈 5목적 탐색은 파일럿 3커널에서 2목적 탐색과 같은 결과(0.984)를 냈습니다.

시드는 하나만 썼고, gate와 대상 커널 모두 전이 결과를 본 뒤에 정했습니다. 자세한 내용은 [NSGA2_REPORT.md](results/NSGA2_REPORT.md), 설계는 [nsga2.seed.yaml](results/nsga2.seed.yaml)에 있습니다.

### 3차. 장치 용량, 구현, 시드, 유전자, 순서, pragma (탐색적)

3차에서는 위 답을 탐색적 실험 6개로 다시 확인했습니다. 합격선 없이 수치만 냅니다. 계획은
[round3.seed.yaml](results/round3.seed.yaml), 모든 표는 [ROUND3_REPORT.md](results/ROUND3_REPORT.md)에 있습니다.

- **C3, 장치 용량:** 모든 자원이 Artix-7 부품에 들어가는 점만 셉니다. 점수는 조금 낮아지고(HLSyn 내부, HW 특징 b = 1:
  0.824 → 0.804), 들어가는 점이 없는 `hlsyn-aes`와 `hlsyn-md`는 표에서 빠집니다.
- **C4, Vivado 구현:** csynth 면적 차이 26개 중 21개는 구현 뒤에도 부호가 유지되고 4개는 뒤집혔으며 1개는 동점입니다.
- **C2, 시드:** 평가 200회의 (NSGA-II − 무작위) 부호가 stencil-2d에서는 시드 5개 중 2개, stencil-3d에서는 5개 모두에서 같습니다.
- **C1, 유전자 탐침:** 유전자 탐색이 -O2에 못 미친 템플릿 4커널 모두에서 펼친 -O2 패스 목록이 -O2 점에 닿습니다.
- **N2, 순서:** 순서를 섞으면 Gate 2 전면 집합 42개 중 17개의 결과가 바뀝니다.
- **pragma 파일럿:** 21커널을 pragma level 3개에서 쟀습니다(1,827회). 전체 측정(19,008회)은 worker 24개로 약 91시간, 디스크
  21.9 GB가 들 것으로 추정합니다. 다음은 HLSyn L2를 뺀 축소 집합(14,848회, 지금 디스크로 약 37시간)이며 별도 작업으로
  합니다.

## 3. 실험 환경

| 항목 | 값 |
|---|---|
| HLS 도구 | Vitis HLS 2024.2, `vitis-run --mode hls`로 실행 |
| `opt` | Vitis에 포함된 LLVM 7.0.0svn (`lnx64/tools/clang-3.9-csynth/bin/opt`), SHA-256 앞부분 `d797b76377acc1d7352f87e8` |
| 패스 표기 | legacy pass manager (`-passes=gvn`이 아니라 `-gvn`) |
| FPGA와 클럭 | Arty A7-100, `xc7a100tcsg324-1`, 10 ns |
| 면적 계산에 쓴 용량 | LUT 63,400, FF 126,800, DSP 240, BRAM_18K 270 |
| OS | Docker 컨테이너의 Ubuntu 22.04.5 (호스트 커널 5.4). 2026-12-21부터 Vitis는 두 번째 컨테이너(worker)에서 실행 |
| 서버 | Xeon Gold 6240R, 논리 코어 96개, RAM 251 GB |
| Python | 3.14.6. 코드는 3.10 이상을 대상으로 하며 표준 라이브러리만 사용 |

- 디바이스는 Artix-7만 설치하면 됩니다. 원래 서버에는 디스크에 맞춰 일부를 지운 축소판이 설치되어 있습니다. 일반 설치에서도 같을 것으로 보지만 확인하지는 않았습니다.
- Vitis에 포함된 `opt`와 `clang`은 `LD_LIBRARY_PATH=<Vitis>/lib/lnx64.o`가 있어야 실행됩니다. 이 저장소의 도구는 알아서 설정합니다.
- 디스크 여유가 3 GB 미만이면 새 실행을 시작하지 않습니다. 실행 한 건은 로그 약 0.1 MB를 남기고 프로젝트는 지웁니다.

## 4. 실험 조건

### 한 번의 측정 과정

```
C 소스 → Vitis 프런트엔드 → IR → [지정한 패스로 opt] → Vitis 백엔드 → RTL → co-simulation
                                   ↑ 공식 hook ::LLVM_CUSTOM_CMD
```

바꿀 수 있는 것은 hook 위치의 패스뿐입니다. 그 뒤의 Vitis 자체 최적화는 고정되어 있습니다. 빈 목록은 보통의 Vitis 흐름입니다. 8커널에서 hook을 아예 쓰지 않은 실행과 수치와 백엔드 IR이 모두 같았습니다.

### 측정값

| 값 | 정의 |
|---|---|
| LUT, FF, DSP, BRAM | csynth 추정치. Vivado 합성 뒤의 값이 아님 |
| latency | RTL co-simulation의 최대 사이클. HLSyn 7커널은 csynth의 최악 추정치 |
| 면적 | LUT/63400 + FF/126800 + DSP/240 + BRAM/270 |
| 정확성 | 같은 소스를 x86에서 실행한 결과와 co-simulation이 일치해야 함 (CHStone은 소스에 든 기대값) |
| 제한 시간 | 실행당 1,800초. HLSyn 본 측정은 3,600초 |

- csynth만 잰 7커널은 adi, correlation, covariance, heat-3d, jacobi-2d, seidel-2d, trmm입니다. 기준 실행이 1,800초를 넘었습니다. 한 커널 안에서 추정치와 시뮬레이션 값을 섞지 않습니다.
- 실패한 실행은 기록만 하고 측정값으로 쓰지 않습니다. HLSyn 본 측정 4,160건 중 31건이 실패했습니다. 시간 초과 29건(symm-opt 28건), `opt` 실패 1건, csynth 실패 1건이며 co-simulation 불일치는 없었습니다.
- 커널 파일, 패스 목록, Vitis 버전, `opt` 바이너리, 디바이스, 클럭, co-simulation 여부가 모두 같거나 `opt`가 똑같은 IR을 낸 경우에만 이전 결과를 재사용합니다.

### 커널

| 묶음 | 커널 | 크기 | 쓰인 질문 |
|---|---|---|---|
| PolyBench/C | gemm, k2mm, atax, bicg, mvt | float, N = 16 | Q2 |
| CHStone | adpcm, dfadd, sha | 원본 | Q1, Q2, Q3 (Q1과 Q3은 adpcm, dfadd) |
| HLSyn | 13계열 32커널 | 원본 크기와 자료형 | Q3, Q4, Q5 |

모든 커널에 HLS pragma가 없고, 입력은 한 세트로 고정했습니다. HLSyn의 `symm`은 기준 합성이 1,800초 안에 끝나지 않아 뺐습니다.

### 패스 조건

| 이름 | 패스 |
|---|---|
| 기본 10개 | `-sroa -instcombine -simplifycfg -licm -gvn -loop-rotate -indvars -loop-unroll -reassociate -jump-threading` |
| 11개 | 위의 10개와 `-inline` |
| 길이 3에 쓴 6개 | `-inline -jump-threading -simplifycfg -gvn -instcombine -loop-rotate` |
| `shuffle0`~`shuffle5` | 기본 10개를 `random.Random(i)`로 섞은 순서, i = 0~5 |
| `O2-expanded` | `opt -O2`를 패스 89개의 한 줄 목록으로 펼친 것. 중첩 구조가 사라져 `-O2`와 똑같지는 않음 |
| HLSyn 130조건 | baseline, hook 없음, 섞은 순서 6개, O2-expanded, 단독 패스 11개, 순서 있는 쌍 110개 |

### 전이 실험 설정 (Q5)

| 항목 | 설정 |
|---|---|
| 제외 단위 | 계열: matmul, matvec, stencil, cov, doitgen, spmv, syrk, trmm, adi, aes, md, nw, symm-opt |
| 특징 | 패스를 적용하기 전의 `-O0` IR에서 추출. HW 특징은 연산 비율, 루프 수와 깊이, 크기, 배열 수, 비트폭 |
| 다른 특징 집합 | 비트폭을 뺀 HW 특징, IR opcode 비율, 제어 흐름 구조 요약 |
| 캐시 | k-means, k = 3 (공통 캐시는 k = 1). 군집 평균 (면적, latency) / 기준값이 파레토 최적인 조건 |
| 정렬 | 면적비 + latency비의 오름차순. 가장 가까운 학습 커널의 값(최근접) 또는 군집 평균(평균)을 사용 |
| 후보 | 128개 조건. baseline과 hook 없음은 제외 |
| 참조점 | 기준값의 (1.1, 1.1)배. 보조로 측정값 중 최악값의 1.1배 |
| 개선 여지 | baseline의 HVR이 0.999 이하 (32커널 중 13개) |
| 평균 | 계열 안에서 커널 평균을 낸 뒤 계열끼리 평균 |
| 시드 | 섞기와 무작위 선택은 20260930, k-means는 1 |
| 실패한 실행 | 학습 평균에서는 1(변화 없음), 대상 커널에서는 이득 없음 |

정확한 규칙은 [transfer.seed.yaml](results/transfer.seed.yaml)과 [transfer.py](gates/common/transfer.py)에 있습니다.

## 5. 한계

- 면적은 csynth 추정치입니다. Vivado 합성 뒤에도 차이가 남는지는 모릅니다.
- 길이 3은 두 커널에서만 전부 쟀고, 길이 4~9는 재지 않았습니다.
- 커널에 pragma가 없으므로 pragma로 최적화한 설계에는 적용할 수 없습니다.
- Q5에서 개선 여지가 있는 커널은 13개뿐이라 한두 커널이 평균을 크게 움직일 수 있습니다.
- HLSyn 본 측정에서 csynth의 latency는 co-simulation과 최대 7.4% 달랐습니다. 따라서 csynth만 잰 커널의 작은 차이는 확정된 것이 아닙니다.
- 반복 측정은 모두 같았지만(G-noise: 12커널 × 순서 2개 × 5회, 캐시 우회), 한 서버에서 같은 시기에 잰 값입니다.
- NSGA-II 탐색은 시드가 하나라 시드에 따른 변동을 모릅니다.
- 면적은 사용률의 합이며 장치 용량을 넘는지 따지지 않습니다. `hlsyn-aes`는 측정 729건 모두에서 장치 LUT의 6.3~8.6배를 써 장치에 들어가는 조건이 없지만, 다른 커널과 똑같이 채점됩니다.

## 진행 상황

| 단계 | 내용 | 상태 |
|---|---|---|
| 0 | 측정 어댑터 수정과 확인 | 완료 |
| 1 | HLSyn 내부 전이 | 완료 (Q5) |
| 2 | 패스 수용 여부, 재현성, 잡음, 대리 평가기와의 일치도 | 완료 (2026-12-18), [gates.md](gates/common/report_notes/gates.md) |
| 3 | 템플릿 32커널 사이의 전이, 순서를 저장한 캐시와 집합만 저장한 캐시의 비교 | 완료 (2026-12-18, Q5) |
| 4 | 템플릿에서 HLSyn으로의 전이 | 완료 (2026-12-18, Q5) |
| 5 | 전이 보고서, `transfer.seed.yaml`의 완료 조건 8개 | 완료 (2026-12-18) |
| 6 | NSGA-II Gate 1~4: 캐시 후보 정렬, 커널별 탐색, warm start, 5목적 | 완료 (2026-12-21, Q6) |
| 7 | 별도 worker 컨테이너에서 Vitis 실행 | 완료 (2026-12-21), [container/README.md](container/README.md) |
| 3차 | 장치 용량 제약으로 다시 채점(C3)한 뒤 Vivado impl 점검(C4), stencil 다중 시드(C2), 유전자 범위 탐침(C1), 순서 순열 대조(N2), pragma 파일럿 | 완료: C3 (2026-12-22), C4·C2·C1·N2 (2026-12-23), pragma 파일럿 (2026-12-24). 다음: HLSyn L2를 뺀 축소 pragma 측정(14,848회), 별도 작업 |

모든 실험의 상태, 수치, 링크는 [상태 페이지](docs/status.html)에 있습니다(파일을 브라우저로 여세요. GitHub에서는 소스가 보입니다). 3차 계획은 [results/round3.seed.yaml](results/round3.seed.yaml)입니다.

## 파일

| 경로 | 내용 |
|---|---|
| `reproduce.py` | 2절의 모든 수치를 검증 |
| `code/phaseorder/` | 측정 도구, 커널, 실험 스크립트 ([사용법](code/phaseorder/README.md), 영어) |
| `gates/` | 전이 실험, NSGA-II gate와 테스트 ([README](gates/README.md), [인계 문서](gates/HANDOFF.md)) |
| `container/` | Vitis worker 컨테이너: 큐 클라이언트, worker, 이미지, 검증 ([README](container/README.md)) |
| `results/*_results.json` | 측정 원자료. 실행 한 건이 한 레코드 |
| `results/transfer_hlsyn_internal.json` | HLSyn 내부 Q5의 특징, 제안 목록, 점수 |
| `results/transfer_{e3,cross}*.json[l]` | 템플릿 내부와 템플릿 → HLSyn의 Q5 점수와 새 측정 |
| `results/nsga2_gate{1,2,3,4}*.json[l]` | Q6: gate별 점수와 측정 |
| `results/{c3_feasible,impl_check,seeds_stencil,genome_probe,perm_control,pragma_pilot,pragma_placement}.json` | 3차 결과(탐색적). 측정은 `gates/experiments/r3_*/results/` |
| `results/*.seed.yaml` | 각 실험이 따른 명세 |
| `results/*.md` | 상세 보고서: [패스 순서](results/REPORT.md), [HLSyn](results/HLSYN_REPORT.md), [전이](results/TRANSFER_REPORT.md), [NSGA-II](results/NSGA2_REPORT.md), [3차](results/ROUND3_REPORT.md) |

Vitis 설치 파일, 측정 캐시와 실행 로그, 벤치마크의 원본 저장소는 넣지 않았습니다.

## 라이선스

Copyright 2026 kevinlim17.

| 내용 | 라이선스 |
|---|---|
| 코드: `reproduce.py`, `gates/`, `code/phaseorder/`의 도구와 스크립트 | [Apache-2.0](LICENSE) |
| 보고서와 데이터: `results/`, `gates/data/`, Markdown 문서 | [CC BY 4.0](licenses/CC-BY-4.0.txt) |
| 벤치마크 커널: `code/phaseorder/benchmarks/`와 `benchmarks_hlsyn/` (생성 스크립트 `make_benchmarks.py`는 Apache-2.0) | 아래의 원본 라이선스 |

### 제3자 커널

| 내용 | 출처 | 라이선스와 변경 사항 |
|---|---|---|
| `code/phaseorder/benchmarks_hlsyn/` | [UCLA-DM/HLSyn](https://github.com/UCLA-DM/HLSyn) (Bai et al., NeurIPS 2023) | [CC BY-SA 4.0](licenses/CC-BY-SA-4.0.txt). 고친 파일도 같은 라이선스로 공유합니다. `#pragma ACCEL` 줄 제거, stencil-3d의 `sol` 배열 확대, testbench 추가 (`make_hlsyn.py`) |
| `code/phaseorder/benchmarks/`의 atax, bicg, gemm, k2mm, mvt | [PolyBench/C 4.2.1](https://github.com/MatthiasJReisinger/PolyBenchC-4.2.1) | [Ohio State University 라이선스](licenses/PolyBenchC-4.2.1-LICENSE.txt). float, N = 16으로 바꾸고 testbench 추가 (`make_benchmarks.py`) |
| 같은 디렉터리의 adpcm, dfadd, sha | [CHStone](https://github.com/ferrandi/CHStone) | 소스 파일마다 있는 고지를 따름. `main()`을 최상위 함수와 testbench로 분리 |
