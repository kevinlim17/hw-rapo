# G-proxy — 대리 평가기 순위가 Vitis 합성 순위와 맞는가 (중간보고서 §7-Q1)

## 상태
- **이미 함**: LLVM 18.1.3 opt + 해석적 대리 평가기로 8개 템플릿 계열 32커널 × 순서 64개 등(10,782건). 값은 `data/proxy_evals_llvm18_tail_none.csv`에 옮겨 두었다(tail=none, BASE·R01–R64·O1–O3, 2,176행).
- **남은 것**: 같은 32커널을 Vitis로 이식하고, 같은 순서를 LLVM 7 표기로 바꿔 csynth·cosim으로 측정한 뒤 순위를 비교한다.

## 질문
대리 평가기의 (면적, 사이클) 순위가 Vitis의 (csynth 면적, cosim latency) 순위와 일치하는가? 대리 평가기를 F0 사전 선별에 써도 되는가?

## 가설과 사전 판정 기준
| 기준 | Go | Pivot | Stop |
|---|---|---|---|
| 커널별 Spearman ρ 중앙값(latency, area 중 작은 값) | ≥ 0.6, 그리고 두 ρ가 모두 양수인 계열 ≥ 6/8 → F0 사전 선별로 사용 | 0.3–0.6 → 하위 분위를 버리는 거친 필터로만 사용 | < 0.3 → 대리 평가기 폐기, 전부 F1 |

0.6/0.3/6/8은 임의값이다. Kendall τ_b와 LUT 단독 ρ도 함께 보고한다.

**반례**: 높은 ρ가 `-inline`·`-loop-unroll`처럼 효과가 큰 소수 순서에서만 나올 수 있다 → 그 순서를 뺀 `rho_cycles_no_sel`로 확인한다. Vitis 쪽 결과가 거의 하나로 수렴하면(`vitis_unique`가 작으면) ρ는 정의상 불안정하다. 이식 과정(전역 배열 → 인자, LLVM 18 → 7 매핑)이 차이를 만들 수도 있다 → `mapping_table.md`의 근사 항목 수(`n_approx`)별로 나눠 본다.

## 이식과 매핑
- `common/hls_kernels.py`: 전역 배열을 top 함수 인자로 바꾸고 pragma는 넣지 않았다(preset P0). tb는 같은 본문의 소프트웨어 사본(`ref_kernel_top`)과 출력을 비교한다(정수는 정확히, 실수는 상대 1e-5). 불일치하면 1을 반환하므로 cosim PASS가 곧 기능 동치다. 입력 생성식은 대리 평가기 하네스와 같다. 32개 모두 gcc로 컴파일·자기검증 통과(`tests/test_common.py`).
- 커널 ID: `tpl_<family>_<dtype>_<S|M>`. phaseorder에 등록되지 않았으므로 **direct backend**(자체 tcl + `LLVM_CUSTOM_CMD`)로 돈다.
- 패스 매핑(LLVM 18 new PM → LLVM 7 legacy): `gen_jobs.py`가 `mapping_table.md`를 쓴다. 근사 항목은 `instcombine<no-verify-fixpoint>`→`-instcombine`, `loop-mssa(licm)`→`-licm`, `loop-unroll-full/partial`→`-loop-unroll`(legacy는 임계값에 따라 full과 runtime을 함께 하고, partial은 전역 옵션이라 쓰지 않음), `aggressive-instcombine`은 LLVM 7 스냅숏에 따라 없을 수 있음(G0가 거부하면 제거).

## 선행 조건 · 입력
G0(opt 수용표가 있으면 거부된 패스를 뺀다). direct backend가 `vitis_hls`와 `VITIS_OPT`를 찾을 수 있어야 한다.

## 건수 · 시간 · 디스크
32커널 × (BASE + 공유 순서 16개 + `-O1/-O2/-O3`) = **640 run**, **약 1.4 h**(16w). 순서 16개는 대리 평가기의 평균 사이클 순위에서 고르게 뽑아 모든 커널에 같게 쓴다. `--all-orders`면 64개(E3와 같은 풀, 2,176 run). direct backend라 디스크는 약 0.2 MB/run. E3가 같은 direct 캐시를 쓰므로 이 640건은 E3에서 다시 돌지 않는다.

## 실행
```bash
./run_gate.sh g2 16
```

## 산출물
`joined.csv`(대리 값과 Vitis 값), `per_kernel.csv`, `per_family.csv`, `fig_proxy_vs_vitis.csv`(산점도용), `mapping_table.md`, `summary.md`.

## 분석 방법
(대리 커널, 순서 ID)로 두 값을 잇고, 커널마다 Spearman/Kendall을 구한 뒤 커널 중앙값과 계열 중앙값으로 판정한다.
