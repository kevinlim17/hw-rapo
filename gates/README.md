# vitis-gates — HW-RAPO decision gate를 독립 실험으로 나눈 서버 실행 패키지

> **2026-12-22 기준:** G0, G-noise, G-proxy, Gate A, E3는 실제 Vitis로 돌렸고(진행과 실행 방법은 `HANDOFF.md`, 확인한 가정은 `probe/ASSUMPTIONS_RESOLVED.md`),
> 그 뒤의 전이 채점(`t1`~`t3`)과 NSGA-II gate(`n1`~`n4`, `results/NSGA2_REPORT.md`)도 끝났다. G1, G-motif, G-crash, G-impl, Gate B는 돌리지 않았고, GC, GD, H2는 stub이다.
> Vitis는 별도 worker 컨테이너에서 실행하므로 합성하는 셸에서 `VITIS_EXEC=queue`가 필요하다(`../container/README.md`).
> 아래의 가정 목록, 경로 `/root/vitis/vitis-gates`, §4의 배포 절차는 수정 전 기준이다.

2026-12-17 · Vitis HLS 2024.2 · `xc7a100tcsg324-1` @ 10 ns · Vitis 번들 LLVM 7 `opt`(legacy, `-name` 표기)

`hw-rapo-method-and-experiment-plan.md`의 gate(E-0a → E-1 → Gate A → Gate B → E-3 → Gate C → Gate D, H2)와
중간보고서 §7의 질문 6개, `REPORT.md` §7의 확장 실험 1~4를 **서로 독립된 실험 디렉터리 13개**로 나눴다.
각 디렉터리는 혼자 돌릴 수 있고, 실험끼리는 코드를 import하지 않는다. 공통 코드는 `common/`에만 있다.
실험 사이의 의존은 결과 파일(예: `alphabet.json`, `noise.json`)로만 이어진다.

> (작성 당시) 이 패키지는 서버에서 아직 한 번도 돌리지 않았다. 로컬에서는 mock backend로 전 과정을 시험했다(`tests/`).
> phaseorder의 `jobs.jsonl` 스키마와 출력 형식은 REPORT.md에 없어서 **가정**했다. 서버에서 먼저 `probe`를 돌려 고친다(§4).

## 1. Gate ↔ 실험 ↔ 상태

