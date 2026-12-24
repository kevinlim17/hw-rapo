"""Pragma pilot of results/round3.seed.yaml v1.0.0. Exploratory, numbers only.

python3 experiments/r3_pragma_pilot/run.py variants   # L1/L2 sources + results/pragma_placement.json, 64 kernels, no synthesis
python3 experiments/r3_pragma_pilot/run.py plan       # pilot jobs and cache hits
python3 experiments/r3_pragma_pilot/run.py measure    # 21 kernels x L-1/L1/L2 x 29 conditions = 1,827 runs (resumable)
python3 experiments/r3_pragma_pilot/run.py score      # -> results/pragma_pilot.json  (--rescore after a C3 change)

Levels: L-1 = config_compile -pipeline_loops 0 (cache tag, common/vitis_direct.key_tags and phaseorder front key);
L1/L2 = the kernel source rewritten by common/pragma.py (template: preset @L1/@L2 of common/hls_kernels.py, written to
results/vitis-gates/direct/kernels; HLSyn: code/phaseorder/benchmarks_pragma/<kernel>@L1|@L2). L0 is the existing data.
Pilot kernels: first kernel id of every family (8 template families, 13 HLSyn families); hlsyn-aes stays in and is only
in the cost table (C3 rule (e)); hlsyn-symm is not used. Conditions (29 per kernel and level, the L0 vocabulary):
HLSyn baseline, 11 solo, O2-expanded, 6 shuffles, 10 of the 110 pairs drawn with rng(20260930, 'r3pilot', 'pairs');
templates BASE, O1, O2, O3 and 25 of R01..R64 drawn with rng(20260930, 'r3pilot', 'R'). Measurement mode per kernel =
its L0 mode (cosim or csynth estimate) at every level. Per run: status, resources, latency, the target loops' pipelining
and achieved II from the run's csynth.xml, synthesis time, disk kept and the largest working directory seen.
"""
import argparse
import os
import hashlib
import json
import re
import shutil
import statistics as st
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, hls_kernels as H, pragma, r3kit as K, transfer as T  # noqa: E402
from common.phaseorder_adapter import make_job  # noqa: E402
from common.runner import Logger  # noqa: E402
from common.seqgen import rng  # noqa: E402

SPEC = "round3.seed.yaml v1.0.0 (seed_9a2fb50d5a51) pragma pilot"
OUT, PLACE = "pragma_pilot.json", "pragma_placement.json"
# the placement table is worked on here and copied to results/ by `score` (a planned item has no result file yet)
PLACE_WORK = HERE / "results" / "placement.json"
MEMORY = HERE / "results" / "memory.jsonl"   # runs that hit the worker's memory limit at 9.3 GB and again at 24 GB
QUEUE_LOG = Path(os.environ.get("VITIS_QUEUE", "/root/vitis/logs/vitis-queue")) / "worker.log"
SWEEP, E3 = "hlsyn_sweep_results.json", "transfer_e3_measurements.jsonl"
RES = ROOT.parent / "results"
PRAGMA_DIR = config.PHASEORDER_ROOT / "benchmarks_pragma"
HLSYN_DIR = config.PHASEORDER_ROOT / "benchmarks_hlsyn"
LEVELS = ("L-1", "L1", "L2")
WORKERS = 16
N_PAIRS, N_R = 10, 25
FULL = {"hlsyn": {"baseline": 1, "nohook": 1, "O2": 1, "solo": 11, "shuffle": 6, "pair": 110},
        "template": {"BASE": 1, "O": 3, "R": 64}}
FULL_N = {"hlsyn": 130, "template": 68}
N_KERNELS = {"hlsyn": 32, "template": 32}


def sha(t):
    return hashlib.sha256(t.encode() if isinstance(t, str) else t).hexdigest()


# ------------------------------------------------------------------ kernels and conditions
def hlsyn_kernels():
    return sorted(k for k in T.HLSYN_FAMILY)              # 32, hlsyn-symm is not in the families


