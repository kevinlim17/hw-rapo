"""N2 of results/round3.seed.yaml v1.0.0: pass-order permutation control on the Gate 2 front sets. Exploratory.

python3 experiments/r3_n2_perm/run.py plan       # sets, permutations, cache hits; no synthesis
python3 experiments/r3_n2_perm/run.py measure    # resumable
python3 experiments/r3_n2_perm/run.py score      # -> results/perm_control.json  (--rescore after a C3 change)

Front sets: for every Gate 2 kernel except the C3 excluded ones, the (area, latency) non-dominated points among the ok
measurements of results/nsga2_gate2_measurements.jsonl; for each point the measurement row with the smallest job id that
reached it. Permutations: 5 shuffles of that row's pass order per set, each with rng(20260930, "r3n2", kernel, row id, i)
(independent draws: a shuffle may repeat another or the original; equal pass lists are measured once).
changed = the permutation's LUT, FF, DSP, BRAM or latency differs from the original order's measurement, or its status
is not ok. HVR: per kernel and shuffle index i, the front sets' points with every set replaced by its i-th shuffle,
against the fixed constrained denominator (round3 pre-work points that fit) plus this experiment's new fitting points;
reported as (permutation HVR - -O2 order HVR), where the -O2 order HVR uses the original rows' points.
"""
import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, r3kit as K, r3score as S  # noqa: E402
from common.pareto import pareto_idx  # noqa: E402
from common.phaseorder_adapter import make_job  # noqa: E402
from common.runner import Logger  # noqa: E402
from common.seqgen import rng  # noqa: E402

SPEC = "round3.seed.yaml v1.0.0 (seed_9a2fb50d5a51) N2"
OUT, G2 = "perm_control.json", "nsga2_gate2_measurements.jsonl"
N_PERM = 5
RES = ROOT.parent / "results"
WORKERS = 2
RESF = ("lut", "ff", "dsp", "bram", "latency")


def front_sets(res: Path):
    tg, base, _ = S.fixed(str(res))
    _, excluded = S.c3_lists(res)
    rows = [r for r in K.strict_jsonl(res / G2) if r["kernel"] not in excluded]
    by = {}
    for r in rows:
        if S.n2().point(r, tg[r["kernel"]]["mode"], base[r["kernel"]])[1] is not None:
            by.setdefault(r["kernel"], []).append(r)
    out = []
    for k in sorted(by):
        pts = sorted({(r["area"], r["latency"]) for r in by[k]})
        for i in pareto_idx(pts):
            first = min((r for r in by[k] if (r["area"], r["latency"]) == pts[i]), key=lambda r: r["id"])
            out.append(first)
    return out, tg, base


def perms(r):
    ps = r["passes"].split()
    out = []
    for i in range(N_PERM):
        p = list(ps)
        rng(config.SEED, "r3n2", r["kernel"], r["id"], i).shuffle(p)
        out.append(p)
    return out


def job(k, passes, tg):
    return make_job(k, passes, group="r3n2", cosim=tg[k]["mode"] == "cosim", family=tg[k]["family"])


def all_jobs(res):
    F, tg, base = front_sets(res)
    js = {}
    for r in F:
        for p in perms(r):
            j = job(r["kernel"], p, tg)
            js[j["id"]] = j
    return F, tg, base, list(js.values())


def cmd_plan(a):
    F, tg, base, jobs = all_jobs(a.results)
    from common import cachecheck
    hits, note = cachecheck.cached_ids(jobs, "phaseorder")
    same = sum(p == r["passes"].split() for r in F for p in perms(r))
    print(f"N2: {len(F)} front sets, {len(F) * N_PERM} permutations ({same} equal to the original order), "
          f"{len(jobs)} distinct jobs, {len(hits)} in the cache [{note}]")
    print(Counter(r["kernel"] for r in F))
    return 0


def cmd_measure(a):
    log = Logger(HERE / "logs" / f"measure_{time.strftime('%Y%m%d_%H%M%S')}.log")
    try:
        K.c3_check(a.results, a.results / OUT)
        F, tg, base, jobs = all_jobs(a.results)
        secs = {}
        for r in K.strict_jsonl(a.results / G2):
            if not r.get("cached") and (r.get("wall_s") or 0) > 5:
                secs.setdefault(r["kernel"], []).append(r["wall_s"])
        mean = {k: sum(v) / len(v) for k, v in secs.items()}
        jobs.sort(key=lambda j: (-mean.get(j["kernel"], 0), j["id"]))       # slowest kernels first
        return K.run(HERE, jobs, "n2", WORKERS, log)
    except K.Stop as e:
        log(str(e))
        return e.code


