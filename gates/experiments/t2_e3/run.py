"""E3 template transfer (Seed stage 3): leave-one-family-out on the e3_transfer runs. No synthesis.

python3 experiments/t2_e3/run.py [--exp experiments/e3_transfer] [--results /root/vitis/results]
Writes transfer_e3_measurements.jsonl (every run, failures included) and transfer_e3.json.
Proposals see phase 1 only; the denominator is every ok run of the kernel in phases 1 and 2.
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "e3_transfer"))
from common import config, transfer as T  # noqa: E402
from common.results_io import load_results, read_jsonl, write_jsonl  # noqa: E402
from common.seqgen import permutations_of  # noqa: E402
from e3_features import feature_sets  # noqa: E402

KEEP = ("id", "kernel", "family", "order_id", "phase", "source_order", "perm_idx", "passes", "status", "latency",
        "latency_source", "lut", "ff", "dsp", "bram", "area", "cached", "wall_s", "backend", "backend_ir_hash")
REPS = 3


def permuted_ids(jobs):
    """(kernel, order) -> condition ids of its phase-2 permutations, in perm_idx order.
    Looked up by pass list: a permutation that equals another condition was measured under that id."""
    by_pass = {(j["kernel"], tuple(j["passes"])): j["meta"]["order_id"] for j in jobs}
    seq = {(j["kernel"], j["meta"]["order_id"]): j["passes"] for j in jobs if j["meta"]["phase"] == 1}

    def ids(k, o):
        p0 = seq[k, o]
        others = [p for p in permutations_of(p0, REPS + 1, config.SEED, f"e3set|{o}") if p != p0][:REPS]
        out = [by_pass.get((k, tuple(p))) for p in others]
        assert None not in out, f"phase 2 was not run for {k} {o}"
        return out
    return ids


def order_vs_set(rows, obj, denom, ids):
    """Seed: each proposed order vs the mean HVR of REPS other orders of the same passes."""
    out = []
    for r in rows:
        if (r["method"], r["rank"]) != ("cache_hw", "nearest"):
            continue
        t = r["target"]
        alts = {o: ids(t, o) for o in r["picks"]}
        reps = [dict(target=t, picks=[alts[o][i % len(alts[o])] if alts[o] else o for o in r["picks"]])
                for i in range(REPS)]          # fewer than REPS permutations: cycle through those there are
        T.score(reps, obj, denom)
        row = dict(target=t, family=r["family"], picks=r["picks"], set_picks=[x["picks"] for x in reps],
                   n_perms={o: len(a) for o, a in alts.items()})
        for m in ("hvr", "hvr_worst_ref"):
            row[m] = {str(b): dict(order=r[m][str(b)], set=sum(x[m][str(b)] for x in reps) / REPS,
                                   set_reps=[x[m][str(b)] for x in reps]) for b in T.BUDGETS}
        out.append(row)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", default=str(ROOT / "experiments" / "e3_transfer"))
    ap.add_argument("--results", default=str(config.VITIS_RESULTS))
    a = ap.parse_args()
    t0, exp, res = time.time(), Path(a.exp), Path(a.results)
    jobs = read_jsonl(exp / "jobs.jsonl")
    R = load_results(exp)
    missing = {j["id"] for j in jobs} - {r["id"] for r in R if r["status"] != "error"}
    if missing:
        sys.exit(f"{len(missing)} of {len(jobs)} E3 jobs have no result yet")
    R.sort(key=lambda r: (r["kernel"], r["phase"], r["order_id"]))
    meas = res / "transfer_e3_measurements.jsonl"
    write_jsonl(meas, [{k: r.get(k) for k in KEEP} for r in R])

    obj, tried_all, _, dropped = T.from_results(R)
    tried = {k: {r["order_id"] for r in R if r["kernel"] == k and r["phase"] == 1} for k in obj}
    feats, fam = feature_sets()
    ks = sorted(obj)
    feats = {n: {k: F[k] for k in ks} for n, F in feats.items()}
    pool = sorted(set().union(*tried.values()) - {"BASE"})
    denom = {k: sorted(obj[k]) for k in ks}
    base = T.headroom(obj, denom)
    train_of = lambda t: [k for k in ks if fam[k] != fam[t]]

    def evaluate(**kw):
        return T.score(T.proposals(ks, train_of, feats, obj, tried, pool, **kw), obj, denom)
    rows, merged = evaluate(), evaluate(distinct=True)
    for r in rows + merged:
        r.update(experiment="e3_templates", family=fam[r["target"]], headroom=base[r["target"]] <= T.HEADROOM,
                 denominator=r["target"], n_proposed={str(b): len(r["picks"][:b]) for b in T.BUDGETS})
    fails = {k: {} for k in fam}
    for r in R:
        if r["status"] != "ok":
            fails[r["kernel"]][r["status"]] = fails[r["kernel"]].get(r["status"], 0) + 1
    ovs = order_vs_set(rows, obj, denom, permuted_ids(jobs))
    n = [x for r in ovs for x in r["n_perms"].values()]
    out = dict(
        experiment="e3_templates", generated=time.strftime("%Y-%m-%d %H:%M:%S"), seed_spec="transfer.seed.yaml v1.4.0",
        source=dict(path=str(meas), sha256=hashlib.sha256(meas.read_bytes()).hexdigest(), n_runs=len(R)),
        settings=dict(k=T.K, budgets=T.BUDGETS, ref_fixed=T.REF_FIXED, ref_margin=T.REF_MARGIN, headroom=T.HEADROOM,
                      seed=config.SEED, kmeans_seed=T.KMEANS_SEED, capacity=config.CAP, n_pool=len(pool),
                      repeats=dict(random_cluster=30, random_pick=200, control_shuffled_hw=30)),
        kernels={k: dict(family=fam[k], mode="cosim", failures=fails[k], dropped=dropped.get(k),
                         denominator=denom.get(k), baseline_hvr=base.get(k),
                         ref_worst=T.ref_worst([obj[k][c] for c in denom[k]]) if k in obj else None) for k in sorted(fam)},
        features=feats, summary=T.summarise(rows, fam, base), rows=rows,
        summary_distinct=T.summarise(merged, fam, base), rows_distinct=merged,
        order_vs_set=dict(rows=ovs, n_candidates=len(n), n_fewer_than_3=sum(0 < x < REPS for x in n),
                          n_no_permutation=sum(x == 0 for x in n)))
    (res / "transfer_e3.json").write_text(json.dumps(out, ensure_ascii=False))
    print(f"{len(rows)} + {len(merged)} rows, {len(ks)} kernels, pool {len(pool)}, dropped {dropped}, "
          f"{time.time() - t0:.0f} s -> {res / 'transfer_e3.json'}")


if __name__ == "__main__":
    main()
