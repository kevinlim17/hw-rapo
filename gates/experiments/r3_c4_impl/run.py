"""C4 of results/round3.seed.yaml v1.0.0: do csynth area differences survive Vivado implementation? Exploratory.

python3 experiments/r3_c4_impl/run.py plan       # points and jobs, no synthesis
python3 experiments/r3_c4_impl/run.py measure    # every point twice with export_design -flow impl (resumable)
python3 experiments/r3_c4_impl/run.py score      # -> results/impl_check.json  (--rescore after a C3 change)

Points (Seed AC C4; the LUT values are checked against the source rows):
  tpl_gemv_u32_S  O2 (847 LUT, E3 -O2), genome best (940, the Gate 2 front row), baseline (940, E3 BASE)
  tpl_fir_u32_M   724 (E3 -O2), 732 (E3 BASE)
  tpl_fir_u32_S   724 (E3 -O2), 731 (E3 BASE), 732 (E3 -O1)
  tpl_syrk_u32_S  764 (E3 -O2), 772 (E3 -O1)
  hlsyn-stencil-2d, -stencil-3d, -2mm, -nw, -mvt: baseline (sweep 'baseline'), and among the Gate 2 front rows (as N2:
  non-dominated (area, latency) of the ok Gate 2 measurements, smallest job id per point) the area minimum, the latency
  minimum and the knee (smallest Euclidean distance to the origin of the baseline-normalised (area, latency); ties: id).
Every point runs twice (key tag repeat=1, repeat=2: distinct cache entries, so a rerun resumes) through the direct backend
with export_design -flow impl and no cosim (the latency is the source row's), limit VG_IMPL_TIMEOUT_S = 5400 s.
Pairs: within a kernel, every pair of points whose csynth area (from the impl jobs' own csynth report) differs. impl area
= mean of the two runs. kept / flipped / tie, tie = |impl difference| <= the larger of the two points' run-to-run
differences. HVR on impl area: per kernel, each point alone (plus baseline) against the kernel's C4 point set, with the
area from csynth and from impl (impl normalised by the baseline's impl area).
"""
import argparse
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, r3kit as K, r3score as S  # noqa: E402
from common.pareto import hv2d, pareto_idx  # noqa: E402
from common.phaseorder_adapter import area_of, make_job  # noqa: E402
from common.runner import Logger  # noqa: E402

SPEC = "round3.seed.yaml v1.0.0 (seed_9a2fb50d5a51) C4"
OUT = "impl_check.json"
E3, G2, SWEEP = "transfer_e3_measurements.jsonl", "nsga2_gate2_measurements.jsonl", "hlsyn_sweep_results.json"
RES = ROOT.parent / "results"
WORKERS = 2                        # Vivado impl: large working directories and memory
REPEATS = (1, 2)
TEMPLATE = {"tpl_gemv_u32_S": [("O2", "e3:O2", 847), ("genome_best", "gate2_front", 940), ("baseline", "e3:BASE", 940)],
            "tpl_fir_u32_M": [("O2", "e3:O2", 724), ("baseline", "e3:BASE", 732)],
            "tpl_fir_u32_S": [("O2", "e3:O2", 724), ("baseline", "e3:BASE", 731), ("O1", "e3:O1", 732)],
            "tpl_syrk_u32_S": [("O2", "e3:O2", 764), ("O1", "e3:O1", 772)]}
HLSYN = ("hlsyn-stencil-2d", "hlsyn-stencil-3d", "hlsyn-2mm", "hlsyn-nw", "hlsyn-mvt")


def gate2_front(res, tg, base):
    rows = [r for r in K.strict_jsonl(res / G2)]
    by = {}
    for r in rows:
        k = r["kernel"]
        if k in tg and S.n2().point(r, tg[k]["mode"], base[k])[1] is not None:
            by.setdefault(k, []).append(r)
    out = {}
    for k, rs in by.items():
        pts = sorted({(r["area"], r["latency"]) for r in rs})
        out[k] = [min((r for r in rs if (r["area"], r["latency"]) == pts[i]), key=lambda r: r["id"])
                  for i in pareto_idx(pts)]
    return out


