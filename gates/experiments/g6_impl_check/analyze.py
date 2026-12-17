"""G-impl analysis: do csynth estimate differences survive Vivado implementation?"""
import argparse
import itertools
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, stats
from common.expkit import PREREG_NOTE, noise_threshold, verdict_md
from common.results_io import group_by, load_results, md_table, write_csv

NOISE = ROOT / "experiments" / "g3_noise_floor" / "results" / "noise.json"
PAIRS = (("lut", "impl_lut"), ("ff", "impl_ff"), ("dsp", "impl_dsp"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--noise", default=str(NOISE))
    a = ap.parse_args()
    tau, tau_src = noise_threshold(0.01, Path(a.noise))
    R = [r for r in load_results(HERE) if r["status"] == "ok" and r.get("impl_lut") is not None]
    out = HERE / "results"
    krows, prs = [], []
    agree = total = 0
    for k, rs in sorted(group_by(R, "kernel").items()):
        row = dict(kernel=k, n=len(rs))
        for c, i in PAIRS:
            row[f"rho_{c}"] = stats.spearman([r[c] for r in rs], [r[i] for r in rs]) if len(rs) >= 3 else float("nan")
        row["timing_met"] = sum(1 for r in rs if r.get("impl_cp_ns") is not None and r["impl_cp_ns"] <= config.CLOCK_NS)
        for x, y in itertools.combinations(rs, 2):
            for c, i in PAIRS[:2]:
                if x[c] and abs(x[c] - y[c]) / max(x[c], y[c]) > tau:
                    total += 1
                    same = (x[c] - y[c]) * (x[i] - y[i]) > 0
                    agree += same
                    prs.append(dict(kernel=k, metric=c, a=x["passes"], b=y["passes"], csynth_diff=x[c] - y[c],
                                    impl_diff=x[i] - y[i], same_sign=same))
        krows.append(row)
    write_csv(out / "per_kernel.csv", krows)
    write_csv(out / "pairs.csv", prs)
    write_csv(out / "fig_impl_scatter.csv", [dict(kernel=r["kernel"], passes=r["passes"], lut=r["lut"], impl_lut=r["impl_lut"],
                                                  ff=r["ff"], impl_ff=r["impl_ff"], dsp=r["dsp"], impl_dsp=r["impl_dsp"],
                                                  latency=r["latency"], impl_cp_ns=r.get("impl_cp_ns")) for r in R])
    rho = [r["rho_lut"] for r in krows if r["rho_lut"] == r["rho_lut"]]
    med = stats.median(rho)
    frac = agree / total if total else float("nan")
    v = [("커널 내 Spearman(csynth LUT, impl LUT) 중앙값 ≥ 0.8 → csynth 추정을 F1 목적으로 유지; 0.5–0.8 → 최종 후보만 F2; < 0.5 → 목적 재정의",
          f"{med:.2f} (n_kernel={len(rho)})" if rho else "n/a",
          ("유지" if med >= 0.8 else ("F2 병행" if med >= 0.5 else "재정의")) if rho else "미실행"),
         (f"csynth에서 τ 이상 차이 난 쌍 중 impl에서도 같은 방향인 비율 ≥ 70%", f"{agree}/{total}",
          ("유지" if frac >= 0.7 else "약함") if total else "n/a")]
    md = ["# G-impl — csynth 추정 차이가 Vivado 구현 후에도 남는가\n\n", PREREG_NOTE + "\n\n", f"- 쌍 비교 임계값: {tau_src}\n\n",
          verdict_md("사전 등록 판정", v),
          md_table(krows, ["kernel", "n", "rho_lut", "rho_ff", "rho_dsp", "timing_met"]),
          "\n반례: 커널을 합쳐 계산한 높은 상관은 커널 간 규모 차이 때문일 수 있다 → 커널 내 상관과 쌍별 방향 일치만 판정에 쓴다. "
          "LUT 몇 개 차이는 구현 무작위성(placement seed)일 수 있다 → 같은 순서를 2회 impl해 편차를 본다(--per-kernel 늘려 재실행).\n"]
    (out / "summary.md").write_text("".join(md))
    print("".join(md[:4]))


if __name__ == "__main__":
    main()
