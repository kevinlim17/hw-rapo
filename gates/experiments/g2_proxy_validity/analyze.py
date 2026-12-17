"""G-proxy analysis: Spearman/Kendall between proxy (LLVM 18 analytic) and Vitis (csynth area, cosim latency)."""
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import stats
from common.expkit import PREREG_NOTE, verdict_md
from common.results_io import group_by, load_results, md_table, write_csv

SELECTION_HEAVY = ("-inline", "-loop-unroll")


def main():
    out = HERE / "results"
    proxy = {(r["kernel"], r["order_id"]): r for r in csv.DictReader(open(ROOT / "data" / "proxy_evals_llvm18_tail_none.csv"))}
    R = load_results(HERE)
    fails = [r for r in R if r["status"] != "ok"]
    ok = [r for r in R if r["status"] == "ok"]
    joined = []
    for r in ok:
        p = proxy.get((r["proxy_kernel"], r["order_id"]))
        if p:
            joined.append(dict(kernel=r["kernel"], family=r["family"], order_id=r["order_id"], passes=r["passes"],
                               proxy_cycles=float(p["cycles"]), proxy_area=float(p["area"]), proxy_lut=float(p["lut"]),
                               proxy_ff=float(p["ff"]), proxy_dsp=float(p["dsp"]), latency=r["latency"], area=r["area"],
                               lut=r["lut"], ff=r["ff"], dsp=r["dsp"],
                               selection_heavy=any(t in r["passes"].split() for t in SELECTION_HEAVY)))
    write_csv(out / "joined.csv", joined)
    write_csv(out / "fig_proxy_vs_vitis.csv", joined,
              ["kernel", "family", "order_id", "proxy_cycles", "latency", "proxy_area", "area"])
    krows = []
    for k, rs in sorted(group_by(joined, "kernel").items()):
        if len(rs) < 4:
            continue
        sub = [r for r in rs if not r["selection_heavy"]]
        krows.append(dict(kernel=k, family=rs[0]["family"], n=len(rs),
                          rho_cycles=stats.spearman([r["proxy_cycles"] for r in rs], [r["latency"] for r in rs]),
                          rho_area=stats.spearman([r["proxy_area"] for r in rs], [r["area"] for r in rs]),
                          tau_cycles=stats.kendall_tau_b([r["proxy_cycles"] for r in rs], [r["latency"] for r in rs]),
                          rho_lut=stats.spearman([r["proxy_lut"] for r in rs], [r["lut"] for r in rs]),
                          rho_cycles_no_sel=stats.spearman([r["proxy_cycles"] for r in sub], [r["latency"] for r in sub]) if len(sub) >= 4 else float("nan"),
                          vitis_unique=len({(r["latency"], r["area"]) for r in rs})))
    write_csv(out / "per_kernel.csv", krows)
    frows = []
    for f, rs in sorted(group_by(krows, "family").items()):
        frows.append(dict(family=f, rho_cycles=stats.median([r["rho_cycles"] for r in rs]),
                          rho_area=stats.median([r["rho_area"] for r in rs])))
    write_csv(out / "per_family.csv", frows)
    mc, ma = stats.median([r["rho_cycles"] for r in krows]), stats.median([r["rho_area"] for r in krows])
    pos = sum(1 for f in frows if f["rho_cycles"] > 0 and f["rho_area"] > 0)
    lo = min(mc, ma) if krows else float("nan")
    verdict = "미실행" if not krows else ("Go(F0 사전 선별로 사용)" if lo >= 0.6 and pos >= 6 else
                                       ("Pivot(하위 분위 제거용 거친 필터만)" if lo >= 0.3 else "Stop(대리 평가기 폐기, 전부 F1)"))
    v = [("커널별 Spearman 중앙값: latency와 area 모두 ≥ 0.6, 그리고 ρ>0 계열 ≥ 6/8 → Go; 둘 중 작은 값 0.3–0.6 → Pivot; < 0.3 → Stop",
          f"ρ_cycles={mc:.2f}, ρ_area={ma:.2f}, 양의 계열 {pos}/{len(frows)}", verdict)]
    md = ["# G-proxy — 대리 평가기 순위 vs Vitis 합성 순위\n\n", PREREG_NOTE + "\n\n", verdict_md("사전 등록 판정", v),
          f"- 실패 {len(fails)}건 (상태별: {dict((s, sum(1 for r in fails if r['status'] == s)) for s in {r['status'] for r in fails})})\n",
          "- 패스 매핑과 근사 항목: `mapping_table.md`\n\n## 계열별\n\n", md_table(frows, ["family", "rho_cycles", "rho_area"]),
          "\n## 커널별\n\n", md_table(krows, ["kernel", "n", "rho_cycles", "rho_area", "tau_cycles", "rho_lut",
                                             "rho_cycles_no_sel", "vitis_unique"]),
          "\n반례: 높은 ρ가 `-inline`·`-loop-unroll`처럼 효과가 큰 소수 순서에서만 나올 수 있다 → `rho_cycles_no_sel`(선택 효과가 큰 "
          "패스를 포함한 순서 제외)로 확인한다. Vitis 쪽 결과가 거의 하나로 수렴하면(`vitis_unique` 작음) ρ는 정의상 불안정하다.\n"]
    (out / "summary.md").write_text("".join(md))
    print("".join(md[:3]))


if __name__ == "__main__":
    main()
