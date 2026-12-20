"""Write the Gate 4 section of NSGA2_REPORT.md from nsga2_gate4.json (numbers only, no verdict).

python3 experiments/n4_objectives/report.py [--results DIR]
The section sits between <!-- gate4:begin --> and <!-- gate4:end -->; other sections are kept.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from common import config  # noqa: E402
from common import report_sections as R  # noqa: E402

GATE = 4
OBJ = {"lut": "LUT", "ff": "FF", "dsp": "DSP", "bram": "BRAM", "latency": "latency"}
NAMES = {"warm": "warm-start NSGA-II (Gate 3)", "cold": "cold NSGA-II (Gate 2)", "random": "무작위 대조 (Gate 2)",
         "obj5": "5목적 NSGA-II (Gate 4)", "cache": "v1.4.0 캐시 b=4"}
SHORT = {"warm": "W", "cold": "C", "random": "R", "obj5": "M"}
SYM = {"cold": "§", "random": "†", "cache": "‡"}
LEG = {"cold": "cold NSGA-II", "random": "무작위 대조", "cache": "v1.4.0 캐시 b=4"}
METRICS = (("hvr", "주 지표"),)
SUITE = {"hlsyn": "HLSyn", "template": "템플릿"}
RULE = {"seed": "Seed 규칙만으로 정함", "seed+fill": "Seed 규칙을 만족한 커널에 나머지 자리를 채움(아래)",
        "explicit": "DSP나 BRAM이 변하는 커널만 쓰기로 사용자가 정함(Seed v1.5.0)"}
TIER = {0: "DSP와 BRAM 모두 변동", 1: "DSP와 BRAM 중 하나만 변동", 2: "DSP와 BRAM 모두 변동 없음"}
ALT = {"either (DSP or BRAM varies, one tier)": "DSP나 BRAM 중 하나만 변동해도 같은 순위 묶음으로 봄",
       "max(DSP, BRAM) instead of the product": "DSP 비율과 BRAM 비율의 곱 대신 큰 쪽을 씀",
       "fill by LUT x FF (no latency)": "채울 때 LUT x FF만 씀(latency 제외)",
       "fill by max of LUT, FF, latency": "채울 때 LUT, FF, latency 비율 중 가장 큰 값을 씀",
       "fill by latency alone": "채울 때 latency 비율만 씀", "fill by name (literal tie)": "채울 때 커널 이름순(비율 동점 그대로)"}


def ratio(c):
    return f"∞ ({c['min']}~{c['max']})" if c["min_zero"] else f"{c['ratio']:.3f}"


def order(K):
    return sorted(K, key=lambda k: (K[k]["suite"], k))


def ticks(ks):
    return ", ".join(f"`{k}`" for k in ks) or "없음"


def names(objs):
    return ", ".join(OBJ[o] for o in objs) or "없음"


def tables(p):
    """Family means, reach, failures and per-kernel table of one part (rescoring or pilot)."""
    ms, n = p["methods"], {m: NAMES[m] for m in [*p["methods"], "cache"]}
    sym = {m: {**{y: SYM[y] for x, y in p["pairs"] if x == m}, "cache": SYM["cache"]} for m in ms}
    L = []
    for s, lab in R.SCOPES:
        L += [f"**{lab}**", "", R.mean_table(p, "hvr", s, ms, n, sym), ""]
    tm = R.kernel_tau_marks(p, "hvr", [*("-".join(x) for x in p["pairs"]), *(f"{m}-cache" for m in ms)])
    L += ["<details><summary>계열별 평균, 평가 20과 200</summary>", "", "평가 20:", "", R.family_table(p, "hvr", "20", ms, n), "",
          "평가 200:", "", R.family_table(p, "hvr", "200", ms, n), "", "</details>", "",
          "캐시 HVR 도달 평가 수:", "", R.reach_table(p, ms, n, METRICS), "", "실패 건수:", "", R.failure_table(p, ms, n), "",
          f"<details><summary>커널별 ({', '.join(f'{SHORT[m]} = {NAMES[m]}' for m in ms)})</summary>", "",
          R.kernel_table(p, "hvr", ms, n, SHORT), "",
          "최종 HVR의 차이가 τ 미만인 커널: " + (", ".join(tm) if tm else "없음") + ".", "", "</details>", ""]
    return L


def part_a(d):
    p, K = d["rescoring"], d["rescoring"]["kernels"]
    zero = [f"`{k}` ({names(K[k]['zero_baseline'])})" for k in order(K)
            if set(K[k]["zero_baseline"]) & set(K[k]["objectives"])]
    rows = [[f"`{k}`", K[k]["family"], K[k]["n_denominator"], names(K[k]["objectives"]),
             ", ".join(f"{OBJ[x['objective']]} (={x['value']})" for x in K[k]["dropped"]) or "없음",
             *(ratio(K[k]["variation"][o]) for o in OBJ)] for k in order(K)]
    return ["### (a) Gate 2·3 탐색의 5목적 재채점", "",
            "새 합성 없이 기존 측정만 다시 채점했다. **세 탐색은 모두 (면적비, latency비) 2목적으로 돌았으므로 이 절의 값은 재채점일 "
            "뿐이고, 5목적으로 탐색한 결과가 아니다.**", "", R.legend({m: SYM[m] for m in SYM}, LEG, d["settings"]["tau"]), "",
            *tables(p),
            "뺀 목적과 목적별 변동 비율(분모 집합과 baseline에서 최대/최소). 최솟값이 0인 목적은 비율을 정할 수 없어 ∞와 원래 값의 "
            "범위를 적었다:", "",
            R.table(["커널", "계열", "분모", "쓴 목적", "뺀 목적(값)", *OBJ.values()], rows), "",
            "baseline이 0이어서 1 + 사용률(%)로 쓴 목적 가운데 빠지지 않은 것: " + (", ".join(zero) or "없음") + ".", ""]


def part_b(d):
    sel, p = d["selection"], d["pilot"]
    T = sel["table"]
    chosen = list(p["kernels"]) if p else [k for v in sel["filled"].values() for k in v]
    row = lambda k: [f"`{k}`", SUITE[T[k]["suite"]], T[k]["family"], TIER[T[k]["tier"]], *(ratio(T[k]["variation"][o]) for o in OBJ)]
    head = ["커널", "묶음", "계열", "DSP·BRAM", *OBJ.values()]
    L = ["### (b) 5목적 NSGA-II 파일럿", "",
         "**파일럿 커널은 Gate 2 결과를 본 뒤에 골랐다.** Seed v1.4.0까지의 규칙은 Gate 2 측정에서 DSP와 BRAM까지 변동이 있는 커널 가운데 변동 "
         "비율 순으로 HLSyn 3개, 템플릿 3개다. DSP와 BRAM이 둘 다 변하는 커널은 " +
         ", ".join(f"{SUITE[s]} {sum(t['tier'] == 0 and t['suite'] == s for t in T.values())}개({ticks(v)})"
                   for s, v in sel["qualified"].items()) +
         ", 하나만 변하는 커널은 " +
         ", ".join(f"{SUITE[s]} {sum(t['tier'] == 1 and t['suite'] == s for t in T.values())}개" for s in SUITE) + "다.", "",
         "아래 표의 순서: 둘 다 변하는 커널, 하나만 변하는 커널, 둘 다 변하지 않는 커널 순이고, 그 안에서는 DSP 비율 x BRAM 비율, LUT x FF x "
         "latency 비율, 커널 이름 순이다. 최솟값이 0이고 최댓값이 0보다 큰 목적의 비율은 ∞로 둔다.", ""]
    if not p:
        return L + ["파일럿은 아직 돌리지 않았다. 이 순서로 자리를 모두 채우면 다음과 같다.", "", R.table(head, map(row, chosen)), ""]
    alt = []
    for n, v in sel["alternatives"].items():
        diff = [f"{SUITE[s]} {ticks(v[s])}" for s in v if set(v[s]) != set(sel["filled"][s])]
        alt.append([ALT[n], "; ".join(diff) if diff else "같음"])
    ops, ev = d["settings"]["ops"], {m: sum(k["methods"][m]["n_evals"] for k in p["kernels"].values()) for m in p["methods"]}
    L += [f"파일럿 커널 {len(chosen)}개. 정한 방법: {RULE[p['rule']]}.", "", R.table(head, map(row, chosen)), "",
          "<details><summary>규칙을 다르게 읽을 때 채운 목록이 바뀌는가, 24커널의 변동 비율(Gate 2 측정)</summary>", "",
          R.table(["다른 읽기", "채운 목록"], alt), "",
          R.table(head, (row(k) for s in SUITE for k in sel["rankings"][s])), "", "</details>", "",
          f"- 개체 {ops['pop']} x 세대 {ops['gens']}, 시드 {d['settings']['seed']}, 연산자, 초기 개체군, 실패 처리와 실행 방식은 "
          "Gate 2와 같다. 난수열도 Gate 2의 것(`" + next(iter(d["settings"]["seed_salts"].values())).split(" ")[0] +
          "`)을 처음부터 끝까지 그대로 써서, 두 탐색은 선택에 쓰는 목적만 다르다.",
          f"- 끝난 세대 {p['generations_done']}/{ops['gens']}, 평가 수 " + ", ".join(f"{NAMES[m]} {v}" for m, v in ev.items()) + ".",
          "- 탐색에 쓴 목적은 탐색 전 측정(Gate 4 제외)에서 값이 변한 것이며 탐색 중에는 바꾸지 않았다: " +
          "; ".join(f"`{k}` {names(v)}" for k, v in p["search_objectives"].items()) + ".",
          "- 탐색 때는 뺐지만 Gate 4 측정에서 값이 변해 채점에는 들어간 목적: " +
          ("; ".join(f"`{k}` {names(v)}" for k, v in p["scored_not_searched"].items() if v) or "없음") + ".",
          "- cold NSGA-II는 같은 커널의 Gate 2 탐색(2목적)을 같은 분모와 목적으로 재채점한 값이다. 이 커널들의 분모에는 Gate 4의 "
          "새 측정이 들어 있다.", "",
          R.legend({m: SYM[m] for m in ("cold", "cache")}, LEG, d["settings"]["tau"]), "", *tables(p)]
    return L


def section(res: Path) -> str:
    f = res / "nsga2_gate4.json"
    L = [R.begin(GATE), "## Gate 4: 면적을 나눈 5목적 평가", ""]
    if not f.exists():
        return "\n".join(L + ["아직 결과가 없다.", "", R.end(GATE)])
    d = json.loads(f.read_text())
    K = d["rescoring"]["kernels"]
    cs = [k for k in order(K) if K[k]["mode"] == "csynth"]
    L += ["### 지표", "",
          "- 목적은 LUT, FF, DSP, BRAM 사용률과 latency 5개이고 모두 작을수록 좋다. 각 목적은 커널 baseline 값으로 나누며, baseline이 "
          "0인 목적은 1 + 사용률(%)로 쓴다.",
          "- 그 커널의 모든 정상 측정과 baseline에서 값이 같은 목적은 뺀다. 분모 집합과 뺀 목적은 한 커널의 모든 방법에 같다. 값이 늘 "
          "같은 목적은 분자와 분모에 같은 두께로 곱해지므로, 빼도 HVR은 바뀌지 않는다.",
          f"- 참조점은 목적마다 {d['settings']['ref']}이고 HV는 정확히 계산한다. Seed가 5목적의 참조점을 하나만 정했으므로 Gate 2·3의 "
          "보조 지표(최악값 x 1.1)는 내지 않았다. 목적이 다르므로 Gate 2·3의 HVR과 크기를 바로 비교할 수 없다.",
          "- 분모 집합, 캐시 후보, 도달 평가 수, 계열 평균의 정의는 Gate 2·3과 같다.", "",
          *part_a(d), *part_b(d),
          "### 단서", "",
          "- (a)는 2목적으로 이뤄진 탐색의 재채점이다.",
          "- (b)의 커널은 Gate 2 결과를 보고 골랐고 수가 적어, 24커널 전체를 대표하지 않는다. 이 gate도 기존 결과를 본 뒤에 설계했다.",
          "- 시드가 하나라 탐색 간 변동은 재지 않았다.",
          f"- csynth만 잰 커널({ticks(cs)})의 latency는 실측이 아니라 최악 추정치이다.",
          f"- 이 표는 {d['generated']}의 채점이다.", "", R.end(GATE)]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(config.VITIS_RESULTS))
    res = Path(ap.parse_args().results)
    print("->", R.write_section(res / "NSGA2_REPORT.md", GATE, section(res)))


if __name__ == "__main__":
    main()
