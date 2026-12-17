"""G-impl — pick one representative per distinct-outcome cluster and re-measure with Vivado --impl."""
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.expkit import write_jobs
from common.pareto import pareto_idx
from common.phaseorder_adapter import make_job
from common.results_io import read_jsonl

DEFAULT_FROM = [ROOT / "experiments" / d / "results" / "results.jsonl" for d in ("g1_e1_survival", "g4_order_motifs")]
# REPORT §4-5 representatives (used when no earlier results are available)
REPORT_REPS = {
    "adpcm": ["", "-jump-threading", "-simplifycfg -jump-threading", "-loop-rotate",
              "-instcombine -simplifycfg", "-simplifycfg -instcombine"],
    "dfadd": ["", "-inline", "-gvn -simplifycfg", "-instcombine", "-jump-threading", "-inline -instcombine"],
    "gemm": ["", "-loop-rotate"], "k2mm": ["", "-loop-rotate"],
    "sha": ["", "-indvars -reassociate -jump-threading -loop-unroll -loop-rotate -licm -sroa -gvn -instcombine -simplifycfg"],
    "atax": [""], "bicg": [""], "mvt": [""],
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="src", nargs="*", default=[str(p) for p in DEFAULT_FROM])
    ap.add_argument("--per-kernel", type=int, default=6)
    a = ap.parse_args()
    rows = [r for f in a.src for r in read_jsonl(f) if r.get("status") == "ok" and not r.get("impl_lut")]
    jobs = []
    if rows:
        byk = {}
        for r in rows:
            byk.setdefault(r["kernel"], []).append(r)
        for k, rs in sorted(byk.items()):
            clusters = {}
            for r in rs:
                key = r.get("backend_ir_hash") or (r["latency"], r["lut"], r["ff"], r["dsp"], r["bram"])
                if key not in clusters or len(r["passes"].split()) < len(clusters[key]["passes"].split()):
                    clusters[key] = r
            reps = sorted(clusters.values(), key=lambda r: (len(r["passes"].split()), r["passes"]))
            pts = [(r["lut"], r["latency"]) for r in reps]
            front = set(pareto_idx(pts))
            ext = {min(range(len(reps)), key=lambda i: reps[i][m]) for m in ("lut", "ff", "latency")} | \
                  {max(range(len(reps)), key=lambda i: reps[i][m]) for m in ("lut", "latency")}
            order = [i for i, r in enumerate(reps) if r["passes"] == ""] + sorted(front) + sorted(ext) + list(range(len(reps)))
            picked = list(dict.fromkeys(order))[:a.per_kernel]
            for i in picked:
                jobs.append(make_job(k, reps[i]["passes"].split(), group="impl", impl=True, n_clusters=len(reps),
                                     csynth_lut=reps[i]["lut"], on_front=i in front))
        note = f"representatives from {len(rows)} earlier results"
    else:
        for k, seqs in REPORT_REPS.items():
            for s in seqs:
                jobs.append(make_job(k, s.split(), group="impl", impl=True, source="REPORT"))
        note = "fallback: REPORT §4-5 representatives (no earlier results found)"
    write_jobs(HERE, jobs, {"note": note})


if __name__ == "__main__":
    main()
