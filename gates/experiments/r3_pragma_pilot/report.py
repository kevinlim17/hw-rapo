"""Pragma pilot and remaining-decisions sections of results/ROUND3_REPORT.md (numbers only, exploratory)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.round3_report import table, write_section  # noqa: E402

RES = ROOT.parent / "results"
LEVELS = ("L-1", "L1", "L2")
LV = {"L-1": "L−1", "L1": "L1", "L2": "L2"}
num = lambda x, f="{:.1f}": "—" if x is None else f.format(x)
pct = lambda x: "—" if x is None else f"{100 * x:.1f}%"


def pilot(d, place):
    lv_rows = []
    for lv in LEVELS:
        t = d["synth_time_by_level"][lv]
        fails = d["failures_by_level"][lv]
        n = sum(1 for r in d["runs"] if r["level"] == lv)
        lv_rows.append([LV[lv], n, t["n"], num(t["median_s"]), num(t["p90_s"]), num(t["max_s"]),
                        ", ".join(f"{k} {v}" for k, v in sorted(fails.items())) or "없음"])
    app = [[LV[k.split("|")[0]], k.split("|")[1], v["n_runs"], v["targets"], pct(v["applied_share"]), pct(v["ii1_share"])]
           for k, v in sorted(d["application"].items()) if v["n_runs"]]
    cost = [[c["suite"], c["kind"], LV[c["level"]], c["n_runs"], c["n_timed"], num(c["median_s"]),
             num(c["median_kept_mb"], "{:.2f}"), num(c["max_work_mb"]), pct(c["fail_rate"])] for c in d["cost"]]
    per = []
    for v in d["per_kernel_level"].values():
        per.append([f"`{v['kernel']}`", LV[v["level"]], v["baseline_status"], v["n_ok"], v["distinct_results"],
                    num(v["best_area_ratio"], "{:.3f}"), num(v["best_latency_ratio"], "{:.3f}"),
                    "—" if v["pragma_targets"] is None else v["pragma_targets"], pct(v["pragma_applied_share"]),
                    "" if v["counted"] else "아니오"])
    mem = [[f"`{r['kernel']}`", LV[r["level"]], f"`{r['condition']}`", r["backend"],
            ", ".join(f"{x:g}" for x in r["limits_gb"]), num(r["vmpeak_gb_max"], "{:.2f}")]
           for r in d["runs"] if r["status"] == "memory"]
    rules = {}
    for e in place["loops"]:
        rules[e["level"], e["rule"]] = rules.get((e["level"], e["rule"]), 0) + 1
    rr = [[lv, r, n] for (lv, r), n in sorted(rules.items())]
    return f"""## pragma 파일럿

**탐색적.** 계열마다 kernel id 정렬 첫 커널 21개(템플릿 8, HLSyn 13)를 L−1(`config_compile -pipeline_loops 0`), L1(PIPELINE
II=1), L2(L1 + ARRAY_PARTITION cyclic)에서 파일럿 조건 29개로 쟀다({d['n_runs']}회, 빠진 실행 {d['n_missing']}). L0은 기존
측정이다. 측정 방식(cosim 또는 csynth 추정)은 각 커널의 L0과 같다. 변형은 템플릿 32개와 HLSyn 32개 모두 만들었고 배치표는
`results/pragma_placement.json`에 있다(루프 {len(place['loops'])}개, 아래는 level·규칙 갈래별 수).

{table(["level", "규칙 갈래", "루프 수"], rr)}

level별 합성 시간(캐시 응답 제외, 초)과 실패 종류:

{table(["level", "실행", "시간을 잰 실행", "중앙값", "90%", "최대", "실패 종류별 건수"], lv_rows)}

timeout은 실행당 3,600초 제한에 걸린 경우다. memory는 worker의 프로세스당 메모리 상한(`vm_limit_gb`)에 걸린 경우로, 9.3 GB에서
두 번 이상, 상한을 24 GB로 올린 재측정에서 다시 걸린 실행만 이렇게 적었다(시도별 기록은
`gates/experiments/r3_pragma_pilot/results/memory.jsonl`). 24 GB 재측정에서 opt 단계가 3,600초를 넘긴 `hlsyn-nw` 3회는
timeout으로 적었다. 나머지 실행은 모두 상한 9.3 GB에서 쟀다.

{table(["커널", "level", "조건", "경로", "상한(GB)", "최대 메모리(GB)"], mem)}

pragma 적용(csynth.xml의 루프 이름(C 레이블이 있으면 레이블, 없으면 `VITIS_LOOP_<줄>_<n>`, 평탄화된 이름은 그 일부)으로 대상 루프를 찾고 PIPELINE 여부와 달성 II를 읽음, 집계 대상 실행만):

{table(["level", "조건 종류", "실행", "대상 루프 합", "적용 비율", "II=1 비율"], app)}

조건 종류 × level별 비용(남는 디스크는 실행이 끝난 뒤 남긴 파일, 최대 작업 디스크는 실행 중 작업 디렉터리의 최대):

{table(["묶음", "조건 종류", "level", "실행", "시간 잰 실행", "합성 시간 중앙값(초)", "남는 디스크 중앙값(MB)", "최대 작업 디스크(MB)", "실패율"], cost)}

커널 × level별 결과. 면적·latency 비율은 그 level의 baseline 대비 최솟값이고, 마지막 열은 집계에서 빠진 경우다(C3 excluded이거나
그 level의 baseline이 ok가 아닌 cosim 커널).

