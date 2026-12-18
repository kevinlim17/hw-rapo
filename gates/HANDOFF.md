# 인계: 커널 간 패스 캐시 전이 실험 (2026-12-18)

기준 문서는 `/root/vitis/results/transfer.seed.yaml`(v1.4.0)이다. 이 문서와 어긋나면 Seed를 따른다.

**사용자가 정한 것 (2026-12-18, v1.4.0):** (1) 본 표는 그대로 두고, 결과가 같은 조건을 합친 캐시를 대조 실행까지 포함한 보조 표로
세 실험 모두에 보고한다. (2) 교차 전이의 대조 실행은 64커널 전체에서 특징을 섞는다. (3) worktree는 `/root/vitis-worktrees/<작업 이름>`에 둔다.

## 현재 상태

| 단계 | 상태 | 결과 |
|---|---|---|
| 0 어댑터 수정, probe, 소규모 확인 | 완료 | `probe/ASSUMPTIONS_RESOLVED.md` |
| 1 HLSyn 내부 전이 | 완료 | `results/transfer_hlsyn_internal.json`, `results/TRANSFER_REPORT.md` |
| 2 G0, G-noise, G-proxy | 완료 | `experiments/{g0_e0a_injection,g3_noise_floor,g2_proxy_validity}/results/`, 해설 `common/report_notes/gates.md` |
| 3 Gate A, E3 phase 1과 2 | 완료 (2,386건, 실패 0) | `results/transfer_e3.json`, `results/transfer_e3_measurements.jsonl`, 채점과 검산 `experiments/t2_e3/` |
| 4 교차 전이 | 완료 (565건, 실패 5) | `results/transfer_cross{.json,_measurements.jsonl,_proposals.json}`, 채점과 검산 `experiments/t3_cross/` |
| 5 보고서 완성, 완료 조건 확인 | 완료 | `results/TRANSFER_REPORT.md`(맨 앞에 요약), 완료 조건 검사 `experiments/acceptance/check.py` (8개 모두 만족, 2026-12-18) |

opt 수용 검사: 패스 45개 중 41개를 받는다. `aggressive-instcombine`, `chr`, `typepromotion`, `vector-combine`은 거부한다.
작업 목록(`jobs.jsonl`)은 이 결과를 반영해 이미 만들어 두었다: G0 354건, G-noise 120건, G-proxy 640건, E3 phase 1 2,176건.

## 이어서 실행하기

Seed대로 24 worker, 조건당 3,600초가 기본값이다. 중단했으면 같은 명령을 다시 실행한다. 끝난 작업은 건너뛴다.

```bash
cd /root/vitis/gates
python3 -m unittest discover -s tests        # 42개, 약 1분
# 2단계
bash experiments/g0_e0a_injection/manifest.sh
./run_gate.sh g0 24
./run_gate.sh g3 24                          # 캐시를 우회한다. 결과의 cached가 모두 false인지 확인
./run_gate.sh g2 24                          # E3와 조건을 공유하므로 E3에서 재사용된다
# 3단계
./run_gate.sh ga
./run_gate.sh e3 24 --phase1-only
./run_gate.sh e3 24                          # phase 1은 건너뛰고 phase 2를 만들어 실행
```

`summary.md`와 `analyze.py`가 찍는 Go/Pivot/Stop 판정은 보고서에 옮기지 않는다. E3의 `analyze.py`는 옛 캐시 규칙(`common/retrieval.py`)을
쓰므로 그 HVR도 쓰지 않는다.

## git 사용 규칙

`/root/vitis`는 git 저장소이다(기본 브랜치 `main`). 작업마다 worktree를 만들고 `main`에서 직접 작업하지 않는다.
커밋 메시지에 Claude의 `Co-Authored-By` 줄을 넣지 않는다.

```bash
cd /root/vitis && git worktree add -b stage2-gates /root/vitis-worktrees/stage2-gates main
cd /root/vitis-worktrees/stage2-gates/gates      # 위의 명령은 여기서 실행한다
```

worktree에서 실행해도 다음은 절대 경로라 `/root/vitis`의 것을 쓴다.
- 측정 캐시와 로그, `results/`: 공유해야 캐시가 재사용된다. 따라서 새 결과 JSON과 보고서는 `/root/vitis/results`에 생기고,
  브랜치에 커밋하려면 worktree의 `results/`로 복사한다.
- `code/phaseorder`: worktree에서 고친 phaseorder를 쓰려면 `PHASEORDER_ROOT`를 지정한다. 단, `python3 -m phaseorder`는 자기 위치 기준으로
  `logs/`를 찾으므로 그 경우 기존 캐시를 쓰지 못한다.

`jobs.jsonl`과 `experiments/*/results/`는 worktree마다 따로 생긴다.

## 새로 작성할 코드

