# Vitis worker 컨테이너

Vitis HLS/Vivado 2024.2를 별도 컨테이너에서 실행한다. 작업 컨테이너의 Python 코드는 공유 디렉터리에 작업 파일을 쓰고, Host에서 띄운
worker가 그것을 실행해 결과를 돌려준다. 명세: `../results/vitis-container.seed.yaml`.

```
작업 컨테이너                          공유 디렉터리                       worker 컨테이너 (네트워크 없음)
phaseorder, gates                     logs/vitis-queue/                   worker.py
  └ vitis_exec.run(cmd) ── job.json ─▶ jobs/<id>/ ─────────────────────▶ prlimit + taskset + vitis-run / opt / clang / llvm-dis
      캐시, 캐시 키, 결과 해석 ◀─ result.json ─                             /root/Xilinx (읽기 전용)
```

| 파일 | 역할 | 실행 위치 |
|---|---|---|
| `vitis_exec.py` | 모든 Vitis 도구 실행이 거치는 모듈. 로컬과 큐가 같은 인터페이스 | 작업 컨테이너 |
| `worker.py`, `worker.json` | 큐를 처리하는 상주 프로세스와 자원 상한 | worker |
| `tool_identity.json` | Vitis 경로, 버전, opt 해시. 캐시 키의 재료 | 양쪽 |
| `Dockerfile`, `packages.txt` | 이미지. 베이스는 digest로, 패키지 54개는 버전으로 고정 | Host |
| `worker.sh`, `move_install.sh` | 이미지 빌드, worker 시작·중지, 설치본 이동·복구 | Host |
| `verify.py`, `isolation_probe.py` | 실제 Vitis로 하는 검증 | 작업 컨테이너 |
| `tests/` | Vitis 없이 도는 worker 테스트 | 작업 컨테이너 |

## 사용

```bash
export VITIS_EXEC=queue          # 없으면 로컬 실행(기본값)
python3 container/vitis_exec.py status
python3 reproduce.py --vitis
```

- 큐 위치는 `VITIS_QUEUE`로 바꾼다(기본값 `/root/vitis/logs/vitis-queue`). 다른 checkout의 worker를 쓸 때 필요하다.
- worker는 시작할 때 지정한 checkout만 본다. `/tmp`는 보이지 않으므로 큐 모드의 임시 파일은 큐의 `tmp/` 아래에 둔다.
- 큐 모드에서 새로 생긴 `opt_fail`, `csynth_fail`, `crash`는 캐시에 쓰지 않는다. 자원 상한 때문에 생긴 실패가 섞일 수 있기 때문이다.
  이미 있는 실패 캐시는 그대로 읽는다.
- 환경 문제(메모리, 디스크, worker 없음·중단, 잘못된 작업 파일)는 로그를 해석하기 전에 `env_fail`(direct backend는 `error`)로 보고한다.

## 자원 상한: `worker.json`

작업을 시작할 때마다 다시 읽으므로 재시작이 필요 없다. 이미 도는 작업에는 적용되지 않는다. 파일이 잘못되면 마지막 정상값을 쓰고
`worker.log`에 `config_ignored`를 남긴다. 컨테이너를 처음 띄울 때 잘못되어 있으면 시작을 거부한다.

| 항목 | 기본값 | 뜻 |
|---|---|---|
| `synth_slots` | 24 | 동시에 도는 vitis-run·Vivado 작업 수 |
| `tool_slots` | 8 | 동시에 도는 opt·clang·llvm-dis 수 |
| `cpu_cores` | 48 | 모든 작업이 함께 쓰는 코어 수. 서버의 코어보다 크면 있는 만큼 쓴다 |
| `vm_limit_gb` | 9.3 | 프로세스 하나의 가상 메모리 상한(1e9 바이트) |
| `min_free_gb` | 3 | 디스크 여유가 이보다 적으면 새 작업을 거부한다(1e9 바이트) |

`vm_limit_gb`의 근거: 로컬에서 10개 조건과 impl 1건을 돌렸을 때 가장 큰 값은 링커 `lld`의 7.41 GB였다(그다음은 impl의 Vivado 2.68 GB).
명세의 규칙대로 1.25배인 9.3 GB를 쓴다. `lld`는 코어 수에 비례해 가상 메모리를 잡으므로, 48코어로 제한한 worker에서는 3.9 GB였다.