def pilot_kernels():
    tpl = {}
    for k in sorted(x["kernel"] for x in H.all_kernels()):
        tpl.setdefault(H.family_of(k), k)
    hl = {}
    for k in hlsyn_kernels():
        hl.setdefault(T.HLSYN_FAMILY[k], k)
    return sorted(tpl.values()) + sorted(hl.values())


def l0_info(res: Path):
    """mode and the condition vocabulary of every pilot kernel from the L0 data."""
    sweep = json.loads((res / SWEEP).read_text())
    e3 = K.strict_jsonl(res / E3)
    pk = pilot_kernels()
    info = {}
    for k in pk:
        if k.startswith("tpl_"):
            rows = {r["order_id"]: r for r in e3 if r["kernel"] == k and r["phase"] == 1}
            mode = rows["BASE"]["latency_source"]
            conds = [(c, "BASE" if c == "BASE" else "O", rows[c]["passes"].split()) for c in ("BASE", "O1", "O2", "O3")]
            R = sorted(c for c in rows if re.fullmatch(r"R\d\d", c))
            assert len(R) == 64, (k, len(R))
            pick = sorted(rng(config.SEED, "r3pilot", "R").sample(R, N_R))
            conds += [(c, "R", rows[c]["passes"].split()) for c in pick]
            info[k] = dict(suite="template", family=H.family_of(k), mode=mode, conditions=conds)
        else:
            rows = [r for r in sweep if r["kernel"] == k]
            mode = rows[0]["mode"]
            kind = lambda n: ("solo" if n.startswith("solo") else "shuffle" if n.startswith("shuffle") else
                              "pair" if n.startswith("pair") else "O2" if n == "O2-expanded" else n)
            cid = lambda r: "|".join([r["name"], *r["pass_seq"]])
            conds = [(cid(r), kind(r["name"]), r["pass_seq"]) for r in rows if kind(r["name"]) in
                     ("baseline", "solo", "O2", "shuffle")]
            pairs = sorted(cid(r) for r in rows if kind(r["name"]) == "pair")
            assert len(pairs) == 110 and len(conds) == 19, (k, len(pairs), len(conds))
            pick = set(rng(config.SEED, "r3pilot", "pairs").sample(pairs, N_PAIRS))
            conds += [(cid(r), "pair", r["pass_seq"]) for r in rows if cid(r) in pick]
            info[k] = dict(suite="hlsyn", family=T.HLSYN_FAMILY[k], mode=mode, conditions=sorted(conds))
        assert len(info[k]["conditions"]) == 29, (k, len(info[k]["conditions"]))
    return info


def job_of(k, level, cond, kind, passes, mode):
    kid = k if level == "L-1" else f"{k}@{level}"
    extra = dict(pipeline_loops=0) if level == "L-1" else {}
    j = make_job(kid, passes, group="r3pilot", variant="L-1" if level == "L-1" else "",
                 cosim=mode == "cosim", base_kernel=k, level=level, condition=cond, kind=kind)
    j.update(extra)
    return j


def pilot_jobs(res):
    info = l0_info(res)
    return info, [job_of(k, lv, c, kd, ps, v["mode"]) for k, v in info.items() for lv in LEVELS
                  for c, kd, ps in v["conditions"]]


# ------------------------------------------------------------------ variants
def variant_sources():
    """(suite, kernel, level, {file: text}, placement per source file, P0 {file: sha256})"""
    for kk in H.all_kernels():
        k = kk["kernel"]
        p0 = H.sources(k)
        mac = pragma.macros_of(p0["kernel.h"])
        for lv in ("L1", "L2"):
            src = H.sources(f"{k}@{lv}")
            _, pl = pragma.apply(p0["kernel.c"], lv, mac)
            yield "template", k, lv, src, {"kernel.c": pl}, {f: sha(t) for f, t in p0.items()}, mac
    for k in hlsyn_kernels():
        d = HLSYN_DIR / k
        meta = json.loads((d / "kernel.json").read_text())
        files = {f.name: f.read_text() for f in sorted(d.iterdir()) if f.is_file()}
        for lv in ("L1", "L2"):
            out, pls = dict(files), {}
            for s in meta["sources"]:
                out[s], pls[s] = pragma.apply(files[s], lv)
            yield "hlsyn", k, lv, out, pls, {f: sha(t) for f, t in files.items()}, None


