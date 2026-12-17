"""Existing HLSyn measurements (results/hlsyn_sweep_results.json, 32 kernels x 130 conditions) and features."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from . import features as F, irsrc
from .phaseorder_adapter import area_of

SWEEP = Path("/root/vitis/results/hlsyn_sweep_results.json")


def cid(r) -> str:
    """Condition id, e.g. 'pair|-gvn|-licm', 'baseline'. Unique within a kernel."""
    return "|".join([r["name"], *r["pass_seq"]])


def load(path=SWEEP):
    """obj, tried, info. obj holds ok runs only, as (area, latency) / baseline."""
    by = {}
    for r in json.loads(Path(path).read_text()):
        c = cid(r)
        assert c not in by.setdefault(r["kernel"], {}), (r["kernel"], c)
        by[r["kernel"]][c] = r
    obj, tried, info = {}, {}, {}
    for k, rs in sorted(by.items()):
        modes = {r["mode"] for r in rs.values()}
        assert len(modes) == 1, (k, modes)
        mode = modes.pop()
        lat = "latency_cosim_cycles" if mode == "cosim" else "latency_est_cycles"

        def point(r):
            if r["status"] != "ok" or not isinstance(r[lat], int):
                return None
            return area_of(dict(lut=r["LUT"], ff=r["FF"], dsp=r["DSP"], bram=r["BRAM"])), r[lat]
        b = point(rs["baseline"])
        info[k] = dict(mode=mode, baseline_ok=b is not None, n=len(rs),
                       failures=dict(Counter(r["status"] for r in rs.values() if r["status"] != "ok")))
        if b is None:
            continue
        obj[k] = {c: (p[0] / b[0], p[1] / b[1]) for c, r in rs.items() if (p := point(r))}
        tried[k] = set(rs)
    return obj, tried, info


def feature_sets(kernels, work: Path) -> dict:
    """The four Seed feature sets from the -O0 IR of the kernel sources (no testbench, no Vitis run)."""
    fn = {"hw": F.hw_features, "hw_nobw": lambda t: F.hw_features(t, drop_bitwidth=True),
          "ir_opcode": F.ir_semantic_features, "struct_lite": F.structure_features}
    raw = {n: {} for n in fn}
    for k in kernels:
        txt = irsrc.o0_ir(k, work)
        assert txt, f"no -O0 IR for {k}"
        for n, f in fn.items():
            raw[n][k] = f(txt)
    return {n: F.align(d)[1] for n, d in raw.items()}
