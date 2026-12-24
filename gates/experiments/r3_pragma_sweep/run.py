"""Reduced pragma measurement (set A) of results/pragma_sweep.seed.yaml v1.0.0. Exploratory, numbers only.

python3 experiments/r3_pragma_sweep/run.py plan           # runs, what the pilot already has, what is left
python3 experiments/r3_pragma_sweep/run.py measure        # resumable; --suite/--from/--skip split it over drivers
python3 experiments/r3_pragma_sweep/run.py record-memory  # runs that ended on memory twice at 9.3 GB -> results/memory.jsonl

Set A: templates 32 x 68 conditions (E3 phase 1: BASE, O1-O3, R01-R64) x L-1/L1/L2 and HLSyn 32 x 130 conditions
(hlsyn_sweep_results.json: baseline, nohook, O2-expanded, 11 solo, 6 shuffles, 110 pairs) x L-1/L1 = 14,848 runs.
Level rules, variants, cache tags, measurement mode and the pragma application record are the pilot's
(experiments/r3_pragma_pilot). nohook runs with phaseorder --no-hook and the variant tag "nohook".
Runs the pilot measured have the same job id: their final records (results.jsonl, memory.jsonl of the pilot) are taken
as they are and not submitted again.
"""
import argparse
import importlib.util
import json
import re
import statistics as st
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, hls_kernels as H, r3kit as K  # noqa: E402
from common.phaseorder_adapter import make_job  # noqa: E402
from common.runner import Logger  # noqa: E402

