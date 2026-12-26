"""## pragma 축소 측정 section of results/ROUND3_REPORT.md (pragma_sweep.seed.yaml v1.0.0). Numbers only, exploratory.

python3 experiments/r3_pragma_sweep/report.py [--partial]   # --partial: print the section from partial_score.json
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.round3_report import table, write_section  # noqa: E402

RES = ROOT.parent / "results"
LV = {"L0": "L0", "L-1": "L−1", "L1": "L1", "L2": "L2"}
SUITE = {"template": "템플릿", "hlsyn": "HLSyn"}
CELLS = ["template|L0", "template|L-1", "template|L1", "template|L2", "hlsyn|L0", "hlsyn|L-1", "hlsyn|L1"]
METHODS = [("baseline", None, "baseline"), ("cache_hw", "nearest", "HW 특징, nearest"),
           ("cache_hw", "mean", "HW 특징, mean"), ("cache_global", "mean", "전역 캐시"),
           ("control_shuffled_hw", "nearest", "섞은 HW 특징(대조)"), ("random_cluster", "mean", "무작위 군집"),
           ("random_pick", None, "무작위 선택")]
num = lambda x, f="{:.1f}": "—" if x is None else f.format(x)
pct = lambda x: "—" if x is None else f"{100 * x:.1f}%"
f3 = lambda x: "—" if x is None else f"{x:.3f}"


def lab(cell):
    s, lv = cell.split("|")
    return SUITE[s], LV[lv]


def med(d, f="{:.1f}"):
    return "—" if not d.get("n") else f"{f.format(d['median'])} ({f.format(d['min'])}~{f.format(d['max'])})"


def pick(summ, m, rk, b, metric="hvr"):
    for s in summ:
        if (s["method"], s["rank"], s["b"], s["metric"]) == (m, rk, b, metric):
            return s
    return None


def fdtd_note(d):
    """The user's decision (2026-12-25) after the first fdtd-2d L-1 runs all timed out: measure every run as the Seed says."""
    k = d["h2"].get("hlsyn|L-1", {}).get("kernels", {}).get("hlsyn-fdtd-2d")
    if not k:
        return ""
    f = k["failures"]
    return (f"`hlsyn-fdtd-2d`의 L−1은 처음 측정이 모두 timeout이었다. 사용자 결정(2026-12-25)으로 규칙을 바꾸지 않고 "
            f"130회를 모두 쟀으며, 그중 ok {k['n_ok']}회, "
            + ", ".join(f"{s} {n}회" for s, n in sorted(f.items())) + "이다.")


def twice_note(d):
    """36 ids written twice on 2026-12-26 (see verify.py); the last, measured record is the one used."""
    n = d.get("recorded_twice", 0)
    if not n:
        return ""
    return (f"결과 파일에서 {n}개 id가 두 번 기록됐다. L−1을 끝낸 주 드라이버가 L1으로 넘어가, L1 드라이버가 아직 쓰지 않은 "
            "결과를 캐시에서 먼저 기록했기 때문이다. 두 기록은 측정값이 모두 같고, 집계에는 나중의 실측 기록을 쓴다.")