def points(res: Path):
    """kernel -> [dict(role, source, passes, lut, area, latency, ratio)] (roles sharing a pass list are merged)."""
    tg, base, _ = S.fixed(str(res))
    _, excluded = S.c3_lists(res)
    e3 = {(r["kernel"], r["order_id"]): r for r in K.strict_jsonl(res / E3) if r.get("phase") == 1}
    fr = gate2_front(res, tg, base)
    out = {}
    for k, spec in TEMPLATE.items():
        P = []
        for role, src, lut in spec:
            r = e3[k, src[3:]] if src.startswith("e3:") else min(fr[k], key=lambda r: (r["area"], r["id"]))
            assert r["status"] == "ok" and r["lut"] == lut, (k, role, r["lut"], lut)
            P.append(dict(role=role, source=f"{E3 if src.startswith('e3') else G2}:{r['id']}", passes=r["passes"],
                          lut=r["lut"], area=r["area"], latency=r["latency"]))
        out[k] = P
    sweep = json.loads((res / SWEEP).read_text())
    for k in HLSYN:
        assert k not in excluded
        b = next(r for r in sweep if r["kernel"] == k and r["name"] == "baseline")
        lat = b["latency_cosim_cycles" if b["mode"] == "cosim" else "latency_est_cycles"]
        P = [dict(role="baseline", source=f"{SWEEP}:baseline", passes="", lut=b["LUT"], area=base[k][0], latency=lat)]
        F = fr[k]
        ratio = lambda r: (r["area"] / base[k][0], r["latency"] / base[k][1])
        pick = {"area_min": min(F, key=lambda r: (ratio(r)[0], ratio(r)[1], r["id"])),
                "latency_min": min(F, key=lambda r: (ratio(r)[1], ratio(r)[0], r["id"])),
                "knee": min(F, key=lambda r: (math.hypot(*ratio(r)), r["id"]))}
        for role, r in pick.items():
            P.append(dict(role=role, source=f"{G2}:{r['id']}", passes=r["passes"], lut=r["lut"], area=r["area"],
                          latency=r["latency"]))
        out[k] = P
    merged = {}
    for k, P in out.items():
        m = {}
        for p in P:
            if p["passes"] in m:
                m[p["passes"]]["roles"].append(p["role"])
            else:
                m[p["passes"]] = dict(p, roles=[p["role"]])
        merged[k] = list(m.values())
    return merged, tg, base


def jobs_of(k, p):
    """Two impl runs per point. The repeat tag must sit on the job itself (make_job puts extra keywords in meta), so
    each repeat has its own direct cache key and neither is answered by the other's cache entry."""
    out = []
    for i in REPEATS:
        j = make_job(k, p["passes"].split(), group="r3c4", variant=f"impl_r{i}", impl=True, cosim=False,
                     backend="direct", roles=p["roles"])
        j["key_tags"] = [f"repeat={i}"]
        out.append(j)
    return out


def cmd_plan(a):
    P, *_ = points(a.results)
    js = [j for k, ps in P.items() for p in ps for j in jobs_of(k, p)]
    for k, ps in P.items():
        print(k, [(p["roles"], p["lut"]) for p in ps])
    print(f"C4: {sum(len(v) for v in P.values())} points, {len(js)} impl jobs")
    return 0


def cmd_measure(a):
    log = Logger(HERE / "logs" / f"measure_{time.strftime('%Y%m%d_%H%M%S')}.log")
    try:
        K.c3_check(a.results, a.results / OUT)
        P, *_ = points(a.results)
        js = [j for k, ps in sorted(P.items(), key=lambda x: x[0].startswith("tpl")) for p in ps for j in jobs_of(k, p)]
        return K.run(HERE, js, "c4", WORKERS, log)
    except K.Stop as e:
        log(str(e))
        return e.code


def impl_area(r):
    v = [r.get(f"impl_{x}") for x in ("lut", "ff", "dsp", "bram")]
    if None in v:
        return None
    return sum(x / config.CAP[n] for x, n in zip(v, ("lut", "ff", "dsp", "bram")))


