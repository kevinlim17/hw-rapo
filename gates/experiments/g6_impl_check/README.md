# G-impl — csynth 추정 차이가 Vivado 구현 후에도 남는가 (REPORT §7 #2)

## 상태
- **이미 함**: `atax` 한 건의 `--impl` 소요 시간(220초, cosim 제외)만 쟀다.
- **남은 것**: 결과 군집마다 대표 순서를 구현 단계까지 측정.

## 질문
LUT·FF 몇 개, 몇 % 차이가 Vivado 합성·배치 후에도 같은 방향으로 남는가? F1(csynth 추정)을 목적 함수로 써도 되는가?

## 가설과 사전 판정 기준
| 기준 | 유지 | 중간 | 재정의 |
|---|---|---|---|
| 커널 내 Spearman(csynth LUT, impl LUT)의 중앙값 | ≥ 0.8 → F1 유지 | 0.5–0.8 → 최종 후보만 F2로 검증 | < 0.5 → 목적 재정의 |
| csynth에서 τ 이상 차이 난 쌍 중 impl에서도 같은 방향인 비율 | ≥ 70% | — | < 70% → "약함" |

τ = `noise.json`, 없으면 1%. 0.8/0.5/70%는 임의값이다. 타이밍 충족(`CP achieved ≤ 10 ns`) 수도 함께 보고한다.

**반례**: 커널을 합쳐 계산한 높은 상관은 커널 사이 규모 차이 때문일 수 있다 → 커널 안의 상관과 쌍별 방향 일치만 판정에 쓴다. LUT 몇 개 차이는 배치 무작위성일 수 있다 → 같은 순서를 두 번 impl해 편차를 본다(같은 job을 variant만 바꿔 추가).

## 선행 조건 · 입력
G1·G-motif 결과가 있으면 그 결과에서 대표를 고른다(백엔드 IR 해시로 군집, 커널당 기준 + 파레토점 + 극값, 최대 6개). 없으면 REPORT §4–5의 대표 순서 18개를 쓴다.

## 건수 · 시간 · 디스크
최대 8커널 × 6 = 48 impl run. run당 csynth + cosim + impl 약 5분, **8 worker로 약 0.5 h**(대체 목록 18개면 약 15분). Vivado가 run당 수 GB 메모리를 쓰므로 worker 8을 권한다. 디스크는 impl 리포트가 커서 run당 약 10 MB로 잡는다(약 0.5 GB).

## 실행
```bash
./run_gate.sh g6 8 --regen      # G1/G-motif 뒤에 대표를 다시 고르려면 --regen
```

## 산출물
`per_kernel.csv`, `pairs.csv`, `fig_impl_scatter.csv`(csynth vs impl, 커널별), `summary.md`.

## 분석 방법
커널 안에서 csynth와 impl의 LUT/FF/DSP Spearman을 구하고, csynth 차이가 τ 이상인 쌍마다 impl 차이의 부호가 같은지 센다.
