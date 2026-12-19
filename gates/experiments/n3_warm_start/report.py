"""Write the Gate 3 section of NSGA2_REPORT.md from nsga2_gate3.json (numbers only, no verdict).

python3 experiments/n3_warm_start/report.py [--results DIR]
The section sits between <!-- gate3:begin --> and <!-- gate3:end -->; other sections are kept, and a missing section
is put before any later gate's section (else at the end).
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from common import config  # noqa: E402
from common import report_sections as R  # noqa: E402

GATE = 3
METHODS = ("warm", "cold", "random")
NAMES = {"warm": "warm-start NSGA-II", "cold": "cold NSGA-II (Gate 2)", "random": "무작위 대조 (Gate 2)",
         "cache": "v1.4.0 캐시 b=4"}
SHORT = {"warm": "W", "cold": "C", "random": "R"}
SYMBOLS = {"warm": {"cold": "§", "random": "†", "cache": "‡"}, "cold": {"random": "†", "cache": "‡"},
           "random": {"cache": "‡"}}
LEG = {"cold": "cold NSGA-II", "random": "무작위 대조", "cache": "v1.4.0 캐시 b=4"}
STATUS = {"kept": "넣음", "pipeline_flag_without_list": "뺌: 펼친 목록이 없는 파이프라인 플래그",
          "empty": "뺌: 37개 밖의 패스만 있음", "not_found": "뺌: 조건의 패스 목록을 못 찾음", "no_slot": "뺌: 자리 없음"}


def status_ko(s):
    if s.startswith("duplicate_of_pick_"):
        return f"뺌: {int(s.rsplit('_', 1)[1]) + 1}번째 후보와 같은 집합"
    return STATUS.get(s, s)


def short_cond(c, n=48):
    c = c if len(c) <= n else c[:n] + "…"
    return c.replace("|", "\\|")              # HLSyn condition ids hold '|': escape inside a table cell


def conversion(d):
    W = d["settings"]["warm_start_rule"]
    C = W["counts"]
    K = d["kernels"]
    by_suite = {s: Counter() for s in ("hlsyn", "template")}
    for k, kk in K.items():
        for p in kk["warm_start"]["picks"]:
            by_suite[kk["suite"]][p["status"] if not p["status"].startswith("duplicate") else "duplicate"] += 1
    sts = sorted({s for c in by_suite.values() for s in c})
    lab = lambda s: "뺌: 앞 후보와 같은 집합" if s == "duplicate" else status_ko(s)
    st_rows = [[lab(s), by_suite["hlsyn"].get(s, 0), by_suite["template"].get(s, 0),
                by_suite["hlsyn"].get(s, 0) + by_suite["template"].get(s, 0)] for s in sts]
    drop_rows = [[f"`{p}`", c] for p, c in C["dropped_pass_occurrences"].items()]
    L = ["### 캐시 후보를 패스 집합으로 바꾸기", "",
         "warm-start의 초기 개체군 20개 가운데 최대 4개는 Gate 1 규칙의 HW 특징 캐시(k=3, 최근접 정렬) b=4 후보다(HLSyn 대상은 "
         "`nsga2_gate1_hlsyn_internal.json`, 템플릿 대상은 `nsga2_gate1_e3.json`의 본 표 행, 대상 계열 제외). 후보는 패스 "
         "순서열이므로 다음 기본 규칙으로 집합 유전자로 바꿨다.", "",
         "- `-O1`/`-O2`/`-O3` 같은 파이프라인 플래그는 저장소에 펼친 목록이 있으면 그 목록으로 바꾼다. 있는 것은 LLVM 7 `-O2`"
         "(`common/o2list.py`)뿐이라, `-O1`과 `-O3` 후보는 통째로 뺀다.",
         "- 37개 유전자 밖의 패스(`-inline`, `-loop-unroll` 등)는 뺀다. 순서와 반복도 사라진다. 실제로 잴 때는 Gate 2와 같은 "
         "`-O2` 순서와 `-jump-threading` 수리를 거친다. 그래서 캐시 개체의 측정은 원래 조건의 측정과 다를 수 있다.",
         "- 남은 패스가 없거나 앞 후보와 같은 집합이 되면 뺀다. 빠진 자리는 무작위 개체로 채운다.",
         "- 나머지는 Gate 2의 같은 커널 NSGA-II 초기 개체군(난수열 `<seed>|n2|nsga2|<kernel>`)을 앞에서부터 쓴다. 캐시 개체와 "
         "같은 집합은 건너뛴다. 그래서 0세대는 Gate 2와 캐시 자리만 다르다. 그 뒤의 모든 난수는 `<seed>|n3|nsga2|<kernel>`에서 "
         "뽑는다. 캐시 개체가 0~c-1번 자리를 차지하므로 평가 번호 1~c가 캐시 개체다.", "",
         f"{C['kernels']}커널, 후보 {sum(sum(c.values()) for c in by_suite.values())}개 가운데 캐시 개체로 들어간 것은 "
         f"{C['cache_individuals_total']}개이다. 커널별 캐시 개체 수: " +
         ", ".join(f"{n}개인 커널 {c}개" for n, c in sorted(C["kernels_by_n_cache"].items(), reverse=True)) +
         f". 들어간 후보 가운데 패스 일부를 뺀 것 {C['kept_picks_with_dropped_passes']}개, `-O2`로 펼친 것 "
         f"{C['expanded_flags'].get('-O2', 0)}개. Gate 2 초기 개체와 같아서 건너뛴 무작위 개체 {C['gate2_init_skipped_total']}개.", "",
         R.table(["후보 처리", "HLSyn", "템플릿", "합"], st_rows), "",
         "<details><summary>뺀 패스(후보마다 한 번씩, 같은 집합으로 빠진 후보 포함)</summary>", "",
         R.table(["패스", "후보 수"], drop_rows) if drop_rows else "없음.", "", "</details>", "",
         "<details><summary>커널별 변환 기록</summary>", ""]
    rows = []
    for k in sorted(K, key=lambda k: (K[k]["suite"], k)):
        ws = K[k]["warm_start"]
        for p in ws["picks"]:
            rows.append([f"`{k}`", p["pick"] + 1, f"`{short_cond(p['condition'])}`", status_ko(p["status"]),
                         p["n_in_alphabet"], ", ".join(f"`{x}`" for x in p["expanded"]) or "",
                         len(p["dropped"]) if len(p["dropped"]) > 4 else (", ".join(f"`{x}`" for x in p["dropped"]) or "")])
    L += [R.table(["커널", "후보", "조건", "처리", "남은 패스 수", "펼친 플래그", "뺀 패스(5개 이상은 개수)"], rows), "", "</details>", ""]
    return L


def section(res: Path) -> str:
    f = res / "nsga2_gate3.json"
    L = [R.begin(GATE), "## Gate 3: 전이 캐시로 시작하는 NSGA-II (warm-start)", ""]
    if not f.exists():
        return "\n".join(L + ["아직 결과가 없다.", "", R.end(GATE)])
    d = json.loads(f.read_text())
    S, ops = d["settings"], d["settings"]["ops"]
    methods = [m for m in METHODS if m in S["methods"]]
    K = d["kernels"]
    ev = {m: sum(v["methods"][m]["n_evals"] for v in K.values()) for m in methods}
    tau = S["tau"]
    L += ["### 설정", "",
          f"- 대상 커널 {len(K)}개(HLSyn {sum(v['suite'] == 'hlsyn' for v in K.values())}, 템플릿 "
          f"{sum(v['suite'] == 'template' for v in K.values())}), 37개 패스 집합 유전자, `-O2` 순서와 `-jump-threading` 수리, "
          f"연산자, 예산(개체 {ops['pop']} x 세대 {ops['gens']}), 실패 처리, 동시 실행, 24 worker, 조건당 3,600초는 Gate 2와 같다. "
          "다른 것은 초기 개체군뿐이다(아래).",
          f"- 시드 {S['seed']}, 난수열: " + ", ".join(f"{m} `{s}`" for m, s in S["seed_salts"].items()) + ".",
          "- Gate 2가 이미 잰 집합은 backend 캐시로 재사용되지만, warm-start의 평가 수에는 자기 것으로 센다. 시간 초과는 어느 "
          "backend도 캐시하지 않아 다시 돈다.",
          f"- 진행: 끝난 세대 {S['generations_done']}/{ops['gens']}, 평가 수 " +
          ", ".join(f"{NAMES[m]} {v}" for m, v in ev.items()) + ".",
          "- cold NSGA-II와 무작위 대조는 `nsga2_gate2_measurements.jsonl`을 이 gate의 분모로 다시 채점한 값이다. 분모에 Gate 3 "
          "측정이 더해지므로 Gate 2 절의 값과 다를 수 있다.", ""]
    if not d["gate2_present"]:
        L += [f"**Gate 2 결과가 없어 warm-start만 채점했다** ({d['gate2_note']}).", ""]
    L += conversion(d)
    L += ["### 계열 평균", "",
          "평가 수 20, 50, 100, 200과 최종에서 각 방법이 지금까지 잰 점과 baseline의 HVR. 아직 그만큼 재지 않은 칸은 —.",
          R.legend({"cold": "§", "random": "†", "cache": "‡"}, LEG, tau), ""]
    for metric, mname in R.METRICS:
        body = []
        for s, lab in R.SCOPES:
            body += [f"**{lab}**", "", R.mean_table(d, metric, s, methods, NAMES, SYMBOLS), ""]
        if metric == "hvr":
            L += [f"{mname}:", "", *body]
        else:
            L += [f"<details><summary>{mname}</summary>", "", *body, "</details>", ""]
    pairs = ["warm-cold", "warm-random", "cold-random", "warm-cache", "cold-cache", "random-cache"]
    tm = R.kernel_tau_marks(d, "hvr", pairs)
    L += ["<details><summary>계열별 평균, 주 지표, 평가 20과 200</summary>", "",
          "평가 20:", "", R.family_table(d, "hvr", "20", methods, NAMES), "",
          "평가 200:", "", R.family_table(d, "hvr", "200", methods, NAMES), "", "</details>", "",
          "### 캐시 HVR 도달 평가 수", "", R.reach_table(d, methods, NAMES), "",
          "### 실패 건수", "", R.failure_table(d, methods, NAMES), "",
          "<details><summary>커널별, 주 지표 (W = warm-start, C = cold NSGA-II, R = 무작위 대조)</summary>", "",
          R.kernel_table(d, "hvr", methods, NAMES, SHORT), "",
          "최종 HVR의 차이가 τ 미만인 커널: " + (", ".join(tm) if tm else "없음") + ".", "", "</details>", "",
          "<details><summary>커널별, 보조 지표</summary>", "", R.kernel_table(d, "hvr_worst_ref", methods, NAMES, SHORT), "",
          "</details>", "",
          "### 단서", "",
          "- 이 gate는 기존 결과를 본 뒤에 설계했다. 시드가 하나라 탐색 간 변동은 재지 않았다.",
          "- 캐시 개체는 원래 조건을 37개 패스 집합으로 줄인 것이라, 원래 조건의 측정(캐시 HVR의 근거)과 같은 조건이 아니다.",
          "- csynth만 잰 커널의 latency는 실측이 아니라 최악 추정치이다.",
          f"- 이 표는 {d['generated']}의 채점이다. 뒤 gate가 측정을 더하면 `run.py score`를 다시 돌린다.", "",
          R.end(GATE)]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(config.VITIS_RESULTS))
    res = Path(ap.parse_args().results)
    print("->", R.write_section(res / "NSGA2_REPORT.md", GATE, section(res)))


if __name__ == "__main__":
    main()
