"""Zeller's ddmin, evaluated in parallel batches (one batch = all subsets/complements of a round).

test_batch(list_of_candidate_lists) -> list[bool]  (True = still fails/crashes)
"""
from __future__ import annotations


def ddmin(seq, test_batch, log=print, max_rounds=200):
    seq = list(seq)
    n = 2
    rounds = 0
    while len(seq) >= 2 and rounds < max_rounds:
        rounds += 1
        size = len(seq) // n
        chunks = [seq[i * size:(i + 1) * size] if i < n - 1 else seq[i * size:] for i in range(n)]
        comps = [[x for j, c in enumerate(chunks) if j != i for x in c] for i in range(n)]
        cands = chunks + comps
        res = test_batch(cands)
        log(f"round {rounds}: len={len(seq)} n={n} fails={sum(res)}/{len(res)}")
        hit = next((i for i, r in enumerate(res) if r), None)
        if hit is not None and hit < n:
            seq, n = chunks[hit], 2
        elif hit is not None:
            seq, n = comps[hit - n], max(n - 1, 2)
        elif n < len(seq):
            n = min(len(seq), 2 * n)
        else:
            break
    return seq, rounds


def one_minimal_check(seq, test_batch):
    """True if removing any single element makes the failure disappear."""
    cands = [seq[:i] + seq[i + 1:] for i in range(len(seq))]
    return not any(test_batch(cands)) if cands else True
