"""Round 3 acceptance check (results/round3.seed.yaml, AC8): one PASS or FAIL line per other acceptance criterion.

AC1-AC6  the result JSON exists and its verifier exits 0 (the verifiers hold the common checks: strict JSONL, final
         statuses only, c3_sha256 against the current file and the pin)
AC7      the four md5 lists of the pre-work results and caches
AC9      a dry rerun of every driver (R3_DRY=1: counts what it would submit, touches nothing) has 0 jobs; no result
         row with an environment status; no r3 job files left in the queue tmp or in direct/proj
AC10     ROUND3_REPORT.md sections, each marked exploratory with a table and no verdict; the remaining-decisions section
         has the full-set wall time and disk; the README Q tables keep main's rows and add round 3 rows; reproduce.py
         checks a number of every round 3 result JSON

cd gates && python3 experiments/r3_acceptance/check.py      # exit 0 when every line is PASS
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATES = HERE.parents[1]
REPO = GATES.parent
RES = REPO / "results"
sys.path.insert(0, str(GATES))
from common import config, r3kit as K  # noqa: E402

EXP = GATES / "experiments"
DRIVERS = {"r3_c4_impl": ["measure"], "r3_c2_seeds": ["search"], "r3_c1_genome": ["measure"],
           "r3_n2_perm": ["measure"], "r3_pragma_pilot": ["measure"],
           "r3_pragma_sweep": ["measure"]}                  # the reduced sweep (results/pragma_sweep.seed.yaml)
OUTS = {"AC1": ("r3_c3_feasible", "c3_feasible.json"), "AC2": ("r3_c4_impl", "impl_check.json"),
        "AC3": ("r3_c2_seeds", "seeds_stencil.json"), "AC4": ("r3_c1_genome", "genome_probe.json"),
        "AC5": ("r3_n2_perm", "perm_control.json"), "AC6": ("r3_pragma_pilot", "pragma_pilot.json")}
SECTIONS = ("C3", "C4", "C2", "C1", "N2", "pragma 파일럿", "남은 결정")
failed = []


def line(ac, ok, what, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {ac}  {what}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        failed.append(ac)


def py(args, env=None, cwd=GATES):
    p = subprocess.run([sys.executable, *args], cwd=cwd, capture_output=True, text=True,
                       env={**os.environ, **(env or {})})
    return p.returncode, (p.stdout + p.stderr).strip().splitlines()


def results_files():
    return sorted(EXP.glob("r3_*/results/results.jsonl"))


def ac_results():
    for ac, (d, f) in OUTS.items():
        if not (RES / f).exists():
            line(ac, False, f"results/{f}", "missing")
            continue
        if d == "r3_pragma_pilot":
            line(ac, (RES / "pragma_placement.json").exists(), "results/pragma_placement.json")
        rc, out = py([str(EXP / d / "verify.py")])
        line(ac, rc == 0, f"results/{f} and {d}/verify.py", f"exit {rc}: {out[-1] if out else ''}")


def ac7():
    checks = [(RES, "round3_prework.md5"), (RES, "transfer_prework.md5"),
              (config.PHASEORDER_DATA, str(RES / "round3_prework_cache.md5")),
              (config.PHASEORDER_DATA, str(RES / "transfer_prework_cache.md5"))]
    for cwd, f in checks:
        p = subprocess.run(["md5sum", "-c", "--quiet", f], cwd=cwd, capture_output=True, text=True)
        line("AC7", p.returncode == 0 and not p.stdout.strip(), f"md5sum -c {Path(f).name}",
             (p.stdout + p.stderr).strip()[:200])


def ac9():
    for d, args in DRIVERS.items():
        rc, out = py([str(EXP / d / "run.py"), *args], env={"R3_DRY": "1"})
        would = sum(int(m.group(1)) for x in out if (m := re.search(r"\(dry\): \d+ jobs, (\d+) would", x)))
        line("AC9", rc == 0 and would == 0, f"{d} rerun submits 0 jobs", f"exit {rc}, {would} jobs")
    ids, env_rows = set(), []
    for f in results_files():
        for r in K.strict_jsonl(f):
            ids.add(r["id"])
            if r.get("status") not in K.FINAL or K.env_kind(r):
                env_rows.append(f"{f.parent.parent.name}:{r['id']}:{r.get('status')}")
    line("AC9", not env_rows, "no env_fail, worker_lost, memory or disk result", ", ".join(env_rows[:5]))
    left = K.leftovers(sorted(ids))
    line("AC9", not left, "no r3 project directories in direct/proj (impl included)", ", ".join(left[:5]))
    tag = f"/{REPO.parent.name}/{REPO.name}/"                 # batch files and run scripts name this worktree
    tmp = config.vitis_exec.queue_dir() / "tmp"
    batch = [str(f) for f in tmp.iterdir() if f.is_file() and tag in f.read_text(errors="replace")] if tmp.is_dir() else []
    line("AC9", not batch, "no r3 batch files in the queue tmp", ", ".join(batch[:5]))
    # phaseorder run dirs do not name the worktree: any working dir left since round 3 started (2026-12-22, UTC+9)
    since = 1797865200          # 2026-12-22T00:00:00+09:00
    work = [str(w) for w in config.RUNS_LOG_DIR.glob("*/work") if w.stat().st_mtime > since]
    line("AC9", not work, "no r3 working directories under phaseorder runs/", ", ".join(work[:5]))


def sections(text):
    out, cur = {}, None
    for ln in text.splitlines():
        if ln.startswith("## "):
            cur = ln[3:].strip().split(":")[0].strip()     # "## C3: <subtitle>" is the C3 section
            out[cur] = []
        elif cur:
            out[cur].append(ln)
    return {k: "\n".join(v) for k, v in out.items()}


def base_ref():
    """main as this branch started from it: the merge base with origin/main (a local main may lag behind)."""
    for ref in ("origin/main", "main"):
        p = subprocess.run(["git", "merge-base", "HEAD", ref], cwd=REPO, capture_output=True, text=True)
        if p.returncode == 0:
            return p.stdout.strip()
    return "main"


def has_table(body):
    ls = body.splitlines()
    return any(a.startswith("|") and re.fullmatch(r"\|(\s*:?-+:?\s*\|)+", b.strip()) for a, b in zip(ls, ls[1:]))


def ac10():
    rep = RES / "ROUND3_REPORT.md"
    S = sections(rep.read_text()) if rep.exists() else {}
    for s in SECTIONS:
        b = S.get(s)
        line("AC10", b is not None, f"ROUND3_REPORT.md ## {s}")
        if b is None:
            continue
        line("AC10", "탐색적" in b and has_table(b), f"## {s}: marked 탐색적, has a table")
        verdict = re.findall(r"\b(?:Go|Stop|PASS|FAIL)\b|합격|불합격", b)
        line("AC10", not verdict, f"## {s}: no verdict", str(verdict[:3]))
    b = S.get("남은 결정", "")
    line("AC10", re.search(r"벽시계", b) is not None and re.search(r"\bGB\b", b) is not None,
         "## 남은 결정: full-set wall time and disk")
    for name, mark in (("README.md", "round 3"), ("README.ko.md", "3차")):
        cur = (REPO / name).read_text().splitlines()
        p = subprocess.run(["git", "show", f"{base_ref()}:{name}"], cwd=REPO, capture_output=True, text=True)
        old = [x for x in p.stdout.splitlines() if re.match(r"\| Q\d+ \|", x)]
        rows = [x for x in cur if re.match(r"\| Q\d+", x)]
        line("AC10", p.returncode == 0 and all(x in cur for x in old), f"{name}: main's Q rows unchanged")
        new = [x for x in rows if x not in old]
        line("AC10", bool(new) and all(mark in x.split("|")[1] for x in new), f"{name}: round 3 annotation rows",
             f"{len(new)} new rows")
    src = (REPO / "reproduce.py").read_text()
    for f in ("c3_feasible.json", "impl_check.json", "seeds_stencil.json", "genome_probe.json", "perm_control.json",
              "pragma_pilot.json"):
        line("AC10", f in src, f"reproduce.py checks numbers of {f}")


def main():
    t0 = time.time()
    ac_results()
    ac7()
    ac9()
    ac10()
    print(f"{'all criteria PASS' if not failed else 'FAILED: ' + ', '.join(sorted(set(failed)))}  "
          f"({time.time() - t0:.0f} s)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
