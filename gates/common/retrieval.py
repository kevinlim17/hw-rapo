"""Cluster-cache retrieval (pure-Python port of phaseord-minexp/phaseord/e2_retrieval.py).

obj[k][o]  : objective vector (minimise) of order id `o` on kernel `k`, normalised to baseline
feats[k]   : label-free feature vector of kernel k (same column order for all kernels)
fam[k]     : provenance family (unit of hold-out)
Cache modes
  ordered : cluster cache stores ordered sequences (RAPO/HW-RAPO)
  set     : cache stores only the pass multiset; at deployment an order must be re-drawn
            (interim §6.1 / §7 Q4 ablation). The caller supplies `set_eval(k, o, b)` that
            returns the objective of the re-drawn permutation(s) on the target.
"""
from __future__ import annotations

import random

from .pareto import hypervolume, pareto_idx, ref_point


def zscore(train, test):
    d = len(train[0])
    mu = [sum(r[i] for r in train) / len(train) for i in range(d)]
    sd = [(sum((r[i] - mu[i]) ** 2 for r in train) / len(train)) ** 0.5 for i in range(d)]
    sd = [s if s > 1e-9 else 1.0 for s in sd]
    f = lambda r: [(r[i] - mu[i]) / sd[i] for i in range(d)]
    return [f(r) for r in train], [f(r) for r in test]


def _d2(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b))


def kmeans(X, k, seed=1, restarts=10, iters=50):
    r = random.Random(seed)
    best = None
    for _ in range(restarts):
        cent = [list(X[r.randrange(len(X))])]
        for _ in range(1, k):
            d2 = [min(_d2(x, c) for c in cent) for x in X]
            tot = sum(d2)
            if tot <= 0:
                cent.append(list(X[r.randrange(len(X))])); continue
            u, acc = r.random() * tot, 0.0
            for x, w in zip(X, d2):
                acc += w
                if acc >= u:
                    cent.append(list(x)); break
        lab = [0] * len(X)
        for _ in range(iters):
            lab = [min(range(k), key=lambda j: _d2(x, cent[j])) for x in X]
            new = []
            for j in range(k):
                mem = [X[i] for i in range(len(X)) if lab[i] == j]
                new.append([sum(c) / len(mem) for c in zip(*mem)] if mem else cent[j])
            if new == cent:
                break
            cent = new
        sse = sum(_d2(X[i], cent[lab[i]]) for i in range(len(X)))
        if best is None or sse < best[0]:
            best = (sse, lab, cent)
    return best[1], best[2]


def medoid(names, feats):
    """family oracle target p*_f = argmin sum of feature distances (method plan §1.8)."""
    return min(names, key=lambda p: sum(_d2(feats[p], feats[q]) ** 0.5 for q in names))


def cluster_cache(members, orders, obj, M=None):
    ords = [o for o in orders if all(o in obj[m] for m in members)]
    if not ords:
        return []
    mean = [[sum(obj[m][o][i] for m in members) / len(members) for i in range(len(obj[members[0]][ords[0]]))]
            for o in ords]
    front = [ords[i] for i in pareto_idx(mean)]
    if M:
        front = front[:M]
    return front


