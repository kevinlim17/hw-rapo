"""C4 section of results/ROUND3_REPORT.md from results/impl_check.json (numbers only, exploratory)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.round3_report import f3, table, write_section  # noqa: E402

RES = ROOT.parent / "results"


def body(d):
    s = d["summary"]
    pts, pairs, hv = [], [], []
    for k, kk in d["kernels"].items():
        for p in kk["points"]:
            r = p["runs"]
            pts.append([f"`{k}`", "+".join(p["roles"]), p["lut"],
                        " / ".join(str(x["impl"]["lut"]) for x in r), " / ".join(str(x["impl"]["ff"]) for x in r),
                        f"{p['csynth_area']:.5f}" if p["csynth_area"] is not None else "—",
                        f"{p['impl_area_mean']:.5f}" if p["impl_area_mean"] is not None else "—",
                        f"{p['impl_spread']:.5f}" if p["impl_spread"] is not None else "—",
                        " / ".join("—" if x["impl_cp_ns"] is None else f"{x['impl_cp_ns']:.2f}" for x in r)])
        for q in kk["pairs"]:
            if q["outcome"] == "missing":
                continue
            pairs.append([f"`{k}`", "+".join(q["a"]), "+".join(q["b"]), f"{q['csynth_diff_pct']:+.2f}%",
                          f"{q['impl_diff_pct']:+.2f}%", {"kept": "유지", "flipped": "뒤집힘", "tie": "동점"}[q["outcome"]]])
        if kk["hvr"]:
            for role in kk["hvr"]["csynth"]:
                hv.append([f"`{k}`", role, f3(kk["hvr"]["csynth"][role]), f3(kk["hvr"]["impl"][role])])
    share = "—" if s["share_kept"] is None else f"{100 * s['share_kept']:.1f}%"
    return f"""## C4

**탐색적.** csynth 면적 차이가 Vivado 구현(export_design -flow impl) 뒤에도 남는지 {s['n_points']}개 점을 각각 2회 쟀다
(cosim 없음, latency는 원래 측정 값, 제한 시간 {d['settings']['impl_timeout_s']}초). 면적은 LUT/63400+FF/126800+DSP/240+BRAM/270이고
impl 면적은 2회 평균이다. csynth 면적이 다른 점 쌍마다 impl 차이의 부호를 유지, 뒤집힘, 동점(impl 차이의 크기가 두 점의 2회 측정 차
중 큰 값 이하)으로 나눴다. 템플릿 4커널의 점은 Seed가 정한 LUT 값(E3 -O2/BASE/-O1 측정과 Gate 2 전면 점)이고, HLSyn 5커널은
baseline과 Gate 2 전면의 면적 최소, latency 최소, 무릎점이다.

{table(["쌍", "유지", "뒤집힘", "동점", "유지 비율"], [[s['n_pairs'], s['kept'], s['flipped'], s['tie'], share]])}

{table(["커널", "쌍 a", "쌍 b", "csynth 면적 차(b 대비)", "impl 면적 차(b 대비)", "범주"], pairs)}

점별 측정(impl LUT·FF는 1회차 / 2회차, CP는 구현 후 달성 주기 ns):

{table(["커널", "점", "csynth LUT", "impl LUT", "impl FF", "csynth 면적", "impl 면적(평균)", "2회 차", "impl CP"], pts)}

HVR은 커널마다 그 점 하나와 baseline을 C4 점 집합 전체(+ baseline)에 대해 잰 값이다(참조점 (1.1, 1.1), 면적은 baseline 대비).
baseline이 없는 `tpl_syrk_u32_S`는 빠진다.

{table(["커널", "점", "HVR (csynth 면적)", "HVR (impl 면적)"], hv)}

impl의 BRAM은 Vitis export 보고서의 값을 그대로 썼다. 수치는 `results/impl_check.json`, 측정은
`gates/experiments/r3_c4_impl/results/results.jsonl`, 검산은 `gates/experiments/r3_c4_impl/verify.py`에 있다."""


def main():
    d = json.loads((RES / "impl_check.json").read_text())
    write_section(RES / "ROUND3_REPORT.md", "c4", body(d))
    print("C4 section written")


if __name__ == "__main__":
    main()