| ID | 디렉터리 | 대응 gate / 질문 | 이미 한 것 (REPORT·중간보고서) | 남은 것 (이 패키지가 하는 일) | 신규 건수* |
|---|---|---|---|---|---|
| G0 | `g0_e0a_injection` | E-0a, 중간 §7-Q2 | AC1–AC6 충족, adpcm·dfadd 53개 패스 단독, 빈 hook = hook 미사용 | version manifest 파일화, Σ_cand 38개의 LLVM 7 수용표(opt 단독 + 8개 커널 합성), 캐시 우회 재현성 | ≈300 |
| G-noise | `g3_noise_floor` | 중간 §7-Q5 | 없음(캐시 때문에 반복 측정이 없었음) | 캐시 우회 5회 반복 → τ(`noise.json`). 다른 실험의 5% 기준을 대체 | 120 |
| G1 | `g1_e1_survival` | E-1, 중간 §7-Q3 | 섞은 순서 6개 × 8커널, 붕괴 48→27→19 | Σ_final 위 무작위 순서 64개 + 같은 다중집합 순열 대조(H2b형) | ≈970 |
| G-motif | `g4_order_motifs` | REPORT §7 #1, #3 | 11개 패스 쌍(adpcm·dfadd) | 6개 패스 길이 3 순열 120개(가산 vs 묻힘), 단독·쌍을 나머지 6커널로 확대 | 250 (+1,200) |
| G-crash | `g5_adpcm_crash_min` | REPORT §7 #4 | `-O2` 펼친 목록에서 segfault 1건 관찰 | 재현 확인 → 병렬 ddmin → 1-minimal 조합, 순열 점검 | 100–250 |
| G-impl | `g6_impl_check` | REPORT §7 #2, 한계 §6 | `atax` 1건 impl 시간(220 s)만 | 결과 군집마다 대표 순서를 `--impl`로 재측정 | ≤48 impl |
| G-proxy | `g2_proxy_validity` | 중간 §7-Q1 | 대리 평가기(LLVM 18) 10,782건 | 8개 템플릿 계열 32커널 Vitis 이식 + tb, 대표 순서 16개 + -O1/2/3 → Spearman | 640 |
| GA | `ga_gate_a_baselines` | Gate A (H1-S 공정성) | 없음 | HW / HW-비트폭제외 / IR-opcode(RAPO-style L4) / structure-lite(DAPO-SR L4) 표현 + 같은 backend 연결 | 0 |
| E3 | `e3_transfer` | E-3, 중간 §7-Q4 | 대리 평가기 E2(HVR 0.91–0.95) | Vitis F1로 LOFO HVR, 비트폭 절제, **순서 vs 집합 캐시** 절제 | 1,536 + ≈700 |
| GB | `gb_gate_b_oracle` | Gate B | 없음 | 계열 medoid target에 NSGA-II(3 seed) → O_f, 적정성 감사 (개발 계열 파일럿) | ≈6,100 |
| GC | `gc_full_hvr` | Gate C (H1, H1-S, H1-M) | — | **stub**: freeze 전에는 job 생성 거부. 분석기(nAUC, sign-flip, Holm, 판정)는 완성 | — |
| GD | `gd_break_even` | Gate D (H1-D) | — | **stub**: N* 계산기 완성, 입력은 GC 비용 로그 | — |
| H2 | `h2_sched_boundary` | H2 | — | **stub**: pragma level 커널 변형이 먼저 필요 | — |

\* 캐시 적중을 빼기 전 신규 실행 추정치. REPORT 실험과 겹치는 job은 phaseorder 캐시가 즉시 돌려준다.

## 2. 의존 DAG

```mermaid
flowchart LR
  P[probe<br/>스키마 확인] --> G0[G0 E-0a<br/>alphabet.json]
  G0 --> N[G-noise<br/>noise.json τ]
  G0 --> G1[G1 E-1 생존]
  G0 --> M[G-motif]
  G0 --> C[G-crash]
  G0 --> X[G-proxy<br/>32커널 이식]
  N -. τ .-> G1
  N -. τ .-> M
  N -. τ .-> I
  G1 --> I[G-impl]
  M --> I
  X --> A[Gate A<br/>표현·backend]
  X --> E3[E3 전이<br/>+ 집합 절제]
  A --> E3
  A --> B[Gate B oracle]
  E3 --> GC[Gate C stub]
  B --> GC
  GC --> GD[Gate D stub]
  GC --> H2[H2 stub]
```

점선은 "있으면 쓰는" 의존이다. `noise.json`이 없으면 분석기는 중간보고서의 5% 기준을 쓰고 summary에 그렇게 적는다.

## 3. 권장 실행 순서와 예산

처리량은 REPORT §2 기준 16 worker에서 시간당 약 450건(24 worker는 약 1.4배로 보수 추정). 캐시 적중은 빼지 않았다.

