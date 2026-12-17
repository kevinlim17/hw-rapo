# Vitis HLS phase-ordering 실험 보고서

2026-12-17 · Vitis HLS 2024.2 · Arty A7-100 (`xc7a100tcsg324-1`, 10 ns)

이 문서는 다음 실험을 정하기 위한 자료다. 서버에서 실험이 어떻게 돌아가는지, 무엇을 측정했는지, 결과가 무엇을 뜻하는지, 어디로 확장할 수 있는지를 차례로 적는다. 전체 명세는 [phase-ordering-infra.seed.yaml](phase-ordering-infra.seed.yaml), 코드는 [code/phaseorder/](../code/phaseorder/)에 있다.

## 1. 요약

- LLVM 패스 순서를 넣으면 Vitis HLS의 리소스 추정치와 RTL 시뮬레이션 latency를 돌려주는 도구가 동작한다. Seed의 완료 기준 6개를 모두 충족했다.
- **패스 순서만으로 하드웨어가 달라진다.** `adpcm`에서 `-jump-threading -simplifycfg`는 3382 사이클, 두 패스를 뒤집으면 3683 사이클이다(약 8% 차이).
- **Vitis 백엔드가 순서 차이를 상당 부분 지운다.** 서로 다른 IR 48개가 백엔드를 지나면 27개, 최종 결과는 19개로 줄었다.
- **`-loop-rotate`는 중첩 루프 커널에서 해롭다.** Vitis의 루프 평탄화(flatten)를 막아 `gemm`과 `k2mm`을 약 2배 느리게 만든다.
- **결과를 바꾸는 패스와 쌍은 소수다.** 53개 패스 중 단독 효과가 있는 것은 `adpcm` 2개, `dfadd` 3개이고, 55개 쌍 중 순서가 중요한 것은 각각 3개와 5개다.
- **가장 큰 개선은 순서가 아니라 패스 선택에서 나왔다.** `-inline` 하나로 `dfadd`가 554 → 239 사이클이 되고 LUT는 35%, FF는 47% 줄었다.
- **패스를 3개로 늘려도 최선값은 좋아지지 않았다.** 커널당 120개 순서를 모두 쟀지만 2개짜리 최선과 같았고, 패스를 더하면 이득이 사라지는 경우도 있었다.
- **기초 조사의 결론:** 이 커널들에서는 순서만 탐색하는 것보다 **어떤 패스를 넣을지 먼저 고르고, 소수의 순서 규칙을 지키는 방식**이 맞다(6절).
- 순서 탐색에는 제어 흐름이 복잡한 `adpcm`과 `dfadd`가 알맞다. PolyBench 커널 5개는 순서에 거의 반응하지 않았다.

## 2. 서버에서의 실행 방식

### 환경

| 항목 | 값 |
|---|---|
| 서버 | Xeon Gold 6240R, 논리 코어 96개, RAM 251 GB, Ubuntu 22.04 Docker 컨테이너(root) |
| Vitis/Vivado | `/root/Xilinx`, 2024.2, Artix-7 전용 축소 설치 |
| opt | Vitis에 포함된 LLVM 7.0.0svn (`clang-3.9-csynth/bin/opt`) |
| 디스크 | 여유 17 GB, 호스트와 공유. 3 GB 미만이면 새 실행을 시작하지 않음 |

### 한 번의 측정 과정

```
C 소스 → Vitis 프런트엔드 → IR → [사용자 패스 순서: opt] → Vitis 백엔드 → RTL → cosim
                                  ↑ 공식 hook ::LLVM_CUSTOM_CMD
```

1. 같은 입력의 결과가 캐시에 있으면 바로 반환한다.
2. 저장해 둔 프런트엔드 IR에 opt를 먼저 실행한다. 잘못된 패스는 여기서 걸러지고, 결과 IR이 이미 측정한 것과 같으면 그 결과를 재사용한다.
3. 작업별 임시 프로젝트에서 `csynth_design`과 `cosim_design`을 실행한다. 제한 시간은 기본 1800초다.
4. 리포트, 로그, IR 해시를 `logs/phaseorder/runs/`에 남기고 프로젝트 디렉터리는 지운다.