def cmd_variants(a):
    rows = []
    PRAGMA_DIR.mkdir(exist_ok=True)
    for suite, k, lv, src, pls, p0, mac in variant_sources():
        if suite == "hlsyn":
            d = PRAGMA_DIR / f"{k}@{lv}"
            if d.exists():
                shutil.rmtree(d)
            d.mkdir()
            for f, t in src.items():
                (d / f).write_text(t)
        for f, pl in pls.items():
            for e in pl["loops"]:
                rows.append(dict(suite=suite, kernel=k, level=lv, file=f, rule=e["branch"], loop_line=e["line"],
                                 variant_line=e["variant_line"], function=e["function"], loop_kind=e["kind"],
                                 var=e["var"], trip=e["trip"], pipeline=e["pipeline"],
                                 unrolled=[dict(line=u["line"], variant_line=u["variant_line"], var=u["var"],
                                                unroll_count=u["trip"]) for u in e["unrolled"]]))
    kern = {}
    for suite, k, lv, src, pls, p0, mac in variant_sources():
        e = kern.setdefault(k, dict(suite=suite, p0_sha256=p0, levels={}))
        e["levels"][lv] = dict(source_sha256={f: sha(t) for f, t in src.items()},
                               files={f: dict(loops=len(pl["loops"]), partitions=pl["partitions"], skipped=pl["skipped"])
                                      for f, pl in pls.items()},
                               identical_to_L1=(lv == "L2" and all(not pl["partitions"] for pl in pls.values())))
    out = dict(experiment="pragma placement", seed_spec=SPEC, generated=time.strftime("%Y-%m-%d %H:%M:%S"),
               c3_sha256=K.c3_check(a.results, rescore=True),
               rules=dict(L1=pragma.__doc__.split("\n")[1:6], pipeline=pragma.PIPELINE, max_factor=pragma.MAX_FACTOR,
                          hlsyn_dir="code/phaseorder/benchmarks_pragma/<kernel>@L1|@L2",
                          template="common/hls_kernels.sources('<kernel>@L1|@L2') (P0 kernel.c rewritten)"),
               n_kernels=len(kern), n_template=sum(v["suite"] == "template" for v in kern.values()),
               n_hlsyn=sum(v["suite"] == "hlsyn" for v in kern.values()), loops=rows, kernels=kern)
    PLACE_WORK.parent.mkdir(parents=True, exist_ok=True)
    PLACE_WORK.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"{len(kern)} kernels, {len(rows)} placed loops -> {PLACE_WORK} (copied to results/{PLACE} by score)")
    return 0


# ------------------------------------------------------------------ pragma application from csynth.xml
def csynth_xml(r) -> Path | None:
    raw = r.get("raw") or {}
    if r.get("backend") == "direct":
        p = config.DIRECT_WORK / "runs" / r["id"] / "csynth.xml"
        if r.get("cached"):          # a cached direct result: the run that wrote the cache keeps its xml under its id
            p2 = raw.get("_xml")
            p = Path(p2) if p2 else p
        return p if p.exists() else None
    d = raw.get("log_dir")
    if raw.get("dedup_of"):
        c = config.PHASEORDER_DATA / "cache" / f"{raw['dedup_of']}.json"
        if c.exists():
            d = json.loads(c.read_text()).get("log_dir")
    p = Path(d or "") / "csynth.xml"
    return p if d and p.exists() else None


def loop_table(xml: Path) -> dict:
    """loop name -> (pipelined, achieved II) over every module of a csynth.xml."""
    out = {}
    for e in ET.parse(xml).getroot().iter():
        if e.find("PipelineType") is not None and e.find("Name") is not None and e.tag.startswith(("VITIS_LOOP", "_")) \
                or (e.find("PipelineII") is not None and e.find("Name") is not None):
            name = e.findtext("Name")
            pt = (e.findtext("PipelineType") or "").strip().lower()
            ii = e.findtext("PipelineII")
            out[name] = (pt not in ("", "no"), int(ii) if ii and ii.strip().isdigit() else None)
    return out


