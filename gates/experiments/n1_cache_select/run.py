"""Gate 1 of nsga2.seed.yaml: cache candidates by nondominated rank and crowding, in the three transfer experiments.

python3 experiments/n1_cache_select/run.py local     # HLSyn internal and E3: rescoring only -> nsga2_gate1_{hlsyn_internal,e3}.json
python3 experiments/n1_cache_select/run.py propose   # cross transfer: (HLSyn kernel, condition) pairs not measured yet -> jobs.jsonl
VG_BACKEND=phaseorder ./run_gate.sh n1               # synthesise them
python3 experiments/n1_cache_select/run.py cross     # -> nsga2_gate1_measurements.jsonl, nsga2_gate1_cross.json

Everything except the order of candidates is transfer.seed.yaml v1.4.0 (common/transfer.proposals, rule="nsga").
Each output also holds the v1.4.0 rule scored on the same denominator ("rows_v140"), and the b=1 check against the
published v1.4.0 result.
"""
import argparse
import hashlib
import importlib.util
import json
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "e3_transfer"))
from common import config, hlsyn_data, transfer as T  # noqa: E402
from common.expkit import write_jobs  # noqa: E402
from common.phaseorder_adapter import make_job  # noqa: E402
from common.results_io import load_results, read_jsonl, write_jsonl  # noqa: E402