**E3 채점 (작성 완료)** (`experiments/t2_e3/run.py` → `results/transfer_e3.json`). `t1_hlsyn_internal/run.py`를 본뜬다.
1. `transfer.from_results(load_results(e3_transfer))`로 obj, tried, 실패 수, 뺀 커널을 얻는다.
2. 제안: phase 1의 조건만(BASE 제외) 후보로 쓴다. tried도 phase 1만 넘긴다. phase 2 조건은 커널마다 달라 섞으면 후보가 줄어든다.
3. 분모: phase 1과 phase 2에서 그 커널에 잰 모든 조건.
4. 순서 저장과 집합 저장의 비교: `cache_hw` 최근접 제안의 각 후보 `o`를 `o~0`, `o~1`, `o~2`(phase 2의 order_id)로 바꾼 HVR 세 번의 평균.
   다른 순열이 3개보다 적으면 있는 만큼, 없으면(`-O1`~`-O3`) 원래 후보를 쓰고 두 경우의 수를 적는다.

5. 보조 표: 같은 방법을 `proposals(distinct=True)`로 한 번 더 돌려 `rows_distinct`, `summary_distinct`에 넣는다. 생성기가 표를 만든다.
   4의 순서/집합 비교는 본 캐시에서만 한다.

**교차 전이 (작성 완료)** (`experiments/t3_cross/` → `results/transfer_cross.json`, 새 측정은 `results/transfer_cross_measurements.jsonl`).
1. 특징은 템플릿과 HLSyn을 함께 `features.align`한다. 따로 정렬하면 열이 어긋난다.
2. `train_of(t)`는 템플릿에서 `transfer.CROSS_EXCLUDE[대상 계열]`을 뺀 것이다. 반복은 세 가지 모두 3회다.
   `feats`에 64커널을 모두 넘기면 대조 실행이 전체에서 섞인다(정한 방식).
3. 본 캐시와 합친 캐시(`distinct=True`)의 `proposals` 결과를 먼저 저장한 뒤, 두 목록을 합쳐 제안된 (커널, 조건)을 `make_job(kernel, passes, cosim=info[k]["mode"] == "cosim")`으로 phaseorder에 보낸다.
   커널 이름은 `hlsyn-*` 그대로 쓰면 된다. 패스 목록은 E3의 `jobs.jsonl`에서 order_id로 찾는다.
4. 분모: 기존 130개 조건과 새 측정 전체 중 정상으로 끝난 것.

**검산**: `t1_hlsyn_internal/verify.py`는 HLSyn 원자료 형식 전용이다. 같은 방식으로 두 실험의 검산을 만든다. 제외한 템플릿이 학습 커널에 없는지도 본다.

**보고서**: `python3 -m common.transfer_report`가 세 JSON을 읽어 표를 만든다. JSON 형식은 `transfer_hlsyn_internal.json`과 같게 한다.
해설은 `common/report_notes/{e3_templates,cross}.md`에, 선행 게이트의 결과는 `gates.md`에 쓴다(있으면 자동으로 들어간다).
E3의 순서/집합 비교표도 생성기가 만든다.

## 시간과 디스크

- 실측: 템플릿 96건이 24 worker에서 274초, 건당 중앙값 46초, 최대 258초. 이 속도면 E3 phase 1은 약 1.7시간이다.
  baseline, R01, `-O3`만 잰 값이라 다른 순서에서는 달라질 수 있다.
- 선행 게이트(약 2.4시간)와 교차 전이(3.4~5시간)는 인터뷰 때의 추정이며 새로 재지 않았다. 보조 표가 추가되어 교차 전이는 이보다 길어진다. HLSyn의 새 합성은 건당 평균 420초, 중앙값 145초였다.
- 디스크 여유는 15GB이고 direct 실행은 건당 0.1MB 안팎을 남긴다.

## 1단계에서 나온, 다음 단계에 영향을 주는 사실

- HLSyn에서는 무작위 4개의 평균이 모든 캐시보다 높았다. `-loop-rotate`가 든 조건이 13개 커널 중 12개에서 항상 이득이었기 때문이다.
- 캐시의 상위 후보에 합성 결과가 같은 조건이 겹친다. 합친 변형은 보조 표로 보고한다. 합치면 HVR이 오르지만 대조 실행도 함께 올랐다.

## 지켜야 할 것

- 기존 파일 보존 확인 (끝날 때마다):
  `cd /root/vitis/results && md5sum -c --quiet transfer_prework.md5` 와
  `cd /root/vitis/logs/phaseorder && md5sum -c --quiet /root/vitis/results/transfer_prework_cache.md5`.
  두 md5 파일은 다시 만들지 않는다.
- 수정 전 코드는 `vitis-gates.tar.gz`에 있다. `TestAdapterFixes` 8개는 그 코드에서 모두 실패한다(확인함). 이 파일을 덮어쓰지 않는다.
- `ooo run`과 ouroboros 인터뷰는 root 권한 문제로 동작하지 않는다. 직접 구현한다.