_PLACE = {}


def targets(kid_base, level, res):
    if level == "L-1":
        return []
    if not _PLACE:
        _PLACE.update(json.loads(PLACE_WORK.read_text()))
    return [e for e in _PLACE["loops"] if e["kernel"] == kid_base and e["level"] == level]


_SRC = {}


def label_of(kid_base, level, f, line):
    """The C label of the loop starting on `line` of the variant source (`name:` on that line or the code line
    before it), or None. Vitis names a labelled loop by its label, an unlabelled one VITIS_LOOP_<line>_<n>."""
    key = (kid_base, level, f)
    if key not in _SRC:
        if kid_base.startswith("hlsyn-"):
            _SRC[key] = (config.PHASEORDER_ROOT / "benchmarks_pragma" / f"{kid_base}@{level}" / f).read_text()
        else:
            _SRC[key] = H.sources(f"{kid_base}@{level}")[f]
    ls = _SRC[key].splitlines()
    here = re.match(r"\s*([A-Za-z_]\w*)\s*:(?!:)", ls[line - 1])
    if here:
        return here.group(1)
    for k in range(line - 2, -1, -1):
        t = ls[k].split("//")[0].strip()
        if t:
            m = re.fullmatch(r"([A-Za-z_]\w*)\s*:", t)
            return m.group(1) if m else None
    return None


def application(r, res, xml=None):
    """Per target loop: found, pipelined, achieved II. Loops are named by their C label, else
    VITIS_LOOP_<variant line>_<n>; a flattened nest joins the names of its levels with '_'."""
    xml = xml or csynth_xml(r)
    if xml is None:
        return dict(report=False)
    tab = loop_table(xml)
    meta = r.get("meta") or {}
    tg = targets(meta.get("base_kernel"), meta.get("level"), res)
    loops = []
    for e in tg:
        # flattened nests are named after every level (VITIS_LOOP_5_1_VITIS_LOOP_6_2): the line may be any part
        lab = label_of(meta.get("base_kernel"), meta.get("level"), e["file"], e["variant_line"])
        pat = rf"(?:^|_){re.escape(lab)}(?:_|$)" if lab else rf"VITIS_LOOP_{e['variant_line']}_\d+(?!\d)"
        hit = [(n, v) for n, v in tab.items() if re.search(pat, n)]
        loops.append(dict(line=e["variant_line"], label=lab, rule=e["rule"], found=bool(hit),
                          pipelined=any(v[0] for _, v in hit) if hit else False,
                          ii=min((v[1] for _, v in hit if v[1] is not None), default=None)))
    return dict(report=True, loops=loops, n_targets=len(tg), n_applied=sum(l["pipelined"] for l in loops),
                n_ii1=sum(l["ii"] == 1 for l in loops),
                n_pipelined_any=sum(v[0] for v in tab.values()), n_loops_in_report=len(tab))


# ------------------------------------------------------------------ commands
def cmd_plan(a):
    info, jobs = pilot_jobs(a.results)
    from common import cachecheck
    hits, note = cachecheck.cached_ids(jobs, "phaseorder")
    print(f"pilot: {len(info)} kernels {sorted(info)}")
    print(f"{len(jobs)} runs, {len({j['id'] for j in jobs})} distinct ids, {len(hits)} in the cache [{note}]")
    return 0