def cmd_score(a):
    c3sha = K.c3_check(a.results, a.results / OUT, rescore=a.rescore)
    P, tg, base = points(a.results)
    store = K.results_by_id(HERE)
    kern, pairs_all = {}, Counter()
    for k, ps in P.items():
        rows = []
        for p in ps:
            runs = [store.get(j["id"]) for j in jobs_of(k, p)]
            ia = [impl_area(r) if r and r["status"] == "ok" else None for r in runs]
            ca = [r["area"] if r and r.get("area") is not None else None for r in runs]
            rows.append(dict(p, runs=[dict(status=r and r["status"], csynth_area=r and r.get("area"),
                                           csynth=r and {f: r.get(f) for f in ("lut", "ff", "dsp", "bram")},
                                           impl={f: r and r.get(f"impl_{f}") for f in ("lut", "ff", "dsp", "bram")},
                                           impl_area=x, impl_cp_ns=r and r.get("impl_cp_ns"),
                                           wall_s=r and r.get("wall_s")) for r, x in zip(runs, ia)],
                             csynth_area=ca[0] if ca[0] is not None else ca[1],
                             csynth_runs_equal=(ca[0] == ca[1]) if None not in ca else None,
                             impl_area_mean=sum(ia) / 2 if None not in ia else None,
                             impl_spread=abs(ia[0] - ia[1]) if None not in ia else None))
        pairs = []
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                x, y = rows[i], rows[j]
                if None in (x["csynth_area"], y["csynth_area"]) or x["csynth_area"] == y["csynth_area"]:
                    continue
                if None in (x["impl_area_mean"], y["impl_area_mean"]):
                    pairs.append(dict(a=x["roles"], b=y["roles"], outcome="missing"))
                    continue
                dc = x["csynth_area"] - y["csynth_area"]
                di = x["impl_area_mean"] - y["impl_area_mean"]
                tol = max(x["impl_spread"], y["impl_spread"])
                out = "tie" if abs(di) <= tol else "kept" if (di > 0) == (dc > 0) else "flipped"
                pairs.append(dict(a=x["roles"], b=y["roles"], csynth_diff=dc, impl_diff=di, tol=tol, outcome=out,
                                  csynth_diff_pct=100 * dc / y["csynth_area"], impl_diff_pct=100 * di / y["impl_area_mean"]))
                pairs_all[out] += 1
        bl = next(r for r in rows if "baseline" in r["roles"]) if any("baseline" in r["roles"] for r in rows) else None
        hv = {}
        if bl and bl["impl_area_mean"] and all(r["impl_area_mean"] for r in rows):
            bc, bi, blat = bl["csynth_area"], bl["impl_area_mean"], bl["latency"]
            for basis in ("csynth", "impl"):
                pts = [((r["csynth_area"] / bc) if basis == "csynth" else (r["impl_area_mean"] / bi),
                        r["latency"] / blat) for r in rows]
                D = [q for q in pts]
                hv[basis] = {"+".join(r["roles"]): hv2d([q, (1.0, 1.0)], (1.1, 1.1)) / hv2d([*D, (1.0, 1.0)], (1.1, 1.1))
                             for r, q in zip(rows, pts)}
        kern[k] = dict(suite="template" if k.startswith("tpl_") else "hlsyn", points=rows, pairs=pairs,
                       outcomes=dict(Counter(p["outcome"] for p in pairs)), hvr=hv)
    n = pairs_all["kept"] + pairs_all["flipped"] + pairs_all["tie"]
    out = dict(experiment="C4", seed_spec=SPEC, analysis="exploratory (designed after seeing earlier results)",
               generated=time.strftime("%Y-%m-%d %H:%M:%S"), c3_sha256=c3sha,
               settings=dict(repeats=len(REPEATS), flow="export_design -flow impl -rtl verilog, no cosim",
                             impl_timeout_s=int(__import__("os").environ.get("VG_IMPL_TIMEOUT_S", "5400")),
                             area="LUT/63400 + FF/126800 + DSP/240 + BRAM/270 (impl numbers as the export report gives them)",
                             tie="|impl difference| <= max of the two points' run-to-run impl differences",
                             hvr="each point alone plus baseline against the kernel's C4 points, reference (1.1, 1.1)",
                             excluded=S.c3_lists(a.results)[1]),
               source={f: dict(sha256=K.sha256(a.results / f)) for f in (E3, G2, SWEEP, "c3_feasible.json")},
               summary=dict(n_points=sum(len(v["points"]) for v in kern.values()), n_pairs=n,
                            kept=pairs_all["kept"], flipped=pairs_all["flipped"], tie=pairs_all["tie"],
                            missing=pairs_all["missing"], share_kept=pairs_all["kept"] / n if n else None),
               kernels=kern)
    (a.results / OUT).write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"-> {a.results / OUT}: {dict(pairs_all)}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "measure", "score"])
    ap.add_argument("--results", type=Path, default=RES)
    ap.add_argument("--rescore", action="store_true")
    a = ap.parse_args()
    sys.exit({"plan": cmd_plan, "measure": cmd_measure, "score": cmd_score}[a.cmd](a))
