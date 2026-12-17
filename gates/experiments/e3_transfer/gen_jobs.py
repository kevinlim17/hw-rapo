"""E3 — cheap transfer gate on the 8 template families (development data, F1 = csynth+cosim).

--phase 1 : pool = BASE + 64 interim orders (LLVM-7 mapped) + -O1/-O2/-O3 on all 32 tpl_* kernels
--phase 2 : set-only ablation — for every order the k=3 HW cache proposes with nearest ranking (b <= 4,
            common/transfer.py, the Seed's rules), up to 3 other permutations of the same multiset.
            Orders with no other permutation (-O1/-O2/-O3) get no job: the Seed keeps the original.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, hls_kernels, passes as P
from common.expkit import write_jobs
from common.phaseorder_adapter import make_job
from common import transfer as T
from common.results_io import load_results, read_jsonl
from common.seqgen import permutations_of

sys.path.insert(0, str(HERE))
from e3_features import feature_sets  # noqa: E402  (local helper, same directory)

OPT_SWEEP = ROOT / "experiments" / "g0_e0a_injection" / "results" / "opt_sweep.json"


def phase1():
    interim = json.loads((ROOT / "data" / "interim_orders_llvm18.json").read_text())
    drop = set()
    if OPT_SWEEP.exists():
        drop = {p for p, r in json.loads(OPT_SWEEP.read_text())["per_pass"].items() if not r["accepted_any"]}
    jobs = []
    for k in hls_kernels.all_kernels():
        kid, meta = k["kernel"], dict(family=k["family"], phase=1)
        jobs.append(make_job(kid, [], group="pool", order_id="BASE", backend="direct", **meta))
        for o in interim["orders"]:
            jobs.append(make_job(kid, P.map_newpm_order(o["passes"], drop), group="pool", order_id=o["id"],
                                 backend="direct", **meta))
        for lv in ("O1", "O2", "O3"):
            jobs.append(make_job(kid, [f"-{lv}"], group="pool", order_id=lv, backend="direct", **meta))
    return jobs


def phase2(p1, reps):
    R = [r for r in load_results(HERE) if r.get("phase") == 1]
    if not R:
        sys.exit("phase 2 needs phase-1 results (run phase 1 first)")
    obj, tried, _, _ = T.from_results(R)
    fsets, fam = feature_sets()
    ks = sorted(obj)
    pool = sorted(set().union(*tried.values()) - {"BASE"})
    rows = T.proposals(ks, lambda t: [k for k in ks if fam[k] != fam[t]], fsets, obj, tried, pool,
                       n_cluster=0, n_pick=0, n_control=0)
    seq_of = {(j["kernel"], j["meta"]["order_id"]): j["passes"] for j in p1}
    jobs = []
    for r in rows:
        if (r["method"], r["rank"]) != ("cache_hw", "nearest"):
            continue
        t = r["target"]
        for o in r["picks"]:
            others = [p for p in permutations_of(seq_of[(t, o)], reps + 1, config.SEED, f"e3set|{o}") if p != seq_of[(t, o)]]
            for i, perm in enumerate(others[:reps]):
                jobs.append(make_job(t, perm, group="setonly", order_id=f"{o}~{i}", source_order=o, perm_idx=i, phase=2,
                                     backend="direct", family=hls_kernels.family_of(t)))
    return jobs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", type=int, default=1, choices=[1, 2])
    ap.add_argument("--reps", type=int, default=3)
    a = ap.parse_args()
    p1 = phase1()
    jobs = p1 + (phase2(p1, a.reps) if a.phase == 2 else [])
    write_jobs(HERE, jobs, {"note": f"phase {a.phase}", "phase1": len(p1), "phase2": len(jobs) - len(p1)})


if __name__ == "__main__":
    main()
