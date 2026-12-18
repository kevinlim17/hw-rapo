"""Cross transfer, templates -> HLSyn (Seed stage 4).

python3 experiments/t3_cross/run.py propose   # caches from E3 phase 1 -> transfer_cross_proposals.json, jobs.jsonl
VG_BACKEND=phaseorder ./run_gate.sh t3        # synthesise the proposed (HLSyn kernel, condition) pairs
python3 experiments/t3_cross/run.py score     # -> transfer_cross_measurements.jsonl, transfer_cross.json
Proposals are written before any of them is measured; score recomputes them and stops if they differ.
"""
import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, hls_kernels, hlsyn_data, transfer as T  # noqa: E402
from common.expkit import write_jobs  # noqa: E402
from common.phaseorder_adapter import make_job  # noqa: E402
from common.results_io import load_results, read_jsonl, write_jsonl  # noqa: E402

RES = config.VITIS_RESULTS
E3 = "transfer_e3_measurements.jsonl"
PROPOSALS, MEAS, OUT = "transfer_cross_proposals.json", "transfer_cross_measurements.jsonl", "transfer_cross.json"
REPEATS = dict(n_cluster=3, n_pick=3, n_control=3)
KEEP = ("id", "kernel", "family", "order_id", "passes", "status", "latency", "latency_source", "lut", "ff", "dsp", "bram",
        "area", "cached", "wall_s", "backend", "opt_ir_hash", "backend_ir_hash")
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


def setup(res):
    """Training data (E3 phase 1 only), the existing HLSyn runs, and features aligned over all 64 kernels."""
    e3 = [r for r in read_jsonl(res / E3) if r["phase"] == 1]
    tobj, ttried, _, dropped = T.from_results(e3)
    assert not dropped, dropped
    hobj, _, info = hlsyn_data.load()
    tpl, hl = sorted(tobj), sorted(hobj)
    assert len(tpl) == 32 and len(hl) == 32 and set(hl) == set(T.HLSYN_FAMILY)
    feats = hlsyn_data.feature_sets(tpl + hl, HERE / "results" / "ir_o0")
    pool = sorted(set().union(*ttried.values()) - {"BASE"})
    seqs = {}
    for r in e3:
        seqs.setdefault(r["order_id"], set()).add(r["passes"])
    assert all(len(v) == 1 for v in seqs.values())      # one pass list per condition on every template
    return tobj, ttried, hobj, info, tpl, hl, feats, pool, {o: next(iter(v)).split() for o, v in seqs.items()}


def propose(ctx):
    tobj, ttried, _, _, tpl, hl, feats, pool, _ = ctx
    skip = lambda t: T.CROSS_EXCLUDE.get(T.HLSYN_FAMILY[t], ())
    train_of = lambda t: [k for k in tpl if hls_kernels.family_of(k) not in skip(t)]
    return [T.proposals(hl, train_of, feats, tobj, ttried, pool, distinct=m, **REPEATS) for m in (False, True)]


def cmd_propose(res):
    ctx = setup(res)
    rows, merged = propose(ctx)
    info, seq = ctx[3], ctx[8]
    f = res / PROPOSALS
    if f.exists() and {k: json.loads(f.read_text())[k] for k in ("rows", "rows_distinct")} != json.loads(
            json.dumps(dict(rows=rows, rows_distinct=merged))):
        sys.exit(f"{f} holds other proposals; not overwritten")
    if not f.exists():
        f.write_text(json.dumps(dict(generated=time.strftime("%Y-%m-%d %H:%M:%S"), seed=config.SEED, repeats=REPEATS,
                                     e3_sha256=sha(res / E3), rows=rows, rows_distinct=merged), ensure_ascii=False))
    measured, secs = {}, {}
    for r in json.loads(hlsyn_data.SWEEP.read_text()):
        measured.setdefault(r["kernel"], set()).add(tuple(r["pass_seq"]))
        if not r["cached"] and not r["dedup_of"]:
            secs.setdefault(r["kernel"], []).append(r["elapsed_s"])
    need = sorted({(r["target"], o) for r in rows + merged for o in r["picks"]})
    assert not [1 for k, o in need if tuple(seq[o]) in measured[k]]     # none of the 130 conditions is an E3 one
    jobs = [make_job(k, seq[o], group="cross", cosim=info[k]["mode"] == "cosim", order_id=o, family=T.HLSYN_FAMILY[k])
            for k, o in need]
    jobs.sort(key=lambda j: -sum(secs[j["kernel"]]) / len(secs[j["kernel"]]))      # slowest kernels first
    main_only = len({(r["target"], o) for r in rows for o in r["picks"]})
    write_jobs(HERE, jobs, {"note": f"{main_only} pairs for the main table, {len(need) - main_only} more for the merged one"})
    print(Counter(j["kernel"] for j in jobs))