def section(d):
    st = d["statuses"]
    src = d["sources"]
    cost_rows = []
    for key, c in d["cost"].items():
        s, lv = lab(key)
        e = c["pilot_estimate"]
        cost_rows.append([s, lv, c["n"], c["n_new"], num(c["cpu_h_new"]), num(e.get("cpu_h")), num(c["median_s_new"]),
                          num(c["kept_gb"], "{:.2f}"), num(c["max_work_mb"], "{:.0f}"), pct(c["failure_rate"])])
    fail_rows = [[*lab(k), sum(v.values()), ", ".join(f"{s} {n}" for s, n in sorted(v.items()) if s != "ok") or "—"]
                 for k, v in d["statuses_by_level"].items()]
    app_rows = [[SUITE[k.split("|")[0]], LV[k.split("|")[1]], k.split("|")[2], v["runs"], v["targets"], pct(v["applied"]),
                 pct(v["ii1"])] for k, v in d["application"].items()]
    h2_rows = []
    for cell in CELLS:
        h = d["h2"][cell]
        h2_rows.append([*lab(cell), h["n_kernels"], h["n_with_baseline"], med(h["distinct"], "{:.0f}"),
                        med(h["order_range"], "{:.2f}"), med(h["best_latency_gain"]), med(h["best_area_gain"]),
                        f"{h['n_any_lower_latency']}/{h['n_with_baseline']}", med(h["spearman_l0"], "{:.2f}")])
    nob = [f"{' '.join(lab(c))}: {', '.join(f'`{k}`' for k in d['h2'][c]['no_baseline'])}" for c in CELLS
           if d["h2"][c]["no_baseline"]]
    q5_rows = {}
    for name in ("constrained", "unconstrained"):
        rows = []
        for cell in CELLS:
            q = d["q5"][cell][name]
            r = [*lab(cell), q["n_kernels"]]
            for m, rk, _ in METHODS:
                for b in (1, 4):
                    s = pick(q["summary"], m, rk, b)
                    r.append(f3(s["overall_room"]["mean"]) if s and s.get("overall_room") else "—")
            rows.append(r)
        q5_rows[name] = rows
    head_q = ["묶음", "level", "커널"] + [f"{n} b={b}" for _, _, n in METHODS for b in (1, 4)]
    room = ", ".join(f"{' '.join(lab(c))} {d['q5'][c]['n_room']}" for c in CELLS)
    return f"""## pragma 축소 측정

**탐색적.** `pragma_sweep.seed.yaml`(v1.0.0)로 사용자가 고른 축소 집합 A를 쟀다. 템플릿 32커널 × 68조건 × L−1/L1/L2와 HLSyn
32커널 × 130조건 × L−1/L1로, 모두 {d['n_runs']:,}회다. 이 가운데 {src.get('pilot', 0):,}회는 파일럿 기록을 그대로 썼다.
상태별로는 {', '.join(f'{k} {v:,}' for k, v in sorted(st.items(), key=lambda x: -x[1]))}이다. level 규칙, 측정 방식과
pragma 적용 기록은 파일럿과 같다. L0은 기존 측정(HLSyn `hlsyn_sweep_results.json` 130조건, 템플릿 E3 1단계 68조건)이다.
C3 공통 검산 규칙 (e)에 따라 {', '.join(f'`{k}`' for k in d['excluded'])}는 H2 표와 Q5 장치 제약 본 표에서 빠진다.

{fdtd_note(d)}

{twice_note(d)}

level별 실행과 실패:

{table(["묶음", "level", "실행", "실패 종류별 건수"], fail_rows)}

비용(새로 잰 실행만. CPU 시간 예상은 파일럿 비용 표로 낸 값):

{table(["묶음", "level", "실행", "새 측정", "CPU 시간(h)", "파일럿 예상(h)", "합성 시간 중앙값(초)", "남는 디스크(GB)", "최대 작업 디스크(MB)", "실패율"], cost_rows)}

pragma 적용(파일럿과 같은 방법. ok이고 대상 루프가 있는 실행만):

{table(["묶음", "level", "조건 종류", "실행", "대상 루프 합", "적용 비율", "II=1 비율"], app_rows)}

H2: 패스 효과의 견고성. 커널마다 값을 구한 뒤 중앙값(최소~최대)을 적었다. 서로 다른 결과는 LUT, FF, DSP, BRAM, latency가 모두
같으면 하나로 센다. 순서 범위는 latency 최대/최소이며, HLSyn은 O2-expanded와 섞은 순서 6개, 템플릿은 R01~R64로 구한다.
개선은 baseline(템플릿은 BASE) 대비 최선값(%)이다. 순위 상관은 L0과 그 level에서 모두 ok인 조건의 latency/baseline 비로 구한
Spearman 상관이다. level의 baseline이 ok가 아닌 커널은 개선과 상관에서 빠진다.

{table(["묶음", "level", "커널", "baseline ok", "서로 다른 결과", "순서 범위", "최선 latency 개선(%)", "최선 면적 개선(%)", "latency가 낮은 조건이 있는 커널", "L0과 순위 상관"], h2_rows)}

{('baseline이 ok가 아닌 커널: ' + '; '.join(nob) + '.') if nob else 'baseline이 ok가 아닌 커널은 없다.'}

Q5: 특징 기반 캐시 전이. HLSyn은 `t1_hlsyn_internal`, 템플릿은 `t2_e3`의 계산을 그대로 쓰고 측정만 그 level의 것으로
바꿨다. 특징은 L0 특징이다. 템플릿은 level에 2단계 순열 측정이 없어서 제안과 분모를 모두 1단계 68조건으로 한정했다.
값은 여지 커널의 계열 평균 HVR(`overall_room`)이고, 여지 커널은 그 level의 baseline HVR ≤ 0.999로 정했다(여지 커널 수: {room}).
HLSyn L0 열은 제약 없는 표가 `transfer_hlsyn_internal.json`과, 제약 본 표가 `c3_feasible.json`과 같다.

장치 제약 본 표(C3 방법: 장치에 들어가지 않는 점을 분모와 제안에서 빼고, 들어가는 점이 없는 커널과 C3 제외 커널은 뺌):

{table(head_q, q5_rows["constrained"])}

제약 없는 보조 표(모든 커널):

{table(head_q, q5_rows["unconstrained"])}"""


def main():
    partial = "--partial" in sys.argv
    d = json.loads(((HERE / "results" / "partial_score.json") if partial else RES / "pragma_sweep.json").read_text())
    body = section(d)
    if partial:
        print(body)
        return 0
    write_section(RES / "ROUND3_REPORT.md", "pragma_sweep", body)
    print("pragma sweep section written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
