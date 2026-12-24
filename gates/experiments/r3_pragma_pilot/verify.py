"""Independent check of the pragma pilot (results/pragma_pilot.json, results/pragma_placement.json). No synthesis.

* Seed: the variant sources and the placement table hold no nested PIPELINE, and the P0 generator output is unchanged
  (equal to the P0 hashes in the placement table and to the kernels earlier experiments wrote to direct/kernels).
* every HLSyn variant on disk (code/phaseorder/benchmarks_pragma) has the hash in the placement table; 64 kernels x L1/L2.
* 21 pilot kernels x 3 levels x 29 conditions = 1,827 runs, each with a result in results.jsonl or, for a run that hit
  the worker's memory limit at 9.3 GB and again at 24 GB, in results/memory.jsonl (status memory, every attempt ended on
  memory); no pragma level run of a kernel outside the pilot in results.jsonl.
* the cost table, the full-set estimate and the per-level counts are recomputed from the runs.

python3 experiments/r3_pragma_pilot/verify.py
"""
import hashlib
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
from common import config, hls_kernels as H, pragma  # noqa: E402  (the generator under test and the loop parser)
from common.r3verify import V, close, common_checks, run  # noqa: E402

RES = ROOT.parent / "results"
PDIR = config.PHASEORDER_ROOT / "benchmarks_pragma"
sha = lambda t: hashlib.sha256(t.encode() if isinstance(t, str) else t).hexdigest()


def nested_by_braces(src):
    """Second, parser-free check: walk the text, track for/while/do bodies by brace depth; a PIPELINE pragma line inside
    a body that already holds one (at an outer level) is nested. Only braced bodies are tracked (the rewriter braces
    every pipelined body)."""
    stack, bad = [], []           # entries: [depth at which body opened, has pipeline]
    depth, pending = 0, False
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group().count("\n"), src, flags=re.S)
    for ln, line in enumerate(text.splitlines(), 1):
        code = line.split("//")[0]
        if "#pragma HLS PIPELINE" in line:
            if any(h for _, h in stack[:-1]):
                bad.append(ln)
            if stack:
                stack[-1][1] = True
            continue
        if code.lstrip().startswith("#"):
            continue
        for tok in re.findall(r"\bfor\b|\bwhile\b|\bdo\b|[{};]", code):
            if tok in ("for", "while", "do"):
                pending = True
            elif tok == "{":
                depth += 1
                if pending:
                    stack.append([depth, False])
                    pending = False
            elif tok == "}":
                if stack and stack[-1][0] == depth:
                    stack.pop()
                depth -= 1
            elif tok == ";":
                pending = False if not code.strip().startswith("for") else pending
    return bad


