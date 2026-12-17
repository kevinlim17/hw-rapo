# G0 · E-0a — Vitis 주입 호환성 재검증과 alphabet 확정

## 상태
- **이미 함(REPORT §3)**: AC1 기준 순서 8/8 통과, AC3 성공 실행 cosim 전부 통과, AC4 실패 상태 코드, AC5 캐시, AC6 빈 hook = hook 미사용(수치·백엔드 IR 해시 8/8 일치). `adpcm`·`dfadd`에서 53개 패스 단독 측정, 섞은 순서의 IR 차이(opt 직후 48개).
- **남은 것**: ① version manifest를 파일로 남기기 ② proposal의 Σ_cand 38개(Tier A/B/C)와 배제 확인용 7개가 LLVM 7 opt에서 받아들여지는지(opt 단독) ③ 그 패스들이 8개 커널 모두에서 csynth·cosim을 통과하는지 ④ 캐시를 우회한 재현성(같은 입력 두 번 → 같은 수치·백엔드 IR 해시).

## 질문
고정한 Vitis 2024.2·LLVM 7·`xc7a100t`·10 ns에서, 외부 패스 순서 주입이 재현 가능하고 기능을 보존하는가? 실제로 쓸 수 있는 alphabet Σ_final은 무엇인가?

## 가설과 사전 판정 기준
| 기준 | Go | Pivot | Stop |
|---|---|---|---|
| Σ_cand 38개 중 opt 수용 + 8개 커널 csynth/cosim 통과 | ≥ 30 | < 30 → alphabet 축소 후 진행 | — |
| 캐시 우회 2회 실행의 수치·백엔드 IR 해시 일치 | 100% | — | 하나라도 불일치 (중간보고서 H1과 같은 기준) |
| 성공한 실행의 cosim 불일치 | 0 | — | ≥ 1 |

30/38은 임의로 정한 값이다(약 80%). 단독 효과가 없는 패스는 Σ에서 빼지 않는다. `-gvn`·`-simplifycfg`는 쌍으로만 효과가 났다(REPORT §5.4). survival mask M은 G1이 정한다.

**반례**: "재현 100%"는 캐시가 같은 결과를 돌려준 탓일 수 있다. 그래서 repro job은 `no_cache=True`이고, 기본 설정에서는 direct backend(매번 새 프로젝트)로 간다. summary의 `backends` 열에서 확인한다.

## 선행 조건 · 입력
- probe로 adapter 가정을 고친 상태. `VITIS_OPT`가 실제 경로를 가리킴.
- 프런트엔드 IR: `VG_FRONTEND_IR` glob(phaseorder가 저장한 IR). 없으면 `opt_sweep.py`가 Vitis clang으로 템플릿 커널 8개를 `-O0`으로 컴파일해 쓴다.
- 재현성 job(direct backend)에는 벤치 소스(`VG_BENCH_SRC`)가 필요하다. 모르면 `VG_NOCACHE_MODE`를 phaseorder 방식으로 바꾸거나 repro를 G-noise의 `tpl_*` 결과로 대신한다.

## 건수 · 시간 · 디스크
- opt 단독: 45 패스 × IR 8개 = 360회 opt 실행, 수 분, 디스크 거의 0.
- 합성: 기준 8 + 단독 8 × 45 = 368 + 재현 18 = 386 job. adpcm·dfadd 단독은 REPORT와 겹쳐 캐시 적중 → 신규 약 300건, **약 0.7 h**(16 worker).
- 디스크: 약 300 × 실측 MB/run (5 MB 가정 시 1.5 GB).

## 실행
```bash
cd /root/vitis/vitis-gates
experiments/g0_e0a_injection/manifest.sh             # version_manifest.json
python3 experiments/g0_e0a_injection/opt_sweep.py    # opt_sweep.json (합성 없음)
./run_gate.sh g0 16 --regen                          # opt_sweep 결과로 거부된 패스를 빼고 job 재생성 후 실행
```

## 산출물 (`results/`)
`version_manifest.json`, `opt_sweep.json`, `results.jsonl`, `pass_table.csv`, `repro.csv`, **`alphabet.json`**(Σ_final, 다른 실험이 읽음), `fig_alphabet.csv`(패스별 ok/fail/효과 커널 수), `summary.md`.

## 분석 방법
패스별로 opt 수용 비율, IR 변경 비율, 커널별 합성 상태, 기준과 수치가 다른 커널 수를 센다. Σ_final = Σ_cand ∩ (opt 수용) ∩ (8개 커널 모두 ok). 재현성은 (커널, 순서)마다 상태·백엔드 IR 해시·5개 지표가 모두 같은지 본다.
