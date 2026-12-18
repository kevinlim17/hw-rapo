"""Transfer evaluation exactly as fixed in results/transfer.seed.yaml (v1.4.0).

Shared by the three experiments (HLSyn internal, E3 templates, templates -> HLSyn). These rules
take precedence over common/retrieval.py, which keeps the older interim-report behaviour.

Data model
  obj[k][cid] : (area ratio, latency ratio) to kernel k's baseline; only runs that ended ok
  tried[k]    : every condition that was run on k, failures included
  pool        : candidate condition ids (never baseline / nohook)
Cache rules (Seed): (1) mean over the cluster's training kernels, a failed run counts as (1, 1),
Pareto-optimal means form the cache; (2) score = area ratio + latency ratio, ascending, taken from
the nearest training kernel ("nearest") or the cluster mean ("mean"); (3) ties: cluster-mean score,
then condition id; (4) fewer conditions than b: propose what is there.
HVR = HV(picks + baseline) / HV(denominator set + baseline); baseline is free and always included.
"""
from __future__ import annotations

from . import config
from .pareto import hv2d, pareto_idx
from .retrieval import _d2, kmeans, zscore
from .seqgen import rng

BUDGETS = (1, 2, 4)
K = 3
REF_FIXED = (1.1, 1.1)          # primary reference point
REF_MARGIN = 1.1                # secondary: worst value of the denominator set x 1.1
HEADROOM = 0.999                # baseline HVR above this: nothing left to gain
KMEANS_SEED = 1
BASE = (1.0, 1.0)
FEATURES = ("hw", "hw_nobw", "ir_opcode", "struct_lite")

HLSYN_FAMILIES = {
    "matmul": "gemm-blocked gemm-ncubed gemm-p 2mm 3mm", "matvec": "atax bicg mvt gemver gesummv",
    "stencil": "stencil-2d stencil-3d jacobi-1d jacobi-2d heat-3d seidel-2d fdtd-2d",
    "cov": "correlation covariance", "doitgen": "doitgen doitgen-red", "spmv": "spmv-crs spmv-ellpack",
    "syrk": "syrk syr2k", "trmm": "trmm trmm-opt", "adi": "adi", "aes": "aes", "md": "md", "nw": "nw",
    "symm-opt": "symm-opt"}
HLSYN_FAMILY = {f"hlsyn-{k}": f for f, ks in HLSYN_FAMILIES.items() for k in ks.split()}
# cross transfer: template families that compute the same thing as the target's family
CROSS_EXCLUDE = {"matmul": ("gemm",), "matvec": ("gemv",), "syrk": ("syrk",), "stencil": ("jacobi1d", "conv2d")}


def from_results(rows):
    """Normalised result rows (common/results_io.load_results) -> obj, tried, failures, dropped kernels.
    Condition id = order_id; BASE is the baseline. Kernels whose baseline failed are dropped (Seed)."""
    by, fails = {}, {}
    for r in rows:
        by.setdefault(r["kernel"], {})[r["order_id"]] = r
        if r["status"] != "ok":
            fails[r["status"]] = fails.get(r["status"], 0) + 1
    good = lambda r: r["status"] == "ok" and r.get("area") and r.get("latency")
    obj, tried, dropped = {}, {}, {}
    for k, rs in sorted(by.items()):
        b = rs.get("BASE")
        if not b or not good(b):
            dropped[k] = b["status"] if b else "missing"
            continue
        obj[k] = {c: (r["area"] / b["area"], r["latency"] / b["latency"]) for c, r in rs.items() if good(r)}
        tried[k] = set(rs)
    return obj, tried, fails, dropped


# ------------------------------------------------------------------ HVR
def hvr(picks, denom, ref) -> float:
    """picks, denom: objective tuples; the baseline is added to both."""
    return hv2d([*picks, BASE], ref) / hv2d([*denom, BASE], ref)


def ref_worst(denom) -> tuple:
    pts = [*denom, BASE]
    return tuple(max(p[i] for p in pts) * REF_MARGIN for i in range(2))


