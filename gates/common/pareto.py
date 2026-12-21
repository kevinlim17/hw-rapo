"""Pareto filtering, exact hypervolume (any small dimension), HVR and log-budget nAUC.
All objectives are minimised. Pure Python."""
from __future__ import annotations

import math


def dominates(a, b) -> bool:
    return all(x <= y for x, y in zip(a, b)) and any(x < y for x, y in zip(a, b))


def pareto_idx(P) -> list[int]:
    return [i for i, p in enumerate(P) if not any(dominates(q, p) for j, q in enumerate(P) if j != i)]


def pareto_front(P):
    uniq = []
    for p in P:
        t = tuple(p)
        if t not in uniq:
            uniq.append(t)
    return [uniq[i] for i in pareto_idx(uniq)]


def hv2d(P, ref) -> float:
    pts = sorted(p for p in pareto_front([p for p in P if p[0] < ref[0] and p[1] < ref[1]]))
    hv, prev = 0.0, ref[1]
    for x, y in pts:
        if y < prev:
            hv += (ref[0] - x) * (prev - y)
            prev = y
    return hv


def hypervolume(P, ref) -> float:
    """Exact HV by recursive slicing on the last objective (fine for |front|<=~60, d<=5)."""
    P = [tuple(p) for p in P if all(x < r for x, r in zip(p, ref))]
    if not P:
        return 0.0
    d = len(ref)
    if d == 1:
        return ref[0] - min(p[0] for p in P)
    if d == 2:
        return hv2d(P, ref)
    P = pareto_front(P)
    P.sort(key=lambda p: p[-1])
    hv = 0.0
    for i, p in enumerate(P):
        upper = P[i + 1][-1] if i + 1 < len(P) else ref[-1]
        depth = upper - p[-1]
        if depth > 0:
            hv += depth * hypervolume([q[:-1] for q in P[:i + 1]], ref[:-1])
    return hv


def hv_exact(P, ref) -> float:
    """Exact HV in any dimension by exclusive contributions (WFG, While et al. 2012); hv2d at two objectives. Same value
    as hypervolume() but usable for the few hundred points per kernel of nsga2.seed.yaml Gate 4 (d <= 5)."""
    P = pareto_front([p for p in P if all(x < r for x, r in zip(p, ref))])
    return _wfg(P, tuple(ref))


def _wfg(F, ref) -> float:
    """F: mutually nondominated points inside the reference box."""
    if not F:
        return 0.0
    if len(ref) == 1:
        return ref[0] - min(p[0] for p in F)
    if len(ref) == 2:
        return hv2d(F, ref)
    F = sorted(F, key=lambda p: p[-1], reverse=True)       # worst last objective first: limited sets lose an objective
    return sum(_exclusive(p, F[i + 1:], ref) for i, p in enumerate(F))


def _exclusive(p, others, ref) -> float:
    box = math.prod(r - x for x, r in zip(p, ref))
    return box - _wfg(pareto_front([tuple(map(max, p, q)) for q in others]), ref) if others else box


def hv_gain(p, front, ref) -> float:
    """HV(front + p) - HV(front); 0 for a point outside the reference box or weakly dominated by the front."""
    if any(x >= r for x, r in zip(p, ref)) or any(all(a <= b for a, b in zip(q, p)) for q in front):
        return 0.0
    return _exclusive(tuple(p), [q for q in front if all(x < r for x, r in zip(q, ref))], tuple(ref))


def hvr(selected, oracle_points, ref) -> float:
    den = hypervolume(oracle_points, ref)
    return hypervolume(selected, ref) / den if den > 0 else float("nan")


def nauc(budgets, values) -> float:
    """log2-budget trapezoid, normalised to [0,1] (method plan §1.8)."""
    pairs = sorted(zip(budgets, values))
    if len(pairs) < 2:
        return pairs[0][1] if pairs else float("nan")
    tot = 0.0
    for (k0, v0), (k1, v1) in zip(pairs, pairs[1:]):
        tot += (v0 + v1) / 2 * (math.log2(k1) - math.log2(k0))
    return tot / (math.log2(pairs[-1][0]) - math.log2(pairs[0][0]))


def ref_point(points, margin: float = 1.1):
    d = len(points[0])
    return tuple(max(p[i] for p in points) * margin for i in range(d))


def knee_point(front):
    """point with max normalised distance to the line between the 2D extremes."""
    if len(front) <= 2:
        return front[0]
    f = sorted(front)
    (x0, y0), (x1, y1) = f[0][:2], f[-1][:2]
    den = math.hypot(x1 - x0, y1 - y0) or 1.0
    return max(f, key=lambda p: abs((y1 - y0) * p[0] - (x1 - x0) * p[1] + x1 * y0 - y1 * x0) / den)
