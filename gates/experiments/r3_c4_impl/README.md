# C4 — Vivado impl 점검

## 상태
끝남(2026-12-23). 27개 점 × 2회 = 54회 Vivado 구현(direct backend, `export_design -flow impl`, cosim 없음). 탐색적이며 수치만
낸다(`results/round3.seed.yaml` v1.0.0).

## 질문
csynth 면적 차이의 부호가 Vivado 구현 뒤에도 남는가? impl 면적으로 다시 잰 HVR은 얼마인가?

## 규칙
- 점: `tpl_gemv_u32_S`(-O2 847 LUT, 유전자 최선 940, baseline 940), `tpl_fir_u32_M`(724/732), `tpl_fir_u32_S`(724/731/732),
  `tpl_syrk_u32_S`(764/772), HLSyn `stencil-2d`, `stencil-3d`, `2mm`, `nw`, `mvt`의 baseline과 Gate 2 전면의 면적 최소, latency
  최소, 무릎점(baseline 정규화 (면적, latency)에서 원점 거리 최소). 같은 패스 목록을 가진 역할은 한 점으로 합친다.
- 각 점을 두 번 잰다. 두 번째 측정이 첫 번째의 캐시 응답이 되지 않도록 direct 캐시 키에 `repeat=1`/`repeat=2` 태그를 넣는다.
- 면적 = LUT/63400 + FF/126800 + DSP/240 + BRAM/270. csynth 면적이 다른 쌍마다 impl 면적(2회 평균) 차이를 유지, 뒤집힘,
  동점(차이의 크기 ≤ 두 점의 2회 측정 차 중 큰 값)으로 나눈다.

## 실행
```bash
cd gates
python3 experiments/r3_c4_impl/run.py plan
python3 experiments/r3_c4_impl/run.py measure   # 재개 가능
python3 experiments/r3_c4_impl/run.py score     # -> results/impl_check.json
python3 experiments/r3_c4_impl/verify.py
python3 experiments/r3_c4_impl/report.py        # results/ROUND3_REPORT.md의 C4 절
```

## 결과
26쌍 중 21쌍은 부호가 유지되고 4쌍은 뒤집혔으며 1쌍은 동점이다. 모든 점에서 두 번의 impl 측정이 같았다. 수치는
`results/ROUND3_REPORT.md`의 C4 절에 있다.

## 측정 기록
처음 측정에서는 `make_job`이 `key_tags`를 meta로 옮겨 repeat 태그가 캐시 키에 들어가지 않았다. 27점 중 26점은 두 측정이 동시에
시작되어 둘 다 실제로 쟀지만, `tpl_fir_u32_S` -O2의 2회차는 스모크 측정의 캐시 응답이었다. 태그를 작업에 직접 넣도록 고치고 그
한 행을 지운 뒤 다시 쟀다. `verify.py`는 모든 impl 측정이 캐시 응답이 아님을 확인한다.