def cmd_measure(a):
    log = Logger(HERE / "logs" / f"measure_{time.strftime('%Y%m%d_%H%M%S')}.log")
    try:
        K.c3_check(a.results, a.results / OUT)
        if not PLACE_WORK.exists():
            raise K.Stop(K.EXIT_LEFT, f"{PLACE_WORK} missing: run `variants` first")
        info, jobs = pilot_jobs(a.results)
        if a.only:
            sel = a.only.split(",")
            jobs = [j for j in jobs if any(re.fullmatch(s, f"{j['meta']['base_kernel']}:{j['meta']['level']}:"
                                                           f"{j['meta']['condition']}") for s in sel)]
        secs = {}
        for r in json.loads((a.results / SWEEP).read_text()):
            if not r["cached"] and not r["dedup_of"] and r.get("elapsed_s"):
                secs.setdefault(r["kernel"], []).append(r["elapsed_s"])
        for r in K.strict_jsonl(a.results / E3):
            if not r.get("cached") and r.get("wall_s"):
                secs.setdefault(r["kernel"], []).append(r["wall_s"])
        med = {k: st.median(v) for k, v in secs.items()}
        order = {lv: i for i, lv in enumerate(LEVELS)}
        jobs.sort(key=lambda j: (order[j["meta"]["level"]], -med.get(j["meta"]["base_kernel"], 0), j["id"]))
        jobs = jobs[a.start:]          # a second process can take the later part of the (sorted) selection
        if a.suite:                    # ... and split it by suite (direct templates / phaseorder HLSyn)
            jobs = [j for j in jobs if info[j["meta"]["base_kernel"]]["suite"] == a.suite]
        jobs = jobs[a.skip:]           # (after --suite) a further driver can take the later part again
        mem = memory_rows()
        if mem:                        # recorded as measured (memory limit at 9.3 GB and 24 GB): not submitted again
            log(f"{a.name}: {sum(j['id'] in mem for j in jobs)} runs recorded in {MEMORY.name}, not submitted")
            jobs = [j for j in jobs if j["id"] not in mem]
        sampler = K.DiskSampler(every=10.0)

        def annotate(r):
            raw = r.get("raw") or {}
            r["meta"] = next((j["meta"] for j in jobs if j["id"] == r["id"]), {})
            r["pragma"] = application(r, a.results)
            name = r["id"] if r.get("backend") == "direct" else Path(raw.get("log_dir") or "x").name
            r["peak_work_bytes"] = sampler.peak.get(name)
            r["kept_bytes"] = None if r.get("cached") or raw.get("dedup_of") else K.kept_bytes(r)
        with sampler:
            chunk = a.chunk or None
            return K.run(HERE, jobs, a.name, WORKERS, log, chunk=chunk, sampler=sampler, annotate=annotate)
    except K.Stop as e:
        log(str(e))
        return e.code


def memory_rows() -> dict:
    return {r["id"]: r for r in K.strict_jsonl(MEMORY)} if MEMORY.exists() else {}


def memory_attempts(j, events, fin) -> list[dict]:
    """Every queue job of this run that the worker ended with reason memory: limit and peak from worker.log."""
    if j.get("backend") == "direct" or j["kernel"].startswith("tpl_"):
        tags = [f"/proj/{j['id']}_"]
    else:                                # phaseorder: the run dirs of this kernel and pass list that ended on memory
        tags = []
        for d in sorted(config.RUNS_LOG_DIR.glob(f"{j['kernel']}-*")):
            f = d / "result.json"
            if not f.is_file():
                continue
            r = json.loads(f.read_text())
            if r.get("status") == "env_fail" and str(r.get("message", "")).startswith("memory") \
                    and r.get("pass_seq") == list(j["passes"]):
                tags.append(f"/{d.name}/")
    out = []
    for e in events:
        f = fin.get(e["id"])
        if f and f.get("reason") == "memory" and any(t in e["cmd"] for t in tags):
            lim = re.search(r"limit ([0-9.]+) GB", f.get("detail", ""))
            out.append(dict(t=round(e["t"], 3), kind=e.get("kind"), limit_gb=float(lim.group(1)) if lim else None,
                            vmpeak_gb=round(f.get("vmpeak_kb", 0) / 2**20, 2), detail=f.get("detail", "")[:120]))
    return out


