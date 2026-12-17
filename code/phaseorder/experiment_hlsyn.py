#!/usr/bin/env python3
"""HLSyn kernels at original size.   experiment_hlsyn.py baseline|sweep [workers] [kernel...]

baseline: no passes, csynth + cosim, 1800 s limit. Decides how each kernel is measured later:
  cosim   baseline passed co-simulation
  csynth  over the time limit, but csynth finished: estimates only
  exclude synthesis failure, cosim mismatch or other failure (see message)
Rows are saved as they finish. A rerun keeps rows whose kernel files are unchanged, except env_fail.

sweep: 130 conditions per kernel that the baseline did not exclude, 3600 s limit per run:
  the 9 of experiment_order.py, 11 single passes, their 110 ordered pairs.
  Interrupt and rerun freely: finished conditions are kept, env_fail and cosim_fail are retried.
"""
import json, os, shutil, sys, threading, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import permutations
from phaseorder import evaluate
from experiment_order import PASSES
from phaseorder.core import DATA, PKG, RESULTS, load_kernel

KERNELS = sorted((PKG / "benchmarks_hlsyn").glob("*/kernel.json"))
BASELINE = RESULTS / "hlsyn_baseline_results.json"
SWEEP = RESULTS / "hlsyn_sweep_results.json"
TIMEOUT, SWEEP_TIMEOUT = 1800, 3600

def mode(r):
    if r["status"] == "ok":
        return "cosim"
    return "csynth" if r["status"] == "timeout" and r["LUT"] is not None else "exclude"

def save(path, rows):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(sorted(rows.values(), key=lambda r: r.get("id", [r["kernel"]])), indent=1))
    os.replace(tmp, path)

def baseline(workers=16, only=()):
    dirs = [k.parent for k in KERNELS if not only or k.parent.name in only]
    rows = {r["kernel"]: r for r in json.loads(BASELINE.read_text())} if BASELINE.exists() else {}
    todo = []
    for d in dirs:
        old = rows.get(d.name)
        if not old or old["status"] == "env_fail" or old["kernel_hash"] != load_kernel(d)[2]:
            todo.append(d)
    low, stop = [shutil.disk_usage(DATA).free], threading.Event()
    def watch():
        while not stop.wait(2):
            low[0] = min(low[0], shutil.disk_usage(DATA).free)
    threading.Thread(target=watch, daemon=True).start()
    start = time.time()
    with ThreadPoolExecutor(workers) as ex:
        fs = {ex.submit(evaluate, d, [], timeout_s=TIMEOUT): d for d in todo}
        for f in as_completed(fs):
            r = f.result().to_dict()
            r["kernel_hash"], r["mode"] = load_kernel(fs[f])[2], mode(r)
            rows[r["kernel"]] = r
            save(BASELINE, rows)
            print(f"{r['kernel']:22} {r['status']:14} {r['mode']:8} {r['elapsed_s']:7.0f} s  LUT {r['LUT']} FF {r['FF']} DSP {r['DSP']} "
                  f"BRAM {r['BRAM']} est {r['latency_est_cycles']} cosim {r['latency_cosim_cycles']}  {r['message'][:200]!r}", flush=True)
    stop.set()
    print(f"{len(todo)} run, {len(rows)} rows, {time.time() - start:.0f} s wall, lowest free disk {low[0] / 1e9:.1f} GB", flush=True)

def conditions():
    """[(name, pass_seq, use_hook)]; the six shuffles and the O2 list are the ones measured before."""
    old = json.loads((RESULTS / "order_results.json").read_text())["sequences"]
    pool = PASSES + ["-inline"]
    c = [("baseline", [], True), ("nohook", [], False)] + [(n, q, True) for n, q in old.items()]
    c += [("solo", [p], True) for p in pool] + [("pair", list(q), True) for q in permutations(pool, 2)]
    assert len(c) == 130 and len({(n, *q) for n, q, _ in c}) == 130
    return c

def sweep(workers=24, only=()):
    modes = {r["kernel"]: r["mode"] for r in json.loads(BASELINE.read_text())}
    kernels = [(k.parent, modes[k.parent.name], load_kernel(k.parent)[2]) for k in KERNELS
               if modes[k.parent.name] != "exclude" and (not only or k.parent.name in only)]
    rows = {tuple(r["id"]): r for r in json.loads(SWEEP.read_text())} if SWEEP.exists() else {}
    # one condition for all kernels, then the next: equal IRs of one kernel rarely run side by side, so they get reused
    todo = [(d, m, h, c) for c in conditions() for d, m, h in kernels
            if (old := rows.get((d.name, c[0], *c[1]))) is None or old["kernel_hash"] != h
            or old["status"] in ("env_fail", "cosim_fail")]
    low, broken, start, saved = shutil.disk_usage(DATA).free, 0, time.time(), time.time()

    def one(job):
        d, m, h, (name, seq, hook) = job
        while not stop.is_set() and shutil.disk_usage(DATA).free < 4e9:
            time.sleep(30)
        if stop.is_set():
            return None
        r = evaluate(d, seq, timeout_s=SWEEP_TIMEOUT, cosim=m == "cosim", use_hook=hook).to_dict()
        if r["LUT"] is not None and r["latency_est_cycles"] is None:
            r["latency_est_cycles"] = "추정 불가"
        return dict(r, id=[d.name, name, *seq], name=name, mode=m, kernel_hash=h)

    stop = threading.Event()
    print(f"{len(todo)} conditions to run, {len(rows)} kept", flush=True)
    with ThreadPoolExecutor(workers) as ex:
        for n, f in enumerate(as_completed([ex.submit(one, j) for j in todo]), 1):
            r = f.result()
            low = min(low, shutil.disk_usage(DATA).free)
            if r is None:
                continue
            rows[tuple(r["id"])] = r
            broken = broken + 1 if r["status"] == "env_fail" else 0
            if broken >= 20 and not stop.is_set():
                print("20 environment failures in a row: stopping", flush=True)
                stop.set()
            if time.time() - saved > 20:
                save(SWEEP, rows)
                saved = time.time()
            how = "reused" if r["dedup_of"] or r["cached"] else f"{r['elapsed_s']:.0f}s"
            print(f"{n}/{len(todo)} {(time.time() - start) / 3600:.2f}h {' '.join(r['id'][:4])[:60]:60} {r['status']:14} {how:8} "
                  f"{r['latency_cosim_cycles'] or r['latency_est_cycles']} {r['LUT']} {r['FF']}"
                  + ("" if r["status"] == "ok" else f"  {r['message'][:150]!r}"), flush=True)
    save(SWEEP, rows)
    print(f"done: {len(rows)} rows, {time.time() - start:.0f} s wall, lowest free disk {low / 1e9:.1f} GB", flush=True)

if __name__ == "__main__":
    cmd = {"baseline": baseline, "sweep": sweep}.get("".join(sys.argv[1:2]))
    if not cmd:
        sys.exit(__doc__)
    cmd(int(sys.argv[2]) if len(sys.argv) > 2 else 24, sys.argv[3:])
