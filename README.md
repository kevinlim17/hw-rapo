# hw-rapo

Vitis HLS에서 **LLVM 패스 순서가 하드웨어 결과(면적, latency)를 얼마나 바꾸는지**, 그리고 **한 커널에서 좋았던 패스 조합을 커널 특징으로 골라 처음 보는 커널에 옮겨 쓸 수 있는지**를 측정하는 실험 저장소입니다.

> 진행 중인 연구입니다. 전이 실험은 세 개 중 첫 번째(HLSyn 내부 전이)까지 끝났습니다.

## 방법

```
C 소스 → Vitis 프런트엔드 → IR → [패스 순서를 지정한 opt] → Vitis 백엔드 → RTL → cosim
                                   ↑ 공식 hook ::LLVM_CUSTOM_CMD
```

- 도구: Vitis HLS 2024.2와 여기에 포함된 LLVM 7 `opt`
- 대상 FPGA: Arty A7-100 (`xc7a100tcsg324-1`), 10 ns
- 면적: csynth가 추정한 LUT, FF, DSP, BRAM 사용률의 합
- latency: RTL 시뮬레이션(cosim) 실측 최댓값. csynth만 잰 커널은 최악 추정치이며 따로 표시합니다.

## 지금까지의 결과

**패스 순서와 선택** ([REPORT.md](results/REPORT.md), [HLSYN_REPORT.md](results/HLSYN_REPORT.md))
- 순서만 바꿔도 결과가 달라집니다. `adpcm`에서 `-jump-threading -simplifycfg`는 3382 사이클, 뒤집으면 3683 사이클입니다.
- 순서의 효과는 드뭅니다. HLSyn 32커널에서 판정할 수 있는 쌍 1,750개 중 순서에 따라 1% 이상 달라진 것은 25개(1.4%)입니다.
- 어떤 패스를 넣는지가 더 중요하고, 그 효과는 커널마다 다릅니다. `-loop-rotate` 하나로 `gemm-blocked`의 latency는 59% 줄지만 `heat-3d`는 83% 늘어납니다(`heat-3d`는 추정치).

**커널 간 전이: HLSyn 내부** ([TRANSFER_REPORT.md](results/TRANSFER_REPORT.md))

대상 커널과 같은 계열을 모두 뺀 커널로 패스 캐시를 만들고, 거기서 후보를 제안했습니다. HVR은 그 커널에서 잰 조건들의 최선 이득을 얼마나 회복했는지를 나타내며 1이 최대입니다. 아래는 개선 여지가 있는 13커널의 계열 평균이고, 괄호는 반복 실행의 최소~최대입니다.

| 방법 | 후보 1개 | 후보 2개 | 후보 4개 |
|---|---|---|---|
| 기본 Vitis | 0.721 | 0.721 | 0.721 |
| 무작위 선택 | 0.778 (0.721~0.901) | 0.826 (0.731~0.957) | 0.886 (0.778~0.977) |
| 특징 없는 공통 캐시 | 0.726 | 0.858 | 0.879 |
| HW 특징 캐시 (최근접 정렬) | 0.824 | 0.837 | 0.841 |
| 대조: 커널끼리 섞은 HW 특징 (최근접 정렬) | 0.784 (0.730~0.869) | 0.807 (0.743~0.882) | 0.816 (0.743~0.888) |

HW 특징 캐시의 값은 특징을 섞은 대조 실행의 범위 안에 있습니다. 이 실험은 HLSyn 측정값을 본 뒤에 설계한 탐색적 분석이며, 합격선을 두지 않고 비교 수치만 보고합니다.

## 진행 상황

| 단계 | 내용 | 상태 |
|---|---|---|
| 0 | 측정 어댑터 수정과 소규모 확인 | 완료 |
| 1 | HLSyn 내부 전이 (기존 측정 4,160건 사용) | 완료 |
| 2 | 선행 게이트: 패스 수용, 재현성, 반복 측정 잡음, 대리 평가기와의 순위 상관 | 예정 |
| 3 | 템플릿 32커널 전이(E3), 순서 저장과 집합 저장의 비교 | 예정 |
| 4 | 템플릿에서 HLSyn으로의 교차 전이 | 예정 |
| 5 | 보고서 완성 | 예정 |

