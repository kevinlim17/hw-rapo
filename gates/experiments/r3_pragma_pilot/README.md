# pragma 파일럿

## 상태
끝남(2026-12-24). 21개 커널 × 3 level × 29조건 = 1,827회. 탐색적이며 수치만 낸다(`results/round3.seed.yaml` v1.0.0).
전체/축소 pragma 측정은 범위 밖이고, 그 비용 추정은 `results/ROUND3_REPORT.md`의 `## 남은 결정` 절에 있다. 결정(2026-12-24):
HLSyn L2를 뺀 축소 집합(14,848회)을 별도 작업으로 잰다.

## 질문
pragma level L−1, L1, L2에서 패스 효과는 얼마나 견고한가? 전체 측정은 얼마나 드는가?

## 규칙
- level: L−1은 `config_compile -pipeline_loops 0`, L1은 PIPELINE II=1, L2는 L1에 ARRAY_PARTITION cyclic(인수 ≤ 16)을 더한다.
  L0은 기존 측정이다. 변형과 배치표는 `variants`가 64개 커널 전부에 대해 만든다(`results/pragma_placement.json`).
- 파일럿 커널: 계열마다 kernel id 정렬 첫 커널(템플릿 8, HLSyn 13). 측정 방식(cosim 또는 csynth 추정)은 각 커널의 L0과 같다.
- 적용 확인: csynth.xml의 루프 이름으로 대상 루프를 찾는다. C 레이블이 있으면 레이블, 없으면 `VITIS_LOOP_<줄>_<n>`, 평탄화된
  이름은 그 일부로 맞춘다.
- 실행당 3,600초 제한(timeout). worker의 메모리 상한에 9.3 GB에서 두 번 이상, 24 GB로 올린 재측정에서 다시 걸린 실행은
  `results/memory.jsonl`에 시도별(상한, 최대 메모리)로 적고 status `memory`로 센다.

## 실행
```bash
cd gates
python3 experiments/r3_pragma_pilot/run.py variants        # 변형과 배치표, 합성 없음
python3 experiments/r3_pragma_pilot/run.py plan
python3 experiments/r3_pragma_pilot/run.py measure         # 재개 가능; --suite/--from/--skip/--name으로 나눠 돌릴 수 있다
python3 experiments/r3_pragma_pilot/run.py record-memory   # 메모리 상한에 걸린 실행을 worker.log에서 모아 기록
python3 experiments/r3_pragma_pilot/run.py score           # -> results/pragma_pilot.json, results/pragma_placement.json
python3 experiments/r3_pragma_pilot/verify.py
python3 experiments/r3_pragma_pilot/report.py              # ROUND3_REPORT.md의 pragma 파일럿, 남은 결정 절
```

## 결과
1,827회 중 ok 1,654, timeout 149, csynth_fail 13, memory 8, opt_fail 3. 전체 집합(19,008회) 예상은 24 worker로 약 91 h,
디스크 약 21.9 GB이고 대부분 HLSyn L2에서 나온다. 수치는 `results/ROUND3_REPORT.md`의 두 절에 있다.

## 측정 기록
- 상한 9.3 GB에서 메모리로 실패한 11회를 상한 24 GB로 다시 쟀다(2026-12-24 18:43–21:20). `hlsyn-nw` 3회는 opt 단계가 3,600초를
  넘겨 timeout, 나머지 8회는 다시 메모리로 끝났다(최대 21.8–22.4 GB). 그 밖의 실행은 모두 9.3 GB에서 쟀다.
- `hlsyn-correlation` L2는 실행당 작업 디스크가 약 750 MB여서 16개가 동시에 돌 때 디스크가 거의 찼다. 그 실행들을 취소하고 3개씩
  다시 쟀다. 취소된 실행은 결과로 남기지 않았고 작업 디렉터리는 지웠다.
- worker가 디스크 부족(3 GB 아래)으로 받지 않은 `hlsyn-adi` L2 13회는 결과로 남기지 않고 다시 쟀다.