| 순서 | 실험 | 명령 | 신규 실행 | 시간(16w) | 디스크** |
|---|---|---|---|---|---|
| 0 | probe | `./run_gate.sh probe` | 0 | 5분 | 0 |
| 1 | G0 | `experiments/g0_e0a_injection/manifest.sh; python3 experiments/g0_e0a_injection/opt_sweep.py; ./run_gate.sh g0 16` | ≈300 | 0.7 h | ≈1.5 GB |
| 2 | G-noise | `./run_gate.sh g3 16` | 120 | 0.3 h | <0.1 GB |
| 3 | G1 | `./run_gate.sh g1 24` | ≈970 | 2.2 h (24w 1.5 h) | ≈4.9 GB |
| 4 | G-motif A | `./run_gate.sh g4 24` | ≈250 | 0.6 h | ≈1.3 GB |
| 5 | G-crash | `./run_gate.sh g5 16` | 100–250 | 0.5–1 h | ≈1 GB |
| 6 | G-proxy | `./run_gate.sh g2 16` | 640 | 1.4 h | ≈0.1 GB |
| 7 | G-impl | `./run_gate.sh g6 8` | ≤48 | 0.3–0.5 h | ≈0.5 GB |
| 8 | Gate A | `./run_gate.sh ga` | 0 | 수 분 | 0 |
| 9 | E3 | `./run_gate.sh e3 16` | ≈2,200 | 4.9 h | ≈0.5 GB |
| 10 | (선택) G-motif B | `python3 experiments/g4_order_motifs/gen_jobs.py --part b && ./run_gate.sh g4 24` | ≈1,200 | 2.7 h | ≈6 GB |
| 11 | Gate B | `./run_gate.sh gb 24` | ≈6,100 | 13.7 h (24w ≈9.8 h) | ≈1.2 GB |

- **핵심 경로(0–9)**: 약 11.5시간. G-motif B와 Gate B까지 포함하면 약 28시간.
- \*\* 디스크: phaseorder backend는 run당 로그 크기를 모른다. 계획값은 5 MB/run(`VG_EST_MB_PER_RUN`), runner는 시작할 때 `logs/phaseorder/runs/`에서 **실측한 평균**으로 바꿔 계산한다. direct backend는 run당 약 0.2 MB만 남긴다.
- ⚠️ 5 MB/run이 맞다면 phaseorder 경로 합계(≈15 GB)가 여유 17 GB − 하한 3 GB를 넘는다. probe의 "MB per run" 값을 먼저 보고, 필요하면 오래된 run 로그를 압축·이동한 뒤 G-motif B를 돌린다. runner는 chunk(기본 48건)마다 3 GB 하한을 다시 확인하고 넘으면 멈춘다. 끝난 job은 남고, 다시 실행하면 이어서 돈다.

## 4. 서버 배포와 첫 실행

```bash
# 로컬(맥)에서
scp vitis-gates.tar.gz <server>:/root/vitis/
# 서버(Docker, root)에서
cd /root/vitis && tar xzf vitis-gates.tar.gz && cd vitis-gates
./run_gate.sh probe                 # 읽기 전용. --with-eval 을 붙이면 dfadd 기준 1건(캐시 적중 예상)만 돌린다
less probe/probe_report.txt         # 아래 '가정 목록'을 실제 값으로 고친다
./run_gate.sh test                  # Vitis 없이 도는 단위·통합 테스트 (30개)
./run_gate.sh g0 16 --dry-run       # 건수·시간·디스크 추정만 출력
```

### 아직 확인하지 못한 가정 (모두 `# ASSUMPTION` 주석, 한 곳씩만 고치면 된다)

| 가정 | 위치 | probe에서 볼 항목 |
|---|---|---|
| phaseorder `jobs.jsonl` 한 줄 = `{"kernel": str, "passes": [flag,...]}` (+`"impl": true`) | `common/phaseorder_adapter.py: to_phaseorder_job` | "batch: how jobs are read" |
| `batch`가 결과를 stdout에 한 줄씩 JSON으로 출력(아니면 run 디렉터리의 `*.json`을 읽음) | `PhaseorderBackend._batch`, `_scan_run_dirs` | "one existing run dir", `--with-eval` |
| 결과 key 이름(latency/cycles, LUT, backend IR hash 등) | `ALIASES` | "result dict keys" |
| 캐시 우회 방법 — 기본은 **direct backend로 우회**(확실히 새로 실행). phaseorder에 `--no-cache`나 환경변수가 있으면 `VG_NOCACHE_MODE=flag|env` | `NOCACHE_MODE` | "cache switches" |
| `--impl` job은 `phaseorder eval --impl`로 한 건씩 실행 | `PhaseorderBackend.run` | "impl flag" |
| Vitis opt 경로 `/root/Xilinx/Vitis/2024.2/lnx64/tools/clang-3.9-csynth/bin/opt`, 옆에 `clang`, `llvm-dis` | `common/config.py: VITIS_OPT` (env `VITIS_OPT`) | "Vitis opt / llvm-dis" |
| 벤치 커널 소스 위치 `phaseorder/kernels/<k>/` (direct backend·Gate A 특징용) | `common/vitis_direct.py`, `common/irsrc.py` (env `VG_BENCH_SRC`) | "KERNELS registry" |
| direct backend tcl의 hook 표기와 리포트 경로(`syn/report/csynth.xml`, `sim/report/<top>_cosim.rpt`, 백엔드 IR `a.o.3.bc`) | `common/vitis_direct.py` | "LLVM_CUSTOM hook" |
| `settings64.sh` 위치 | `common/run_common.sh` (env `VG_SETTINGS`) | "Vitis opt / settings" |