## Host에서 할 일

`<DEV>`는 작업 컨테이너의 `/root`에 해당하는 Host 디렉터리다. 스크립트는 자기 위치에서 이 값을 알아낸다. 여유 공간은 빌드에 4 GB가 필요하다.

```bash
cd <DEV>/vitis-worktrees/vitis-container/container     # 병합한 뒤에는 <DEV>/vitis/container

# 1. 빌드하고, 관문 전에는 이동이 거부되는지 본다
./worker.sh build
./move_install.sh move          # "gate 2 is missing ... Nothing was moved."
./worker.sh start
```

```bash
# 2. 작업 컨테이너에서
cd /root/vitis-worktrees/vitis-container
python3 container/verify.py gate                       # 격리, 10개 조건, 기준값 4건
python3 container/verify.py faults limits kill death cache
```

```bash
# 3. 관문을 통과하면 Host에서 왕복 한 번
./worker.sh stop
./move_install.sh move
./move_install.sh restore
./move_install.sh move
./worker.sh start
```

```bash
# 4. 작업 컨테이너에서. /root/Xilinx는 이제 보이지 않는다
ls /root/Xilinx
python3 container/verify.py no-local gate faults limits kill death cache
export VITIS_EXEC=queue VITIS_QUEUE=$PWD/logs/vitis-queue PHASEORDER_ROOT=$PWD/code/phaseorder
VITIS_EXEC=queue python3 reproduce.py --vitis
(cd code/phaseorder && TMPDIR=$VITIS_QUEUE/tmp python3 -m unittest discover -s tests)
(cd gates && TMPDIR=$VITIS_QUEUE/tmp python3 -m unittest discover -s tests)
```

이동한 뒤에는 작업 컨테이너의 셸 설정에 `export VITIS_EXEC=queue`를 넣어 둔다. 설치본은 기본으로 `<DEV>`의 상위 디렉터리에 있는
`vitis-install/`로 간다. 다른 곳을 쓰려면 모든 명령에 같은 `VITIS_STORE=<디렉터리>`를 준다. 이동은 같은 파일 시스템 안의 rename이라 바로 끝난다.

그 밖의 명령: `./worker.sh status`, `./worker.sh logs 100`, `./worker.sh stop`. `<DEV>/vitis/container`에서 띄운 worker는
`<DEV>/vitis-worktrees` 전체도 읽기 전용으로 보므로 새 worktree를 만들어도 다시 띄울 필요가 없다. worktree에서 쓰는 방법은 저장소 루트의
`CLAUDE.md`에 있다.

worker가 비정상 종료하면 docker가 세 번까지 다시 띄운다. 그때 돌던 작업은 다시 실행하지 않고 실패로 보고한다. Host를 재부팅했으면
`./worker.sh start`를 다시 실행한다.

## 다른 서버에서

1. rootless 또는 일반 Docker, Vitis/Vivado 2024.2 설치본, 이 저장소를 준비한다. worker 이미지에 Vitis는 들어 있지 않다.
2. 저장소가 작업 컨테이너의 `/root/vitis`가 되도록 배치한다. 위치가 다르면 `DEV_ROOT`를 준다.
3. 설치본 위치를 준다: `VITIS_HOST_DIR=<Xilinx 디렉터리> ./worker.sh start`. worker 안에서는 항상 `/root/Xilinx`다.
4. `worker.json`을 서버에 맞춘다.
5. opt가 `tool_identity.json`과 다르면 worker가 시작을 거부한다. 다른 Vitis를 정말 쓰려면 이 파일의 해시를 새로 적는다. 그러면 캐시 키가 달라져
   기존 캐시는 쓰이지 않는다.

이 절차는 다른 서버에서 실행해 보지 않았다.

## 격리 경계와 한계

경계는 mount와 네트워크 차단이다. 명령 허용 목록은 두지 않았으므로, 큐에 쓸 수 있는 프로세스는 worker 안에서 아무 명령이나 실행할 수 있다.

