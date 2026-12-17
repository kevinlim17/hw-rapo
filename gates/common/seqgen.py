"""Deterministic sequence generators (seeded; identical across Python versions)."""
from __future__ import annotations

import hashlib
import itertools
import random


def rng(seed, *salt) -> random.Random:
    h = hashlib.sha256(("|".join(map(str, (seed,) + salt))).encode()).hexdigest()
    return random.Random(int(h[:16], 16))


def random_orders(alphabet, n, length, seed, salt="orders"):
    """n sequences of `length` drawn with replacement (interim E1 grammar)."""
    r = rng(seed, salt)
    return [[r.choice(alphabet) for _ in range(length)] for _ in range(n)]


def permutations_of(seq, n, seed, salt="perm", include_original=True):
    """n distinct permutations of the multiset `seq` (original first if requested)."""
    r = rng(seed, salt, " ".join(seq))
    seen, out = set(), []
    if include_original:
        seen.add(tuple(seq)); out.append(list(seq))
    tries = 0
    while len(out) < n and tries < 50 * n:
        p = list(seq); r.shuffle(p); tries += 1
        if tuple(p) not in seen:
            seen.add(tuple(p)); out.append(p)
    return out


def k_permutations(items, k):
    return [list(p) for p in itertools.permutations(items, k)]


def seq_key(kernel: str, passes, variant: str = "") -> str:
    return f"{kernel}|{variant}|{' '.join(passes)}"


def job_id(kernel: str, passes, variant: str = "") -> str:
    return hashlib.sha1(seq_key(kernel, passes, variant).encode()).hexdigest()[:12]
