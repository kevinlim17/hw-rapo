"""Gate B — step 2: long-budget NSGA-II per family target x seeds (5 objectives normalised to BASE).
Every generation is one parallel batch through the shared runner (resumable via results.jsonl)."""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import alphabet, nsga2, passes as P
from common.phaseorder_adapter import make_job
from common.results_io import objective, read_jsonl, write_jsonl
from common.runner import Logger, run_jobs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--backend", default="direct")
    ap.add_argument("--pop", type=int, default=16)
    ap.add_argument("--gens", type=int, default=15)
    ap.add_argument("--seeds", default="0,1,2")
    ap.add_argument("--families", default=None)
    a = ap.parse_args()
    log = Logger(HERE / "logs" / "nsga2.log")
    alpha, src = alphabet.load()
    log(f"alphabet: {src}")
    targets = json.loads((HERE / "results" / "targets.json").read_text())
    if a.families:
        targets = {f: k for f, k in targets.items() if f in a.families.split(",")}
    res_file = HERE / "results" / "results.jsonl"
    cache = {(r["kernel"], r["passes"]): r for r in read_jsonl(res_file)}
    for fam, kernel in targets.items():
        base = cache.get((kernel, ""))
        if not base or base["status"] != "ok":
            log(f"{fam}: BASE of {kernel} missing/failed — skipped"); continue
        for seed in map(int, a.seeds.split(",")):
            hist_f = HERE / "results" / f"nsga_{fam}_s{seed}.json"
            if hist_f.exists():
                log(f"{fam} seed {seed}: done"); continue

            def evaluate_batch(seqs, kernel=kernel, base=base, fam=fam, seed=seed):
                jobs = [make_job(kernel, P.flags(s), group="nsga", family=fam, seed=seed) for s in seqs]
                todo = list({j["id"]: j for j in jobs if (kernel, " ".join(j["passes"])) not in cache}.values())
                if todo:
                    write_jsonl(HERE / "jobs.jsonl", todo, mode="a")
                    for r in run_jobs(HERE, todo, a.workers, a.backend, 10 ** 6, log):
                        cache[(r["kernel"], r["passes"])] = r
                out = []
                for j in jobs:
                    r = cache.get((kernel, " ".join(j["passes"])))
                    if r is None:
                        sys.exit("missing results (disk floor?) — rerun to resume")
                    out.append(objective(r, "5d", base) if r["status"] == "ok" else None)
                return out

            Pf, Of, hist = nsga2.run(alpha, evaluate_batch, pop=a.pop, gens=a.gens, seed=seed, log=log)
            hist_f.write_text(json.dumps({"family": fam, "kernel": kernel, "seed": seed, "pop": a.pop, "gens": a.gens,
                                          "history": [[g, [[s, o] for s, o in pairs]] for g, pairs in hist]}))
            log(f"{fam} seed {seed}: finished")


if __name__ == "__main__":
    main()