실험 명세는 [transfer.seed.yaml](results/transfer.seed.yaml), 이어서 실행하는 방법은 [HANDOFF.md](gates/HANDOFF.md)에 있습니다.

## 저장소 구성

| 위치 | 내용 |
|---|---|
| `code/phaseorder/` | 측정 도구. 패스 순서를 받아 합성하고 수치를 돌려줍니다. 커널 소스, 실험 스크립트, 테스트가 있습니다. [사용법](code/phaseorder/README.md) |
| `gates/` | 결정 게이트 실험 묶음. 공통 코드는 `common/`, 실험은 `experiments/<id>/`에 있습니다. [설명](gates/README.md) |
| `gates/common/transfer.py` | 캐시 구성, 후보 정렬, HVR 계산 규칙 |
| `gates/vitis-gates.tar.gz` | 어댑터를 고치기 전의 원본. 회귀 테스트를 대조할 때 씁니다 |
| `results/` | 보고서, 실험 명세(`*.seed.yaml`), 측정값 원본(`*_results.json`), 전이 결과 |

용량이나 출처 때문에 저장소에 넣지 않은 것: Vitis 설치 파일(`install/`), 측정 캐시와 실행 로그(`logs/`, `results/vitis-gates/`), 외부 저장소의 원본(`benchmark/HLSyn/`, `code/third_party/`).

## 실행

필요한 것은 Linux, Python 3.10 이상, Vitis HLS 2024.2입니다. 측정 도구와 전이 분석은 Python 표준 라이브러리만 씁니다.

```bash
git clone https://github.com/kevinlim17/hw-rapo.git /root/vitis      # 경로 주의: 아래 참고
cd /root/vitis/code/phaseorder
python3 -m phaseorder eval gemm -- -sroa -licm -gvn                  # 한 조건 측정

cd /root/vitis/gates
python3 -m unittest discover -s tests                                # Vitis 합성 없음, 약 1분
bash experiments/t1_hlsyn_internal/run.sh                            # HLSyn 내부 전이 재계산, 검산, 보고서 생성
./run_gate.sh list                                                   # 실험 목록
```

- **경로:** `gates/`의 기본 경로는 `/root/vitis`와 `/root/Xilinx`입니다. 일부는 환경 변수(`PHASEORDER_ROOT`, `PHASEORDER_DATA`, `VITIS_RESULTS`, `XILINX_ROOT`, 측정 도구는 `PHASEORDER_VITIS`)로 바꿀 수 있지만, 결과 경로와 테스트 일부는 고정되어 있어 같은 위치에 두는 편이 간단합니다.
- **Vitis가 필요한 범위:** HLSyn 내부 전이는 새로 합성하지 않지만, 특징을 뽑을 때 Vitis에 포함된 clang을 씁니다. `verify.py`는 저장된 JSON만으로 동작하되, 측정 원본을 `/root/vitis/results`에서 읽습니다.
- **캐시:** `logs/`는 저장소에 없으므로 새로 측정하면 처음부터 합성합니다.

## 커널의 출처

| 커널 | 원본 | 바꾼 것 |
|---|---|---|
| `benchmarks_hlsyn/` (33개) | [UCLA-DM/HLSyn](https://github.com/UCLA-DM/HLSyn) | `#pragma ACCEL` 제거, `stencil-3d`의 배열 크기 수정, testbench 추가 |
| `benchmarks/`의 atax, bicg, gemm, k2mm, mvt | [PolyBench/C 4.2.1](https://github.com/MatthiasJReisinger/PolyBenchC-4.2.1) | `make_benchmarks.py`에 기록 |
| `benchmarks/`의 adpcm, dfadd, sha | [CHStone](https://github.com/ferrandi/CHStone) | `make_benchmarks.py`에 기록 |
| `tpl_*` (32개) | 이 저장소의 `gates/common/hls_kernels.py`가 생성 | |

커널 소스의 권리는 각 원저작자에게 있고 원본의 조건을 따릅니다. 이 저장소에는 아직 별도의 라이선스를 정하지 않았습니다.
