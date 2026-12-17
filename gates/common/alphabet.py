"""Resolve the pass alphabet an experiment should use (G0 output if present, else documented fallback)."""
from __future__ import annotations

import json
from pathlib import Path

from . import config, passes as P

DEFAULT_G0 = config.PKG_ROOT / "experiments" / "g0_e0a_injection" / "results" / "alphabet.json"


def load(path: str | Path | None = None) -> tuple[list[str], str]:
    p = Path(path) if path else DEFAULT_G0
    if p.exists():
        a = json.loads(p.read_text())["sigma_final"]
        if a:
            return a, f"G0 Σ_final ({len(a)}) from {p}"
    return list(P.TIER_A), "fallback: Tier A (20) — G0 alphabet.json 없음. G0 후 --regen 권장"