def cmd_score(a):
    c3sha = K.c3_check(a.results, a.results / OUT, rescore=a.rescore)
    F, tg, base, jobs = all_jobs(a.results)
    store = K.results_by_id(HERE)
    new = {}
    for j in jobs:
        r = store.get(j["id"])
        if r:
            lab, p, f = S.point(r, tg[j["kernel"]]["mode"], base[j["kernel"]])
            if p is not None and f:
                new.setdefault(j["kernel"], []).append(p)
    keep = ("id", "status", "latency", "latency_source", "lut", "ff", "dsp", "bram", "area", "cached", "wall_s")
    sets_out, changed_n, missing = [], 0, 0
    per_kernel = {}
    for r in F:
        k = r["kernel"]
        mode = tg[k]["mode"]
        orig = S.point(r, mode, base[k])
        ps = []
        for i, p in enumerate(perms(r)):
            m = store.get(job(k, p, tg)["id"])
            if m is None:
                missing += 1
                ps.append(dict(index=i, passes=" ".join(p), status="missing", changed=None))
                continue
            ch = m["status"] != "ok" or any(m.get(f) != r.get(f) for f in RESF)
            lab, pt, fit = S.point(m, mode, base[k])
            ps.append(dict(index=i, passes=" ".join(p), same_order=p == r["passes"].split(), changed=ch, label=lab,
                           fits=fit, **{f: m.get(f) for f in keep}))
        ch_any = any(x["changed"] for x in ps if x["changed"] is not None)
        changed_n += ch_any
        sets_out.append(dict(kernel=k, family=tg[k]["family"], suite=tg[k]["suite"], row_id=r["id"],
                             order_id=r["order_id"], passes=r["passes"], n_passes=len(r["passes"].split()),
                             original={f: r.get(f) for f in (*RESF, "area", "status")}, original_fits=orig[2],
                             permutations=ps, changed=ch_any,
                             n_changed=sum(1 for x in ps if x["changed"])))
        per_kernel.setdefault(k, []).append(sets_out[-1])
    K_out = {}
    for k, ss in sorted(per_kernel.items()):
        D = S.denominator(a.results, k, new.get(k, []))
        mode = tg[k]["mode"]
        o_pts = [p for s in ss for (_, p, f) in [S.point(dict(s["original"], latency_source=mode), mode, base[k])]
                 if p is not None and f]
        h0 = S.hvr(o_pts, D)
        hp = []
        for i in range(N_PERM):
            pts = []
            for s in ss:
                x = s["permutations"][i]
                if x.get("status") == "ok" and x.get("fits"):
                    pts.append((x["area"] / base[k][0], x["latency"] / base[k][1]))
            hp.append(S.hvr(pts, D))
        K_out[k] = dict(suite=tg[k]["suite"], family=tg[k]["family"], n_sets=len(ss), n_denominator=len(D),
                        n_new_points=len(new.get(k, [])), hvr_o2_order=h0, hvr_perm=hp,
                        hvr_diff=[h - h0 for h in hp], hvr_diff_mean=sum(h - h0 for h in hp) / N_PERM,
                        n_sets_changed=sum(s["changed"] for s in ss))
    fam_all, fam = S.fam_mean({k: v["hvr_diff_mean"] for k, v in K_out.items()}, tg)
    summ = dict(n_sets=len(F), n_permutation_runs=len(F) * N_PERM, n_distinct_jobs=len(jobs),
                n_missing=missing, n_sets_changed=changed_n, share_sets_changed=changed_n / len(F),
                n_permutations_changed=sum(s["n_changed"] for s in sets_out),
                share_permutations_changed=sum(s["n_changed"] for s in sets_out) / (len(F) * N_PERM),
                hvr_diff_family_mean=fam_all, hvr_diff_family=fam,
                hvr_diff_kernel_min=min(v["hvr_diff_mean"] for v in K_out.values()),
                hvr_diff_kernel_max=max(v["hvr_diff_mean"] for v in K_out.values()),
                statuses=dict(Counter(x.get("status") for s in sets_out for x in s["permutations"])))
    for scope in ("hlsyn", "template"):
        ss = [s for s in sets_out if s["suite"] == scope]
        summ[scope] = dict(n_sets=len(ss), n_sets_changed=sum(s["changed"] for s in ss),
                           share_sets_changed=sum(s["changed"] for s in ss) / len(ss) if ss else None,
                           hvr_diff_family_mean=S.fam_mean({k: v["hvr_diff_mean"] for k, v in K_out.items()
                                                            if v["suite"] == scope}, tg)[0])
    out = dict(experiment="N2", seed_spec=SPEC, analysis="exploratory (designed after seeing earlier results)",
               generated=time.strftime("%Y-%m-%d %H:%M:%S"), c3_sha256=c3sha,
               settings=dict(n_permutations=N_PERM, seed=config.SEED, salt="rng(20260930, 'r3n2', kernel, row id, i)",
                             excluded=S.c3_lists(a.results)[1], ref=[1.1, 1.1],
                             changed="LUT, FF, DSP, BRAM or latency differs from the original order, or status not ok",
                             denominator="pre-work points that fit (C3 rule) + this experiment's new fitting points"),
               source={f: dict(sha256=K.sha256(a.results / f)) for f in (G2, "c3_feasible.json")},
               summary=summ, kernels=K_out, sets=sets_out)
    (a.results / OUT).write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"-> {a.results / OUT}: {changed_n}/{len(F)} sets changed, HVR diff family mean {fam_all:.4f}, "
          f"{missing} missing")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "measure", "score"])
    ap.add_argument("--results", type=Path, default=RES)
    ap.add_argument("--rescore", action="store_true")
    a = ap.parse_args()
    sys.exit({"plan": cmd_plan, "measure": cmd_measure, "score": cmd_score}[a.cmd](a))
