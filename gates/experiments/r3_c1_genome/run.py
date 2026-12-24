"""C1 of results/round3.seed.yaml v1.0.0: genome range probe. Exploratory, numbers only.

python3 experiments/r3_c1_genome/run.py plan       # sets and cache hits, no synthesis
python3 experiments/r3_c1_genome/run.py measure    # (1) + (2), then (3) ddmin where needed; resumable
python3 experiments/r3_c1_genome/run.py score      # -> results/genome_probe.json  (--rescore after a C3 change)

Kernels tpl_gemv_u32_S, tpl_fir_u32_M, tpl_fir_u32_S, tpl_syrk_u32_S (direct backend, cosim).
(1) O2-expanded: the LLVM 7 -O2 expanded list, 89 passes, as it is.
(2) S33: the -O2 passes that are in the Gate 2 genome (33 of its 53 distinct passes), in -O2 first-position order with the
    Gate 2 order rule (common/setga); S33+<p>: S33 plus one of the 20 dropped passes, ordered the same way (22 sets).
explained = some set of (1) or (2) has area <= and latency <= the kernel's E3 -O2 point (transfer_e3_measurements.jsonl,
order_id O2, ok); witness = the first such set in the order above.
(3) only where explained is false: ddmin over the dropped passes added to S33 (test: the set reaches the -O2 point);
    when S33 + all 20 dropped passes does not reach it, ddmin has no start and is reported as not applicable.
"""
import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import ddmin, o2list, r3kit as K, setga  # noqa: E402
from common.phaseorder_adapter import make_job  # noqa: E402
from common.runner import Logger  # noqa: E402

SPEC = "round3.seed.yaml v1.0.0 (seed_9a2fb50d5a51) C1"
KERNELS = ("tpl_gemv_u32_S", "tpl_fir_u32_M", "tpl_fir_u32_S", "tpl_syrk_u32_S")
OUT = "genome_probe.json"
E3 = "transfer_e3_measurements.jsonl"
RES = ROOT.parent / "results"
WORKERS = 1


def sets(res: Path):
    o2, src = o2list.load(str(res / "order_results.json"))
    assert len(o2) == 89, src
    sigma = setga.load_sigma()
    distinct = list(dict.fromkeys(o2))
    conv = [p for p in distinct if p in sigma]
    dropped = [p for p in distinct if p not in sigma]
    assert (len(conv), len(dropped)) == (33, 20), (len(conv), len(dropped))
    order = lambda ps: setga.repair(setga.canonical(ps, sigma, o2))[0]
    out = [("O2-expanded", list(o2)), ("S33", order(conv))]
    out += [(f"S33+{p}", order(conv + [p])) for p in dropped]
    return out, conv, dropped, order


def o2_points(res: Path) -> dict:
    pts = {}
    for r in K.strict_jsonl(res / E3):
        if r["kernel"] in KERNELS and r["order_id"] == "O2" and r["status"] == "ok":
            assert r["kernel"] not in pts, r["kernel"]
            pts[r["kernel"]] = r
    assert set(pts) == set(KERNELS)
    return pts


def job(k, passes, group="r3c1", **meta):
    return make_job(k, passes, group=group, cosim=True, **meta)


def reaches(r, o2r) -> bool:
    return (r is not None and r["status"] == "ok" and r.get("area") is not None and r.get("latency") is not None
            and r["area"] <= o2r["area"] and r["latency"] <= o2r["latency"])


def explained_of(k, S, store, o2r):
    for sid, ps in S:
        r = store.get(job(k, ps)["id"])
        if reaches(r, o2r):
            return True, sid
    return False, None


def cmd_plan(a):
    S, *_ = sets(a.results)
    from common import cachecheck
    jobs = [job(k, ps, set_id=sid) for k in KERNELS for sid, ps in S]
    hits, note = cachecheck.cached_ids(jobs, "phaseorder")
    print(f"C1: {len(jobs)} jobs, {len(hits)} in the cache ({note})")
    return 0