# ------------------------------------------------------------------ caches
def build_cache(members, pool, obj, distinct=False):
    """(condition id, mean objective) of the Pareto-optimal cluster means.
    distinct=True keeps one condition per identical mean (the Seed's supplementary table, not the main rule)."""
    pool = sorted(pool)
    mean = [tuple(sum(obj[m].get(c, BASE)[i] for m in members) / len(members) for i in range(2)) for c in pool]
    if distinct:
        seen = {}
        for c, p in zip(pool, mean):
            seen.setdefault(p, c)
        pool, mean = list(seen.values()), list(seen)
    return [(pool[i], mean[i]) for i in pareto_idx(mean)]


def rank_cache(cache, obj, nearest=None):
    """Condition ids in proposal order; nearest=None ranks by the cluster mean."""
    def key(e):
        c, m = e
        s = sum(obj[nearest].get(c, BASE)) if nearest else sum(m)
        return s, sum(m), c
    return [c for c, _ in sorted(cache, key=key)]


def rank_nsga(members, pool, obj, nearest=None, distinct=False):
    """nsga2.seed.yaml Gate 1: every candidate, in proposal order.
    First: the v1.4.0 first pick (Pareto-mean cache, old score). Rest: nondominated rank 0, 1, ... of the ranking
    points (nearest kernel's ratios, or the cluster mean), larger crowding first inside a rank, crowding taken over
    that rank without the already picked one; ties: old score key (score, mean score, id)."""
    from .nsga2 import crowding, nondominated_sort
    pool = sorted(pool)
    mean = {c: tuple(sum(obj[m].get(c, BASE)[i] for m in members) / len(members) for i in range(2)) for c in pool}
    if distinct:
        seen = {}
        for c in pool:
            seen.setdefault(mean[c], c)
        pool = sorted(seen.values())
    pt = {c: (obj[nearest].get(c, BASE) if nearest else mean[c]) for c in pool}
    key = lambda c: (sum(pt[c]), sum(mean[c]), c)
    first = rank_cache(build_cache(members, pool, obj, distinct), obj, nearest)[:1]
    rest = [c for c in pool if c not in first]
    objs = [pt[c] for c in rest]
    out = list(first)
    for fr in nondominated_sort(objs):
        d = crowding(objs, fr)
        out += [rest[i] for i in sorted(fr, key=lambda i: (-d[i], key(rest[i])))]
    return out


def cluster(F, train, target, k=K, seed=KMEANS_SEED):
    """k-means on the training kernels (z-scored on them); returns (clusters, index of the target's
    cluster, its members ordered by distance to the target)."""
    Xtr, Xte = zscore([F[x] for x in train], [F[target]])
    lab, cent = kmeans(Xtr, k, seed=seed)
    groups = [[i for i in range(len(train)) if lab[i] == j] for j in range(k)]
    c = min((j for j in range(k) if groups[j]), key=lambda j: (_d2(cent[j], Xte[0]), j))
    near = sorted(groups[c], key=lambda i: (_d2(Xtr[i], Xte[0]), train[i]))
    return [[train[i] for i in g] for g in groups], c, [train[i] for i in near]


def permute_features(F, seed, salt):
    """Control: the same vectors handed to other kernels."""
    ks = sorted(F)
    src = list(ks)
    rng(seed, "control", salt).shuffle(src)
    return {k: F[s] for k, s in zip(ks, src)}


