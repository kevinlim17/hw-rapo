"""Scoring pieces the round3 drivers share: the fixed denominator (round3 pre-work measurements, as C3 rebuilt it),
the C3 device-fit rule, and HVR with a driver's own new points added to the denominator (Seed constraint 7).

Imports the Gate 2 driver (experiments/n2_set_search/run.py) and the C3 driver (experiments/r3_c3_feasible/run.py) for
their loaders, so the targets, baselines and the denominator are byte-for-byte the published ones.
"""
from __future__ import annotations

import importlib.util
import json
from functools import lru_cache
from pathlib import Path

from . import config, transfer as T
from .pareto import hv2d, pareto_front

EXP = config.PKG_ROOT / "experiments"
RESOURCES = ("lut", "ff", "dsp", "bram")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@lru_cache(maxsize=None)
def n2():
    return _load("r3_n2_gate2", EXP / "n2_set_search" / "run.py")


@lru_cache(maxsize=None)
def c3():
    return _load("r3_c3_run", EXP / "r3_c3_feasible" / "run.py")


def fits(r) -> bool:
    return all(r[k] / config.CAP[k] <= 1 for k in RESOURCES)


def c3_lists(res: Path) -> tuple[list, list]:
    d = json.loads((Path(res) / "c3_feasible.json").read_text())
    return d["room"], d["excluded"]


@lru_cache(maxsize=None)
def fixed(res_str: str):
    """tg (room kernels: suite, family, mode), base (area, latency), pts[k] = [(ratio point, fits)] of the pre-work."""
    res = Path(res_str)
    N2, C3 = n2(), c3()
    tg = N2.targets(res)
    base = N2.baselines(res, tg)
    pts, _ = C3.gate_points(N2, res, tg, base)
    return tg, base, pts


def point(r, mode, base):
    """(label, ratio point, fits) of a measurement row (the Gate 2 rule, then the C3 fit)."""
    lab, p = n2().point(r, mode, base)
    return lab, p, (fits(r) if p is not None else None)


def denominator(res: Path, k: str, new_points=()):
    """Constrained denominator of kernel k: pre-work points that fit + this experiment's new fitting points."""
    _, _, pts = fixed(str(res))
    return [p for p, f in pts[k] if f] + [p for p in new_points if p is not None]


def hvr(picks, D, ref=T.REF_FIXED) -> float:
    return hv2d([*picks, T.BASE], ref) / hv2d([*D, T.BASE], ref)


def prefix_hvr(series, D, ref=T.REF_FIXED):
    return n2().prefix_hvr(series, D, ref)


def front(P):
    return pareto_front(P)


def fam_mean(vals: dict, tg: dict):
    """Family means, then their mean (as the published summaries). vals: kernel -> value (None skipped)."""
    g = {}
    for k, v in vals.items():
        if v is not None:
            g.setdefault(f"{tg[k]['suite']}:{tg[k]['family']}", []).append(v)
    fm = {f: sum(v) / len(v) for f, v in sorted(g.items())}
    return (sum(fm.values()) / len(fm) if fm else None), fm
