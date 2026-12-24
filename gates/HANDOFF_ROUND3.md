# 인계: 3차 실험 (2026-12-23)

기준 문서는 `results/round3.seed.yaml`(v1.0.0, `seed_9a2fb50d5a51`)이다. 이 문서와 어긋나면 Seed를 따른다.
작업 세션 안내(Vitis worker, worktree, 테스트)는 저장소 맨 위의 `CLAUDE.md`에 있다.
전이 실험(2026-12-18)의 단계와 명령은 `HANDOFF.md`에 그대로 있다.

## 현재 상태

| 항목 | 상태 | 결과와 위치 |
|---|---|---|
| 3차 Seed | 완료, PR #5 | `results/round3.seed.yaml` |
| C3 장치 용량 제약 재채점 | 완료, PR #6·#7 (2026-12-22) | `results/c3_feasible.json`, `results/ROUND3_REPORT.md`의 `## C3`, `gates/experiments/r3_c3_feasible/` |
| 실험 상태 페이지 | 완료, PR #8 (2026-12-23) | `docs/status.html`, 생성기 `docs/status/` |
| C4 impl 점검 | 계획 | `results/impl_check.json`, `gates/experiments/r3_c4_impl/` |
| C2 stencil 다중 시드 | 계획 | `results/seeds_stencil.json`, `gates/experiments/r3_c2_seeds/` |
| C1 유전자 범위 탐침 | 계획 | `results/genome_probe.json`, `gates/experiments/r3_c1_genome/` |
| N2 순서 순열 대조 | 계획 | `results/perm_control.json`, `gates/experiments/r3_n2_perm/` |
| pragma 파일럿 | 계획 | `results/pragma_pilot.json`, `results/pragma_placement.json`, `gates/experiments/r3_pragma_pilot/` |
| 완료 조건 검사 | 없음 | `gates/experiments/r3_acceptance/check.py` (AC8) |

C3에서 고정된 것:
- `results/c3_feasible.json`의 sha256은 `21c2087c4e802f65a5c51e038272ebf7b6658645d527cab18ad0f9da7359e0b8`이다.
  나머지 다섯 실험의 결과 JSON은 이 값을 `c3_sha256`으로 담는다. 이 파일은 다시 쓰지 않는다(Seed 제약 7).
- 장치에 들어가는 점이 없는 여지 커널은 hlsyn-aes 하나다. 제약 표에서 빠지고 파일럿 비용 표에만 든다(공통 검산 규칙 (e)).
- 작업 전 md5 목록 `results/round3_prework.md5`, `results/round3_prework_cache.md5`는 C3에서 만들었다. 다시 만들지 않는다.

## 다음에 할 일

Seed 제약 7의 순서를 따른다. C3가 끝났으므로 파일럿과 C4, C2, C1, N2를 함께 돌린다.
24 worker는 batch마다 (실험별 작업 수 × 이미 잰 작업당 평균 시간)에 비례해 나눈다(제약 3).

1. **worktree와 브랜치.** 남은 실험은 모두 브랜치 `round3-exps`(worktree `/root/vitis-worktrees/round3-exps`, logs 연결됨)에서
   진행하고, 끝나면 PR #9 하나로 main에 병합한다(사용자 결정, 2026-12-23). PR #9는 실험이 끝날 때까지 draft로 둔다.
   ```bash
   cd /root/vitis-worktrees/round3-exps
   export VITIS_EXEC=queue PHASEORDER_ROOT=/root/vitis-worktrees/round3-exps/code/phaseorder
   export TMPDIR=/root/vitis/logs/vitis-queue/tmp
   python3 /root/vitis/container/vitis_exec.py status      # "no worker"이면 CLAUDE.md의 "worker가 없을 때"
   ```
   실험 하나가 끝날 때마다 이 브랜치에 커밋한다. push는 매번 사용자에게 묻는다.
2. **드라이버 공통 코드부터.** 다섯 드라이버가 같이 쓸 부분을 먼저 만들면 중복이 준다.
   - 재개(제약 4): 기록된 timeout, csynth_fail, opt_fail, crash는 다시 내지 않는다. env_fail, worker_lost, memory는 결과에 남기지 않고 다시 잰다.
     disk를 받으면 새 작업을 내지 않고 0이 아닌 코드로 끝난다. 시작할 때 자기 r3 작업 id로 남은 디렉터리를 지운다.
   - 잘린 JSONL(제약 5): 마지막 줄만 `<파일>.torn`으로 옮기고 다시 잰다. 중간 줄이 깨졌으면 멈춘다. 공용 `read_jsonl`은 바꾸지 않는다.
   - `c3_sha256`이 다르면 새 측정 없이 멈추고 `--rescore`로만 다시 채점한다(제약 7).
