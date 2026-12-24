"""Small toolkit for the round3 verifiers (experiments/r3_*/verify.py): no synthesis, no driver code.

Shared verification rule (a)/(b): the result JSON carries c3_sha256 equal to the current results/c3_feasible.json and to
the pinned value; every line of the experiment's results.jsonl parses (constraint 5). The hypervolume here is its own
implementation (exact fractions over x strips), not common/pareto.hv2d.
"""
from __future__ import annotations

import hashlib
import json
import sys
from fractions import Fraction
from pathlib import Path

PIN = "21c2087c4e802f65a5c51e038272ebf7b6658645d527cab18ad0f9da7359e0b8"


class V:
    def __init__(self, name):
        self.name, self.fails, self.n = name, [], 0

    def check(self, what, ok, detail=""):
        self.n += 1
        if not ok:
            self.fails.append(f"{what} {detail}".strip())

    def close(self, t0=None):
        import time
        dt = f" in {time.time() - t0:.1f} s" if t0 else ""
        if self.fails:
            for f in self.fails[:40]:
                print("FAIL", f)
            print(f"{self.name}: {len(self.fails)} of {self.n} checks failed{dt}")
            return 1
        print(f"{self.name}: all {self.n} checks pass{dt}")
        return 0


def sha256(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def strict(path) -> list[dict]:
    data = Path(path).read_text()
    if data and not data.endswith("\n"):
        raise SystemExit(f"FAIL {path}: last line has no newline")
    out = []
    for i, line in enumerate(data.splitlines(), 1):
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                raise SystemExit(f"FAIL {path}:{i}: line does not parse")
    return out


def common_checks(v: V, res: Path, out: dict, exp_dir: Path):
    cur = sha256(res / "c3_feasible.json")
    v.check("c3_sha256 equals the current c3_feasible.json", out.get("c3_sha256") == cur, out.get("c3_sha256", "")[:12])
    v.check("c3_feasible.json equals the pinned C3 result", cur == PIN, cur[:12])
    rows = strict(exp_dir / "results" / "results.jsonl")
    final = ("ok", "cosim_mismatch", "cosim_fail", "impl_fail", "timeout", "csynth_fail", "opt_fail", "crash")
    v.check("results.jsonl holds only final outcomes", all(r["status"] in final for r in rows),
            str({r["status"] for r in rows} - set(final)))
    excluded = json.loads((res / "c3_feasible.json").read_text())["excluded"]
    return rows, excluded


def hv(points, ref=(1.1, 1.1)) -> Fraction:
    """Exact 2-D hypervolume of minimised points below ref (x strips, fractions)."""
    R = (Fraction(ref[0]), Fraction(ref[1]))
    P = [(Fraction(x), Fraction(y)) for x, y in points if x < ref[0] and y < ref[1]]
    xs = sorted({x for x, _ in P} | {R[0]})
    tot = Fraction(0)
    for a, b in zip(xs, xs[1:]):
        ys = [y for x, y in P if x <= a]
        if ys:
            tot += (b - a) * (R[1] - min(ys))
    return tot


def hvr(picks, D, ref=(1.1, 1.1)) -> float:
    return float(hv([*picks, (1.0, 1.0)], ref) / hv([*D, (1.0, 1.0)], ref))


def close(a, b, tol=1e-9) -> bool:
    if a is None or b is None:
        return a is b
    return abs(a - b) <= tol


def area(r) -> float:
    return r["lut"] / 63400 + r["ff"] / 126800 + r["dsp"] / 240 + r["bram"] / 270


def fits(r) -> bool:
    return r["lut"] <= 63400 and r["ff"] <= 126800 and r["dsp"] <= 240 and r["bram"] <= 270


def run(main):
    sys.exit(main())


def prework(res: Path):
    """Own rebuild of the fixed denominator: room kernels (nsga2_gate2.json), their baselines, and every ok point
    (ratio, fits) of the round3 pre-work measurement files (HLSyn sweep, E3, cross, nsga2_gate*_measurements)."""
    info = json.loads((res / "nsga2_gate2.json").read_text())["kernels"]
    sweep = json.loads((res / "hlsyn_sweep_results.json").read_text())
    res4 = lambda r: dict(lut=r["LUT"], ff=r["FF"], dsp=r["DSP"], bram=r["BRAM"])
    lat = lambda r: r["latency_cosim_cycles" if r["mode"] == "cosim" else "latency_est_cycles"]
    base = {}
    for r in sweep:
        if r["kernel"] in info and r["name"] == "baseline":
            base[r["kernel"]] = (area(res4(r)), lat(r))
    for r in strict(res / "transfer_e3_measurements.jsonl"):
        if r["kernel"] in info and r["order_id"] == "BASE" and r["phase"] == 1:
            base[r["kernel"]] = (r["area"], r["latency"])
    pts = {k: [] for k in info}
    for r in sweep:
        k = r["kernel"]
        if k in info and r["status"] == "ok" and isinstance(lat(r), int):
            pts[k].append(((area(res4(r)) / base[k][0], lat(r) / base[k][1]), fits(res4(r))))
    files = ["transfer_e3_measurements.jsonl", "transfer_cross_measurements.jsonl"] + sorted(
        p.name for p in res.glob("nsga2_gate*_measurements.jsonl"))
    for f in files:
        for r in strict(res / f):
            k = r["kernel"]
            if k in info and r["status"] == "ok" and r.get("area") and r.get("latency") \
                    and r.get("latency_source") == info[k]["mode"]:
                pts[k].append(((r["area"] / base[k][0], r["latency"] / base[k][1]), fits(r)))
    return info, base, pts
