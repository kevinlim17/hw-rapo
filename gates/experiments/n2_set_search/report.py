"""Write the Gate 2 section of NSGA2_REPORT.md from nsga2_gate2.json (numbers only, no verdict).

python3 experiments/n2_set_search/report.py [--results DIR]
The section sits between <!-- gate2:begin --> and <!-- gate2:end -->; other sections are kept, and a missing section
is put before any later gate's section (else at the end).
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from common import config  # noqa: E402
from common import report_sections as R  # noqa: E402

GATE = 2
METHODS = ("nsga2", "random")
NAMES = {"nsga2": "NSGA-II", "random": "무작위 대조", "cache": "v1.4.0 캐시 b=4"}
SHORT = {"nsga2": "N", "random": "R"}
SYMBOLS = {"nsga2": {"random": "†", "cache": "‡"}, "random": {"cache": "‡"}}
LEG = {"random": "무작위 대조", "cache": "v1.4.0 캐시 b=4"}

NOTE_TRMM = (
    "`hlsyn-trmm`(csynth만 잼)은 조건 하나의 csynth에 약 1,250~1,500초가 걸린다. 자동 파이프라인된 루프가 메모리 포트에 묶여 "
    "Vitis가 II를 90까지 올려 가며 스케줄을 찾기 때문이다. `-loop-rotate`가 들어가면 루프 평탄화가 막혀 latency가 두 갈래로 "
    "나뉜다: `-loop-rotate`가 없으면 433,093 cycle, 있으면 499,500 또는 498,240 cycle(약 15% 더 길다). 두 사실 모두 실행 "
    "로그에서 확인했다.")
NOTE_ADI = (
    "`hlsyn-adi`의 opt 실패 5건(NSGA-II 4, 무작위 대조 1)은 모두 `-loop-load-elim`이 든 집합이다. 다만 `-loop-load-elim`이 든 "
    "`adi` 집합 53개는 정상으로 끝났으므로, 이 패스 하나만으로 실패하지는 않고 함께 고른 패스에 따라 달라진다. Gate 1에서는 "
    "`adi`의 `-O2`·`-O3`가 같은 패스(`Loop Load Elimination`)에서 segfault를 냈다.")
NOTE_NW = (
    "Gate 1에서 `hlsyn-nw`의 `-O2`가 `Loop Vectorization`에서 끝나지 않는 것을 확인했다. 이 패스(`-loop-vectorize`)는 "
    "Gate 2의 37개 유전자에 없으므로 이 gate의 조건에서는 나오지 않는다.")


def settings(d):
    S, ops = d["settings"], d["settings"]["ops"]
    K = d["kernels"]
    n_h = sum(v["suite"] == "hlsyn" for v in K.values())
    n_t = sum(v["suite"] == "template" for v in K.values())
    cs = sorted(k for k, v in K.items() if v["mode"] == "csynth")
    st = S.get("nsga2_stats") or {}
    tot = {x: sum(g.get(x, 0) for v in st.values() for g in v) for x in ("remutations", "fallbacks", "dup_kept")}
    rej = S.get("random_rejected") or {}
    ev = {m: sum(v["methods"][m]["n_evals"] for v in K.values()) for m in S["methods"]}
    rules = ", ".join(f"`{a}` → `{b}`" for a, b in S["order_rules"])
    return [
        f"- **대상**: v1.4.0 주 지표에서 baseline HVR ≤ {S['headroom']}인 커널, HLSyn {n_h}개, 템플릿 {n_t}개, 모두 {len(K)}개. "
        f"csynth만 잰 커널: " + (", ".join(f"`{k}`" for k in cs) or "없음") + ".",
        f"- **유전자**: G0 Σ_final 36개 패스에 `-instcombine`을 더한 {len(S['sigma'])}개 패스의 이진 벡터(Seed v1.1.0). G0는 `sha`의 "
        "csynth 실패 1건으로 `-instcombine`을 뺐지만 HLSyn 커널에서 효과가 큰 패스라 다시 넣었다. 빈 집합은 허용하지 않는다.",
        "- **패스 목록**: 고른 패스를 LLVM 7 `-O2` 펼친 목록(89개)에서 처음 나오는 위치 순으로 나열하고, 목록에 없는 패스는 Σ_final "
        f"순서로 뒤에 붙인다. 순서 규칙({rules}, 앞이 먼저)을 어기면 `-jump-threading`을 둘 중 더 앞의 패스 바로 앞으로 옮긴다.",
        f"- **NSGA-II**: 개체 {ops['pop']}, 세대 {ops['gens']}(초기 포함, 커널당 {ops['pop'] * ops['gens']} 평가). 이항 토너먼트"
        f"(등급, crowding 순, 완전 동점은 동전), 균등 교차(교차 확률 {ops['p_crossover']}, 비트마다 {ops['p_swap']}), 비트 반전 변이"
        f"(비트당 1/{round(1 / ops['p_mutation'])}), 부모+자식에서 등급과 crowding 순으로 {ops['pop']}개를 남긴다. 비지배 정렬과 "
        "crowding은 `common/nsga2.py`를 그대로 쓴다.",
        f"- **초기화와 무작위 대조**: 집합 크기를 {ops['init_size'][0]}~{ops['init_size'][1]}에서 균등하게 뽑고 그 수만큼 서로 다른 "
        "패스를 균등하게 뽑는다. 무작위 대조는 같은 분포에서 서로 다른 집합 200개를 커널마다 뽑는다. 시드 "
        f"{S['seed']}, 난수열: " + ", ".join(f"{m} `{s}`" for m, s in S["seed_salts"].items()) + ".",
        "- **실패**: constrained-domination. 실패(시간 초과, opt/csynth 실패, cosim 불일치, 값 없음)는 성공한 개체 모두에게 "
        "지배당하는 마지막 등급이고 crowding은 0이며, 실패끼리는 동등하다.",
        "- **중복**: 같은 집합은 측정을 재사용하고 평가 수에 처음 한 번만 센다. 이미 잰 집합이 된 자식은 다시 변이시키고"
        f"(합 {tot['remutations']}회), 그래도 겹치면 초기 분포에서 새로 뽑았다(합 {tot['fallbacks']}회). 그대로 둔 자식 "
        f"{tot['dup_kept']}개. 무작위 대조의 중복 거절 합 {sum(rej.values())}회.",
        "- **실행**: 세대 하나가 batch 하나이며, 한 batch 안의 HLSyn 작업(phaseorder)과 템플릿 작업(direct backend)을 동시에 "
        "돌린다. 24 worker는 batch마다 두 backend의 작업 수 x 이미 잰 작업당 평균 시간에 비례해 나눈다(Seed v1.3.0. 0세대 "
        "도중까지는 작업 수 비례, 그 뒤 1세대 도중까지는 고정 2/22였다. 배분은 측정값에 영향이 없다). 조건당 제한 시간 3,600초.",
        f"- **진행**: 끝난 세대 {S['generations_done']}/{ops['gens']}, 평가 수 " +
        ", ".join(f"{NAMES[m]} {v}" for m, v in ev.items()) + ".",
        "- **지표**: 분모 집합은 커널마다 정상으로 끝난 모든 측정(기존 측정, Gate 1·2와 뒤 gate의 새 측정)의 합집합이며 모든 "
        "방법에 같다. 캐시는 v1.4.0 HW 특징 캐시(k=3, 최근접 정렬)의 b=4 후보를 이 분모로 다시 채점한 값이다. 도달 평가 수는 "
        "그 캐시 HVR 이상이 처음 되는 평가 수이고, 0은 baseline만으로 이미 같다는 뜻이다. 계열 평균은 계열마다 평균을 내고 그 "
        "평균을 다시 평균한다.",
    ]


def section(res: Path) -> str:
    f = res / "nsga2_gate2.json"
    L = [R.begin(GATE), "## Gate 2: 커널별 패스 집합 탐색 (NSGA-II, 무작위 대조)", ""]
    if not f.exists():
        return "\n".join(L + ["아직 결과가 없다.", "", R.end(GATE)])
    d = json.loads(f.read_text())
    methods = [m for m in METHODS if m in d["settings"]["methods"]]
    tau = d["settings"]["tau"]
    L += ["### 설정", "", *settings(d), "",
          "### 계열 평균", "",
          "평가 수 20, 50, 100, 200과 최종에서 각 방법이 지금까지 잰 점과 baseline의 HVR. 아직 그만큼 재지 않은 칸은 —.",
          R.legend({"random": "†", "cache": "‡"}, LEG, tau), ""]
    for metric, mname in R.METRICS:
        body = []
        for s, lab in R.SCOPES:
            body += [f"**{lab}**", "", R.mean_table(d, metric, s, methods, NAMES, SYMBOLS), ""]
        if metric == "hvr":
            L += [f"{mname}:", "", *body]
        else:
            L += [f"<details><summary>{mname}</summary>", "", *body, "</details>", ""]
    L += ["<details><summary>계열별 평균, 주 지표, 평가 200</summary>", "",
          R.family_table(d, "hvr", "200", methods, NAMES), "", "</details>", "",
          "### 캐시 HVR 도달 평가 수", "", R.reach_table(d, methods, NAMES), "",
          "### 실패 건수", "", "새 평가 가운데 상태별 건수. `no_value`는 상태가 ok인데 면적이나 latency가 없거나 latency 출처가 "
          "커널의 측정 방식과 다른 경우다.", "", R.failure_table(d, methods, NAMES), ""]
    tm = R.kernel_tau_marks(d, "hvr", ["nsga2-random", "nsga2-cache", "random-cache"])
    L += ["<details><summary>커널별, 주 지표 (N = NSGA-II, R = 무작위 대조)</summary>", "",
          R.kernel_table(d, "hvr", methods, NAMES, SHORT), "",
          "최종 HVR의 차이가 τ 미만인 커널: " + (", ".join(tm) if tm else "없음") + ".", "", "</details>", "",
          "<details><summary>커널별, 보조 지표</summary>", "", R.kernel_table(d, "hvr_worst_ref", methods, NAMES, SHORT), "",
          "</details>", "",
          "### 단서", "",
          f"- {NOTE_TRMM}",
          f"- {NOTE_NW}",
          f"- {NOTE_ADI}",
          "- 이 gate는 기존 결과를 본 뒤에 설계했고, 대상 커널도 v1.4.0 결과로 골랐다. 시드가 하나라 탐색 간 변동은 재지 않았다.",
          "- csynth만 잰 커널의 latency는 실측이 아니라 최악 추정치이다.",
          "- 뒤 gate가 측정을 더하면 분모가 바뀌므로 `run.py score`를 다시 돌리면 이 표의 값이 달라질 수 있다. "
          f"이 표는 {d['generated']}의 채점이다.", "",
          R.end(GATE)]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(config.VITIS_RESULTS))
    res = Path(ap.parse_args().results)
    print("->", R.write_section(res / "NSGA2_REPORT.md", GATE, section(res)))


if __name__ == "__main__":
    main()
