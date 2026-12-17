"""Reading/writing experiment files (jsonl/csv/markdown) without pandas."""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path


def read_jsonl(path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return out


def write_jsonl(path, rows, mode="w"):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, mode) as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def write_csv(path, rows, cols=None):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    rows = list(rows)
    cols = cols or (list(dict.fromkeys(k for r in rows for k in r if k != "raw")) if rows else [])
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: _fmt(r.get(k)) for k in cols})


def read_csv(path) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _fmt(v):
    if isinstance(v, float):
        return f"{v:.6g}"
    if isinstance(v, (list, tuple)):
        return " ".join(map(str, v))
    return v


def load_results(exp_dir, ok_only=False) -> list[dict]:
    """results.jsonl joined with jobs.jsonl metadata (group, meta.*). Last result per id wins."""
    exp = Path(exp_dir)
    jobs = {j["id"]: j for j in read_jsonl(exp / "jobs.jsonl")}
    res = {}
    for r in read_jsonl(exp / "results" / "results.jsonl"):
        res[r["id"]] = r
    out = []
    for rid, r in res.items():
        j = jobs.get(rid, {})
        row = dict(r)
        row["group"] = j.get("group", r.get("group", ""))
        for k, v in (j.get("meta") or {}).items():
            row.setdefault(k, v)
        if ok_only and row.get("status") != "ok":
            continue
        out.append(row)
    return out


def group_by(rows, *keys):
    g = defaultdict(list)
    for r in rows:
        g[tuple(r.get(k) for k in keys) if len(keys) > 1 else r.get(keys[0])].append(r)
    return g


def md_table(rows, cols, floatfmt="{:.3g}") -> str:
    if not rows:
        return "_(no rows)_\n"
    f = lambda v: floatfmt.format(v) if isinstance(v, float) else ("" if v is None else str(v))
    s = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    for r in rows:
        s += "| " + " | ".join(f(r.get(c)) for c in cols) + " |\n"
    return s


def objective(r, kind="5d", base=None):
    """5d = (lut, ff, dsp, bram, latency) [optionally /base]; 2d = (area, latency)."""
    if kind == "2d":
        v = (r["area"], r["latency"])
        b = (base["area"], base["latency"]) if base else (1, 1)
    else:
        v = (r["lut"], r["ff"], r["dsp"], r["bram"], r["latency"])
        b = (base["lut"], base["ff"], base["dsp"], base["bram"], base["latency"]) if base else (1,) * 5
    return tuple((x / y if y else (1.0 if x == 0 else x + 1.0)) for x, y in zip(v, b))
