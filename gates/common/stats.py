"""Small statistics toolkit (pure Python): ranks, Spearman, Kendall, bootstrap, sign-flip, Holm."""
from __future__ import annotations

import itertools
import math
import random
import statistics


def rankdata(x):
    idx = sorted(range(len(x)), key=lambda i: x[i])
    r = [0.0] * len(x)
    i = 0
    while i < len(x):
        j = i
        while j + 1 < len(x) and x[idx[j + 1]] == x[idx[i]]:
            j += 1
        for k in range(i, j + 1):
            r[idx[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def pearson(x, y):
    n = len(x)
    if n < 2:
        return float("nan")
    mx, my = sum(x) / n, sum(y) / n
    sx = math.sqrt(sum((a - mx) ** 2 for a in x))
    sy = math.sqrt(sum((b - my) ** 2 for b in y))
    if sx == 0 or sy == 0:
        return float("nan")
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy)


def spearman(x, y):
    return pearson(rankdata(x), rankdata(y))


def kendall_tau_b(x, y):
    nc = nd = tx = ty = 0
    for i, j in itertools.combinations(range(len(x)), 2):
        dx, dy = x[i] - x[j], y[i] - y[j]
        if dx == 0 and dy == 0:
            continue
        if dx == 0:
            tx += 1
        elif dy == 0:
            ty += 1
        elif dx * dy > 0:
            nc += 1
        else:
            nd += 1
    den = math.sqrt((nc + nd + tx) * (nc + nd + ty))
    return (nc - nd) / den if den else float("nan")


def rel_range(v):
    v = [a for a in v if a is not None]
    if not v:
        return float("nan")
    med = statistics.median(v)
    return (max(v) - min(v)) / med if med else float("nan")


def n_unique(rows, keys):
    return len({tuple(r.get(k) for k in keys) for r in rows})


def bootstrap_ci(v, stat=statistics.mean, n=5000, alpha=0.05, seed=0):
    if not v:
        return (float("nan"), float("nan"))
    r = random.Random(seed)
    bs = sorted(stat([r.choice(v) for _ in v]) for _ in range(n))
    return bs[int(alpha / 2 * n)], bs[int((1 - alpha / 2) * n) - 1]


def signflip_test(d, alternative="greater", n_mc=20000, seed=0):
    """paired sign-flip randomisation test on differences d; exact for n<=16."""
    d = [x for x in d if x == x]
    n = len(d)
    if n == 0:
        return float("nan")
    obs = sum(d) / n
    if n <= 16:
        stats_ = [sum(s * x for s, x in zip(signs, d)) / n for signs in itertools.product((1, -1), repeat=n)]
    else:
        r = random.Random(seed)
        stats_ = [sum(r.choice((1, -1)) * x for x in d) / n for _ in range(n_mc)]
    if alternative == "greater":
        return sum(s >= obs - 1e-12 for s in stats_) / len(stats_)
    if alternative == "less":
        return sum(s <= obs + 1e-12 for s in stats_) / len(stats_)
    return sum(abs(s) >= abs(obs) - 1e-12 for s in stats_) / len(stats_)


def holm(pvals: dict) -> dict:
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m, out, run = len(items), {}, 0.0
    for i, (k, p) in enumerate(items):
        run = max(run, min(1.0, (m - i) * p))
        out[k] = run
    return out


def eta_squared(groups):
    """share of variance between groups (selection) vs total; groups = list of lists."""
    allv = [x for g in groups for x in g]
    if len(allv) < 2:
        return float("nan")
    m = sum(allv) / len(allv)
    sst = sum((x - m) ** 2 for x in allv)
    ssb = sum(len(g) * ((sum(g) / len(g)) - m) ** 2 for g in groups if g)
    return ssb / sst if sst else float("nan")


def median(v):
    v = [a for a in v if a == a]
    return statistics.median(v) if v else float("nan")