# ------------------------------------------------------------------ one experiment
def proposals(targets, train_of, feats, obj, tried, pool, n_cluster=30, n_pick=200, n_control=30,
              seed=config.SEED, distinct=False, kmeans_seed=KMEANS_SEED, rule="v1.4.0"):
    """Ordered candidates (at most max(BUDGETS)) for every target and method. Uses no target result.
    rule="nsga": candidate order of nsga2.seed.yaml Gate 1 (rank_nsga) for every cache method; cache_size is then the
    number of candidates. Default: transfer.seed.yaml v1.4.0, unchanged."""
    assert rule in ("v1.4.0", "nsga")
    bmax = max(BUDGETS)
    perms = [permute_features(feats["hw"], seed, r) for r in range(n_control)]
    memo, rows = {}, []

    def cache(members, pl):
        key = tuple(members)
        if key not in memo:
            memo[key] = build_cache(key, pl, obj, distinct)
        return memo[key]

    def ranked(members, pl, nearest=None):
        """(proposal order, cache size)"""
        if rule == "nsga":
            r = rank_nsga(sorted(members), pl, obj, nearest, distinct)
            return r, len(r)
        ca = cache(sorted(members), pl)
        return rank_cache(ca, obj, nearest), len(ca)

    for t in targets:
        train = sorted(train_of(t))
        assert t not in train
        pl = [c for c in pool if all(c in tried[m] for m in train)]
        memo.clear()

        def add(method, rank, members, ranked, size, repeat=None, s=None, used=None, nearest=None):
            rows.append(dict(target=t, method=method, rank=rank, repeat=repeat, seed=s,
                             train=train if used is None else used, cluster=sorted(members), nearest=nearest, cache_size=size,
                             picks=ranked[:bmax]))

        add("baseline", None, [], [], 0, used=[])
        add("cache_global", "mean", train, *ranked(train, pl))
        hw = None
        for name, F, rep in ([(f"cache_{n}", feats[n], None) for n in FEATURES]
                             + [("control_shuffled_hw", P, r) for r, P in enumerate(perms)]):
            groups, c, near = cluster(F, train, t, seed=kmeans_seed)
            if name == "cache_hw":
                hw = ([len(x) for x in groups], c)
            s = None if rep is None else f"{seed}|control|{rep}"
            add(name, "nearest", near, *ranked(near, pl, near[0]), rep, s, nearest=near[0])
            add(name, "mean", near, *ranked(near, pl), rep, s)
        sizes, c = hw
        for r in range(n_cluster):
            ks = list(train)
            rng(seed, "random_cluster", t, r).shuffle(ks)
            lo = sum(sizes[:c])
            add("random_cluster", "mean", ks[lo:lo + sizes[c]], *ranked(ks[lo:lo + sizes[c]], pl), r,
                f"{seed}|random_cluster|{t}|{r}")
        for r in range(n_pick):
            add("random_pick", None, [], rng(seed, "random_pick", t, r).sample(sorted(pl), min(bmax, len(pl))), len(pl),
                r, f"{seed}|random_pick|{t}|{r}", used=[])
    return rows


def score(rows, obj, denom):
    """Add hvr / hvr_worst_ref per budget. denom[k]: condition ids of the denominator set (ok runs count)."""
    D = {k: [obj[k][c] for c in denom[k] if c in obj[k]] for k in denom}
    R = {k: ref_worst(D[k]) for k in D}
    for r in rows:
        t = r["target"]
        for name, ref in (("hvr", REF_FIXED), ("hvr_worst_ref", R[t])):
            r[name] = {str(b): hvr([obj[t][c] for c in r["picks"][:b] if c in obj[t]], D[t], ref) for b in BUDGETS}
    return rows


def headroom(obj, denom) -> dict:
    """kernel -> baseline HVR with the fixed reference point; > HEADROOM means no room to improve."""
    return {k: hvr([], [obj[k][c] for c in denom[k] if c in obj[k]], REF_FIXED) for k in denom}


def summarise(rows, fam, base_hvr):
    """Family means, then their mean, per repeat; repeats are reduced to mean / min / max."""
    mean = lambda v: sum(v) / len(v)
    room = {k for k, v in base_hvr.items() if v <= HEADROOM}
    cell = {}
    for r in rows:
        for met in ("hvr", "hvr_worst_ref"):
            for b, v in r[met].items():
                cell.setdefault((r["method"], r["rank"], met, int(b)), {}).setdefault(r["repeat"], {})[r["target"]] = v
    out = []
    for (m, rk, met, b), reps in cell.items():
        per = {"all": [], "room": []}
        fams = {}
        for rep in reps.values():
            for scope in per:
                g = {}
                for k, v in rep.items():
                    if scope == "all" or k in room:
                        g.setdefault(fam[k], []).append(v)
                fm = {f: mean(v) for f, v in g.items()}
                per[scope].append(mean(list(fm.values())) if fm else None)
                for f, v in fm.items():
                    fams.setdefault((scope, f), []).append(v)
        red = lambda v: {"mean": mean(v), "min": min(v), "max": max(v)} if v and v[0] is not None else None
        out.append(dict(method=m, rank=rk, metric=met, b=b, repeats=len(reps), overall=red(per["all"]),
                        overall_room=red(per["room"]),
                        family={f: red(v) for (s, f), v in sorted(fams.items()) if s == "all"},
                        family_room={f: red(v) for (s, f), v in sorted(fams.items()) if s == "room"}))
    return out