PILOT_DIR = ROOT / "experiments" / "r3_pragma_pilot"
_spec = importlib.util.spec_from_file_location("r3_pragma_pilot_run", PILOT_DIR / "run.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

SPEC = "pragma_sweep.seed.yaml v1.0.0 (seed_pragma_sweep_a, parent seed_9a2fb50d5a51) reduced set A"
OUT, MEAS = "pragma_sweep.json", "pragma_sweep_measurements.jsonl"
RES = ROOT.parent / "results"
MEMORY = HERE / "results" / "memory.jsonl"      # runs that ended on memory at two attempts at 9.3 GB
LEVELS = {"template": ("L-1", "L1", "L2"), "hlsyn": ("L-1", "L1")}
N_COND = {"template": 68, "hlsyn": 130}
N_RUNS = 32 * 68 * 3 + 32 * 130 * 2            # 14,848
WORKERS = 10
MEM_LIMIT_GB, MEM_TRIES = 9.3, 2


# ------------------------------------------------------------------ kernels and conditions
def kinds_hlsyn(n):
    return ("solo" if n.startswith("solo") else "shuffle" if n.startswith("shuffle") else
            "pair" if n.startswith("pair") else "O2" if n == "O2-expanded" else n)


def sweep_info(res: Path):
    """kernel -> suite, family, L0 mode and its full L0 condition vocabulary [(condition id, kind, passes)]."""
    sweep = json.loads((res / P.SWEEP).read_text())
    e3 = K.strict_jsonl(res / P.E3)
    info = {}
    for k in sorted(x["kernel"] for x in H.all_kernels()):
        rows = {r["order_id"]: r for r in e3 if r["kernel"] == k and r["phase"] == 1}
        kind = lambda c: "BASE" if c == "BASE" else "O" if re.fullmatch(r"O\d", c) else "R"
        conds = sorted((c, kind(c), r["passes"].split()) for c, r in rows.items())
        info[k] = dict(suite="template", family=H.family_of(k), mode=rows["BASE"]["latency_source"], conditions=conds)
    for k in P.hlsyn_kernels():
        rows = [r for r in sweep if r["kernel"] == k]
        cid = lambda r: "|".join([r["name"], *r["pass_seq"]])
        conds = sorted((cid(r), kinds_hlsyn(r["name"]), r["pass_seq"]) for r in rows)
        info[k] = dict(suite="hlsyn", family=P.T.HLSYN_FAMILY[k], mode=rows[0]["mode"], conditions=conds)
    for k, v in info.items():
        assert len(v["conditions"]) == N_COND[v["suite"]], (k, len(v["conditions"]))
        assert len({c for c, _, _ in v["conditions"]}) == N_COND[v["suite"]], k
    assert Counter(v["suite"] for v in info.values()) == {"template": 32, "hlsyn": 32}
    return info


def job_of(k, level, cond, kind, passes, mode):
    """The pilot's job for every condition it knows (same id); nohook adds the variant tag and --no-hook."""
    if kind != "nohook":
        return P.job_of(k, level, cond, kind, passes, mode)
    assert not passes
    kid = k if level == "L-1" else f"{k}@{level}"
    j = make_job(kid, passes, group="r3pilot", variant="L-1+nohook" if level == "L-1" else "nohook",
                 cosim=mode == "cosim", base_kernel=k, level=level, condition=cond, kind=kind)
    if level == "L-1":
        j["pipeline_loops"] = 0
    j["use_hook"] = False
    return j


def sweep_jobs(res):
    info = sweep_info(res)
    jobs = [job_of(k, lv, c, kd, ps, v["mode"]) for k, v in info.items() for lv in LEVELS[v["suite"]]
            for c, kd, ps in v["conditions"]]
    assert len(jobs) == N_RUNS and len({j["id"] for j in jobs}) == N_RUNS, (len(jobs), len({j["id"] for j in jobs}))
    return info, jobs


def pilot_final() -> dict:
    """id -> the pilot's final record (results.jsonl final statuses and memory.jsonl rows)."""
    out = {i: r for i, r in K.results_by_id(PILOT_DIR).items() if r.get("status") in K.FINAL}
    out.update(P.memory_rows())
    return out


def memory_rows() -> dict:
    return {r["id"]: r for r in K.strict_jsonl(MEMORY)} if MEMORY.exists() else {}


# ------------------------------------------------------------------ commands
def cmd_plan(a):
    info, jobs = sweep_jobs(a.results)
    pf, mine, mem = pilot_final(), K.results_by_id(HERE), memory_rows()
    ids = {j["id"] for j in jobs}
    from_pilot = ids & set(pf)
    left = [j for j in jobs if j["id"] not in pf and j["id"] not in mem
            and (mine.get(j["id"]) or {}).get("status") not in K.FINAL]
    print(f"set A: {len(jobs)} runs over {len(info)} kernels; from the pilot {len(from_pilot)} "
          f"({dict(Counter(pf[i]['status'] for i in from_pilot))}); final here {sum(i in mine for i in ids)}; "
          f"memory here {len(mem)}; left {len(left)}")
    by = Counter((info[j['meta']['base_kernel']]['suite'], j['meta']['level']) for j in left)
    for key in sorted(by):
        print(f"  {key[0]:8} {key[1]:4} {by[key]}")
    return 0


def cmd_measure(a):
    log = Logger(HERE / "logs" / f"measure_{time.strftime('%Y%m%d_%H%M%S')}.log")
    try:
        K.c3_check(a.results, a.results / OUT)
        info, jobs = sweep_jobs(a.results)
        pf, mem = pilot_final(), memory_rows()
        skip = sum(j["id"] in pf for j in jobs), sum(j["id"] in mem for j in jobs)
        jobs = [j for j in jobs if j["id"] not in pf and j["id"] not in mem]
        log(f"{a.name}: {skip[0]} runs final in the pilot, {skip[1]} recorded in {MEMORY.name}: not submitted")
        if a.only:
            sel = a.only.split(",")
            jobs = [j for j in jobs if any(re.fullmatch(s, f"{j['meta']['base_kernel']}:{j['meta']['level']}:"
                                                           f"{j['meta']['condition']}") for s in sel)]
        secs = {}                      # L0 time per kernel: the long kernels go first within a level
        for r in json.loads((a.results / P.SWEEP).read_text()):
            if not r["cached"] and not r["dedup_of"] and r.get("elapsed_s"):
                secs.setdefault(r["kernel"], []).append(r["elapsed_s"])
        for r in K.strict_jsonl(a.results / P.E3):
            if not r.get("cached") and r.get("wall_s"):
                secs.setdefault(r["kernel"], []).append(r["wall_s"])
        med = {k: st.median(v) for k, v in secs.items()}
        order = {"L-1": 0, "L1": 1, "L2": 2}
        jobs.sort(key=lambda j: (order[j["meta"]["level"]], -med.get(j["meta"]["base_kernel"], 0), j["id"]))
        jobs = jobs[a.start:]
        if a.suite:
            jobs = [j for j in jobs if info[j["meta"]["base_kernel"]]["suite"] == a.suite]
        if a.level:
            jobs = [j for j in jobs if j["meta"]["level"] in a.level.split(",")]
        jobs = jobs[a.skip:]
        sampler = K.DiskSampler(every=10.0)
        by_id = {j["id"]: j for j in jobs}

        def annotate(r):
            raw = r.get("raw") or {}
            r["meta"] = by_id.get(r["id"], {}).get("meta", {})
            r["pragma"] = P.application(r, a.results)
            name = r["id"] if r.get("backend") == "direct" else Path(raw.get("log_dir") or "x").name
            r["peak_work_bytes"] = sampler.peak.get(name)
            r["kept_bytes"] = None if r.get("cached") or raw.get("dedup_of") else K.kept_bytes(r)
        with sampler:
            return K.run(HERE, jobs, a.name, WORKERS, log, chunk=a.chunk or None, sampler=sampler, annotate=annotate)
    except K.Stop as e:
        log(str(e))
        return e.code


def _attempts(tags, events, fin):
    """P.memory_attempts for given run-dir tags (the pilot's function globs every run dir per job)."""
    out = []
    for e in events:
        f = fin.get(e["id"])
        if f and any(t in e["cmd"] for t in tags):
            lim = re.search(r"limit ([0-9.]+) GB", f.get("detail", ""))
            out.append(dict(t=round(e["t"], 3), kind=e.get("kind"), limit_gb=float(lim.group(1)) if lim else None,
                            vmpeak_gb=round(f.get("vmpeak_kb", 0) / 2**20, 2), detail=f.get("detail", "")[:120]))
    return out


def cmd_record_memory(a):
    """Record the runs without a final result whose every attempt (two or more at 9.3 GB) ended on memory."""
    info, jobs = sweep_jobs(a.results)
    store, pf, have = K.results_by_id(HERE), pilot_final(), memory_rows()
    ev = [json.loads(x) for x in P.QUEUE_LOG.read_text().splitlines() if x.strip()]
    fin = {e["id"]: e for e in ev if e.get("event") == "finished" and e.get("reason") == "memory"}
    events = [e for e in ev if e.get("event") == "running" and e["id"] in fin]   # memory attempts only
    # phaseorder runs: the run dirs named in those attempts, by (kernel, pass list); read once, not per job
    dirs = {}
    for e in events:
        for name in re.findall(r"/runs/([^/\s'\"]+)/", e["cmd"]):
            f = config.RUNS_LOG_DIR / name / "result.json"
            if f.is_file():
                r = json.loads(f.read_text())
                dirs.setdefault((r.get("kernel"), tuple(r.get("pass_seq") or [])), set()).add(name)
    rows = []
    for j in jobs:
        if (store.get(j["id"]) or {}).get("status") in K.FINAL or j["id"] in pf or j["id"] in have:
            continue
        if j["kernel"].startswith("tpl_"):
            att = P.memory_attempts(j, events, fin)
        else:
            tags = [f"/{d}/" for d in sorted(dirs.get((Path(str(j["kernel"])).name, tuple(j["passes"])), ()))]
            att = _attempts(tags, events, fin) if tags else []
        n = sum(x["limit_gb"] == MEM_LIMIT_GB for x in att)
        if not att or n < MEM_TRIES:
            continue
        rows.append(dict(id=j["id"], status="memory", kernel=j["kernel"], backend="direct" if j["kernel"].startswith(
            "tpl_") else "phaseorder", meta=j["meta"], attempts=att,
            vmpeak_gb_max=max(x["vmpeak_gb"] for x in att), limits_gb=sorted({x["limit_gb"] for x in att})))
        print(f"{j['id']} {j['kernel']} {j['meta']['condition']}: {n} attempts at {MEM_LIMIT_GB} GB -> memory")
    with MEMORY.open("a") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"-> {MEMORY}: {len(rows)} runs added, {len(have) + len(rows)} in all")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "measure", "record-memory"])
    ap.add_argument("--results", type=Path, default=RES)
    ap.add_argument("--only", default=None, help="regexes over <kernel>:<level>:<condition> (smoke batches)")
    ap.add_argument("--from", dest="start", type=int, default=0, help="skip the first N jobs of the selection")
    ap.add_argument("--name", default="sweep", help="worker-share key in logs/r3_workers.json")
    ap.add_argument("--suite", choices=("template", "hlsyn"), default=None)
    ap.add_argument("--level", default=None, help="comma list of levels (L-1,L1,L2)")
    ap.add_argument("--skip", type=int, default=0, help="skip the first N jobs after --suite/--level")
    ap.add_argument("--chunk", type=int, default=0)
    a = ap.parse_args()
    sys.exit({"plan": cmd_plan, "measure": cmd_measure, "record-memory": cmd_record_memory}[a.cmd](a))
