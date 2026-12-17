"""Helpers every experiment script uses (path setup, job writing, verdict tables)."""
from __future__ import annotations

import json
import time
from pathlib import Path

from .results_io import write_jsonl

PREREG_NOTE = ("사전 등록 기준은 결과를 보기 전에 README에 고정했다. 5%·결과 3개 기준은 중간보고서에서 "
               "가져온 임의값이며, G-noise(g3_noise_floor) 결과가 있으면 그 잡음 하한으로 대체한다.")


def write_jobs(exp_dir: Path, jobs: list[dict], info: dict) -> None:
    seen, uniq = set(), []
    for j in jobs:
        if j["id"] not in seen:
            seen.add(j["id"]); uniq.append(j)
    write_jsonl(Path(exp_dir) / "jobs.jsonl", uniq)
    info = dict(info, n_jobs=len(uniq), n_dup_removed=len(jobs) - len(uniq),
                generated=time.strftime("%Y-%m-%d %H:%M:%S"))
    (Path(exp_dir) / "jobs.info.json").write_text(json.dumps(info, indent=1, ensure_ascii=False))
    print(f"wrote {len(uniq)} jobs -> {Path(exp_dir) / 'jobs.jsonl'}  ({info.get('note', '')})")


def noise_threshold(default_rel: float = 0.05, noise_summary: Path | None = None) -> tuple[float, str]:
    """Relative-range threshold τ: G-noise output if present, else the arbitrary 5%."""
    if noise_summary and Path(noise_summary).exists():
        d = json.loads(Path(noise_summary).read_text())
        tau = d.get("tau_rel")
        if tau is not None:
            return max(float(tau), 1e-9), f"G-noise τ={tau:.4g} (from {noise_summary})"
    return default_rel, f"임의 기준 τ={default_rel:.0%} (G-noise 결과 없음)"


def verdict_md(title: str, rows: list[tuple[str, str, str]]) -> str:
    s = f"## {title}\n\n| 기준 | 관측 | 판정 |\n|---|---|---|\n"
    for c, o, v in rows:
        s += f"| {c} | {o} | **{v}** |\n"
    return s + "\n"