def cmd_record_memory(a):
    """Record the runs that are not final and failed on memory at every attempt, at 9.3 GB and at 24 GB."""
    info, jobs = pilot_jobs(a.results)
    store = K.results_by_id(HERE)
    ev = [json.loads(x) for x in QUEUE_LOG.read_text().splitlines() if x.strip()]
    fin = {e["id"]: e for e in ev if e.get("event") == "finished"}
    events = [e for e in ev if e.get("event") == "running"]
    have = memory_rows()
    rows = []
    for j in jobs:
        if j["id"] in store or j["id"] in have:
            continue
        att = memory_attempts(j, events, fin)
        lims = {x["limit_gb"] for x in att}
        if not ({9.3, 24.0} <= lims):
            print(f"{j['id']} {j['kernel']} {j['meta']['condition']}: not recorded (memory attempts at {sorted(lims)})")
            continue
        rows.append(dict(id=j["id"], status="memory", kernel=j["kernel"], backend=j.get("backend") or
                         ("direct" if j["kernel"].startswith("tpl_") else "phaseorder"), meta=j["meta"],
                         attempts=att, vmpeak_gb_max=max(x["vmpeak_gb"] for x in att), limits_gb=sorted(lims)))
    with MEMORY.open("a") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"-> {MEMORY}: {len(rows)} runs added, {len(have) + len(rows)} in all")
    return 0


