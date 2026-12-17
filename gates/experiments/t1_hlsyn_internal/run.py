"""HLSyn internal transfer (Seed stage 1): leave-one-family-out on the existing 4,160 runs. No synthesis.

python3 experiments/t1_hlsyn_internal/run.py [--out /root/vitis/results/transfer_hlsyn_internal.json]
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from common import config, hlsyn_data, transfer as T  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/root/vitis/results/transfer_hlsyn_internal.json")
    a = ap.parse_args()
    t0 = time.time()
    obj, tried, info = hlsyn_data.load()
    fam = T.HLSYN_FAMILY
    ks = sorted(obj)
    assert set(info) == set(fam), set(info) ^ set(fam)
    feats = hlsyn_data.feature_sets(ks, HERE / "results" / "ir_o0")
    pool = sorted(set().union(*tried.values()) - {"baseline", "nohook"})
    denom = {k: sorted(obj[k]) for k in ks}
    train_of = lambda t: [k for k in ks if fam[k] != fam[t]]
    base = T.headroom(obj, denom)

    def evaluate(**kw):
        return T.score(T.proposals(ks, train_of, feats, obj, tried, pool, **kw), obj, denom)
    rows, merged = evaluate(), evaluate(distinct=True)      # merged: conditions with equal results count once
    for r in rows + merged:
        r.update(experiment="hlsyn_internal", family=fam[r["target"]], headroom=base[r["target"]] <= T.HEADROOM,
                 denominator=r["target"],        # key into kernels[...]["denominator"]
                 n_proposed={str(b): len(r["picks"][:b]) for b in T.BUDGETS})
    small = dict(n_cluster=0, n_pick=0, n_control=0)
    main_only = lambda rs: T.summarise([r for r in rs if r["method"].startswith("cache_")], fam, base)
    sens = {}
    for s in (2, 3, 4, 5):
        sens[f"kmeans_seed_{s}"] = main_only(evaluate(kmeans_seed=s, **small))
    out = dict(
        experiment="hlsyn_internal", generated=time.strftime("%Y-%m-%d %H:%M:%S"), seed_spec="transfer.seed.yaml v1.4.0",
        source=dict(path=str(hlsyn_data.SWEEP), sha256=hashlib.sha256(hlsyn_data.SWEEP.read_bytes()).hexdigest()),
        settings=dict(k=T.K, budgets=T.BUDGETS, ref_fixed=T.REF_FIXED, ref_margin=T.REF_MARGIN, headroom=T.HEADROOM,
                      seed=config.SEED, kmeans_seed=T.KMEANS_SEED, capacity=config.CAP, n_pool=len(pool),
                      repeats=dict(random_cluster=30, random_pick=200, control_shuffled_hw=30)),
        kernels={k: dict(family=fam[k], **info[k], denominator=denom.get(k), baseline_hvr=base.get(k),
                         ref_worst=T.ref_worst([obj[k][c] for c in denom[k]]) if k in obj else None) for k in info},
        features=feats, summary=T.summarise(rows, fam, base), sensitivity=sens, rows=rows,
        summary_distinct=T.summarise(merged, fam, base), rows_distinct=merged)
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False))
    print(f"{len(rows)} + {len(merged)} rows, {len(ks)} kernels, pool {len(pool)}, {time.time() - t0:.0f} s -> {a.out}")


if __name__ == "__main__":
    main()
