"""G-motif — REPORT §7 #1 (length-3 permutations of 6 effective passes) and #3 (solo/pair on 6 more kernels).

--part a   : 6P3 = 120 triples (+ baseline, 6 solos, 30 ordered pairs for additivity) on adpcm, dfadd
--all-kernels : part a on all 8 kernels
--part b   : solo (53 passes from solo_results.json, else Σ_cand+P) x {plain, -sroa prefix} + 110 ordered
             pairs of the 11-pass set on the 6 kernels not yet covered
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, passes as P
from common.expkit import write_jobs
from common.phaseorder_adapter import make_job
from common.seqgen import k_permutations


def solo_passes(path: Path) -> tuple[list[str], str]:
    try:
        d = json.loads(path.read_text())
    except Exception:
        return P.SIGMA_CAND + P.PROBE_EXCLUDED["P"], f"fallback Σ_cand+P ({path} unreadable)"
    found = set()

    def walk(x):
        if isinstance(x, list) and x and all(isinstance(s, str) for s in x):
            fl = [s for s in x if s.startswith("-")]
            if 1 <= len(fl) <= 2 and len(fl) == len(x):
                found.add(fl[-1].lstrip("-"))
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(d)
    return (sorted(found), f"{len(found)} passes parsed from {path}") if len(found) >= 10 else \
        (P.SIGMA_CAND + P.PROBE_EXCLUDED["P"], f"fallback Σ_cand+P (parsed only {len(found)})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", default="a", choices=["a", "b", "all"])
    ap.add_argument("--all-kernels", action="store_true")
    ap.add_argument("--solo-from", default=str(config.VITIS_RESULTS / "solo_results.json"))
    a = ap.parse_args()
    jobs, info = [], {}
    if a.part in ("a", "all"):
        ks = config.BENCH_KERNELS if a.all_kernels else config.CONTROL_KERNELS
        for k in ks:
            jobs.append(make_job(k, [], group="m_base", part="a", seq_len=0))
            for p in P.MOTIF6:
                jobs.append(make_job(k, [P.flag(p)], group="m_solo", part="a", seq_len=1))
            for s in k_permutations(P.MOTIF6, 2):
                jobs.append(make_job(k, P.flags(s), group="m_pair", part="a", seq_len=2))
            for s in k_permutations(P.MOTIF6, 3):
                jobs.append(make_job(k, P.flags(s), group="m_triple", part="a", seq_len=3,
                                     set_id="+".join(sorted(s))))
        info["part_a_kernels"] = ks
    if a.part in ("b", "all"):
        sp, src = solo_passes(Path(a.solo_from))
        info["solo_source"] = src
        rest = [k for k in config.BENCH_KERNELS if k not in config.CONTROL_KERNELS]
        for k in rest:
            jobs.append(make_job(k, [], group="b_base", part="b"))
            jobs.append(make_job(k, ["-sroa"], group="b_base_sroa", part="b"))
            for p in sp:
                jobs.append(make_job(k, [P.flag(p)], group="b_solo", part="b", pass_name=p, prefix=""))
                if p != "sroa":
                    jobs.append(make_job(k, ["-sroa", P.flag(p)], group="b_solo", part="b", pass_name=p, prefix="sroa"))
            for x, y in k_permutations(P.PAIR11, 2):
                jobs.append(make_job(k, [P.flag(x), P.flag(y)], group="b_pair", part="b", a=x, b=y,
                                     pair_id="+".join(sorted((x, y)))))
        info["part_b_kernels"] = rest
    write_jobs(HERE, jobs, dict(info, note=f"part={a.part}"))


if __name__ == "__main__":
    main()
