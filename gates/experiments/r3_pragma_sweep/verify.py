"""Check results/pragma_sweep.json and pragma_sweep_measurements.jsonl (pragma_sweep.seed.yaml v1.0.0). No synthesis.

python3 experiments/r3_pragma_sweep/verify.py
Set A rebuilt from the L0 vocabularies; every run once, with a final record from this experiment, the pilot or the
memory record; the pilot's ids and records taken unchanged; memory runs failed on memory at two or more attempts at
9.3 GB; c3_sha256; every JSONL line parses; H2 recomputed here from the measurement file and the L0 files with its
own code; Q5 L0 columns equal the published HLSyn transfer (unconstrained) and C3 (constrained).
"""
import json
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import r3kit as K  # noqa: E402

RES = ROOT.parent / "results"
PILOT = ROOT / "experiments" / "r3_pragma_pilot" / "results"
N_COND = {"template": 68, "hlsyn": 130}
LEVELS = {"template": ("L-1", "L1", "L2"), "hlsyn": ("L-1", "L1")}
FAIL = []
N = [0]


def check(ok, what):
    N[0] += 1
    if not ok:
        FAIL.append(what)
        print("FAIL", what)


def lines(path):
    """Every line must parse (r3 torn-JSONL rule for verifiers)."""
    out = []
    for i, x in enumerate(Path(path).read_text().splitlines()):
        try:
            out.append(json.loads(x))
        except json.JSONDecodeError:
            check(False, f"{path.name}:{i + 1} does not parse")
    return out


def area(p):
    return p["lut"] / 63400 + p["ff"] / 126800 + p["dsp"] / 240 + p["bram"] / 270


def close(a, b, tol=1e-9):
    if a is None or b is None:
        return a is b
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def ranks(v):
    s = sorted(set(v))
    pos = {}
    for x in s:
        idx = [i for i, y in enumerate(sorted(v)) if y == x]
        pos[x] = (idx[0] + idx[-1]) / 2 + 1
    return [pos[x] for x in v]


def pearson(a, b):
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = (sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) ** 0.5
    return num / den if den else None


