"""G-proxy — interim §7 Q1: does the LLVM-18 proxy's (area, cycles) ranking agree with Vitis csynth/cosim?
32 tpl_* kernels (ported template families, direct backend) x (BASE + 16 shared interim orders + -O1/-O2/-O3)."""
import argparse
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import hls_kernels, passes as P
from common.expkit import write_jobs
from common.phaseorder_adapter import make_job

DATA = ROOT / "data"
OPT_SWEEP = ROOT / "experiments" / "g0_e0a_injection" / "results" / "opt_sweep.json"


def rejected_on_llvm7() -> set:
    if not OPT_SWEEP.exists():
        return set()
    per = json.loads(OPT_SWEEP.read_text())["per_pass"]
    return {p for p, r in per.items() if not r["accepted_any"]}


def pick_orders(n: int) -> list[str]:
    """n interim orders spread evenly over the mean normalised proxy-cycles ranking (shared by all kernels)."""
    rows = list(csv.DictReader(open(DATA / "proxy_evals_llvm18_tail_none.csv")))
    base = {r["kernel"]: float(r["cycles"]) for r in rows if r["order_id"] == "BASE"}
    score = {}
    for r in rows:
        if r["order_id"].startswith("R"):
            score.setdefault(r["order_id"], []).append(float(r["cycles"]) / base[r["kernel"]])
    ranked = sorted(score, key=lambda o: (sum(score[o]) / len(score[o]), o))
    step = (len(ranked) - 1) / (n - 1)
    return sorted({ranked[round(i * step)] for i in range(n)})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-orders", type=int, default=16)
    ap.add_argument("--all-orders", action="store_true", help="all 64 interim orders (E3 pool size)")
    a = ap.parse_args()
    interim = json.loads((DATA / "interim_orders_llvm18.json").read_text())
    orders = {o["id"]: o["passes"] for o in interim["orders"]}
    chosen = sorted(orders) if a.all_orders else pick_orders(a.n_orders)
    drop = rejected_on_llvm7()
    jobs = []
    for k in hls_kernels.all_kernels():
        kid = k["kernel"]
        common_meta = dict(family=k["family"], proxy_kernel=k["proxy_kernel"])
        jobs.append(make_job(kid, [], group="base", order_id="BASE", backend="direct", **common_meta))
        for oid in chosen:
            seq = P.map_newpm_order(orders[oid], drop)
            approx = sum(P.NEWPM_TO_LEGACY[n][1] != "exact" for n in orders[oid])
            jobs.append(make_job(kid, seq, group="interim", order_id=oid, backend="direct", n_approx=approx, **common_meta))
        for lv in ("O1", "O2", "O3"):
            jobs.append(make_job(kid, [f"-{lv}"], group="olevel", order_id=lv, backend="direct", **common_meta))
    (HERE / "mapping_table.md").write_text("# LLVM 18 new-PM → LLVM 7 legacy 매핑\n\n" + P.mapping_table_md() +
                                           f"\nLLVM 7에서 거부되어 제거한 패스: {sorted(drop) or '없음(또는 G0 미실행)'}\n")
    write_jobs(HERE, jobs, {"note": f"{len(chosen)} interim orders: {' '.join(chosen)}", "orders": chosen,
                            "dropped_on_llvm7": sorted(drop)})


if __name__ == "__main__":
    main()