사용자가 바꿀 수 있는 것은 hook 위치의 일반 LLVM 패스뿐이다. 그 뒤에 도는 Vitis 자체 최적화는 닫힌 바이너리라 순서를 바꿀 수 없다.

### 명령

```bash
cd /root/vitis/code/phaseorder
python3 -m phaseorder eval adpcm -- -jump-threading -simplifycfg   # 한 건
python3 -m phaseorder batch --workers 16 < jobs.jsonl              # 여러 건
python3 -m phaseorder convergence                                  # 백엔드 수렴 통계
python3 experiment_order.py 16      # 4절 실험 → order_results.json
python3 experiment_causes.py        # 5절 실험 → cause_results.json
python3 experiment_pairs.py solo             # 5.3절 → solo_results.json
python3 experiment_pairs.py pairs -inline    # 5.4절 → pair_results.json
python3 experiment_pairs.py triples          # 5.5절 → triple_results.json
python3 -m unittest discover -s tests
```

실험 스크립트의 결과 JSON은 `/root/vitis/results/`에 저장된다.

### 소요 시간

16개 병렬 실행에서 csynth와 cosim을 합쳐 한 건에 걸린 시간의 중앙값은 `dfadd` 38초, `adpcm` 61초, PolyBench 64~71초, `sha` 94초였다. 순서 실험 72건은 약 10분 걸렸으므로 시간당 약 450건꼴이다. 24개 병렬에서는 단독 실험 212건이 2분 35초, 쌍별 실험 220건이 5분 1초, 길이 3 실험 240건이 8분 27초 걸렸다. 각각 150건, 84건, 19건은 IR이 같은 이전 결과를 재사용했다. Vivado 합성(`--impl`)은 `atax` 한 건에 220초(cosim 제외) 걸렸다.

## 3. 실험 과정

**벤치마크 8개.** PolyBench/C 4.2.1의 `gemm`, `k2mm`(원래 이름 2mm), `atax`, `bicg`, `mvt`는 float, N=16이다. CHStone에서는 `adpcm`, `dfadd`, `sha`를 썼다. PolyBench는 x86에서 실행한 같은 소스의 결과와 정확히 일치하는지, CHStone은 원본에 든 기대값과 일치하는지 cosim에서 검사한다. 입력은 커널마다 한 세트로 고정했다.

**비교한 순서 9가지, 총 72건.**
- `baseline`: 빈 목록. 보통의 Vitis 흐름과 같다.
- `nohook`: hook을 아예 쓰지 않은 실행. hook 자체의 영향이 없는지 확인한다.
- `shuffle0~5`: 같은 패스 10개를 무작위로 섞은 순서(부록 A).
- `O2-expanded`: LLVM 7의 `opt -O2`를 패스 89개로 펼친 목록. 한 줄로 펼치면서 패스의 중첩 구조가 사라지므로 실제 `-O2`와 똑같지는 않다.

**원인 확인 실험 56건.** 위 결과에서 나온 가설을 패스를 빼거나 옮겨서 검증했다(5절). 이 중 18건은 opt 직후 IR이 이미 측정한 것과 같아 그 결과를 재사용했다.

**단독 효과 212건, 쌍별 순서 220건** (`adpcm`과 `dfadd`). 단독 효과는 기존 10개와 `-O2` 목록을 합친 서로 다른 패스 53개를 하나씩 넣어 쟀다. hook에 들어오는 IR은 아직 변수가 메모리에 있는 상태라, `-sroa`를 먼저 적용한 조건에서도 쟀다. 쌍별 순서는 기존 10개에 `-inline`을 더한 11개의 모든 쌍을 양방향으로 쟀다(커널당 110건).

**길이 3 순서 240건** (`adpcm`과 `dfadd`). 효과가 확인된 6개 패스에서 3개를 고르는 20개 조합마다 가능한 순서 6개를 모두 쟀다(커널당 120건).

**완료 기준 판정**

| 기준 | 결과 |
|---|---|
| AC1 기준 순서로 전체 통과 | 8개 모두 csynth와 cosim 통과 |
| AC2 순서에 따른 차이 | `adpcm`, `dfadd`, `sha`, `k2mm`에서 확인 |
| AC3 성공한 실행은 cosim 통과 | 순서 71건, 원인 56건, 단독 212건, 쌍별 220건, 길이 3 240건 모두 통과 |
| AC4 실패를 상태 코드로 반환 | 테스트 통과 |
| AC5 캐시 | 테스트 통과 |
| AC6 빈 hook = hook 미사용 | 8개 모두 수치와 백엔드 IR 해시 일치 |