def median(v):
    v = sorted(v)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def main():
    t0 = time.time()
    out = json.loads((RES / "pragma_sweep.json").read_text())
    meas = lines(RES / "pragma_sweep_measurements.jsonl")
    check(out["c3_sha256"] == K.sha256(RES / "c3_feasible.json"), "c3_sha256 equals results/c3_feasible.json")
    check(out["measurements"]["sha256"] == K.sha256(RES / "pragma_sweep_measurements.jsonl"), "measurements sha256")
    excluded = set(json.loads((RES / "c3_feasible.json").read_text())["excluded"])
    check(sorted(excluded) == out["excluded"], "excluded kernels")

    # ---- the set, rebuilt from the L0 files
    sweep = json.loads((RES / "hlsyn_sweep_results.json").read_text())
    e3 = [json.loads(x) for x in (RES / "transfer_e3_measurements.jsonl").read_text().splitlines()]
    vocab = {}
    for r in sweep:
        vocab.setdefault(("hlsyn", r["kernel"]), set()).add("|".join([r["name"], *r["pass_seq"]]))
    for r in e3:
        if r["phase"] == 1:
            vocab.setdefault(("template", r["kernel"]), set()).add(r["order_id"])
    want = {(s, k, lv, c) for (s, k), cs in vocab.items() for lv in LEVELS[s] for c in cs}
    for (s, k), cs in vocab.items():
        check(len(cs) == N_COND[s], f"{k}: {len(cs)} conditions")
    check(Counter(s for s, _ in vocab) == {"template": 32, "hlsyn": 32}, "32 template and 32 HLSyn kernels")
    got = Counter((m["suite"], m["base_kernel"], m["level"], m["condition"]) for m in meas)
    check(len(want) == 14848 and set(got) == want and set(got.values()) == {1}, "every run of set A exactly once")
    check(len({m["id"] for m in meas}) == len(meas) == 14848, "14,848 distinct job ids")
    check(not [m for m in meas if m["suite"] == "hlsyn" and m["level"] == "L2"], "no HLSyn L2 run")
    st = Counter(m["status"] for m in meas)
    check(not {"missing", "env_fail", "worker_lost", "disk", "error"} & set(st), f"no unfinished status: {dict(st)}")
    check(dict(st) == out["statuses"] and len(meas) == out["n_runs"], "statuses in pragma_sweep.json")

    # ---- sources: this experiment, the pilot, the memory record
    mine, seen = {}, {}
    for r in lines(HERE / "results" / "results.jsonl"):
        if r.get("status") in K.FINAL:
            seen.setdefault(r["id"], []).append(r)
            mine[r["id"]] = r                      # last wins, as in r3kit.results_by_id
    # An id recorded twice (2026-12-26: a driver that ran past L-1 took 36 L1 results from the cache before the L1
    # driver wrote the same runs): allowed only when the records agree on every measured field and the last one is
    # the measured (non-cached) record.
    same = ("status", "latency", "latency_source", "lut", "ff", "dsp", "bram", "area", "opt_ir_hash", "backend_ir_hash")
    twice = {i: v for i, v in seen.items() if len(v) > 1}
    check(all(len(v) == 2 and all(v[0].get(f) == v[1].get(f) for f in same) and not v[1].get("cached")
              for v in twice.values()), f"{len(twice)} ids recorded twice agree, the last one measured")
    mem = {r["id"]: r for r in lines(HERE / "results" / "memory.jsonl")} if (HERE / "results" / "memory.jsonl").exists() else {}
    pres = {}
    for r in lines(PILOT / "results.jsonl"):
        if r.get("status") in K.FINAL:
            pres[r["id"]] = r
    pmem = {r["id"]: r for r in lines(PILOT / "memory.jsonl")}
    for m in meas:
        i = m["id"]
        src = "sweep" if i in mine else "pilot" if i in pres or i in pmem else "sweep_memory" if i in mem else None
        if src != m["source"]:
            check(False, f"{i}: source {m['source']}, expected {src}")
            continue
        ref = mine.get(i) or pres.get(i) or pmem.get(i) or mem.get(i)
        for f in ("status", "lut", "ff", "dsp", "bram", "latency", "latency_source"):
            if ref.get(f) != m.get(f):
                check(False, f"{i}: {f} {m.get(f)} != record {ref.get(f)}")
                break
    N[0] += len(meas)
    pilot_ids = {m["id"] for m in meas if m["source"] == "pilot"}
    check(len(pilot_ids) == 1450, f"1,450 runs from the pilot ({len(pilot_ids)})")
    check(not (set(mine) & (set(pres) | set(pmem))), "no pilot run measured again")
    for i, r in mem.items():
        at = r["attempts"]
        check(sum(a["limit_gb"] == 9.3 for a in at) >= 2 and r["status"] == "memory"
              and close(r["vmpeak_gb_max"], max(a["vmpeak_gb"] for a in at)), f"{i}: two memory attempts at 9.3 GB")
        check(i not in mine, f"{i}: memory run has no final result")

    # ---- H2, recomputed from the measurement file
    L0 = {}
    for r in sweep:
        lat = r["latency_cosim_cycles" if r["mode"] == "cosim" else "latency_est_cycles"]
        L0.setdefault(r["kernel"], {})["|".join([r["name"], *r["pass_seq"]])] = \
            dict(lut=r["LUT"], ff=r["FF"], dsp=r["DSP"], bram=r["BRAM"], latency=lat) \
            if r["status"] == "ok" and isinstance(lat, int) else None
    for r in e3:
        if r["phase"] == 1:
            L0.setdefault(r["kernel"], {})[r["order_id"]] = dict(lut=r["lut"], ff=r["ff"], dsp=r["dsp"], bram=r["bram"],
                                                                latency=r["latency"]) \
                if r["status"] == "ok" and r.get("latency") and r.get("area") else None
    LV = {}
    for m in meas:
        ok = m["status"] == "ok" and isinstance(m.get("latency"), int) and \
            (m["mode"] != "cosim" or m.get("latency_source") == "cosim")
        LV.setdefault((m["suite"], m["level"], m["base_kernel"]), {})[m["condition"]] = \
            {f: m[f] for f in ("lut", "ff", "dsp", "bram", "latency")} if ok else None
    for (s, lv), cell in ((tuple(x.split("|")), v) for x, v in out["h2"].items()):
        for k, h in cell["kernels"].items():
            check(k not in excluded, f"H2 {s} {lv}: excluded kernel {k}")
            pts = L0[k] if lv == "L0" else LV[s, lv, k]
            ok = {c: p for c, p in pts.items() if p}
            bc = "baseline" if s == "hlsyn" else "BASE"
            oc = [ok[c]["latency"] for c in ok if (c.startswith(("O2-expanded|", "shuffle")) if s == "hlsyn"
                                                    else c.startswith("R"))]
            mine_ = dict(n_ok=len(ok), distinct=len({tuple(p.values()) for p in ok.values()}),
                         order_range=max(oc) / min(oc) if len(oc) >= 2 and min(oc) > 0 else None)
            b = ok.get(bc)
            if b:
                mine_["best_latency_gain"] = 100 * (1 - min(p["latency"] for p in ok.values()) / b["latency"])
                mine_["best_area_gain"] = 100 * (1 - min(area(p) for p in ok.values()) / area(b))
                mine_["any_lower_latency"] = any(p["latency"] < b["latency"] for p in ok.values())
                l0 = {c: p for c, p in L0[k].items() if p}
                b0 = l0.get(bc)
                com = sorted(c for c in ok if c in l0) if lv != "L0" and b0 else []
                mine_["spearman_l0"] = pearson(ranks([l0[c]["latency"] / b0["latency"] for c in com]),
                                               ranks([ok[c]["latency"] / b["latency"] for c in com])) \
                    if len(com) >= 5 else None
            for f, v in mine_.items():
                if isinstance(v, float) or isinstance(h.get(f), float):
                    good = close(v, h.get(f))
                else:
                    good = v == h.get(f)
                if not good:
                    check(False, f"H2 {s} {lv} {k} {f}: {h.get(f)} != {v}")
            N[0] += 1
        meds = [h["best_latency_gain"] for h in cell["kernels"].values() if h["best_latency_gain"] is not None]
        check(not meds or close(median(meds), cell["best_latency_gain"]["median"]), f"H2 {s} {lv}: median gain")
        check(cell["n_any_lower_latency"] == sum(bool(h["any_lower_latency"]) for h in cell["kernels"].values()),
              f"H2 {s} {lv}: kernels with a lower latency")

    # ---- Q5 L0 columns against the published results
    key = lambda s: (s["method"], str(s["rank"]), s["metric"], s["b"])

    def same(a, b, what):
        A, B = {key(s): s for s in a}, {key(s): s for s in b}
        d = max(abs(A[x][f]["mean"] - B[x][f]["mean"]) for x in A for f in ("overall", "overall_room")
                if A[x][f]) if set(A) == set(B) else 1.0
        check(d < 1e-12, f"{what}: max difference {d}")
    pub = json.loads((RES / "transfer_hlsyn_internal.json").read_text())
    c3 = json.loads((RES / "c3_feasible.json").read_text())
    h = out["q5"]["hlsyn|L0"]
    same(h["unconstrained"]["summary"], pub["summary"], "Q5 HLSyn L0 unconstrained = transfer_hlsyn_internal.json")
    same(h["constrained"]["summary"], c3["experiments"]["hlsyn_internal"]["variants"]["constrained"]["summary"],
         "Q5 HLSyn L0 constrained = c3_feasible.json")
    for cell_name, cell in out["q5"].items():
        check(not (set(cell["constrained"]["kernels"]) & excluded), f"Q5 {cell_name}: no excluded kernel constrained")

    dt = time.time() - t0
    check(dt < 600, f"finished in {dt:.0f} s")
    print(f"{N[0]} checks, {len(FAIL)} failed ({dt:.0f} s)")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
