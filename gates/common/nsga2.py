"""Minimal NSGA-II over variable-length pass sequences (pure Python).

evaluate_batch(list_of_seqs) -> list of objective tuples (None = infeasible).
Operators: one-point crossover, mutation = replace / insert / delete / swap.
"""
from __future__ import annotations

import random


def _dom(a, b):
    return all(x <= y for x, y in zip(a, b)) and any(x < y for x, y in zip(a, b))


def nondominated_sort(objs):
    n = len(objs)
    S = [[] for _ in range(n)]
    cnt = [0] * n
    fronts = [[]]
    for p in range(n):
        for q in range(n):
            if p == q:
                continue
            if _dom(objs[p], objs[q]):
                S[p].append(q)
            elif _dom(objs[q], objs[p]):
                cnt[p] += 1
        if cnt[p] == 0:
            fronts[0].append(p)
    i = 0
    while fronts[i]:
        nxt = []
        for p in fronts[i]:
            for q in S[p]:
                cnt[q] -= 1
                if cnt[q] == 0:
                    nxt.append(q)
        i += 1
        fronts.append(nxt)
    return fronts[:-1]


def crowding(objs, front):
    d = {i: 0.0 for i in front}
    if len(front) <= 2:
        return {i: float("inf") for i in front}
    for m in range(len(objs[front[0]])):
        f = sorted(front, key=lambda i: objs[i][m])
        lo, hi = objs[f[0]][m], objs[f[-1]][m]
        d[f[0]] = d[f[-1]] = float("inf")
        if hi == lo:
            continue
        for a, b, c in zip(f, f[1:], f[2:]):
            d[b] += (objs[c][m] - objs[a][m]) / (hi - lo)
    return d


def run(alphabet, evaluate_batch, pop=16, gens=15, min_len=4, max_len=16, seed=0, init=None, log=print,
        bad=(1e9,)):
    r = random.Random(seed)
    P = [list(s) for s in (init or [])][:pop]
    while len(P) < pop:
        P.append([r.choice(alphabet) for _ in range(r.randint(min_len, max_len))])

    def ev(seqs):
        o = evaluate_batch(seqs)
        dim = next((len(x) for x in o if x is not None), len(bad))
        return [x if x is not None else tuple(bad[0] for _ in range(dim)) for x in o]

    O = ev(P)
    history = [(0, list(zip(P, O)))]
    for g in range(1, gens + 1):
        fr = nondominated_sort(O)
        rank = {i: k for k, f in enumerate(fr) for i in f}
        cd = {}
        for f in fr:
            cd.update(crowding(O, f))

        def tour():
            a, b = r.randrange(len(P)), r.randrange(len(P))
            return P[a] if (rank[a], -cd[a]) < (rank[b], -cd[b]) else P[b]

        kids = []
        while len(kids) < pop:
            x, y = tour(), tour()
            if r.random() < 0.9 and len(x) > 1 and len(y) > 1:
                cx, cy = r.randrange(1, len(x)), r.randrange(1, len(y))
                c = x[:cx] + y[cy:]
            else:
                c = list(x)
            op = r.random()
            if op < 0.3 and c:
                c[r.randrange(len(c))] = r.choice(alphabet)
            elif op < 0.5 and len(c) < max_len:
                c.insert(r.randrange(len(c) + 1), r.choice(alphabet))
            elif op < 0.7 and len(c) > min_len:
                del c[r.randrange(len(c))]
            elif len(c) > 1:
                i, j = r.randrange(len(c)), r.randrange(len(c))
                c[i], c[j] = c[j], c[i]
            kids.append(c[:max_len])
        KO = ev(kids)
        U, UO = P + kids, O + KO
        fr = nondominated_sort(UO)
        newP = []
        for f in fr:
            if len(newP) + len(f) <= pop:
                newP += f
            else:
                cdf = crowding(UO, f)
                newP += sorted(f, key=lambda i: -cdf[i])[:pop - len(newP)]
                break
        P, O = [U[i] for i in newP], [UO[i] for i in newP]
        history.append((g, list(zip(kids, KO))))
        log(f"gen {g}: front0={len(nondominated_sort(O)[0])}")
    return P, O, history