## 4. 결과

### 4.1 커널별 측정값

latency는 cosim에서 잰 사이클 수, 리소스는 csynth 추정치다. 범위는 섞은 순서 6개의 최솟값과 최댓값이다.

| 커널 | 기준 cosim latency | 섞은 순서 6개 | `-O2` 목록 | 기준 LUT / FF / DSP | 섞은 순서 LUT / FF / DSP |
|---|---|---|---|---|---|
| adpcm | 3683 | 3381~3682 | csynth_fail | 19308 / 18286 / 133 | 19312~19594 / 17629~18290 / 133~135 |
| dfadd | 554 | 556 | 240 | 10557 / 8602 / 0 | 10355~10778 / 9361~9595 / 0 |
| sha | 44403 | 44427 | 44426 | 53685 / 32770 / 0 | 53921~53922 / 31968~31969 / 0 |
| k2mm | 4325 | 8016 | 8016 | 3933 / 6678 / 16 | 5536~5537 / 8912 / 52 |
| gemm | 4785 | 9584 | 9472 | 1113 / 1362 / 8 | 843 / 1057 / 5 |
| atax | 291 | 290 | 291 | 3984 / 8406 / 20 | 3984 / 8853 / 20 |
| bicg | 273 | 272 | 273 | 3477 / 7477 / 20 | 3989 / 8915 / 20 |
| mvt | 487 | 487 | 487 | 3459 / 7190 / 10 | 3415 / 7178 / 10 |

- 순서에 따른 차이는 `adpcm`(latency 약 8%)과 `dfadd`(LUT 약 4%)에서 뚜렷하고, `sha`와 `k2mm`은 LUT나 FF 1개 수준이다.
- `dfadd`는 `-O2` 목록에서 554 → 240 사이클로 빨라지고 FF도 40% 줄었다. 원인은 `-inline`이다(5.3절).
- 실패는 `adpcm`의 `-O2` 목록 1건이다. opt는 성공했지만 Vitis HLS가 segfault로 종료됐다.

### 4.2 백엔드를 지나며 사라지는 차이

섞은 순서 6개에서 나온 서로 다른 IR과 결과의 수다.

| 커널 | opt 직후 | 백엔드 후 | 서로 다른 결과 |
|---|---|---|---|
| adpcm | 6 | 6 | 6 |
| dfadd | 6 | 6 | 5 |
| sha | 6 | 4 | 2 |
| k2mm | 6 | 3 | 2 |
| gemm | 6 | 2 | 1 |
| atax | 6 | 2 | 1 |
| bicg | 6 | 3 | 1 |
| mvt | 6 | 1 | 1 |
| **합계** | **48** | **27** | **19** |

백엔드 후 IR이 같은데 수치가 다른 경우는 한 번도 없었다. 이후 실험까지 합친 성공 799건에서도 마찬가지였다. 따라서 백엔드 IR 해시는 결과가 같은 순서를 묶는 기준으로 쓸 만하다.

## 5. 원인 분석

### 5.1 `-loop-rotate`가 루프 평탄화를 막는다 (`gemm`, `k2mm`)

기준 실행에서 Vitis는 안쪽 두 루프를 합쳐 256번 도는 파이프라인 하나로 만든다. `-loop-rotate`를 거치면 루프가 do-while 형태가 되고, 로그에 `Cannot flatten loop ... do-while loop`가 남는다. 그러면 바깥 루프를 돌 때마다 파이프라인을 새로 채워야 한다.

| 순서 | gemm | k2mm |
|---|---|---|
| 기준 | 4785 | 4325 |
| `-loop-rotate`만 | **9584** | **8016** |
| `-sroa`만 | 4785 | 4325 |
| shuffle0, shuffle1 | 9584 | 8016 |
| shuffle0, shuffle1에서 `-loop-rotate` 제거 | 4785 | 4325 |

