"""Gate C analysis (ready now): family-level nAUC, paired sign-flip vs RAPO-style, bootstrap CI, Holm, verdict.
Input: results/hvr_curves.csv with columns family, method, b, hvr  (method names: hw_rapo, rapo_style, dapo_sr,
global, random_cluster, per_design_small)."""
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import stats
from common.expkit import verdict_md
from common.pareto import nauc
from common.results_io import md_table, read_csv, write_csv


def main():
    out = HERE / "results"
    f = out / "hvr_curves.csv"
    if not f.exists():
        (out).mkdir(exist_ok=True)
        (out / "summary.md").write_text("# Gate C — 미실행 (later stage)\n\n선행 조건은 README 참고.\n")
        print("no hvr_curves.csv — stub"); return
    rows = read_csv(f)
    curves = {}
    for r in rows:
        curves.setdefault((r["family"], r["method"]), {})[int(r["b"])] = float(r["hvr"])
    fams = sorted({k[0] for k in curves})
    meths = sorted({k[1] for k in curves})
    na = {(f, m): nauc(sorted(c), [c[b] for b in sorted(c)]) for (f, m), c in curves.items()}
    write_csv(out / "nauc_by_family.csv", [dict(family=f, method=m, nauc=v) for (f, m), v in na.items()])
    res, pv = [], {}
    for m in meths:
        if m == "hw_rapo":
            continue
        d = [na[(f, "hw_rapo")] - na[(f, m)] for f in fams if (f, m) in na and (f, "hw_rapo") in na]
        p = stats.signflip_test(d)
        lo, hi = stats.bootstrap_ci(d)
        pv[m] = p
        res.append(dict(vs=m, n_fam=len(d), mean_delta=statistics.mean(d) if d else float("nan"), ci_lo=lo, ci_hi=hi, p=p))
    adj = stats.holm({k: v for k, v in pv.items() if k != "rapo_style"})
    for r in res:
        r["p_holm"] = r["p"] if r["vs"] == "rapo_style" else adj.get(r["vs"])
    write_csv(out / "tests.csv", res)
    prim = next((r for r in res if r["vs"] == "rapo_style"), None)

    def end(b, m):
        return statistics.mean(curves[(f, m)].get(b, float("nan")) for f in fams if (f, m) in curves)
    if prim is None:
        verdict = "rapo_style 없음"
    else:
        low = end(1, "hw_rapo") > end(1, "rapo_style") or end(4, "hw_rapo") > end(4, "rapo_style")
        full = max(curves[(fams[0], "hw_rapo")]) if fams else None
        fullwin = end(full, "hw_rapo") > end(full, "rapo_style") if full else False
        verdict = ("strong positive" if prim["p"] < 0.05 and low else "bounded-only" if low and prim["p"] >= 0.05 else
                   "full-cache-only" if fullwin else "negative")
    md = ["# Gate C — Full budgeted HVR (확증)\n\n",
          verdict_md("판정 (사전 등록: primary = family-level nAUC, one-sided paired sign-flip vs RAPO-style, α는 freeze.json)",
                     [("H1: E[Δ_f] > 0", f"{prim}" if prim else "n/a", verdict)]),
          md_table(res, ["vs", "n_fam", "mean_delta", "ci_lo", "ci_hi", "p", "p_holm"])]
    (out / "summary.md").write_text("".join(md))
    print("".join(md))


if __name__ == "__main__":
    main()
