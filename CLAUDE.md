# 작업 세션 가이드

## Vitis는 이 컨테이너에 없다

`/root/Xilinx`가 보이지 않는 것이 정상이다. Vitis 2024.2는 Host에서 띄운 worker 컨테이너에만 있고, 공유 디렉터리 큐로 작업을 맡긴다.
설계·한계·Host 절차는 `container/README.md`에 있다.

```bash
export VITIS_EXEC=queue                                  # 합성, opt, clang이 필요한 모든 셸에서. 없으면 env_fail로 멈춘다
python3 /root/vitis/container/vitis_exec.py status       # worker 상태. "no worker"이면 아래 "worker가 없을 때"
python3 reproduce.py --vitis 10                          # 동작 확인, 약 2분
python3 container/vitis_exec.py run /root/Xilinx/Vitis/2024.2/lnx64/tools/clang-3.9-csynth/bin/opt --version   # 도구 직접 실행
```

환경 변수는 셸마다 새로 지정한다. 큐는 기본값이 `/root/vitis/logs/vitis-queue`이므로 `VITIS_QUEUE`는 지정하지 않는다.
기존 캐시만 읽는 평가는 worker가 꺼져 있어도 되지만 `VITIS_EXEC=queue`는 필요하다.

## 새 worktree에서

worker는 `/root/vitis-worktrees` 전체를 **읽기 전용**으로 보고, `/root/vitis/logs`와 `/root/vitis/results/vitis-gates`에만 쓴다.
worktree에서 `phaseorder`를 직접 돌리려면 `logs`를 쓰기 가능한 곳으로 연결한다. Host에서 할 일은 없다.

```bash
git worktree add -b <이름> /root/vitis-worktrees/<이름> main
mkdir -p /root/vitis/logs/worktrees/<이름>
ln -s /root/vitis/logs/worktrees/<이름> /root/vitis-worktrees/<이름>/logs
```

- 이렇게 하면 캐시가 `main`과 분리된다. 기존 캐시를 쓰려면 `evaluate(..., data_dir="/root/vitis/logs/phaseorder")`로 부른다.
- `gates/`는 기본으로 `/root/vitis`의 `phaseorder`, 캐시, `results/vitis-gates`를 쓴다. worktree에서 고친 `phaseorder`를 쓰려면
  `PHASEORDER_ROOT=<worktree>/code/phaseorder`를 준다.
- 임시 파일은 `/tmp`에 두지 않는다. worker가 보지 못한다. `TMPDIR=/root/vitis/logs/vitis-queue/tmp`를 쓴다.

## 테스트

```bash
python3 -m unittest discover -s container/tests          # Vitis 불필요, 약 40초
cd gates && python3 -m unittest discover -s tests         # 약 1분. worktree에서는 PHASEORDER_ROOT를 준다
cd code/phaseorder && VITIS_EXEC=queue TMPDIR=/root/vitis/logs/vitis-queue/tmp python3 -m unittest discover -s tests   # 약 5분, 실제 합성
```

## 결과 읽기

| 증상 | 뜻과 할 일 |
|---|---|
| `env_fail` / direct의 `error`, `unavailable` | worker가 없다. 아래 참고 |
| `worker_lost` | 도는 중에 worker가 죽었다. 자동으로 다시 뜨므로 다시 측정한다 |
| `memory`, `disk` | 자원 상한. 패스 탓이 아니다. `container/worker.json`을 본다 |
| `rejected: not shared with the worker` | worker가 보지 못하는 경로다. 위 "새 worktree에서"를 따른다 |
| `opt_fail`, `csynth_fail`, `crash` | 패스나 설계의 실패. 큐 모드에서는 캐시하지 않으므로 부를 때마다 다시 돈다 |

자원 상한은 `/root/vitis/container/worker.json`을 고치면 다음 작업부터 적용된다. 큐의 작업과 다른 세션도 함께 영향을 받는다.
로그는 `/root/vitis/logs/vitis-queue/worker.log`에 있다.

## worker가 없을 때

이 컨테이너에는 docker가 없다. 사용자에게 Host에서 다음을 실행해 달라고 한다(`<DEV>`는 이 컨테이너의 `/root`에 해당하는 Host 디렉터리).
Host를 재부팅한 뒤에도 필요하다.

```bash
cd <DEV>/vitis/container && ./worker.sh status && ./worker.sh start     # 이미지가 없으면 먼저 ./worker.sh build
```

`container/worker.py`, `vitis_exec.py`, `tool_identity.json`을 고쳐 병합했으면 `./worker.sh stop` 후 `start`,
`Dockerfile`이나 `packages.txt`를 고쳤으면 그 사이에 `build`도 필요하다.

## 지킬 것

- Vitis 도구는 `container/vitis_exec.py`(gates에서는 `config.run_tool`)로만 실행한다. `subprocess`로 직접 부르지 않는다.
- `tool_identity.json`의 경로와 해시를 바꾸지 않는다. 기존 캐시 키가 모두 달라진다.
- 여유 디스크가 적다(약 10 GB). 큐의 `tmp/`에 남긴 파일은 직접 지운다.
- 저장소가 공개이므로 Host 경로와 자격 증명을 커밋하지 않는다.