즉 4.1에서 이 두 커널이 2배 느려진 것은 순서가 아니라 **패스 선택**의 효과다.

### 5.2 `-jump-threading`과 `-simplifycfg`의 순서가 latency를 정한다 (`adpcm`)

| 순서 | latency | LUT | FF | DSP |
|---|---|---|---|---|
| `-jump-threading` | 3382 | 19362 | 17689 | 135 |
| `-jump-threading -simplifycfg` | **3382** | 19362 | 17689 | 135 |
| `-simplifycfg -jump-threading` | **3683** | 19310 | 18286 | 133 |
| `-simplifycfg` | 3683 | 19308 | 18286 | 133 |

- 섞은 순서 6개도 이 규칙과 모두 일치한다. `-jump-threading`이 앞선 1, 2, 3은 3381, 뒤선 0, 4, 5는 3682 사이클이다.
- 느린 0과 4에서 `-jump-threading`을 `-simplifycfg` 앞으로 옮기면 3381이 된다. 빠른 1에서 `-jump-threading`을 빼면 3682로 돌아간다.
- 빠른 순서는 모두 `-indvars`가 `-loop-unroll`보다 앞섰지만, 옮겨 보니 영향이 없었다. 우연한 상관이었다.
- `-simplifycfg`가 분기를 먼저 합쳐 `-jump-threading`이 다룰 기회를 없앤다고 추정한다. IR을 비교해 확인하지는 않았다.

### 5.3 단독으로 효과가 있는 패스

53개 중 기준과 수치가 달라진 패스만 적었다. `-sroa`를 먼저 적용해도 결과는 모두 같았다.

| 커널 | 패스 | latency | LUT | FF | DSP |
|---|---|---|---|---|---|
| adpcm | 기준 | 3683 | 19308 | 18286 | 133 |
| | `-jump-threading` | **3382** | 19362 | 17689 | 135 |
| | `-loop-rotate` | 3682 | 19312 | 18290 | 133 |
| dfadd | 기준 | 554 | 10557 | 8602 | 0 |
| | `-inline` | **239** | **6896** | **4594** | 0 |
| | `-instcombine` | 554 | 10200 | 8609 | 0 |
| | `-jump-threading` | 556 | 10363 | 9382 | 0 |

- `-O2` 목록에서 `dfadd`가 빨라진 것은 `-inline`으로 설명된다. `-inline`만 쓴 결과(LUT 6896)가 `-O2` 목록 전체(LUT 8920)보다 작다.
- `-jump-threading`은 `adpcm`에는 이롭고 `dfadd`에는 약간 해롭다. 모든 커널에 좋은 한 가지 순서를 기대하기 어렵다는 뜻이다.
- `adpcm`을 충돌시키는 단일 패스는 없었다. `-O2` 목록의 충돌은 여러 패스가 겹쳐야 일어난다.

### 5.4 순서가 중요한 쌍

55개 쌍 중 A→B와 B→A의 수치가 다른 쌍 전부다. 값은 latency / LUT / FF이며 DSP는 따로 적은 경우 외에는 같다.

| 커널 | A, B | A→B | B→A |
|---|---|---|---|
| adpcm | `-jump-threading`, `-simplifycfg` | **3382** / 19362 / 17689 (DSP 135) | 3683 / 19310 / 18286 (DSP 133) |
| | `-instcombine`, `-simplifycfg` | 3683 / 19308 / 18286 | 3683 / 19382 / 18286 |
| | `-instcombine`, `-loop-rotate` | 3682 / 19312 / 18290 | 3682 / 19308 / 18290 |
| dfadd | `-gvn`, `-simplifycfg` | **510** / 10606 / **7011** | 554 / 10557 / 8602 |
| | `-instcombine`, `-simplifycfg` | 554 / 10200 / 8609 | 554 / 10550 / 8601 |
| | `-jump-threading`, `-simplifycfg` | 556 / 10363 / 9382 | 556 / 10782 / 9603 |
| | `-gvn`, `-jump-threading` | 556 / 10713 / 9369 | 556 / 10363 / 9382 |
| | `-jump-threading`, `-inline` | 240 / 6914 / 4666 | 240 / 6996 / 4673 |