## 5. 구조

```
vitis-gates/
  run_gate.sh                 list | probe | test | <id> [args]
  probe/probe.sh              읽기 전용 스키마·경로 조사 → probe_report.txt
  common/                     공유 코드 (순수 Python 표준 라이브러리, numpy 불필요)
    phaseorder_adapter.py     job 스키마 변환, 결과 정규화, phaseorder backend   ← 가정은 여기에만
    vitis_direct.py           자체 tcl + LLVM_CUSTOM_CMD backend (tpl_* 커널, 캐시 우회)
    mock_backend.py           테스트용 가짜 평가기 (REPORT의 정성적 사실을 흉내, 수치는 가짜)
    runner.py                 재시작 가능·디스크 하한·chunk 실행기
    disk_guard.py config.py   3 GB 하한, 경로, 처리량 상수
    passes.py alphabet.py     Σ_cand 38개, LLVM 18→7 매핑, 모티프·쌍 집합
    hls_kernels.py            8개 템플릿 계열 32커널의 Vitis 이식 + 자기검증 tb
    features.py irsrc.py      -O0 IR 특징 (HW / 비트폭 제외 / opcode / structure-lite)
    retrieval.py pareto.py    k-means 군집 캐시, LOFO, HV(N차원), HVR, nAUC
    stats.py nsga2.py ddmin.py Spearman/Kendall/sign-flip/Holm, NSGA-II, ddmin
    qor.py results_io.py expkit.py o2list.py seqgen.py
  experiments/<id>/           README.md gen_jobs.py run.sh analyze.py (+ 전용 driver)
    results/                  results.jsonl(원자료) summary.md *.csv fig_*.csv(그림용)
    logs/                     run_*.log
  data/                       중간보고서 대리 평가기 결과(LLVM 18, tail=none)와 순서 64개
  tests/                      python3 -m unittest discover -s tests
```

모든 `run.sh`의 공통 인자: `./run.sh [WORKERS] [--backend phaseorder|direct|mock] [--dry-run] [--regen] [--no-analyze]`.
`--backend mock`으로 서버 없이 전 과정을 시험할 수 있다(수치는 가짜이므로 보고하지 않는다).

## 6. 사전 등록 원칙

- 각 README의 판정 기준은 결과를 보기 전에 썼다. 기준을 바꾸면 그 실험은 탐색적(exploratory)으로 표시한다.
- 중간보고서의 "상대 범위 5%"와 "결과 3개 이상"은 임의값이다. 다시 쓰되 그렇다고 적었고, G-noise가 `noise.json`(τ = max(3 × 최대 반복 편차, 1% 실용 하한))을 만들면 분석기가 그것을 쓴다.
- 모든 README에 "반례" 줄을 두었다. 양성 결과의 가장 그럴듯한 대안 설명과, 그것을 가르는 대조군을 적는다.
- 판정 단위: 커널(G0–G-impl), 계열(GA–GC). 변형(variant)을 독립 표본으로 세지 않는다.