def cmd_score(a):
    c3sha = K.c3_check(a.results, a.results / OUT, rescore=a.rescore)
    info, jobs = pilot_jobs(a.results)
    excluded = json.loads((a.results / "c3_feasible.json").read_text())["excluded"]
    store = K.results_by_id(HERE)
    for i, r in memory_rows().items():   # measured: the memory limit at 9.3 GB and again at 24 GB
        store.setdefault(i, r)
    keep = ("id", "status", "latency", "latency_source", "lut", "ff", "dsp", "bram", "area", "cached", "wall_s",
            "backend", "peak_work_bytes", "kept_bytes", "pragma", "vmpeak_gb_max", "limits_gb")
    shutil.copyfile(PLACE_WORK, a.results / PLACE)
    place = json.loads((a.results / PLACE).read_text())["kernels"]
    jid = {(j["meta"]["base_kernel"], j["meta"]["level"], j["meta"]["condition"]): j["id"] for j in jobs}
    for j in jobs:                       # application from the kept csynth.xml (the rules may have been refined)
        r, m = store.get(j["id"]), j["meta"]
        if r is None or m["level"] == "L-1":
            continue
        xml = csynth_xml(r)
        src = "own"
        if xml is None and m["level"] == "L2" and place[m["base_kernel"]]["levels"]["L2"]["identical_to_L1"]:
            sib = store.get(jid[m["base_kernel"], "L1", m["condition"]])
            xml = sib and csynth_xml(sib)
            src = "L1 run (identical source)"
        r["meta"] = m
        r["pragma"] = dict(application(r, a.results, xml), source=src) if xml else dict(report=False)
    runs = []
    for j in jobs:
        m = j["meta"]
        r = store.get(j["id"])
        row = dict(kernel=m["base_kernel"], suite=info[m["base_kernel"]]["suite"], level=m["level"],
                   condition=m["condition"], kind=m["kind"], mode=info[m["base_kernel"]]["mode"],
                   **({f: r.get(f) for f in keep} if r else dict(status="missing")))
        if r:
            row["dedup"] = bool((r.get("raw") or {}).get("dedup_of"))
            ok = r["status"] == "ok" and r.get("area") is not None and r.get("latency") is not None \
                and r.get("latency_source") == row["mode"]
            if r["status"] == "ok" and not ok:
                row["status"] = "no_value"
        runs.append(row)
    # a level counts for a cosim kernel only when its baseline passed cosim at that level
    basecond = {k: next(c for c, kd, _ in v["conditions"] if kd in ("baseline", "BASE")) for k, v in info.items()}
    for row in runs:
        b = next(x for x in runs if x["kernel"] == row["kernel"] and x["level"] == row["level"]
                 and x["condition"] == basecond[row["kernel"]])
        row["counted"] = row["kernel"] not in excluded and b["status"] == "ok"
    # per kernel and level
    per = {}
    for k, v in info.items():
        for lv in LEVELS:
            R = [x for x in runs if x["kernel"] == k and x["level"] == lv]
            okr = [x for x in R if x["status"] == "ok"]
            b = next(x for x in R if x["condition"] == basecond[k])
            pr = [x["pragma"] for x in R if x.get("pragma") and x["pragma"].get("report")]
            per[f"{k}|{lv}"] = dict(
                kernel=k, level=lv, suite=v["suite"], counted=R[0]["counted"], baseline_status=b["status"],
                n_runs=len(R), n_ok=len(okr), failures=dict(Counter(x["status"] for x in R if x["status"] != "ok")),
                distinct_results=len({(x["lut"], x["ff"], x["dsp"], x["bram"], x["latency"]) for x in okr}),
                best_area_ratio=(min(x["area"] for x in okr) / b["area"]) if okr and b["status"] == "ok" else None,
                best_latency_ratio=(min(x["latency"] for x in okr) / b["latency"]) if okr and b["status"] == "ok" else None,
                baseline=dict(area=b.get("area"), latency=b.get("latency"), lut=b.get("lut")),
                pragma_targets=pr[0]["n_targets"] if pr else None,
                pragma_applied_share=(sum(p["n_applied"] for p in pr) / sum(p["n_targets"] for p in pr))
                if pr and sum(p["n_targets"] for p in pr) else None,
                pragma_ii1_share=(sum(p["n_ii1"] for p in pr) / sum(p["n_targets"] for p in pr))
                if pr and sum(p["n_targets"] for p in pr) else None,
                runs_all_applied=sum(1 for p in pr if p["n_targets"] and p["n_applied"] == p["n_targets"]),
                n_runs_with_report=len(pr))
    # cost table: (suite, kind, level)
    cost = []
    groups = {}
    for x in runs:
        groups.setdefault((x["suite"], x["kind"], x["level"]), []).append(x)
    for (suite, kind, lv), R in sorted(groups.items()):
        t = [x["wall_s"] for x in R if x.get("wall_s") is not None and not x.get("cached")]
        kb = [x["kept_bytes"] for x in R if x.get("kept_bytes") is not None]
        pk = [x["peak_work_bytes"] for x in R if x.get("peak_work_bytes")]
        cost.append(dict(suite=suite, kind=kind, level=lv, n_runs=len(R), n_timed=len(t),
                         median_s=st.median(t) if t else None, mean_s=sum(t) / len(t) if t else None,
                         median_kept_mb=st.median(kb) / 2 ** 20 if kb else None,
                         max_work_mb=max(pk) / 2 ** 20 if pk else None,
                         fail_rate=sum(x["status"] != "ok" for x in R) / len(R),
                         n_dedup=sum(1 for x in R if x.get("dedup")), n_cached=sum(1 for x in R if x.get("cached"))))
    cell = {(c["suite"], c["kind"], c["level"]): c for c in cost}
    max_work = max((c["max_work_mb"] or 0) for c in cost)
    est = {}
    for lv in LEVELS:
        for suite, kinds in FULL.items():
            tot_s = tot_mb = 0.0
            n = 0
            for kind, per_k in kinds.items():
                c = cell.get((suite, kind if kind != "nohook" else "baseline", lv))
                nn = per_k * N_KERNELS[suite]
                n += nn
                tot_s += nn * (c["median_s"] or 0)
                tot_mb += nn * (c["median_kept_mb"] or 0)
            est[f"{suite}|{lv}"] = dict(n_runs=n, cpu_h=tot_s / 3600, wall_h_24w=tot_s / 24 / 3600, kept_gb=tot_mb / 1024)
    full = dict(n_runs=sum(v["n_runs"] for v in est.values()), wall_h_24w=sum(v["wall_h_24w"] for v in est.values()),
                kept_gb=sum(v["kept_gb"] for v in est.values()), peak_work_gb_24w=24 * max_work / 1024)
    full["disk_gb"] = full["kept_gb"] + full["peak_work_gb_24w"]
    lv_time = {lv: dict(n=len(t), median_s=st.median(t) if t else None, p90_s=sorted(t)[int(0.9 * (len(t) - 1))] if t else None,
                        max_s=max(t) if t else None)
               for lv in LEVELS for t in [[x["wall_s"] for x in runs if x["level"] == lv and x.get("wall_s") is not None
                                           and not x.get("cached")]]}
    app = {}
    for lv in ("L1", "L2"):
        for kind in sorted({x["kind"] for x in runs}):
            pr = [x["pragma"] for x in runs if x["level"] == lv and x["kind"] == kind and x["counted"]
                  and x.get("pragma") and x["pragma"].get("report")]
            t = sum(p["n_targets"] for p in pr)
            app[f"{lv}|{kind}"] = dict(n_runs=len(pr), targets=t,
                                       applied_share=sum(p["n_applied"] for p in pr) / t if t else None,
                                       ii1_share=sum(p["n_ii1"] for p in pr) / t if t else None)
    out = dict(experiment="pragma pilot", seed_spec=SPEC, analysis="exploratory (designed after seeing earlier results)",
               generated=time.strftime("%Y-%m-%d %H:%M:%S"), c3_sha256=c3sha,
               settings=dict(levels=list(LEVELS), kernels=sorted(info), n_conditions=29, excluded=excluded,
                             pairs_draw="rng(20260930, 'r3pilot', 'pairs').sample(110 pairs, 10)",
                             r_draw="rng(20260930, 'r3pilot', 'R').sample(R01..R64, 25)",
                             conditions={k: [c for c, _, _ in v["conditions"]] for k, v in info.items()},
                             cost_rule="estimate = sum over (kind, level) of n_full x median s / 24; disk = sum n_full x "
                                       "median kept + 24 x max working directory; medians over the non-cached pilot "
                                       "runs (by_ir reuse included as it happens); nohook uses the baseline's cell",
                             full_sets=FULL, kernels_per_suite=N_KERNELS,
                             counted="cosim kernel x level counts only when that level's baseline is ok; excluded "
                                     "kernels (C3) are in the cost table only"),
               source={f: dict(sha256=K.sha256(a.results / f)) for f in (SWEEP, E3, PLACE, "c3_feasible.json")},
               n_runs=len(runs), n_missing=sum(x["status"] == "missing" for x in runs),
               statuses=dict(Counter(x["status"] for x in runs)),
               failures_by_level={lv: dict(Counter(x["status"] for x in runs if x["level"] == lv and x["status"] != "ok"))
                                  for lv in LEVELS},
               synth_time_by_level=lv_time, application=app, per_kernel_level=per, cost=cost,
               estimate=dict(per_suite_level=est, full=full, max_work_mb=max_work), runs=runs)
    (a.results / OUT).write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"-> {a.results / OUT}: {out['statuses']}, full estimate {full['wall_h_24w']:.1f} h, {full['disk_gb']:.1f} GB")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["variants", "plan", "measure", "record-memory", "score"])
    ap.add_argument("--results", type=Path, default=RES)
    ap.add_argument("--rescore", action="store_true")
    ap.add_argument("--only", default=None, help="regexes over <kernel>:<level>:<condition> (smoke batches)")
    ap.add_argument("--from", dest="start", type=int, default=0, help="skip the first N jobs of the selection")
    ap.add_argument("--name", default="pilot", help="worker-share key in logs/r3_workers.json")
    ap.add_argument("--suite", choices=("template", "hlsyn"), default=None, help="only this suite (after --from)")
    ap.add_argument("--skip", type=int, default=0, help="skip the first N jobs after --suite")
    ap.add_argument("--chunk", type=int, default=0)
    a = ap.parse_args()
    sys.exit({"variants": cmd_variants, "plan": cmd_plan, "measure": cmd_measure, "record-memory": cmd_record_memory,
              "score": cmd_score}[a.cmd](a))