{table(["커널", "level", "baseline", "ok", "서로 다른 결과", "최소 면적 비", "최소 latency 비", "대상 루프", "적용 비율", "집계"], per)}

수치는 `results/pragma_pilot.json`, 측정은 `gates/experiments/r3_pragma_pilot/results/results.jsonl`, 검산은
`gates/experiments/r3_pragma_pilot/verify.py`에 있다."""


FREE_GB, FLOOR_GB = 6.8, 3.0     # /root free space when the pilot ended (2026-12-24 21:40 KST); the worker's start floor


def remaining(d):
    est = d["estimate"]
    tmo = {lv: sum(1 for r in d["runs"] if r["level"] == lv and r["status"] == "timeout") for lv in LEVELS}
    nlv = {lv: sum(1 for r in d["runs"] if r["level"] == lv) for lv in LEVELS}
    part = [k for k in est["per_suite_level"] if k != "hlsyn|L2"]          # reduced set A: all but HLSyn L2
    work = max(c["max_work_mb"] or 0 for c in d["cost"] if f"{c['suite']}|{c['level']}" in part)
    ra = dict(n=sum(est["per_suite_level"][k]["n_runs"] for k in part), cpu=sum(est["per_suite_level"][k]["cpu_h"] for k in part),
              kept=sum(est["per_suite_level"][k]["kept_gb"] for k in part), work=work)
    ra["w"] = max(1, min(24, int((FREE_GB - FLOOR_GB - ra["kept"]) * 1024 // work)))
    rows = []
    for lv in LEVELS:
        for suite in ("template", "hlsyn"):
            e = est["per_suite_level"][f"{suite}|{lv}"]
            rows.append([suite, LV[lv], e["n_runs"], f"{e['cpu_h']:.1f}", f"{e['wall_h_24w']:.1f}", f"{e['kept_gb']:.2f}"])
    f = est["full"]
    rows.append(["합", "", f["n_runs"], f"{24 * f['wall_h_24w']:.1f}", f"{f['wall_h_24w']:.1f}", f"{f['kept_gb']:.2f}"])
    return f"""## 남은 결정

**탐색적.** 전체/축소 pragma 측정은 이 Seed 범위 밖이다. 파일럿 비용 표로 계산한 전체 집합(level마다 템플릿 32커널 × 68조건,
HLSyn 32커널 × 130조건, level L−1/L1/L2)의 예상은 아래와 같다. 예상 벽시계 = Σ 실행 수 × 합성 시간 중앙값 / 24 worker, 예상
디스크 = Σ 실행 수 × 남는 디스크 중앙값 + 24 × 최대 작업 디스크. by_ir 재사용과 캐시 응답은 파일럿에서 일어난 만큼만 중앙값에
들어 있다.

{table(["묶음", "level", "실행", "CPU 시간(h)", "24 worker 벽시계(h)", "남는 디스크(GB)"], rows)}

- 전체 집합 예상 벽시계: **{f['wall_h_24w']:.1f} h** (24 worker)
- 전체 집합 예상 디스크: **{f['disk_gb']:.2f} GB** (남는 파일 {f['kept_gb']:.2f} GB + 24 × 최대 작업 디스크 {est['max_work_mb']:.0f} MB =
  {f['peak_work_gb_24w']:.2f} GB)
- 파일럿에서 3,600초 제한에 걸린 실행: {", ".join(f"{LV[lv]} {tmo[lv]}/{nlv[lv]}" for lv in LEVELS)}. 이 실행들의 시간은 3,600초로
  들어가 있으므로 위 벽시계는 제한을 그대로 둔 경우의 값이다.
- 파일럿이 끝난 때 `/root` 여유 {FREE_GB:g} GB, worker가 작업을 시작하는 하한 {FLOOR_GB:g} GB. 그 사이 {FREE_GB - FLOOR_GB:.1f} GB는
  전체 집합의 남는 파일 {f['kept_gb']:.2f} GB보다 작다. 작업 디스크만 보면 동시 실행
  {int((FREE_GB - FLOOR_GB) * 1024 // est['max_work_mb'])}개(최대 작업 디스크 {est['max_work_mb']:.0f} MB 기준)까지 들어간다.

결정(2026-12-24): 축소 집합 A를 잰다. HLSyn L2를 빼고 L−1·L1은 두 묶음 모두, L2는 템플릿만 잰다. 이 Seed 밖의 별도 작업이다.

{table(["축소 집합 A", "실행", "CPU 시간(h)", "남는 디스크(GB)", "최대 작업 디스크(MB)", "디스크로 본 동시 실행", "예상 벽시계(h)"],
       [["HLSyn L2 제외", ra["n"], f"{ra['cpu']:.1f}", f"{ra['kept']:.2f}", f"{ra['work']:.0f}", ra["w"], f"{ra['cpu'] / ra['w']:.1f}"]])}

동시 실행 = ({FREE_GB:g} − {FLOOR_GB:g} − 남는 디스크) GB / 최대 작업 디스크(24 이하), 예상 벽시계 = CPU 시간 / 동시 실행."""


def main():
    d = json.loads((RES / "pragma_pilot.json").read_text())
    place = json.loads((RES / "pragma_placement.json").read_text())
    write_section(RES / "ROUND3_REPORT.md", "pragma_pilot", pilot(d, place))
    write_section(RES / "ROUND3_REPORT.md", "remaining", remaining(d))
    print("pragma pilot and remaining-decisions sections written")


if __name__ == "__main__":
    main()