def cmd_measure(a):
    log = Logger(HERE / "logs" / f"measure_{time.strftime('%Y%m%d_%H%M%S')}.log")
    try:
        K.c3_check(a.results, a.results / OUT)
    except K.Stop as e:
        log(str(e))
        return e.code
    S, conv, dropped, order = sets(a.results)
    jobs = [job(k, ps, set_id=sid) for k in KERNELS for sid, ps in S]
    try:
        rc = K.run(HERE, jobs, "c1", WORKERS, log)
    except K.Stop as e:
        log(str(e))
        return e.code
    if rc:
        return rc
    store = K.results_by_id(HERE)
    o2p = o2_points(a.results)
    for k in KERNELS:
        ok, wit = explained_of(k, S, store, o2p[k])
        log(f"{k}: explained={ok} witness={wit}")
        if ok:
            continue
        full = order(conv + dropped)
        rc = K.run(HERE, [job(k, full, set_id="S33+all")], "c1", WORKERS, log)
        if rc:
            return rc
        if not reaches(K.results_by_id(HERE).get(job(k, full)["id"]), o2p[k]):
            log(f"{k}: S33 + all dropped passes does not reach the -O2 point; ddmin not applicable")
            continue
        state = {"rc": 0}

        def test_batch(cands):
            js = [job(k, order(conv + c), set_id="ddmin") for c in cands]
            rc = K.run(HERE, js, "c1", WORKERS, log)
            if rc:
                state["rc"] = rc
                raise K.Stop(rc, "ddmin interrupted; rerun to resume")
            st = K.results_by_id(HERE)
            return [reaches(st.get(j["id"]), o2p[k]) for j in js]
        try:
            ddmin.ddmin(dropped, test_batch, log=log)
        except K.Stop as e:
            log(str(e))
            return e.code
    return 0


def cmd_score(a):
    c3sha = K.c3_check(a.results, a.results / OUT, rescore=a.rescore)
    S, conv, dropped, order = sets(a.results)
    store = K.results_by_id(HERE)
    o2p = o2_points(a.results)
    keep = ("id", "status", "latency", "latency_source", "lut", "ff", "dsp", "bram", "area", "cached", "wall_s")
    kern = {}
    for k in KERNELS:
        o = o2p[k]
        rows = []
        for sid, ps in S:
            r = store.get(job(k, ps)["id"])
            rows.append(dict(set_id=sid, n_passes=len(ps), passes=" ".join(ps),
                             **({f: r.get(f) for f in keep} if r else dict(status="missing")),
                             reaches_o2=reaches(r, o)))
        ok, wit = explained_of(k, S, store, o)
        kk = dict(o2_point=dict(id=o["id"], area=o["area"], latency=o["latency"], lut=o["lut"], ff=o["ff"],
                                dsp=o["dsp"], bram=o["bram"]),
                  sets=rows, explained=ok, witness=wit, ddmin=None)
        if not ok:
            full = order(conv + dropped)
            rf = store.get(job(k, full)["id"])
            if not reaches(rf, o):
                kk["ddmin"] = dict(applicable=False, reason="S33 + all 20 dropped passes does not reach the -O2 point",
                                   full_set=dict(status=rf and rf["status"], area=rf and rf.get("area"),
                                                 latency=rf and rf.get("latency")))
            else:
                log = []
                res = ddmin.ddmin(dropped, lambda cands: [reaches(store.get(job(k, order(conv + c))["id"]), o)
                                                          for c in cands], log=log.append)
                kk["ddmin"] = dict(applicable=True, minimal_added=res[0], rounds=res[1], log=log)
        kern[k] = kk
    out = dict(experiment="C1", seed_spec=SPEC, analysis="exploratory (designed after seeing earlier results)",
               generated=time.strftime("%Y-%m-%d %H:%M:%S"), c3_sha256=c3sha,
               settings=dict(converted=conv, dropped=dropped, n_sets_per_kernel=len(S), backend="direct", cosim=True,
                             explained_rule="a set of (1) or (2) with area <= and latency <= the E3 -O2 point",
                             order="-O2 first position (common/setga.canonical), then setga.repair"),
               source={f: dict(sha256=K.sha256(a.results / f)) for f in (E3, "order_results.json")},
               kernels=kern, n_explained=sum(v["explained"] for v in kern.values()), n_kernels=len(kern))
    (a.results / OUT).write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"-> {a.results / OUT}: explained {out['n_explained']}/{len(kern)}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "measure", "score"])
    ap.add_argument("--results", type=Path, default=RES)
    ap.add_argument("--rescore", action="store_true", help="score with the current c3_feasible.json (no synthesis)")
    a = ap.parse_args()
    sys.exit({"plan": cmd_plan, "measure": cmd_measure, "score": cmd_score}[a.cmd](a))
