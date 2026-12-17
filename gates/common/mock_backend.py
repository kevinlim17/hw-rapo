"""Deterministic fake evaluator for local tests and dry runs (NO Vitis needed).

It mimics the qualitative facts of REPORT.md so analysis code paths get exercised:
  * adpcm: -jump-threading before -simplifycfg -> 3382 else 3683 cycles
  * dfadd: -inline -> 239 cycles; -gvn immediately-before-ish -simplifycfg -> 510
  * gemm/k2mm: -loop-rotate doubles latency; PolyBench otherwise insensitive
  * adpcm crashes when -licm, -loop-unroll, -gvn all appear in that relative order
  * tpl_* kernels: hash-driven smooth effects
  * results are perfectly repeatable (noise floor 0) unless VG_MOCK_NOISE=1
Numbers are fake. Never report them.
"""
from __future__ import annotations

import hashlib
import os

from .phaseorder_adapter import Backend, normalize

BASE = {"adpcm": (3683, 19308, 18286, 133, 10), "dfadd": (554, 10557, 8602, 0, 2),
        "sha": (44403, 53685, 32770, 0, 8), "k2mm": (4325, 3933, 6678, 16, 4),
        "gemm": (4785, 1113, 1362, 8, 4), "atax": (291, 3984, 8406, 20, 4),
        "bicg": (273, 3477, 7477, 20, 4), "mvt": (487, 3459, 7190, 10, 4)}


def _h(*a) -> int:
    return int(hashlib.sha1("|".join(map(str, a)).encode()).hexdigest()[:8], 16)


def _before(ps, a, b):
    return a in ps and b in ps and ps.index(a) < ps.index(b)


def evaluate(kernel: str, passes: list[str], impl: bool = False, rep: int = 0) -> dict:
    ps = [p.lstrip("-") for p in passes]
    if kernel in BASE:
        lat, lut, ff, dsp, bram = BASE[kernel]
    else:
        h = _h(kernel)
        lat, lut, ff, dsp, bram = 200 + h % 3000, 500 + h % 4000, 600 + h % 5000, h % 12, h % 6
    eff = []  # which passes "did something" -> opt IR identity
    if kernel == "adpcm":
        if all(p in ps for p in ("licm", "loop-unroll", "gvn")) and _before(ps, "licm", "loop-unroll") \
                and _before(ps, "loop-unroll", "gvn"):
            return {"status": "crash", "opt_ir_hash": "x", "backend_ir_hash": None}
        if "jump-threading" in ps and (_before(ps, "jump-threading", "simplifycfg") or "simplifycfg" not in ps):
            lat, lut, ff, dsp = 3382, 19362, 17689, 135; eff.append("jt")
        if "loop-rotate" in ps:
            lat -= 1; lut += 4; ff += 4; eff.append("lr")
    elif kernel == "dfadd":
        if "inline" in ps:
            lat, lut, ff = 239, 6896, 4594; eff.append("inl")
            if "instcombine" in ps:
                lut -= 107; eff.append("ic")
        elif _before(ps, "gvn", "simplifycfg"):
            lat, lut, ff = 510, 10606, 7011; eff.append("gvn<scfg")
        elif "jump-threading" in ps:
            lat, lut, ff = 556, 10363, 9382; eff.append("jt")
        elif "instcombine" in ps:
            lut = 10200; eff.append("ic")
    elif kernel in ("gemm", "k2mm"):
        if "loop-rotate" in ps:
            lat = {"gemm": 9584, "k2mm": 8016}[kernel]; eff.append("lr")
    elif kernel.startswith("tpl_"):
        for i, p in enumerate(ps):
            e = _h(kernel, p) % 7
            if e:
                pos = _h(kernel, p, ps[i - 1] if i else "^") % 3   # weak order dependence
                lat = int(lat * (1 - 0.02 * e + 0.01 * pos)); lut = int(lut * (1 + 0.01 * (e - 3)))
                eff.append(f"{p}{pos}")
        lat = max(lat, 10); lut = max(lut, 50)
    if kernel not in BASE and not kernel.startswith("tpl_"):
        pass
    if os.environ.get("VG_MOCK_NOISE") == "1":
        lat += _h(kernel, rep, "n") % 2
    opt_h = hashlib.sha1((kernel + "|" + " ".join(eff) + "|" + " ".join(sorted(set(ps)))).encode()).hexdigest()[:16]
    be_h = hashlib.sha1(f"{kernel}|{lat}|{lut}|{ff}|{dsp}".encode()).hexdigest()[:16]
    d = {"status": "ok", "latency": lat, "lut": lut, "ff": ff, "dsp": dsp, "bram": bram,
         "opt_ir_hash": opt_h, "backend_ir_hash": be_h, "wall_s": 1.0, "cached": False}
    if impl:
        d.update(impl_lut=int(lut * 0.85) + _h(kernel, lut) % 50, impl_ff=int(ff * 0.9),
                 impl_dsp=dsp, impl_bram=bram, impl_cp_ns=round(7 + (_h(kernel, ff) % 300) / 100, 2))
    return d


class MockBackend(Backend):
    name = "mock"

    def run(self, jobs, workers, log):
        out = []
        for j in jobs:
            rep = j.get("meta", {}).get("rep", 0)
            out.append(normalize(evaluate(j["kernel"], j["passes"], bool(j.get("impl")), rep), j, self.name))
        return out