RES = config.VITIS_RESULTS
SPEC = "nsga2.seed.yaml v1.1.0 Gate 1"
MEAS = "nsga2_gate1_measurements.jsonl"
KEEP = ("id", "kernel", "family", "order_id", "passes", "status", "latency", "latency_source", "lut", "ff", "dsp", "bram",
        "area", "cached", "wall_s", "backend", "opt_ir_hash", "backend_ir_hash")
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _t3():
    spec = importlib.util.spec_from_file_location("t3_cross_run", ROOT / "experiments" / "t3_cross" / "run.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def check_b1(new, old_published):
    """Seed AC: the first pick and the b=1 HVR of every row equal the v1.4.0 result (|diff| <= 1e-9)."""
    key = lambda r: (r["target"], r["method"], r["rank"], r["repeat"])
    old = {key(r): r for r in old_published}
    assert set(old) == {key(r) for r in new}, "row sets differ"
    bad = []
    for r in new:
        o = old[key(r)]
        if r["picks"][:1] != o["picks"][:1] or any(abs(r[m]["1"] - o[m]["1"]) > 1e-9 for m in ("hvr", "hvr_worst_ref")):
            bad.append(key(r))
    return dict(rows=len(new), mismatched=len(bad), examples=bad[:5])


def evaluate(name, targets, train_of, feats, obj, tried, pool, denom, fam, base, published=None, **kw):
    out = {}
    for rule in ("nsga", "v1.4.0"):
        for distinct in (False, True):
            rows = T.score(T.proposals(targets, train_of, feats, obj, tried, pool, distinct=distinct, rule=rule, **kw),
                           obj, denom)
            for r in rows:
                r.update(experiment=name, family=fam[r["target"]], headroom=base[r["target"]] <= T.HEADROOM,
                         rule=rule, n_proposed={str(b): len(r["picks"][:b]) for b in T.BUDGETS})
            sfx = ("" if rule == "nsga" else "_v140") + ("_distinct" if distinct else "")
            out["rows" + sfx], out["summary" + sfx] = rows, T.summarise(rows, fam, base)
    if published is not None:
        out["check_b1"] = {s: check_b1(out["rows" + s], published["rows" + s]) for s in ("", "_distinct")}
        out["check_v140_reproduced"] = {
            s: [r["picks"] for r in out["rows_v140" + s]] == [r["picks"] for r in published["rows" + s]]
            for s in ("", "_distinct")}
    return out


def settings(pool, repeats):
    return dict(k=T.K, budgets=T.BUDGETS, ref_fixed=T.REF_FIXED, ref_margin=T.REF_MARGIN, headroom=T.HEADROOM,
                seed=config.SEED, kmeans_seed=T.KMEANS_SEED, capacity=config.CAP, n_pool=len(pool), repeats=repeats)


def write(res, name, body):
    f = res / f"nsga2_gate1_{name}.json"
    f.write_text(json.dumps(dict(experiment=name, gate=1, seed_spec=SPEC, generated=time.strftime("%Y-%m-%d %H:%M:%S"),
                                 **body), ensure_ascii=False))
    for k, v in body.items():
        if k.startswith("check"):
            print(name, k, v)
    print("->", f)


def cmd_local(res):
    # HLSyn internal: as experiments/t1_hlsyn_internal/run.py
    obj, tried, info = hlsyn_data.load()
    fam, ks = T.HLSYN_FAMILY, sorted(obj)
    feats = hlsyn_data.feature_sets(ks, HERE / "results" / "ir_o0_hlsyn")
    pool = sorted(set().union(*tried.values()) - {"baseline", "nohook"})
    denom = {k: sorted(obj[k]) for k in ks}
    base = T.headroom(obj, denom)
    pub = json.loads((res / "transfer_hlsyn_internal.json").read_text())
    body = evaluate("hlsyn_internal", ks, lambda t: [k for k in ks if fam[k] != fam[t]], feats, obj, tried, pool,
                    denom, fam, base, pub)
    write(res, "hlsyn_internal", dict(settings=settings(pool, dict(random_cluster=30, random_pick=200,
                                                                   control_shuffled_hw=30)),
                                      source=dict(path=str(hlsyn_data.SWEEP), sha256=sha(hlsyn_data.SWEEP)),
                                      baseline_hvr=base, denominator=denom, **body))
    # E3: as experiments/t2_e3/run.py (phase 1 proposes, phases 1 and 2 form the denominator)
    from e3_features import feature_sets
    R = read_jsonl(res / "transfer_e3_measurements.jsonl")
    obj, _, _, dropped = T.from_results(R)
    tried = {k: {r["order_id"] for r in R if r["kernel"] == k and r["phase"] == 1} for k in obj}
    feats, fam = feature_sets()
    ks = sorted(obj)
    feats = {n: {k: F[k] for k in ks} for n, F in feats.items()}
    pool = sorted(set().union(*tried.values()) - {"BASE"})
    denom = {k: sorted(obj[k]) for k in ks}
    base = T.headroom(obj, denom)
    pub = json.loads((res / "transfer_e3.json").read_text())
    body = evaluate("e3_templates", ks, lambda t: [k for k in ks if fam[k] != fam[t]], feats, obj, tried, pool,
                    denom, fam, base, pub)
    write(res, "e3", dict(settings=settings(pool, dict(random_cluster=30, random_pick=200, control_shuffled_hw=30)),
                          source=dict(path=str(res / "transfer_e3_measurements.jsonl"),
                                      sha256=sha(res / "transfer_e3_measurements.jsonl")),
                          dropped=dropped, baseline_hvr=base, denominator=denom, **body))


def cross_proposals(t3, ctx):
    tobj, ttried, _, _, tpl, hl, feats, pool, _ = ctx
    skip = lambda t: T.CROSS_EXCLUDE.get(T.HLSYN_FAMILY[t], ())
    train_of = lambda t: [k for k in tpl if t3.hls_kernels.family_of(k) not in skip(t)]
    return {d: T.proposals(hl, train_of, feats, tobj, ttried, pool, distinct=d, rule="nsga", **t3.REPEATS)
            for d in (False, True)}


def cmd_propose(res):
    t3 = _t3()
    ctx = t3.setup(res)
    info, seq = ctx[3], ctx[8]
    props = cross_proposals(t3, ctx)
    have = {(r["kernel"], r["order_id"]) for r in read_jsonl(res / t3.MEAS)}
    need = sorted({(r["target"], o) for rows in props.values() for r in rows for o in r["picks"]} - have)
    secs = {}
    for r in json.loads(hlsyn_data.SWEEP.read_text()):
        if not r["cached"] and not r["dedup_of"]:
            secs.setdefault(r["kernel"], []).append(r["elapsed_s"])
    jobs = [make_job(k, seq[o], group="n1cross", cosim=info[k]["mode"] == "cosim", order_id=o, family=T.HLSYN_FAMILY[k])
            for k, o in need]
    jobs.sort(key=lambda j: -sum(secs[j["kernel"]]) / len(secs[j["kernel"]]))
    main_only = len({(r["target"], o) for r in props[False] for o in r["picks"]} - have)
    write_jobs(HERE, jobs, {"note": f"{main_only} pairs for the main table, {len(need) - main_only} more for the merged one"})
    print(f"{len(jobs)} new pairs ({main_only} for the main table); {len(have)} already measured in the cross transfer")
    print(Counter(j["kernel"] for j in jobs))


def cmd_cross(res):
    t3 = _t3()
    ctx = t3.setup(res)
    _, _, hobj, info, _, hl, feats, pool, _ = ctx
    jobs = read_jsonl(HERE / "jobs.jsonl")
    R = load_results(HERE) if jobs else []
    missing = {j["id"] for j in jobs} - {r["id"] for r in R if r["status"] != "error"}
    if missing:
        sys.exit(f"{len(missing)} jobs have no result yet")
    R.sort(key=lambda r: (r["kernel"], r["order_id"]))
    write_jsonl(res / MEAS, [{k: r.get(k) for k in KEEP} for r in R])
    old = read_jsonl(res / t3.MEAS)
    base = {}
    for r in json.loads(hlsyn_data.SWEEP.read_text()):
        if r["name"] == "baseline":
            lat = r["latency_cosim_cycles" if r["mode"] == "cosim" else "latency_est_cycles"]
            base[r["kernel"]] = (hlsyn_data.area_of(dict(lut=r["LUT"], ff=r["FF"], dsp=r["DSP"], bram=r["BRAM"])), lat)
    obj = {k: dict(v) for k, v in hobj.items()}
    fails = {k: Counter() for k in hl}
    for r in old + R:
        k = r["kernel"]
        if r["status"] == "ok" and r["area"] and r["latency"]:
            assert r["latency_source"] == info[k]["mode"], r["id"]
            obj[k][r["order_id"]] = (r["area"] / base[k][0], r["latency"] / base[k][1])
        elif r in R:
            fails[k][r["status"] if r["status"] != "ok" else "no_value"] += 1
    fam = T.HLSYN_FAMILY
    denom = {k: sorted(obj[k]) for k in hl}
    bh = T.headroom(obj, denom)
    # tobj / ttried come from E3 phase 1 (training only); proposals use no HLSyn result
    tobj, ttried, _, _, tpl, _, _, _, _ = ctx
    skip = lambda t: T.CROSS_EXCLUDE.get(fam[t], ())
    train_of = lambda t: [k for k in tpl if t3.hls_kernels.family_of(k) not in skip(t)]
    out = {}
    for rule in ("nsga", "v1.4.0"):
        for d in (False, True):
            rows = T.score(T.proposals(hl, train_of, feats, tobj, ttried, pool, distinct=d, rule=rule, **t3.REPEATS),
                           obj, denom)
            missing = [(r["target"], c) for r in rows for c in r["picks"]
                       if c not in obj[r["target"]] and not any(x["kernel"] == r["target"] and x["order_id"] == c
                                                                for x in old + R)]
            assert not missing, missing[:5]
            for r in rows:
                r.update(experiment="cross", family=fam[r["target"]], headroom=bh[r["target"]] <= T.HEADROOM, rule=rule,
                         n_proposed={str(b): len(r["picks"][:b]) for b in T.BUDGETS},
                         excluded_templates=list(skip(r["target"])))
            sfx = ("" if rule == "nsga" else "_v140") + ("_distinct" if d else "")
            out["rows" + sfx], out["summary" + sfx] = rows, T.summarise(rows, fam, bh)
    # b=1 check: against v1.4.0 rows rescored on this denominator, and against the published file where the
    # denominator did not grow (it grows by the Gate 1 runs that ended ok)
    pub = json.loads((res / t3.OUT).read_text())
    grown = sorted(k for k in hl if denom[k] != pub["kernels"][k]["denominator"])
    out["check_b1"] = {s: check_b1(out["rows" + s], out["rows_v140" + s]) for s in ("", "_distinct")}
    out["check_v140_reproduced"] = {s: [r["picks"] for r in out["rows_v140" + s]] == [r["picks"] for r in pub["rows" + s]]
                                    for s in ("", "_distinct")}
    keep = lambda rows: [r for r in rows if r["target"] not in grown]
    out["check_b1_published"] = {s: check_b1(keep(out["rows" + s]), keep(pub["rows" + s])) for s in ("", "_distinct")}
    write(res, "cross", dict(
        settings=settings(pool, dict(random_cluster=3, random_pick=3, control_shuffled_hw=3)),
        source=dict(train=dict(path=str(res / t3.E3), sha256=sha(res / t3.E3)),
                    existing=dict(path=str(hlsyn_data.SWEEP), sha256=sha(hlsyn_data.SWEEP)),
                    cross=dict(path=str(res / t3.MEAS), sha256=sha(res / t3.MEAS), n_runs=len(old)),
                    new=dict(path=str(res / MEAS), sha256=sha(res / MEAS), n_runs=len(R))),
        kernels_denominator_grown=grown, failures_new={k: dict(v) for k, v in fails.items() if v},
        baseline_hvr=bh, denominator=denom, **out))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["local", "propose", "cross"])
    ap.add_argument("--results", default=str(RES))
    a = ap.parse_args()
    dict(local=cmd_local, propose=cmd_propose, cross=cmd_cross)[a.cmd](Path(a.results))