def lofo(kernels, fam, feats, obj, orders, budgets=(1, 2, 4), ks=(1, 3), feature_sets=None,
         n_rand_cluster=30, n_rand_pick=200, seed=7, baselines=None, set_eval=None):
    """leave-one-family-out evaluation -> list of row dicts (method, k, b, family, kernel, hvr).

    feature_sets: {"hw": feats_hw, "ir": feats_ir, ...} (each kernel -> vector)
    baselines   : {"default": ["BASE"], "O_levels": ["O1","O2","O3"]} order ids to evaluate as fixed picks
    set_eval    : optional f(kernel, order_id) -> list of objectives of the multiset re-drawn in other orders
                  (one per draw); HVR is averaged over draws
    """
    feature_sets = feature_sets or {"hw": feats}
    rng = random.Random(seed)
    fams = sorted(set(fam[k] for k in kernels))
    rows = []

    def ref(k):
        pts = list(obj[k].values())
        return ref_point(pts + [tuple(1.0 for _ in pts[0])])

    def value(k, picks_pts):
        den = hypervolume(list(obj[k].values()), ref(k))
        return hypervolume(picks_pts, ref(k)) / den if den > 0 else float("nan")

    def pts(k, ords):
        return [obj[k][o] for o in ords if o in obj[k]]

    for f in fams:
        test = [k for k in kernels if fam[k] == f]
        train = [k for k in kernels if fam[k] != f]
        for t in test:
            for b in budgets:
                rv = [value(t, pts(t, rng.sample(orders, min(b, len(orders))))) for _ in range(n_rand_pick)]
                rows.append(dict(method="random_pick", k=0, b=b, family=f, kernel=t, hvr=sum(rv) / len(rv)))
                for name, ids in (baselines or {}).items():
                    rows.append(dict(method=name, k=0, b=b, family=f, kernel=t, hvr=value(t, pts(t, ids[:b]))))
            for k in ks:
                for fname, F in feature_sets.items():
                    Xtr, Xte = zscore([F[x] for x in train], [F[t]])
                    if k == 1:
                        lab, cent = [0] * len(train), [[sum(c) / len(Xtr) for c in zip(*Xtr)]]
                    else:
                        lab, cent = kmeans(Xtr, k)
                    c = min(range(len(cent)), key=lambda j: _d2(cent[j], Xte[0]))
                    mi = [i for i in range(len(train)) if lab[i] == c]
                    members = [train[i] for i in mi]
                    cache = cluster_cache(members, orders, obj)
                    nn = members[min(range(len(mi)), key=lambda q: _d2(Xtr[mi[q]], Xte[0]))]
                    ranked = sorted(cache, key=lambda o: sum(obj[nn][o]))
                    for b in budgets:
                        rows.append(dict(method=f"cache_{fname}", k=k, b=b, family=f, kernel=t,
                                         hvr=value(t, pts(t, ranked[:b])), cache_size=len(cache),
                                         picks=" ".join(ranked[:b])))
                        if set_eval is not None and fname == "hw":
                            draws = [set_eval(t, o) or [] for o in ranked[:b]]
                            R = max((len(d) for d in draws), default=0)
                            vals = [value(t, [d[r] for d in draws if len(d) > r]) for r in range(R)]
                            vals = [x for x in vals if x == x]
                            rows.append(dict(method="cache_hw_setonly", k=k, b=b, family=f, kernel=t,
                                             hvr=sum(vals) / len(vals) if vals else float("nan"), draws=R))
                if k >= 2:
                    acc = {b: [] for b in budgets}
                    for _ in range(n_rand_cluster):
                        lab = [i % k for i in range(len(train))]
                        rng.shuffle(lab)
                        c = rng.randrange(k)
                        members = [train[i] for i in range(len(train)) if lab[i] == c]
                        cache = cluster_cache(members, orders, obj)
                        rng.shuffle(cache)
                        for b in budgets:
                            acc[b].append(value(t, pts(t, cache[:b])))
                    for b in budgets:
                        rows.append(dict(method="cache_random", k=k, b=b, family=f, kernel=t,
                                         hvr=sum(acc[b]) / len(acc[b])))
    return rows


def candidates_for_targets(kernels, fam, feature_sets, obj, orders, k=3, bmax=4):
    """label-free: which (target, order) pairs any cache would propose (for set-only phase 2)."""
    out = set()
    for f in sorted(set(fam.values())):
        test = [x for x in kernels if fam[x] == f]
        train = [x for x in kernels if fam[x] != f]
        for t in test:
            for F in feature_sets.values():
                Xtr, Xte = zscore([F[x] for x in train], [F[t]])
                lab, cent = kmeans(Xtr, k) if k > 1 else ([0] * len(train), [[0.0] * len(Xtr[0])])
                c = min(range(len(cent)), key=lambda j: _d2(cent[j], Xte[0]))
                mi = [i for i in range(len(train)) if lab[i] == c]
                members = [train[i] for i in mi]
                nn = members[min(range(len(mi)), key=lambda q: _d2(Xtr[mi[q]], Xte[0]))]
                for o in sorted(cluster_cache(members, orders, obj), key=lambda o: sum(obj[nn][o]))[:bmax]:
                    out.add((t, o))
    return sorted(out)
