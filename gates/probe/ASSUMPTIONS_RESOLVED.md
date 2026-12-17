# 확인한 어댑터 가정 (2026-12-18)

| 항목 | 원래 코드 | 실제 | 고친 곳 |
|---|---|---|---|
| batch 입력의 key | `passes` | `pass_seq` | `phaseorder_adapter.to_phaseorder_job` |
| `hlsyn-*` 커널 이름 | 이름 그대로 | 소스 디렉터리 경로를 줘야 찾는다 | 같은 함수, `config.bench_dir` |
| 캐시 우회 | direct backend로 보냄 | `--no-cache`(호출 전체에 적용) | `PhaseorderBackend.run`이 작업을 나눠 호출 |
| 결과 key | `latency`, `backend_ir_hash` 등 | `latency_cosim_cycles`, `post_backend_ir_hash`, `elapsed_s` 등 | `ALIASES` |
| cosim 불일치 | `cosim_fail`에 합침 | `cosim_mismatch`로 구분 | `_status`, direct backend |
| 실행 로그 | `code/phaseorder/logs/...` | `/root/vitis/logs/phaseorder/runs` | `config.RUNS_LOG_DIR` |
| 벤치 소스 | `kernels/`, `top.txt` | `benchmarks/`, `benchmarks_hlsyn/`, `kernel.json` | `config.bench_dir`, direct backend |
| Vitis 실행 | `vitis_hls -f run.tcl` | `vitis-run --mode hls --tcl run.tcl` | `vitis_direct.run_vitis` |
| 번들 opt, clang, llvm-dis | 그대로 실행 | `LD_LIBRARY_PATH=.../lib/lnx64.o` 필요 | `config.tool_env`, opt 래퍼 |
| direct의 latency | cosim 평균 | cosim 최댓값 | `parse_cosim_rpt` |
| direct의 캐시 키 | Vitis 버전, opt 해시, cosim 여부 없음 | 추가 | `DirectBackend.cache_key` |
| E3 phase 2의 후보 | 옛 정렬 규칙 | Seed 규칙(HW 특징, k=3, 최근접 정렬) | `e3_transfer/gen_jobs.py` |
| `opt_sweep`의 "IR 바뀜" | 입력 파일과 비교 | 패스 없이 통과시킨 출력과 비교 | `g0_e0a_injection/opt_sweep.py` |

실제 Vitis로 확인한 것: 템플릿 3커널 x 2순서에서 direct와 phaseorder의 수치가 같았고, 템플릿 32커널의 baseline, R01, `-O3` 96건이 모두 성공했다.