def main():
    t0 = time.time()
    v = V("r3_pragma_pilot")
    place = json.loads((RES / "pragma_placement.json").read_text())
    out = json.loads((RES / "pragma_pilot.json").read_text())
    rows, excluded = common_checks(v, RES, out, HERE)
    # ---- placement and variants
    v.check("placement: 64 kernels (32 + 32)", (place["n_kernels"], place["n_template"], place["n_hlsyn"]) == (64, 32, 32))
    disk = config.DIRECT_WORK / "kernels"
    for k, e in place["kernels"].items():
        v.check(f"{k}: L1 and L2", sorted(e["levels"]) == ["L1", "L2"])
        if e["suite"] == "template":
            p0 = H.sources(k)
            v.check(f"{k}: P0 hashes unchanged", {f: sha(t) for f, t in p0.items()} == e["p0_sha256"])
            if (disk / k / "kernel.c").exists():
                v.check(f"{k}: P0 equals the kernel written by earlier experiments",
                        all((disk / k / f).read_text() == t for f, t in p0.items()))
            for lv in ("L1", "L2"):
                src = H.sources(f"{k}@{lv}")
                v.check(f"{k}@{lv}: source hash", {f: sha(t) for f, t in src.items()} == e["levels"][lv]["source_sha256"])
                mac = pragma.macros_of(src["kernel.h"])
                v.check(f"{k}@{lv}: no nested PIPELINE", not pragma.nested_pipelines(src["kernel.c"], mac)
                        and not nested_by_braces(src["kernel.c"]))
                v.check(f"{k}@{lv}: header and testbench untouched", src["kernel.h"] == p0["kernel.h"]
                        and src["tb.c"] == p0["tb.c"])
                if (disk / f"{k}@{lv}" / "kernel.c").exists():
                    v.check(f"{k}@{lv}: the kernel measured is this source",
                            (disk / f"{k}@{lv}" / "kernel.c").read_text() == src["kernel.c"])
        else:
            base = config.PHASEORDER_ROOT / "benchmarks_hlsyn" / k
            v.check(f"{k}: original sources unchanged", {f.name: sha(f.read_bytes()) for f in sorted(base.iterdir())
                                                          if f.is_file()} == e["p0_sha256"])
            for lv in ("L1", "L2"):
                d = PDIR / f"{k}@{lv}"
                got = {f.name: sha(f.read_bytes()) for f in sorted(d.iterdir()) if f.is_file()} if d.is_dir() else {}
                v.check(f"{k}@{lv}: variant on disk", got == e["levels"][lv]["source_sha256"])
                meta = json.loads((d / "kernel.json").read_text()) if d.is_dir() else {"sources": []}
                for s in meta["sources"]:
                    t = (d / s).read_text()
                    v.check(f"{k}@{lv} {s}: no nested PIPELINE", not pragma.nested_pipelines(t)
                            and not nested_by_braces(t))
    for e in place["loops"]:
        v.check(f"{e['kernel']}@{e['level']} line {e['loop_line']}: rule", e["rule"] in ("parent", "innermost",
                                                                                      "innermost_top"))
        if e["rule"] == "parent":
            v.check(f"{e['kernel']}@{e['level']} line {e['loop_line']}: unrolled children have constant trips",
                    e["unrolled"] and all(u["unroll_count"] for u in e["unrolled"]))
        else:
            v.check(f"{e['kernel']}@{e['level']} line {e['loop_line']}: nothing unrolled", not e["unrolled"])
    for k, e in place["kernels"].items():
        for f, x in e["levels"]["L1"]["files"].items():
            v.check(f"{k}@L1: no partitions", not x["partitions"])
        for f, x in e["levels"]["L2"]["files"].items():
            v.check(f"{k}@L2: factors <= 16", all(1 <= p["factor"] <= 16 for p in x["partitions"]))
    # ---- runs
    R = out["runs"]
    pilot = out["settings"]["kernels"]
    v.check("21 pilot kernels", len(pilot) == 21)
    v.check("1,827 runs", len(R) == 1827 and len({(r["kernel"], r["level"], r["condition"]) for r in R}) == 1827)
    v.check("no missing run", out["n_missing"] == 0 and all(r["status"] != "missing" for r in R), str(out["n_missing"]))
    v.check("29 conditions per kernel and level", all(c == 29 for c in Counter((r["kernel"], r["level"]) for r in R)
                                                       .values()))
    st_ids = {r["id"]: r for r in rows}
    mem_file = HERE / "results" / "memory.jsonl"
    mem = {r["id"]: r for r in (json.loads(x) for x in mem_file.read_text().splitlines() if x.strip())} \
        if mem_file.exists() else {}
    v.check("every run is in results.jsonl or memory.jsonl", all(r.get("id") in st_ids or r.get("id") in mem for r in R))
    v.check("memory runs are exactly the memory.jsonl rows",
            {r["id"] for r in R if r["status"] == "memory"} == set(mem), str(len(mem)))
    v.check("a memory run has no final result", not (set(mem) & set(st_ids)))
    for i, m in mem.items():
        lims = {x["limit_gb"] for x in m["attempts"]}
        v.check(f"{m['kernel']} {m['meta']['condition']}: memory at 9.3 GB and at 24 GB, every attempt",
                {9.3, 24.0} <= lims and all(x["detail"].startswith(("'bad_alloc'", "'Out of Memory'"))
                                            for x in m["attempts"]))
        v.check(f"{m['kernel']} {m['meta']['condition']}: peak is the attempts' max",
                close(m["vmpeak_gb_max"], max(x["vmpeak_gb"] for x in m["attempts"])))
    outside = [r for r in rows if (r.get("meta") or {}).get("base_kernel") not in pilot]
    v.check("no pragma level run outside the 21 pilot kernels", not outside, str(len(outside)))
    v.check("excluded kernels are not counted", all(not r["counted"] for r in R if r["kernel"] in excluded))
    for r in R:
        if r["status"] in ("ok", "no_value") and r["level"] in ("L1", "L2"):
            v.check(f"{r['kernel']} {r['level']} {r['condition']}: pragma application recorded", r.get("pragma") is not None)
    # cost table
    groups = {}
    for r in R:
        groups.setdefault((r["suite"], r["kind"], r["level"]), []).append(r)
    cell = {(c["suite"], c["kind"], c["level"]): c for c in out["cost"]}
    v.check("cost cells", set(cell) == set(groups))
    for key, rs in groups.items():
        c = cell[key]
        t = [r["wall_s"] for r in rs if r.get("wall_s") is not None and not r.get("cached")]
        v.check(f"{key}: n", c["n_runs"] == len(rs))
        v.check(f"{key}: median s", close(c["median_s"], st.median(t) if t else None))
        v.check(f"{key}: fail rate", close(c["fail_rate"], sum(r["status"] != "ok" for r in rs) / len(rs)))
    full = {"hlsyn": {"baseline": 1, "nohook": 1, "O2": 1, "solo": 11, "shuffle": 6, "pair": 110},
            "template": {"BASE": 1, "O": 3, "R": 64}}
    v.check("full sets: 130 and 68 conditions", sum(full["hlsyn"].values()) == 130 and sum(full["template"].values()) == 68)
    wall = kept = 0.0
    for lv in ("L-1", "L1", "L2"):
        for suite, kinds in full.items():
            for kind, n in kinds.items():
                c = cell.get((suite, kind if kind != "nohook" else "baseline", lv))
                wall += n * 32 * (c["median_s"] or 0) / 24 / 3600
                kept += n * 32 * (c["median_kept_mb"] or 0) / 1024
    E = out["estimate"]["full"]
    v.check("full-set wall time", close(E["wall_h_24w"], wall, 1e-6), f"{E['wall_h_24w']} vs {wall}")
    v.check("full-set disk", close(E["disk_gb"], kept + 24 * out["estimate"]["max_work_mb"] / 1024, 1e-6))
    v.check("full-set runs", E["n_runs"] == 3 * 32 * (130 + 68))
    return v.close(t0)


if __name__ == "__main__":
    run(main)
