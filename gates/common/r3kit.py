"""Rules every round3 driver shares (results/round3.seed.yaml v1.0.0, constraints 4, 5 and 7).

Resume (constraint 4)
  * A driver's own results file (<exp>/results/results.jsonl) holds only final outcomes: ok, cosim_mismatch and the
    design failures timeout, csynth_fail, opt_fail, crash (and cosim_fail, impl_fail). They are never submitted again.
  * env_fail / error from the environment (worker_lost, memory, a tool that did not start, ...) is not written and the
    job is measured again on the next run. disk (the worker's 3 GB floor, or a disk that filled up) is not written
    either; the driver submits nothing more and exits with EXIT_DISK.
  * At start a driver deletes what dead jobs of its own left in results/vitis-gates/direct/proj and in the queue's
    tmp/ (directory names start with the job id, gates/common/vitis_direct.py:199).
Truncated JSONL (constraint 5)
  * A last line that does not end in a newline or does not parse is moved to <file>.torn (appended, never deleted) and
    measured again. Any other line that does not parse is damage: nothing is written and the driver exits EXIT_CORRUPT.
  * Verifiers use strict_jsonl, which fails on any line that does not parse. common/results_io.read_jsonl is not changed.
c3_sha256 (constraint 7)
  * Every result JSON carries c3_sha256 = sha256 of results/c3_feasible.json, pinned to C3_SHA256. If the file differs
    from the pin, or an existing result JSON carries another value, the driver measures nothing and exits EXIT_C3;
    only --rescore (no synthesis, cache and measurement JSONL only) may score again.
Worker shares (constraint 3)
  * logs/r3_workers.json {"<experiment>": n} is read before every batch; missing -> the driver's default.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
from collections import Counter
from pathlib import Path

from . import config

C3_SHA256 = "21c2087c4e802f65a5c51e038272ebf7b6658645d527cab18ad0f9da7359e0b8"
FINAL = ("ok", "cosim_mismatch", "cosim_fail", "impl_fail", "timeout", "csynth_fail", "opt_fail", "crash")
EXIT_OK, EXIT_LEFT, EXIT_DISK, EXIT_C3, EXIT_CORRUPT = 0, 2, 3, 4, 5
DRY_TODO: list[str] = []          # job ids a dry run (R3_DRY=1) would have submitted
ROOT = config.PKG_ROOT.parent                      # repository (worktree) root
# phaseorder started from a worktree uses the shared measurement cache (read existing entries, add new ones);
# without this it would open an empty cache under the worktree's logs/ (user decision 2026-12-23)
os.environ.setdefault("PHASEORDER_DATA", str(config.PHASEORDER_DATA))
SHARES = ROOT / "logs" / "r3_workers.json"


class Stop(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ------------------------------------------------------------------ c3_sha256
def c3_check(results: Path, out_json: Path | None = None, rescore: bool = False) -> str:
    """Return the c3_sha256 to write. Raise Stop(EXIT_C3) when C3 changed and this is not --rescore."""
    cur = sha256(Path(results) / "c3_feasible.json")
    if rescore:
        return cur
    if cur != C3_SHA256:
        raise Stop(EXIT_C3, f"results/c3_feasible.json changed (sha256 {cur[:12]}…, pinned {C3_SHA256[:12]}…): "
                            "no new measurement; score again with --rescore")
    if out_json and Path(out_json).exists():
        old = json.loads(Path(out_json).read_text()).get("c3_sha256")
        if old != cur:
            raise Stop(EXIT_C3, f"{out_json} was scored with c3_sha256 {str(old)[:12]}…, now {cur[:12]}…: "
                                "no new measurement; score again with --rescore")
    return cur


# ------------------------------------------------------------------ JSONL
def strict_jsonl(path) -> list[dict]:
    """Every line must parse and the file must end with a newline (verifiers)."""
    p = Path(path)
    if not p.exists():
        return []
    data = p.read_text()
    if data and not data.endswith("\n"):
        raise ValueError(f"{p}: last line has no newline (torn)")
    out = []
    for i, line in enumerate(data.splitlines(), 1):
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise ValueError(f"{p}:{i}: line does not parse ({e})")
    return out


def load_jsonl(path, log=print) -> list[dict]:
    """Driver start: repair a torn last line (moved to <file>.torn), refuse damage elsewhere."""
    p = Path(path)
    if not p.exists():
        return []
    data = p.read_bytes()
    lines = data.split(b"\n")
    tail = lines.pop()                     # b"" when the file ends with a newline
    rows, bad = [], []
    for i, line in enumerate(lines):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                bad.append(i)
    torn = None
    if tail.strip():                       # no newline at the end: an interrupted write
        torn = tail
    elif bad and bad[-1] == len(lines) - 1:
        torn = lines[bad.pop()] + b"\n"
        lines = lines[:-1]
    if bad:
        raise Stop(EXIT_CORRUPT, f"{p}: line {bad[0] + 1} does not parse and is not the last line: damaged, "
                                 "nothing written")
    if torn is not None:
        with open(str(p) + ".torn", "ab") as f:
            f.write(torn if torn.endswith(b"\n") else torn + b"\n")
        keep = b"".join(l + b"\n" for l in lines)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_bytes(keep)
        os.replace(tmp, p)
        log(f"{p.name}: torn last line moved to {p.name}.torn; that measurement is submitted again")
    return rows


def append_jsonl(path, rows):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


# ------------------------------------------------------------------ outcomes
def message(r: dict) -> str:
    raw = r.get("raw") or {}
    return str(raw.get("message") or raw.get("error") or r.get("error") or "")


def env_kind(r: dict) -> str | None:
    """None: a final outcome. 'disk': out of disk (stop). 'retry': the environment failed; measure again."""
    st = r.get("status")
    if st in FINAL:
        return None
    m = message(r)
    if ("disk:" in m or "disk full" in m or "No space left" in m or "GB free" in m or "disk filled" in m):
        return "disk"
    return "retry"


# ------------------------------------------------------------------ leftovers
def cleanup(job_ids, log=print) -> int:
    """Delete directories of dead jobs of ours: <id>_* in direct/proj and in the queue tmp/."""
    ids = set(job_ids)
    n = 0
    from .config import vitis_exec
    for d in (config.DIRECT_WORK / "proj", vitis_exec.queue_dir() / "tmp"):
        if not d.is_dir():
            continue
        for e in d.iterdir():
            if e.is_dir() and e.name.split("_", 1)[0] in ids:
                shutil.rmtree(e, ignore_errors=True)
                n += 1
    if n:
        log(f"removed {n} leftover project directories of earlier runs")
    return n


def leftovers(job_ids) -> list[str]:
    ids = set(job_ids)
    from .config import vitis_exec
    out = []
    for d in (config.DIRECT_WORK / "proj", vitis_exec.queue_dir() / "tmp"):
        if d.is_dir():
            out += [str(e) for e in d.iterdir() if e.name.split("_", 1)[0] in ids]
    return out


# ------------------------------------------------------------------ workers
def workers(name: str, default: int) -> int:
    try:
        v = int(json.loads(SHARES.read_text()).get(name, default))
        return max(1, v)
    except (OSError, ValueError, AttributeError):
        return default


# ------------------------------------------------------------------ disk sampler
class DiskSampler:
    """Largest size seen of each running job's working directory (direct proj/<id>_*, phaseorder runs/<kernel>-<key>-*).
    Sampled every `every` seconds while active; key -> bytes."""

    def __init__(self, every: float = 15.0):
        self.every, self.peak, self._stop = every, {}, threading.Event()
        self._t = None

    @staticmethod
    def _size(d: Path) -> int:
        tot = 0
        for root, _, files in os.walk(d):
            for f in files:
                try:
                    tot += os.lstat(os.path.join(root, f)).st_size
                except OSError:
                    pass
        return tot

    def _loop(self):
        while not self._stop.wait(self.every):
            dirs = []
            proj = config.DIRECT_WORK / "proj"
            if proj.is_dir():
                dirs += [(e.name.split("_", 1)[0], e) for e in proj.iterdir() if e.is_dir()]
            runs = config.PHASEORDER_DATA / "runs"
            if runs.is_dir():
                now = time.time()
                for e in runs.iterdir():                 # only directories with a live work/ subdirectory
                    w = e / "work"
                    try:
                        if w.is_dir() and now - e.stat().st_mtime < 4 * 3600:
                            dirs.append((e.name, e))
                    except OSError:
                        pass
            for key, d in dirs:
                s = self._size(d)
                if s > self.peak.get(key, 0):
                    self.peak[key] = s

    def __enter__(self):
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()
        return self

    def __exit__(self, *a):
        self._stop.set()
        self._t.join(timeout=60)


def kept_bytes(r: dict) -> int | None:
    """Disk a finished run leaves behind: its run/log directory plus its cache entry."""
    tot = 0
    raw = r.get("raw") or {}
    if r.get("backend") == "direct":
        d = config.DIRECT_WORK / "runs" / r["id"]
    else:
        d = Path(raw.get("log_dir") or "")
        if not raw.get("log_dir"):
            return None
    if d.is_dir():
        tot += DiskSampler._size(d)
    return tot


# ------------------------------------------------------------------ runner
def run(exp: Path, jobs: list[dict], name: str, default_workers: int, log, chunk: int | None = None,
        sampler: DiskSampler | None = None, annotate=None) -> int:
    """Measure every job without a final result in <exp>/results/results.jsonl. Returns an EXIT_* code.

    Jobs go out in chunks (default: all at once); before each chunk the worker share is re-read. Within a chunk the
    phaseorder and direct jobs run at the same time, the share split by n_jobs x measured mean wall time per backend.
    annotate(result) may add fields (pragma application, disk) before a final result is written."""
    from concurrent.futures import ThreadPoolExecutor
    from .phaseorder_adapter import get_backend, route
    res_file = Path(exp) / "results" / "results.jsonl"
    done = {r["id"] for r in load_jsonl(res_file, log) if r.get("status") in FINAL}
    todo = [j for j in jobs if j["id"] not in done]
    if os.environ.get("R3_DRY"):        # acceptance check: count what a rerun would submit, touch nothing
        log(f"{name} (dry): {len(jobs)} jobs, {len(todo)} would be submitted")
        DRY_TODO.extend(j["id"] for j in todo)
        return EXIT_LEFT if todo else EXIT_OK
    cleanup([j["id"] for j in jobs], log)
    log(f"{name}: {len(jobs)} jobs, {len(jobs) - len(todo)} already final, {len(todo)} to submit")
    if not todo:
        return EXIT_OK
    chunk = chunk or len(todo)
    left = 0
    for i in range(0, len(todo), chunk):
        # another process may share this results file (a second driver on later jobs): skip what it finished
        now = {r["id"] for r in load_jsonl(res_file, log) if r.get("status") in FINAL}
        part = [j for j in todo[i:i + chunk] if j["id"] not in now]
        if len(part) < len(todo[i:i + chunk]):
            log(f"{name} chunk {i // chunk}: {len(todo[i:i + chunk]) - len(part)} jobs already final elsewhere")
        if not part:
            continue
        w = workers(name, default_workers)
        groups = {}                 # one concurrent batch per backend and per batch-wide phaseorder option
        for j in part:
            b = route(j, "phaseorder")
            g = b if b != "phaseorder" else (f"phaseorder|cosim={j.get('cosim', True)}|pl={j.get('pipeline_loops')}"
                                             + ("|nohook" if j.get("use_hook", True) is False else ""))
            groups.setdefault(g, []).append(j)
        secs = _job_secs(res_file)       # expected time per job: its kernel and variant so far, else its backend
        est = lambda j, g: secs.get((j["kernel"], j.get("variant", "")), secs.get(g.split("|")[0], 60.0))
        load = {g: sum(est(j, g) for j in js) for g, js in groups.items()}
        share = _split(load, w)
        log(f"{name} chunk {i // chunk}: {len(part)} jobs on {w} workers: "
            + ", ".join(f"{g} {len(groups[g])} on {share[g]}" for g in sorted(groups)))
        stop = []

        def one(b):
            res = get_backend(b.split("|")[0]).run(groups[b], share[b], log)
            keep, again = [], Counter()
            for r in res:
                k = env_kind(r)
                if k is None:
                    if annotate:
                        annotate(r)
                    keep.append(r)
                else:
                    again[k] += 1
                    if k == "disk":
                        stop.append(r["id"])
            append_jsonl(res_file, keep)
            st = Counter(r["status"] for r in keep)
            log(f"{name} backend={b}: {dict(st)} kept, not kept (measured again): {dict(again)}"
                + (f"; first: {message(next(r for r in res if env_kind(r)))[:300]}" if again else ""))
            return sum(again.values())
        with ThreadPoolExecutor(len(groups)) as ex:
            left += sum(ex.map(one, sorted(groups)))
        if stop:
            log(f"{name}: the worker reported disk for {len(stop)} jobs; nothing more is submitted. Rerun after "
                "free space is back above 3 GB")
            return EXIT_DISK
    return EXIT_LEFT if left else EXIT_OK


def _job_secs(res_file: Path) -> dict:
    """Mean measured wall time per (kernel, variant) and per backend, from the non-cached results so far."""
    acc = {}
    if res_file.exists():
        for r in load_jsonl(res_file, lambda m: None):
            if not r.get("cached") and (r.get("wall_s") or 0) > 5 and r.get("backend"):
                acc.setdefault((r.get("kernel"), r.get("variant", "")), []).append(r["wall_s"])
                acc.setdefault(r["backend"], []).append(r["wall_s"])
    return {k: sum(v) / len(v) for k, v in acc.items()}


def _split(load: dict, w: int) -> dict:
    names = sorted(load)
    if len(names) == 1:
        return {names[0]: w}
    tot = sum(load.values()) or 1
    s = {b: max(1, round(w * load[b] / tot)) for b in names}
    big = max(names, key=lambda b: load[b])
    s[big] = max(1, s[big] + w - sum(s.values()))
    return s


def results_by_id(exp: Path) -> dict:
    """Final results of an experiment, id -> result (last wins)."""
    return {r["id"]: r for r in strict_jsonl(Path(exp) / "results" / "results.jsonl") if r.get("status") in FINAL}
