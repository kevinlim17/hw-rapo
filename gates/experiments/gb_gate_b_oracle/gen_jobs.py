"""Gate B — step 1: BASE run of each family's medoid target (label-free medoid on HW features)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import features as F, hls_kernels, irsrc
from common.expkit import write_jobs
from common.phaseorder_adapter import make_job
from common.retrieval import medoid, zscore


def targets() -> dict:
    fam = {k["kernel"]: k["family"] for k in hls_kernels.all_kernels()}
    work = HERE / "results" / "ir_o0"
    raw = {}
    for k in fam:
        t = irsrc.o0_ir(k, work)
        if t:
            raw[k] = F.hw_features(t)
    if not raw:     # no clang available: deterministic fallback = size M, wider dtype variant
        return {f: max(k for k in fam if fam[k] == f) for f in sorted(set(fam.values()))}
    cols, M = F.align(raw)
    names = sorted(M)
    Z, _ = zscore([M[n] for n in names], [M[names[0]]])
    Zd = dict(zip(names, Z))
    return {f: medoid([k for k in names if fam[k] == f], Zd) for f in sorted(set(fam.values()))}


def main():
    t = targets()
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "targets.json").write_text(json.dumps(t, indent=1))
    jobs = [make_job(k, [], group="base", family=f, backend="direct") for f, k in t.items()]
    write_jobs(HERE, jobs, {"note": "family medoid targets (QoR not used)", "targets": t})


if __name__ == "__main__":
    main()
