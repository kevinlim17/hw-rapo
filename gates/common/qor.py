"""Turn normalised result rows into objective dictionaries for retrieval / HVR analysis."""
from __future__ import annotations

from .results_io import objective, read_csv


def build_obj(rows, kind="2d", order_key="order_id", base_id="BASE"):
    """obj[kernel][order_id] = objective tuple normalised to the kernel's BASE run (ok rows only)."""
    base = {r["kernel"]: r for r in rows if r.get(order_key) == base_id and r.get("status") == "ok"}
    obj = {}
    for r in rows:
        if r.get("status") != "ok" or r["kernel"] not in base:
            continue
        obj.setdefault(r["kernel"], {})[r[order_key]] = objective(r, kind, base[r["kernel"]])
    return obj


def load_features(path):
    rows = read_csv(path)
    cols = [c for c in rows[0] if c not in ("kernel", "family")] if rows else []
    return {r["kernel"]: [float(r[c]) for c in cols] for r in rows}, {r["kernel"]: r["family"] for r in rows}
