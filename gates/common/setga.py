"""Set-genome NSGA-II for nsga2.seed.yaml (v1.1.0) Gates 2-4.

Genome   : 0/1 tuple over G0 Σ_final (36 passes, g0_e0a_injection/results/alphabet.json "sigma_final") plus -instcombine
           (37 bits; nsga2.seed.yaml v1.1.0 — G0 left it out after one csynth failure on sha). Never empty.
Phenotype: the chosen passes ordered by their first position in the LLVM 7 -O2 expanded list (common/o2list.py);
           passes missing from that list follow in Σ_final order. Then the order rules are enforced (repair()).
Ranking  : constrained-domination. Failed individuals (objective None) form one front after every front of successful
           ones and are equal among themselves (crowding 0). Successful ones: nondominated_sort and crowding of
           common/nsga2.py (reused, not changed).
Every probability and bound is fixed in OPS and written to the result JSON by the experiment.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import config
from .nsga2 import crowding, nondominated_sort

ALPHABET_JSON = config.PKG_ROOT / "experiments" / "g0_e0a_injection" / "results" / "alphabet.json"
# (a, b): a must come before b whenever both are selected (nsga2.seed.yaml Gate 2)
ORDER_RULES = (("-jump-threading", "-simplifycfg"), ("-jump-threading", "-instcombine"))

EXTRA = ["-instcombine"]                  # added to Σ_final for Gates 2-4 (Seed v1.1.0)
N_BITS = 37
OPS = dict(
    pop=20, gens=10,                         # 10 generations including the initial one -> 200 evaluations
    init_size=(1, 12),                       # |set| uniform on 1..12, then that many distinct passes uniformly
    tournament="binary; lower (rank, -crowding) wins, exact tie -> fair coin",
    crossover="uniform", p_crossover=1.0, p_swap=0.5, children_per_pair=1,
    mutation="bit-flip", p_mutation=1.0 / N_BITS,
    max_remutate=50,                         # a child that is empty or already evaluated is mutated again, at most this often
    fallback_tries=1000,                     # then fresh draws from the initial distribution, at most this often
    survival="(mu+lambda): parents+children by rank, then crowding descending, ties by index (parents first)",
    failures="constrained-domination: one front after all successful fronts, crowding 0, equal among themselves",
)


def load_sigma(path: Path = ALPHABET_JSON) -> list[str]:
    s = json.loads(Path(path).read_text())["sigma_final"]
    s = [p if p.startswith("-") else "-" + p for p in s]
    assert not set(EXTRA) & set(s), "Σ_final already holds an extra pass"
    return s + EXTRA


def canonical(passes, sigma: list[str], o2: list[str]) -> list[str]:
    """Passes (a set) in the -O2 order: first position in o2, then the ones missing from o2 in sigma order."""
    first = {}
    for i, p in enumerate(o2):
        first.setdefault(p, i)
    key = lambda p: (0, first[p]) if p in first else (1, sigma.index(p))
    return sorted(set(passes), key=key)


def repair(seq: list[str]) -> tuple[list[str], bool]:
    """Enforce ORDER_RULES. A pass that must come first ('-jump-threading') and sits after any pass it must precede
    is moved to just before the earliest of those passes; everything else keeps its order. Returns (seq, moved)."""
    seq = list(seq)
    moved = False
    for a in dict.fromkeys(a for a, _ in ORDER_RULES):
        if a not in seq:
            continue
        after = [seq.index(b) for x, b in ORDER_RULES if x == a and b in seq]
        if after and min(after) < seq.index(a):
            seq.remove(a)
            seq.insert(min(after), a)
            moved = True
    return seq, moved


def satisfies_rules(seq) -> bool:
    return all(not (a in seq and b in seq) or seq.index(a) < seq.index(b) for a, b in ORDER_RULES)


class Space:
    """Genome <-> pass list."""

    def __init__(self, sigma: list[str], o2: list[str]):
        assert len(sigma) == len(set(sigma)), "duplicate pass in sigma"
        self.sigma, self.o2 = list(sigma), list(o2)
        self.n = len(sigma)

    def passes(self, g) -> list[str]:
        assert len(g) == self.n and any(g), "empty set is not allowed"
        return repair(canonical([p for p, b in zip(self.sigma, g) if b], self.sigma, self.o2))[0]

    def repaired(self, g) -> bool:
        return repair(canonical([p for p, b in zip(self.sigma, g) if b], self.sigma, self.o2))[1]

    def genome(self, passes) -> tuple:
        s = set(passes)
        assert s <= set(self.sigma), s - set(self.sigma)
        return tuple(int(p in s) for p in self.sigma)


def bits_str(g) -> str:
    return "".join(map(str, g))


# ------------------------------------------------------------------ ranking
def rank_crowd(objs):
    """Constrained-domination ranking. objs: objective tuples, None = failed. Returns (rank, crowd, fronts)."""
    ok = [i for i, o in enumerate(objs) if o is not None]
    fronts = [[ok[j] for j in f] for f in nondominated_sort([objs[i] for i in ok])] if ok else []
    bad = [i for i, o in enumerate(objs) if o is None]
    rank, crowd = {}, {}
    for k, f in enumerate(fronts):
        crowd.update(crowding(objs, f))
        for i in f:
            rank[i] = k
    if bad:
        for i in bad:
            rank[i], crowd[i] = len(fronts), 0.0
        fronts.append(bad)
    return rank, crowd, fronts


def better(i, j, rank, crowd) -> int:
    """-1: i better, 1: j better, 0: equal (crowded comparison)."""
    a, b = (rank[i], -crowd[i]), (rank[j], -crowd[j])
    return -1 if a < b else 1 if b < a else 0


# ------------------------------------------------------------------ the algorithm (ask/tell, one kernel)
class SetGA:
    """One kernel's search. The caller evaluates every genome it is given (batched across kernels) and passes the
    objectives back. `seen` holds every genome this search has evaluated, so a repeated set is reused, not re-run."""

    def __init__(self, n_bits: int, rng, ops: dict = OPS):
        self.n, self.r, self.ops = n_bits, rng, dict(ops)
        self.seen: set = set()

    # -- initial distribution (also the random control's)
    def draw(self) -> tuple:
        lo, hi = self.ops["init_size"]
        k = self.r.randint(lo, min(hi, self.n))
        on = set(self.r.sample(range(self.n), k))
        return tuple(int(i in on) for i in range(self.n))

    def draw_distinct(self, m: int, exclude: set) -> tuple[list, int]:
        """m genomes from the initial distribution that are not in `exclude` and not repeated. Returns (genomes, rejected)."""
        out, rej, taken = [], 0, set(exclude)
        while len(out) < m:
            g = self.draw()
            if g in taken:
                rej += 1
                assert rej < 10 ** 6, "set space exhausted"
                continue
            taken.add(g)
            out.append(g)
        return out, rej

    def initial(self) -> tuple[list, dict]:
        P, rej = self.draw_distinct(self.ops["pop"], self.seen)
        return P, dict(init_rejected=rej)

    # -- variation
    def mutate(self, g) -> tuple:
        pm = self.ops["p_mutation"]
        return tuple(1 - b if self.r.random() < pm else b for b in g)

    def crossover(self, x, y) -> tuple:
        if self.r.random() >= self.ops["p_crossover"]:
            return tuple(x)
        return tuple(b if self.r.random() < self.ops["p_swap"] else a for a, b in zip(x, y))

    def tournament(self, rank, crowd, n) -> int:
        a, b = self.r.randrange(n), self.r.randrange(n)
        c = better(a, b, rank, crowd)
        return a if c < 0 else b if c > 0 else (a if self.r.random() < 0.5 else b)

    def offspring(self, P: list, O: list) -> tuple[list, dict]:
        """pop children. A child that is empty or already evaluated (by this search, or earlier in this batch) is
        mutated again (max_remutate), then replaced by fresh draws (fallback_tries); if still a repeat it is kept and
        its stored measurement is reused (no new evaluation)."""
        rank, crowd, _ = rank_crowd(O)
        kids, st = [], dict(remutations=0, fallbacks=0, dup_kept=0, empty_kept=0)
        batch = set()
        bad = lambda g: not any(g) or g in self.seen or g in batch
        while len(kids) < self.ops["pop"]:
            x, y = P[self.tournament(rank, crowd, len(P))], P[self.tournament(rank, crowd, len(P))]
            c = self.mutate(self.crossover(x, y))
            t = 0
            while bad(c) and t < self.ops["max_remutate"]:
                c = self.mutate(c)
                t += 1
            st["remutations"] += t
            if bad(c):
                for _ in range(self.ops["fallback_tries"]):
                    st["fallbacks"] += 1
                    c = self.draw()
                    if not bad(c):
                        break
            if not any(c):                       # cannot happen with init_size >= 1; kept for safety
                st["empty_kept"] += 1
                c = self.draw()
            if c in self.seen or c in batch:
                st["dup_kept"] += 1
            batch.add(c)
            kids.append(c)
        return kids, st

    def survive(self, P, O, K, KO) -> tuple[list, list]:
        U, UO = list(P) + list(K), list(O) + list(KO)
        _, crowd, fronts = rank_crowd(UO)
        keep = []
        for f in fronts:
            if len(keep) + len(f) <= self.ops["pop"]:
                keep += sorted(f)
            else:
                keep += sorted(f, key=lambda i: (-crowd[i], i))[:self.ops["pop"] - len(keep)]
                break
        return [U[i] for i in keep], [UO[i] for i in keep]