- **`-gvn -simplifycfg`는 둘이 순서대로 있을 때만 효과가 난다.** `dfadd`에서 각 패스는 단독으로 아무 효과가 없지만, 이 순서로 쓰면 latency가 8%, FF가 18% 줄고 LUT는 거의 그대로다. 단독 효과만 보고 패스를 버리면 이런 조합을 놓친다.
- 8개 쌍 중 5개에 `-simplifycfg`가 들어 있다. 이 패스를 **나중에** 두는 편이 유리했다.
- 긴 순서에서는 이 이득이 묻힐 수 있다. `dfadd`의 shuffle0~3은 `-gvn`이 `-simplifycfg`보다 앞서지만 모두 556 사이클이었다. 원인은 `-jump-threading`과 `-instcombine`이다(5.5절).
- 11개 안에서 쌍으로 얻은 최선은 `adpcm` 3381 사이클(`-loop-rotate`와 `-jump-threading`, 순서 무관), `dfadd` 239 사이클과 LUT 6789(`-inline`과 `-instcombine`, 순서 무관)이다.

### 5.5 길이 3 순서

| | adpcm | dfadd |
|---|---|---|
| 순서에 따라 수치가 달라지는 조합 | 20개 중 10개 | 20개 중 14개 |
| 그중 latency까지 달라지는 조합 | 4개 | 3개 |
| 120개 순서에서 나온 서로 다른 결과 | 13 | 30 |
| 최선 latency (길이 2의 최선) | 3381 (3381) | 239 (239) |
| 최소 LUT (길이 2의 최소) | 19308 (19308) | 6789 (6789) |

- **`adpcm`의 latency는 규칙 하나로 설명된다.** `-jump-threading`이 있고 `-simplifycfg`보다 앞서면 3381~3382, 아니면 3682~3683이다. 지금까지 성공한 서로 다른 순서 370개에서 예외가 없었다.
- **`dfadd`의 latency는 `-inline`이 거의 정한다.** `-inline`이 든 실행은 모두 239~286, 없는 실행은 모두 510~556 사이클이었다. 그 안에서는 순서가 나쁘면 손해를 볼 수 있다. `-simplifycfg -jump-threading -inline`은 286 사이클로, 같은 세 패스의 다른 순서(239~240)보다 약 19% 느리다.
- **패스를 더하면 이득이 사라질 수 있다.** `-gvn -simplifycfg`의 510 사이클은 `-loop-rotate`를 더하면 유지되지만, `-jump-threading`이나 `-instcombine`을 더하면 위치와 상관없이 554~556으로 돌아간다. `-inline -instcombine`의 LUT 6789는 `-gvn`을 더하면 8208~8725로 늘어난다.
- **latency가 같아도 리소스는 순서에 따라 다르다.** `dfadd`에서 같은 조합 안의 차이는 LUT 최대 6%, FF 최대 36%였다.

## 6. 기초 조사의 결론

1. **순서의 효과는 실재한다.** 같은 패스의 순서만 바꿔 latency가 8~19%, FF가 최대 36% 달라졌다.
2. **그러나 큰 효과는 소수의 패스와 쌍에 몰려 있다.** latency는 `-inline`의 유무와 `-simplifycfg`가 얽힌 순서 몇 개로 거의 설명된다.
3. **긴 순서가 더 좋은 것은 아니다.** 길이 2에서 얻은 최선을 길이 3이 넘지 못했고, 89개짜리 `-O2` 목록은 `dfadd`에서 `-inline` 하나보다 나빴다.
4. **따라서 패스 선택을 먼저 다루는 편이 낫다.** 이 커널들만 보면 고정된 패스 집합의 순서만 찾는 GA나 RL은 얻을 것이 적다. 탐색기를 만든다면 패스를 넣고 빼는 선택을 포함해야 하고, 쌍별 규칙을 쓰는 간단한 방법을 비교 기준으로 둬야 한다.

이 결론은 커널 2개, 패스 6개, 길이 3까지의 csynth 추정치에 근거한다.

## 7. 한계