def cmd_score(res):
    t0 = time.time()
    ctx = setup(res)
    _, _, hobj, info, _, hl, feats, pool, _ = ctx
    rows, merged = propose(ctx)
    saved = json.loads((res / PROPOSALS).read_text())
    assert json.loads(json.dumps([rows, merged])) == [saved["rows"], saved["rows_distinct"]], "proposals changed"
    R = load_results(HERE)
    missing = {j["id"] for j in read_jsonl(HERE / "jobs.jsonl")} - {r["id"] for r in R if r["status"] != "error"}
    if missing:
        sys.exit(f"{len(missing)} jobs have no result yet")
    R.sort(key=lambda r: (r["kernel"], r["order_id"]))
    write_jsonl(res / MEAS, [{k: r.get(k) for k in KEEP} for r in R])
    base = {}
    for r in json.loads(hlsyn_data.SWEEP.read_text()):
        if r["name"] == "baseline":
            lat = r["latency_cosim_cycles" if r["mode"] == "cosim" else "latency_est_cycles"]
            base[r["kernel"]] = (hlsyn_data.area_of(dict(lut=r["LUT"], ff=r["FF"], dsp=r["DSP"], bram=r["BRAM"])), lat)
    obj = {k: dict(v) for k, v in hobj.items()}
    new_fail = {k: Counter() for k in hl}
    for r in R:
        k = r["kernel"]
        if r["status"] == "ok" and r["area"] and r["latency"]:
            assert r["latency_source"] == info[k]["mode"], r["id"]
            obj[k][r["order_id"]] = (r["area"] / base[k][0], r["latency"] / base[k][1])
        else:
            new_fail[k][r["status"] if r["status"] != "ok" else "no_value"] += 1
    fam = T.HLSYN_FAMILY
    denom = {k: sorted(obj[k]) for k in hl}
    bh = T.headroom(obj, denom)
    for r in T.score(rows, obj, denom) + T.score(merged, obj, denom):
        r.update(experiment="cross", family=fam[r["target"]], headroom=bh[r["target"]] <= T.HEADROOM,
                 denominator=r["target"], n_proposed={str(b): len(r["picks"][:b]) for b in T.BUDGETS},
                 excluded_templates=list(T.CROSS_EXCLUDE.get(fam[r["target"]], ())))
    out = dict(
        experiment="cross", generated=time.strftime("%Y-%m-%d %H:%M:%S"), seed_spec="transfer.seed.yaml v1.4.0",
        source=dict(train=dict(path=str(res / E3), sha256=sha(res / E3)),
                    existing=dict(path=str(hlsyn_data.SWEEP), sha256=sha(hlsyn_data.SWEEP)),
                    new=dict(path=str(res / MEAS), sha256=sha(res / MEAS), n_runs=len(R)),
                    proposals=dict(path=str(res / PROPOSALS), sha256=sha(res / PROPOSALS))),
        settings=dict(k=T.K, budgets=T.BUDGETS, ref_fixed=T.REF_FIXED, ref_margin=T.REF_MARGIN, headroom=T.HEADROOM,
                      seed=config.SEED, kmeans_seed=T.KMEANS_SEED, capacity=config.CAP, n_pool=len(pool),
                      repeats=dict(random_cluster=3, random_pick=3, control_shuffled_hw=3)),
        kernels={k: dict(family=fam[k], mode=info[k]["mode"], failures=dict(new_fail[k]),
                         failures_existing=info[k]["failures"], denominator=denom[k], baseline_hvr=bh[k],
                         ref_worst=T.ref_worst([obj[k][c] for c in denom[k]])) for k in hl},
        features=feats, summary=T.summarise(rows, fam, bh), rows=rows,
        summary_distinct=T.summarise(merged, fam, bh), rows_distinct=merged)
    (res / OUT).write_text(json.dumps(out, ensure_ascii=False))
    print(f"{len(rows)} + {len(merged)} rows, {len(R)} new runs, {time.time() - t0:.0f} s -> {res / OUT}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["propose", "score"])
    ap.add_argument("--results", default=str(RES))
    a = ap.parse_args()
    (cmd_propose if a.cmd == "propose" else cmd_score)(Path(a.results))