3. **실험별 정의.** 감사 정의 원문은 Seed 제약 21에, 결과 내용은 AC2~AC6에 있다.
   - C4: 지정된 점을 Vivado impl로 2회 잰다. impl 제한 시간은 5,400초(`VG_IMPL_TIMEOUT_S`)다.
   - C2: hlsyn-stencil-2d/3d, 시드 20260930~20260934.
   - C1: 템플릿 4커널. ddmin은 explained가 거짓인 커널에만 돌린다.
   - N2: Gate 2 전면 집합 42개 × 무작위 순열 5개 = 210 실행.
   - 파일럿: 21커널 × L−1/L1/L2 × 29조건 = 1,827 실행. 변형과 배치표는 64커널 전체를 합성 없이 만든다(제약 10~17).
     L−1은 캐시 키에 태그를 더하되 기존 키 13,873개와 SCHEMA=2는 바꾸지 않는다(제약 11).
4. **실험마다 상태 페이지 갱신.** 실험 하나를 커밋할 때 `docs/status/nodes.yaml`에서 그 노드의 status(planned→done),
   numbers(결과 JSON 필드), `pr`(모두 9)을 고치고 `python3 docs/status/build.py`로 페이지를 다시 만들어 함께 커밋한다.
   PR #9가 main에 병합되기 전에는 check.py가 `pr: 9`를 검사하지 않고 건너뛴다.
   안 하면 gates 테스트(`test_status_page.py`)가 실패하고 무엇을 고칠지 알려 준다.
   새 `r3_<항목>_*` 디렉터리는 그 항목의 노드에 이미 묶여 있다. 규칙은 `docs/status/README.md`에 있다.
5. **보고.** `results/ROUND3_REPORT.md`에 절을 더한다. 절을 갈아 끼우는 도구는 `gates/common/round3_report.py`이고,
   `gates/experiments/r3_c3_feasible/report.py`가 예시다. 판정 없이 수치만 쓰고 '탐색적'으로 표시한다.
   README의 Q 표 주석 행, `reproduce.py`의 인용 수치 대조, `r3_acceptance/check.py`는 마지막에 만든다(AC8, AC10).
6. **끝.** 파일럿 예상치가 `## 남은 결정` 절에 있고 파일럿 밖 pragma 실행이 없으면 이 Seed가 끝난다.
   전체/축소 측정은 사용자가 수치를 본 뒤 정하고 Seed v1.1.0의 `metadata.changes`에 기록한다.

## 확인 명령

```bash
cd /root/vitis/results && md5sum -c --quiet round3_prework.md5 transfer_prework.md5
cd /root/vitis/logs/phaseorder && md5sum -c --quiet /root/vitis/results/round3_prework_cache.md5 \
  && md5sum -c --quiet /root/vitis/results/transfer_prework_cache.md5
cd /root/vitis/gates && VITIS_EXEC=queue python3 -m unittest discover -s tests   # 83개, 약 1분
python3 /root/vitis/reproduce.py
python3 /root/vitis/docs/status/check.py
python3 /root/vitis/gates/experiments/r3_c3_feasible/verify.py
```

worktree에서는 `/root/vitis` 대신 그 worktree 경로를 쓰고 `PHASEORDER_ROOT`를 준다. 캐시 md5는 항상 `/root/vitis/logs/phaseorder`에서 검사한다.

## 알아 둘 것

- **디스크.** 2026-12-23 기준 `/root` 여유가 약 7.7 GB다. 3 GB 아래로 내려가면 worker가 작업을 시작하지 않는다(`container/worker.py:390`).
  파일럿과 impl이 함께 돌면 여유가 빠르게 준다. 큐 `tmp/`와 `results/vitis-gates/direct/proj`의 잔여물은 직접 지운다(AC9).
- **Ouroboros.** `ooo run`은 이 컨테이너에서 시작되지 않는다(Git 2.34.1, 2.36 이상 필요). `ooo interview` MCP는 root에서 거부된다.
  지금까지는 Seed만 Ouroboros로 만들고 실행은 세션에서 직접 했다.
- **쌓인 PR.** 다른 브랜치를 base로 연 PR은 base가 먼저 병합돼도 main으로 바뀌지 않을 수 있다(PR #6 사례). 병합 전에 base를 확인한다.
- **Python.** 기본 `python3`(miniconda)에는 PyYAML이 없다. YAML을 읽는 일회성 스크립트는 `/usr/bin/python3`로 돌린다. 저장소 코드는 표준 라이브러리만 쓴다.
- **인터뷰 기록.** `/root/vitis/logs/interviews/round3-interview-ledger.md`는 커밋되지 않는 로컬 파일이다. 실행에 필요한 내용은 Seed에 모두 옮겼다.
- **열린 지적.** Seed 자문 QA(0.70)의 남은 새 지적은 무릎점 거리 동률 처리와 오래 없는 worker의 멈춤 조건이다.
  상태 페이지는 `main`의 1차 부모 줄에 오지 않는 잘못된 PR 번호(예: #6)를 잡지 못한다.