- 보이는 것: Vitis(읽기 전용), checkout의 `code`·`gates`·`container`와 worktree 전체(읽기 전용), `logs`·`results/vitis-gates`(쓰기 가능).
- 보이지 않는 것: 작업 컨테이너의 홈 디렉터리, `.git`, 자격 증명, docker.sock, 네트워크.
- capability는 모두 제거하고 `no-new-privileges`를 켠다.
- `logs`와 `results/vitis-gates`는 쓰기 가능하므로, 잘못된 작업이 측정 캐시를 망가뜨리는 일은 막지 못한다.
- 메모리 상한은 프로세스별 가상 메모리이고 전체 합계가 아니다. rootless Docker와 cgroup v1에서는 컨테이너 전체 상한을 걸 수 없다.
- 환경 변수로 표시된 프로세스, 같은 세션, 그 자손을 종료한다. 환경을 비우고 세션을 바꾼 뒤 부모까지 먼저 끝난 프로세스는 작업 종료 때
  남을 수 있고, 컨테이너를 멈추면 사라진다.
- 메모리 부족은 오류 문구와 최대 가상 메모리로 판정하므로 놓칠 수 있다. 놓쳐도 실패를 캐시하지 않아 다시 측정하면 된다.

## 대안과 비교

| 방법 | 고르지 않은 이유 |
|---|---|
| 작업마다 `docker run` | 작업 컨테이너에 docker.sock이 필요하고, 그것은 Host 사용자 권한을 주는 것과 같다. 짧은 opt 호출마다 컨테이너 기동 시간이 든다 |
| worker를 HTTP·SSH 서비스로 | 네트워크를 열어야 하고 인증이 필요하다. 파일은 어차피 공유해야 한다 |
| Vitis를 넣은 이미지 | 28 GB인데 디스크 여유가 약 11 GB다 |
| `docker --memory`, `--cpus` | 이 Host(rootless, cgroup v1)에서 무시된다 |
| 작업 컨테이너 안에서 chroot·bubblewrap | 이 컨테이너는 새 namespace를 만들 권한이 없다 |

## 검증 결과

2026-12-21, 실제 worker 컨테이너. 설치본을 옮긴 뒤 작업 컨테이너에 `/root/Xilinx`가 없는 상태에서 쟀다. 검사별 원자료는
`results/vitis_container_verification.json`과 `results/vitis_container_gate.json`에 있다(이동 전 기록은 커밋 `2711a48`).

| 검사 | 결과 |
|---|---|
| `reproduce.py --vitis`의 10개 조건 | 모두 일치, MISMATCH 0. 이동 전에도 같음 |
| 로컬 기준값 4건 | impl(LUT 4533, FF 7195, DSP 20, BRAM 0), direct backend 3건, clang IR 3건, IR 해시 3건 모두 일치 |
| 기존 캐시 | phaseorder 4건, direct 4건 모두 적중, 새 작업 0. worker가 없어도 같음. 13,873개의 키가 그대로임을 확인 |
| 테스트 | phaseorder 13, gates 75, worker 13 통과(이동 전 로컬, 이동 후 큐) |
| 격리 | Vitis·소스 쓰기 실패, 네트워크 없음, docker.sock 없음, 자격 증명 파일 없음 |
| 자원 상한 | 30 + 30개를 넣어 최대 24 + 8개, 48코어, 9.3 GB. config 변경은 재시작 없이 적용, 잘못된 파일은 무시 |
| 장애 7가지 | 문제 발생 뒤 2초 안에 `env_fail`(direct는 `error`), 새 캐시 0. 없는 패스는 `opt_fail` |
| 제한 시간 / 클라이언트 강제 종료 | 0.1초 안 / 0.3초 뒤 남은 프로세스 0 |
| 이동 후 로컬 모드 | `VITIS_EXEC=queue`를 알려 주는 오류로 멈춤 |
| 이미지 | 약 270~280 MB(빌드 출력) |
| 설치본 이동 | 관문 전에는 거부됨. 관문 뒤 이동, 복구, 다시 이동 왕복 성공 |

첫 이미지에는 `en_US.UTF-8` 로캘이 없어 `vitis-run`이 시작하자마자 종료되었다. 로캘을 이미지에 넣었고, 없으면 worker가 시작을 거부한다.