- 전수 조사는 `adpcm`과 `dfadd`에서 길이 3까지만 했다. 긴 순서는 커널당 무작위 6개와 `-O2` 목록뿐이고, 나머지 6개 커널은 단독·쌍별 효과를 재지 않았다.
- 같은 패스를 여러 번 쓰는 순서와 `-unroll-count=N` 같은 인자는 다루지 않았다(`-O2` 목록의 반복은 예외).
- 리소스는 csynth 추정치다. LUT 몇 개 차이가 Vivado 합성 뒤에도 남는지는 모른다.
- cosim은 고정 입력 한 세트만 검사한다. 통과했다고 모든 입력에서 같다는 뜻은 아니다.
- PolyBench 커널은 N=16으로 작고, 벤치마크에 HLS pragma를 넣지 않았다. 더 큰 문제 크기나 pragma를 쓴 설계에서는 결과가 다를 수 있다.

## 8. 확장 방안

추천 순서대로 적었다. 1과 2는 지금 도구만으로 가능하다.

| | 실험 | 답하려는 질문 | 필요한 작업 |
|---|---|---|---|
| 1 | 대표 결과를 `--impl`로 재측정 | 추정치의 차이가 실제 합성에도 남나 | 결과별 대표 순서 선정 |
| 2 | 단독·쌍별 실험을 나머지 6개 커널로 확대 | `-inline`의 이득과 `-simplifycfg` 규칙이 일반화되나 | `KERNELS` 변경 |
| 3 | CHStone 커널 추가, 문제 크기와 pragma 변경 | 다른 설계에도 같은 결론이 나오나 | 커널 추가와 기준 검증 |
| 4 | `adpcm` 충돌의 최소 패스 조합 찾기 | 탐색기가 피해야 할 조합은 무엇인가 | 목록을 줄여 가는 스크립트 |
| 5 | 선택을 포함한 탐색기를 무작위·쌍별 규칙과 비교 | 탐색이 간단한 방법보다 나은가 | 탐색기 작성 (Seed 범위 밖) |
| 6 | 직접 만든 LLVM 패스 추가 | HLS에 맞춘 패스가 더 나은가 | opt 빌드. 2024.2 태그가 없어 호환성 확인 필요 |

**설계할 때 고려할 점**
- **탐색 공간을 줄이되 단독 효과만으로 고르지 않는다.** `-gvn`과 `-simplifycfg`처럼 짝을 이뤄야 효과가 나는 패스가 있다. 쌍별 결과까지 보고 고른다.
- **선택과 순서를 나눠 본다.** `-inline`과 `-loop-rotate`처럼 선택 효과가 큰 패스는 고정하거나 별도 변수로 둬야 순서 효과가 가려지지 않는다.
- **중복 재사용을 활용한다.** 쌍별 실험은 220건 중 84건을 재사용해, 24개 병렬로 5분 만에 끝났다.

**본 연구로 넘어간다면 1번부터 권한다.** 지금까지의 결론은 모두 추정치에 근거하므로, 합성 뒤에도 차이가 남는지가 이후 모든 실험의 전제가 된다. 대표 순서 10개 안팎이면 충분하다.

## 부록 A. 섞은 순서

| 이름 | 순서 |
|---|---|
| shuffle0 | `-loop-unroll -reassociate -instcombine -loop-rotate -licm -gvn -simplifycfg -sroa -jump-threading -indvars` |
| shuffle1 | `-indvars -reassociate -jump-threading -loop-unroll -loop-rotate -licm -sroa -gvn -instcombine -simplifycfg` |
| shuffle2 | `-loop-rotate -jump-threading -licm -gvn -indvars -loop-unroll -simplifycfg -reassociate -instcombine -sroa` |
| shuffle3 | `-instcombine -loop-rotate -indvars -sroa -jump-threading -gvn -loop-unroll -simplifycfg -reassociate -licm` |
| shuffle4 | `-reassociate -simplifycfg -sroa -loop-unroll -indvars -jump-threading -loop-rotate -instcombine -gvn -licm` |
| shuffle5 | `-simplifycfg -licm -instcombine -sroa -reassociate -loop-unroll -indvars -loop-rotate -gvn -jump-threading` |

`-O2` 목록 전체와 모든 측정값은 같은 디렉터리의 `order_results.json`, 원인 실험은 `cause_results.json`, 단독, 쌍별, 길이 3 실험은 `solo_results.json`, `pair_results.json`, `triple_results.json`에 있다.
