"""Gate 1 check: recompute every HVR in nsga2_gate1_*.json from the raw measurements with a separate 2-D HV.

python3 experiments/n1_cache_select/verify.py [--results DIR]
Raw data: hlsyn_sweep_results.json (via hlsyn_data.load), transfer_e3_measurements.jsonl, transfer_cross_measurements.jsonl,
nsga2_gate1_measurements.jsonl. Denominator: every ok run of the kernel. Reference points: (1.1, 1.1) and worst x 1.1.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from common import config, hlsyn_data  # noqa: E402
from common.results_io import read_jsonl  # noqa: E402

TOL = 1e-9


def hv(points, ref):
    """Sweep over x; points need not be filtered or sorted."""
    pts = sorted({p for p in points if p[0] < ref[0] and p[1] < ref[1]})
    area, best_y = 0.0, ref[1]
    for i, (x, y) in enumerate(pts):
        if y < best_y:
            best_y = y
        nx = pts[i + 1][0] if i + 1 < len(pts) else ref[0]
        area += (nx - x) * (ref[1] - best_y)
    return area


def ratios(rows, base):
    out = {}
    for r in rows:
        if r["status"] == "ok" and r.get("area") and r.get("latency"):
            b = base[r["kernel"]]
            out.setdefault(r["kernel"], {})[r["order_id"]] = (r["area"] / b[0], r["latency"] / b[1])
    return out


def check(path, obj):
    d = json.loads(path.read_text())
    worst = 0.0
    for key in [k for k in d if k.startswith("rows")]:
        for r in d[key]:
            P = obj[r["target"]]
            D = list(P.values()) + [(1.0, 1.0)]
            refs = {"hvr": (1.1, 1.1), "hvr_worst_ref": tuple(max(p[i] for p in D) * 1.1 for i in range(2))}
            for m, ref in refs.items():
                for b, v in r[m].items():
                    picks = [P[c] for c in r["picks"][:int(b)] if c in P] + [(1.0, 1.0)]
                    worst = max(worst, abs(hv(picks, ref) / hv(D, ref) - v))
    print(f"{path.name}: max |diff| {worst:.2e}")
    return worst <= TOL


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(config.VITIS_RESULTS))
    res = Path(ap.parse_args().results)
    ok = True
    hobj, _, _ = hlsyn_data.load()
    f = res / "nsga2_gate1_hlsyn_internal.json"
    ok &= check(f, hobj)
    e3 = read_jsonl(res / "transfer_e3_measurements.jsonl")
    base = {r["kernel"]: (r["area"], r["latency"]) for r in e3 if r["order_id"] == "BASE"}
    ok &= check(res / "nsga2_gate1_e3.json", ratios(e3, base))
    f = res / "nsga2_gate1_cross.json"
    if f.exists():
        base = {}
        for r in json.loads(hlsyn_data.SWEEP.read_text()):
            if r["name"] == "baseline":
                lat = r["latency_cosim_cycles" if r["mode"] == "cosim" else "latency_est_cycles"]
                base[r["kernel"]] = (hlsyn_data.area_of(dict(lut=r["LUT"], ff=r["FF"], dsp=r["DSP"], bram=r["BRAM"])), lat)
        new = read_jsonl(res / "transfer_cross_measurements.jsonl") + read_jsonl(res / "nsga2_gate1_measurements.jsonl")
        obj = {k: dict(v) for k, v in hobj.items()}
        for k, v in ratios(new, base).items():
            obj[k].update(v)
        ok &= check(f, obj)
    else:
        print("nsga2_gate1_cross.json not there yet")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
