"""Recover REPORT's `O2-expanded` 89-pass list from the server's order_results.json (structure-agnostic)."""
from __future__ import annotations

import json
from pathlib import Path


def longest_flag_list(obj, min_len=40):
    best = []

    def walk(x):
        nonlocal best
        if isinstance(x, list) and x and all(isinstance(s, str) and s.startswith("-") for s in x):
            if len(x) > len(best):
                best = list(x)
        elif isinstance(x, str) and x.count(" -") >= min_len:
            toks = x.split()
            if all(t.startswith("-") for t in toks) and len(toks) > len(best):
                best = toks
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(obj)
    return best if len(best) >= min_len else []


def load(path_json: str | None, path_txt: str | None = None) -> tuple[list[str], str]:
    if path_txt and Path(path_txt).exists():
        return Path(path_txt).read_text().split(), f"from {path_txt}"
    if path_json and Path(path_json).exists():
        lst = longest_flag_list(json.loads(Path(path_json).read_text()))
        if lst:
            return lst, f"longest flag list ({len(lst)}) in {path_json}"
    return [], "not found — pass --o2-list FILE (one line, space separated flags)"
