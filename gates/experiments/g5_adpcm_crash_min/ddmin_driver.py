"""G-crash — step 2/3: parallel ddmin to a 1-minimal crashing subsequence, then a permutation check."""
import argparse
import itertools
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.ddmin import ddmin, one_minimal_check
from common.phaseorder_adapter import make_job
from common.results_io import read_jsonl, write_jsonl
from common.runner import Logger, run_jobs
from common.seqgen import permutations_of


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--backend", default="phaseorder")
    ap.add_argument("--kernel", default="adpcm")
    ap.add_argument("--fail-status", default="crash,csynth_fail")
    a = ap.parse_args()
    fail = set(a.fail_status.split(","))
    log = Logger(HERE / "logs" / "ddmin.log")
    full = (HERE / "o2_expanded.txt").read_text().split()
    res_file = HERE / "results" / "results.jsonl"
    cache = {(r["kernel"], r["passes"]): r["status"] for r in read_jsonl(res_file)}

    def test_batch(cands, step="ddmin"):
        jobs = [make_job(a.kernel, c, group=step, step=step, n=len(c)) for c in cands]
        todo = [j for j in jobs if (a.kernel, " ".join(j["passes"])) not in cache]
        uniq = list({j["id"]: j for j in todo}.values())
        if uniq:
            write_jsonl(HERE / "jobs.jsonl", uniq, mode="a")
            for r in run_jobs(HERE, uniq, a.workers, a.backend, 10 ** 6, log):
                cache[(r["kernel"], r["passes"])] = r["status"]
        missing = [c for c in cands if (a.kernel, " ".join(c)) not in cache]
        if missing:
            sys.exit(f"{len(missing)} candidates without result (disk floor / backend stop) — rerun to resume")
        return [cache.get((a.kernel, " ".join(c))) in fail for c in cands]

    rep = [s for (k, p), s in cache.items() if k == a.kernel and p == " ".join(full)]
    log(f"full-list statuses so far: {rep}")
    if not test_batch([full], "repro_full")[0]:
        log("full list does not fail -> nothing to minimise"); return
    minimal, rounds = ddmin(full, test_batch, log)
    one_min = one_minimal_check(minimal, test_batch)
    perms = list(itertools.permutations(minimal)) if len(minimal) <= 5 else permutations_of(minimal, 20, 0, "crash")
    pres = test_batch([list(p) for p in perms], "perm")
    # cache-bypassing repeat of the minimal list (determinism of the crash)
    rj = [make_job(a.kernel, minimal, group="min_repeat", variant=f"rep{i}", no_cache=True, step="min_repeat") for i in range(3)]
    write_jsonl(HERE / "jobs.jsonl", rj, mode="a")
    rr = run_jobs(HERE, rj, a.workers, a.backend, 10 ** 6, log)
    out = {"kernel": a.kernel, "full_len": len(full), "minimal": minimal, "rounds": rounds,
           "one_minimal": one_min, "n_evaluations": len(cache),
           "perm_fail": sum(pres), "perm_total": len(pres),
           "min_repeat_statuses": [r["status"] for r in rr]}
    (HERE / "results" / "ddmin.json").write_text(json.dumps(out, indent=1))
    log(json.dumps(out))


if __name__ == "__main__":
    main()
