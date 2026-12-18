"""Check every acceptance criterion of transfer.seed.yaml (v1.4.0) against the files on disk.

Usage, from /root/vitis/gates:  python3 experiments/acceptance/check.py [--skip-slow]

It reads the report and the result JSON files in /root/vitis/results and the raw gate results in this
checkout. It changes nothing. Each criterion prints PASS or FAIL with what was checked; the exit code is
the number of failed criteria. --skip-slow skips the unit tests and the check that the adapter tests fail
on the code from before the fixes.
"""
import hashlib
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from pathlib import Path

GATES = Path(__file__).resolve().parents[2]
RES = Path("/root/vitis/results")
CACHE_ROOT = Path("/root/vitis/logs/phaseorder")
REPORT = RES / "TRANSFER_REPORT.md"

EXPS = [("hlsyn_internal", "## HLSyn 내부 전이", "transfer_hlsyn_internal.json", "t1_hlsyn_internal"),
        ("e3", "## 템플릿 32커널 전이 (E3)", "transfer_e3.json", "t2_e3"),
        ("cross", "## 템플릿에서 HLSyn으로의 교차 전이", "transfer_cross.json", "t3_cross")]
# Written here again on purpose rather than imported from the report generator.
LABELS = {"기본 Vitis (baseline)": ("baseline", None), "무작위 선택": ("random_pick", None),
          "특징 없는 공통 캐시 (k=1), 평균 정렬": ("cache_global", "mean"),
          "무작위 군집 캐시, 평균 정렬": ("random_cluster", "mean"),
          "HW 특징, 최근접 정렬": ("cache_hw", "nearest"), "HW 특징, 평균 정렬": ("cache_hw", "mean"),
          "대조: 섞은 HW 특징, 최근접 정렬": ("control_shuffled_hw", "nearest"),
          "대조: 섞은 HW 특징, 평균 정렬": ("control_shuffled_hw", "mean"),
          "HW 특징(비트폭 제외), 최근접 정렬": ("cache_hw_nobw", "nearest"),
          "HW 특징(비트폭 제외), 평균 정렬": ("cache_hw_nobw", "mean"),
          "IR opcode, 최근접 정렬": ("cache_ir_opcode", "nearest"), "IR opcode, 평균 정렬": ("cache_ir_opcode", "mean"),
          "struct_lite, 최근접 정렬": ("cache_struct_lite", "nearest"),
          "struct_lite, 평균 정렬": ("cache_struct_lite", "mean")}
RANDOM = {"random_pick", "random_cluster", "control_shuffled_hw"}
METRICS = {"주 지표 (참조점 1.1 x baseline)": "hvr", "보조 지표 (참조점 = 분모 집합 최악값 x 1.1)": "hvr_worst_ref"}
FAILED = []


def result(name, ok, lines):
    print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    for x in lines:
        print("       " + x)
    if not ok:
        FAILED.append(name)


def sections(text, marks):
    """Split the report at the given level-2 headings; each part runs to the next level-2 heading."""
    out = {}
    for m in marks:
        i = text.index(m + "\n")
        j = text.find("\n## ", i + 1)
        out[m] = text[i:] if j < 0 else text[i:j]
    return out


def tables(sec):
    """Yield (heading, header cells, rows of cells) for each table, under the nearest heading above it."""
    heading, lines = None, sec.split("\n")
    i = 0
    while i < len(lines):
        if lines[i].startswith("#"):
            heading = lines[i].lstrip("#").strip()
        if lines[i].startswith("| ") and i + 1 < len(lines) and lines[i + 1].startswith("| ---"):
            head = [c.strip() for c in lines[i].strip("|").split("|")]
            rows, i = [], i + 2
            while i < len(lines) and lines[i].startswith("| "):
                rows.append([c.strip() for c in lines[i].strip("|").split("|")])
                i += 1
            yield heading, head, rows
            continue
        i += 1


def fmt(v, rng):
    if v is None:
        return "N/A"
    return f"{v['mean']:.3f}" + (f" ({v['min']:.3f}~{v['max']:.3f})" if rng else "")


def check_method_tables(key, sec, d):
    """AC1 and the report part of AC2 for one experiment. Returns (problems, info, number of cells compared)."""
    problems, info, n = [], [], 0
    seen = set()
    S = {}
    for kind in ("summary", "summary_distinct"):
        for s in d[kind]:
            S[kind, s["method"], s["rank"], s["metric"], s["b"]] = s
    fams = sorted({v["family"] for v in d["kernels"].values()})
    for heading, head, rows in tables(sec):
        m = re.match(r"(주 지표 \(참조점 1\.1 x baseline\)|보조 지표 \(참조점 = 분모 집합 최악값 x 1\.1\)): 계열 평균$", heading)
        m2 = re.match(r"보조 표: 결과가 같은 조건을 합친 캐시, (.+)$", heading)
        m3 = re.match(r"계열별 값: (.+), (전체 커널|여지 있는 커널만), b=(\d)$", heading)
        if m or m2:
            metric, kind = (METRICS[m.group(1)], "summary") if m else (METRICS[m2.group(1)], "summary_distinct")
            seen.add((kind, metric, "avg"))
            for r in rows:
                meth, rank = LABELS[r[0]]
                for col, txt in zip(head[1:], r[1:]):
                    scope, b = re.match(r"(전체|여지 있는 커널), b=(\d)", col).groups()
                    s = S[kind, meth, rank, metric, int(b)]
                    want = fmt(s["overall" if scope == "전체" else "overall_room"], meth in RANDOM)
                    n += 1
                    if txt != want:
                        problems.append(f"{key} {heading} {r[0]} {col}: report {txt} json {want}")
            labels = [r[0] for r in rows]
            if set(labels) != set(LABELS):
                problems.append(f"{key} {heading}: methods {sorted(set(LABELS) ^ set(labels))} missing or extra")
            for rk, hw in (("최근접", "HW 특징, 최근접 정렬"), ("평균", "HW 특징, 평균 정렬")):
                i = labels.index(hw)
                if labels[i + 1] != f"대조: 섞은 HW 특징, {rk} 정렬":
                    problems.append(f"{key} {heading}: control is not right after {hw}")
            cols = {(c.split(", ")[0], c.split("=")[1]) for c in head[1:]}
            if cols != {(s, b) for s in ("전체", "여지 있는 커널") for b in "124"}:
                problems.append(f"{key} {heading}: columns {head[1:]}")
        elif m3:
            metric, room, b = METRICS[m3.group(1)], m3.group(2) != "전체 커널", int(m3.group(3))
            seen.add(("summary", metric, room, b))
            if head[1:] != fams:
                problems.append(f"{key} {heading}: family columns {head[1:]} != {fams}")
            for r in rows:
                meth, rank = LABELS[r[0]]
                s = S["summary", meth, rank, metric, b]
                for fam, txt in zip(head[1:], r[1:]):
                    v = s["family_room" if room else "family"].get(fam)
                    n += 1
                    if txt != fmt(v, meth in RANDOM):
                        problems.append(f"{key} {heading} {r[0]} {fam}: report {txt} json {fmt(v, meth in RANDOM)}")
    for metric in METRICS.values():
        for kind in ("summary", "summary_distinct"):
            if (kind, metric, "avg") not in seen:
                problems.append(f"{key}: no family-average table for {kind} {metric}")
        for room in (False, True):
            for b in (1, 2, 4):
                if ("summary", metric, room, b) not in seen:
                    problems.append(f"{key}: no per-family table for {metric} room={room} b={b}")
    room_free = sum(1 for v in d["kernels"].values() if v["baseline_hvr"] > 0.999)
    m = re.search(r"개선 여지가 없는 커널\(baseline HVR > 0\.999\) (\d+)개", sec)
    if not m or int(m.group(1)) != room_free:
        problems.append(f"{key}: count of kernels without room missing or wrong (json {room_free})")
    reps = {s["method"]: s["repeats"] for s in d["summary"] if s["method"] in RANDOM}
    info.append(f"{key}: {len(d['kernels'])} kernels, {room_free} without room, repeats {reps}")
    return problems, info, n


def ac1_ac2(text, secs, data):
    problems, info, cells = [], [], 0
    for key, mark, _, _ in EXPS:
        p, i, n = check_method_tables(key, secs[mark], data[key])
        problems += p
        info += i
        cells += n
    want_reps = {"hlsyn_internal": (200, 30, 30), "e3": (200, 30, 30), "cross": (3, 3, 3)}
    for key, (rp, rc, ct) in want_reps.items():
        reps = {s["method"]: s["repeats"] for s in data[key]["summary"]}
        if (reps["random_pick"], reps["random_cluster"], reps["control_shuffled_hw"]) != (rp, rc, ct):
            problems.append(f"{key}: repeats {reps}")
    result("AC1 tables for each experiment, method, ordering, b, both metrics, families, both averages",
           not problems, info + [f"{cells} report cells equal the JSON rounded to 3 places"] + problems[:20])
    return cells


def ac2_recompute(data):
    lines, ok = [], True
    for key, _, _, exp_dir in EXPS:
        p = subprocess.run([sys.executable, f"experiments/{exp_dir}/verify.py"], cwd=GATES, capture_output=True,
                           text=True, stdin=subprocess.DEVNULL)
        out = (p.stdout + p.stderr).strip().splitlines()
        last = out[-1] if out else ""
        m = re.search(r"max abs error ([0-9.e+-]+), leaking rows (\d+), proposal mismatches (\d+)", last)
        good = p.returncode == 0 and m and float(m.group(1)) <= 1e-9 and m.group(2) == "0" and m.group(3) == "0"
        ok &= bool(good)
        lines.append(f"{exp_dir}/verify.py: {last}")
    # leak check done here too, straight from the result JSON
    excl = {"matmul": {"gemm"}, "matvec": {"gemv"}, "syrk": {"syrk"}, "stencil": {"jacobi1d", "conv2d"}}
    for key, _, _, _ in EXPS:
        d = data[key]
        fam = {k: v["family"] for k, v in d["kernels"].items()}
        bad = 0
        nrows = 0
        for rows in ("rows", "rows_distinct"):
            for r in d[rows]:
                nrows += 1
                tf = fam[r["target"]]
                for t in r.get("train", []):
                    if fam.get(t) == tf and key != "cross":
                        bad += 1
                    if key == "cross" and fam.get(t) in excl.get(tf, ()):
                        bad += 1
                    if t == r["target"]:
                        bad += 1
        ok &= bad == 0
        lines.append(f"{key}: {nrows} rows, {bad} with a same-family or excluded training kernel")
    result("AC2 HVR recomputed from raw data within 1e-9, no leaking training kernels", ok, lines)


def ac3(secs, data):
    sec = secs["## 템플릿 32커널 전이 (E3)"]
    lines, ok = [], True
    o = data["e3"]["order_vs_set"]
    fams = sorted({v["family"] for v in data["e3"]["kernels"].values()})
    for heading, head, rows in tables(sec[sec.index("### 순서까지 저장한 캐시"):]):
        scopes = {(r[0].split(", ")[0], r[0][-1]) for r in rows}
        have = all(f"차이: {f}" in head for f in fams)
        ok &= have and scopes == {(s, b) for s in ("전체 커널", "여지 있는 커널") for b in "124"}
        lines.append(f"{heading}: rows {len(rows)}, family columns {'all' if have else 'missing'}")
    ok &= len(lines) == 2
    lines.append(f"candidates {o['n_candidates']}, fewer than 3 permutations {o['n_fewer_than_3']}, "
                 f"none {o['n_no_permutation']} (both counts in report: "
                 f"{('다른 순열이 1~2개뿐' in sec) and ('하나도 없어' in sec)})")
    ok &= ("다른 순열이 1~2개뿐" in sec) and ("하나도 없어" in sec)
    result("AC3 order vs set difference in E3 for b=1, 2, 4 by family", ok, lines)


def ac4(secs):
    sec = secs["## 선행 게이트 (실제 Vitis 실행)"]
    rd = lambda e: [json.loads(x) for x in open(GATES / f"experiments/{e}/results/results.jsonl")]
    g0, gn, gp = rd("g0_e0a_injection"), rd("g3_noise_floor"), rd("g2_proxy_validity")
    rep = [r for r in g0 if r["variant"].startswith("repro")]
    combos = Counter((r["kernel"], r["passes"]) for r in rep)
    ncombos = Counter((r["kernel"], r["passes"]) for r in gn)
    same = lambda rs, ks: all(len({(x["latency"], x["lut"], x["ff"], x["dsp"], x["bram"], x["backend_ir_hash"])
                                   for x in rs if (x["kernel"], x["passes"]) == k}) == 1 for k in ks)
    lines = [f"G0 total {len(g0)}; reproducibility {len(rep)} runs, kernels {sorted({r['kernel'] for r in rep})}, "
             f"{len(combos)} kernel x order, each twice: {set(combos.values()) == {2}}, cached=true {sum(r['cached'] for r in rep)}, "
             f"all pairs identical: {same(rep, combos)}",
             f"G-noise {len(gn)} runs, {len({r['kernel'] for r in gn})} kernels, {len(ncombos)} combinations x "
             f"{set(ncombos.values())}, cached=true {sum(r['cached'] for r in gn)}, all repeats identical: {same(gn, ncombos)}",
             f"G-proxy {len(gp)} runs, {len({r['kernel'] for r in gp})} kernels, status {dict(Counter(r['status'] for r in gp))}"]
    ok = (len(rep) == 18 and {r["kernel"] for r in rep} == {"adpcm", "dfadd", "gemm"} and len(combos) == 9
          and set(combos.values()) == {2} and not any(r["cached"] for r in rep)
          and len(gn) == 120 and len({r["kernel"] for r in gn}) == 12 and len(ncombos) == 24
          and set(ncombos.values()) == {5} and not any(r["cached"] for r in gn) and len(gp) == 640)
    for h in ("### 쓸 수 있는 패스", "### 재현성", "### 반복 측정 잡음", "### 대리 평가기와 Vitis의 순위 상관"):
        ok &= h in sec
    ok &= "커널별 Spearman의 중앙값" in sec and "| latency |" in sec and "| 면적 |" in sec
    lines.append("report has alphabet, reproducibility, noise and Spearman (latency, area) subsections: "
                 f"{all(h in sec for h in ('### 쓸 수 있는 패스', '### 재현성', '### 반복 측정 잡음', '### 대리 평가기'))}")
    result("AC4 gates: alphabet, uncached reproducibility, noise, proxy rank correlation", ok, lines)


def ac5(secs, data):
    lines, ok = [], True
    sweep = json.loads((RES / "hlsyn_sweep_results.json").read_text())
    raw = {"hlsyn_internal": [r for r in sweep],
           "e3": [json.loads(x) for x in open(RES / "transfer_e3_measurements.jsonl")],
           "cross": [json.loads(x) for x in open(RES / "transfer_cross_measurements.jsonl")]}
    for key, mark, _, _ in EXPS:
        fails = Counter(r["status"] for r in raw[key] if r["status"] != "ok")
        rep = Counter()
        for v in data[key]["kernels"].values():
            rep.update(v["failures"])
        m = re.search(r"- 실패한 조건: (.*?)\. 커널별", secs[mark])
        txt = m.group(1) if m else ""
        said = Counter({k: int(n) for k, n in re.findall(r"(\w+) (\d+)건", txt)})
        good = fails == rep == said
        ok &= good
        lines.append(f"{key}: raw {dict(fails)}, result JSON {dict(rep)}, report {dict(said)}"
                     + ("" if good else "  <- differ"))
        # failed conditions never enter a denominator; HLSyn sweep conditions are named by their id minus the kernel
        cid = lambda r: r["order_id"] if "order_id" in r else "|".join(r["id"][1:])
        pool = raw[key] + (raw["hlsyn_internal"] if key == "cross" else [])
        okset = {(r["kernel"], cid(r)) for r in pool if r["status"] == "ok"}
        known = {(r["kernel"], cid(r)) for r in pool}
        bad = unknown = 0
        for k, v in data[key]["kernels"].items():
            for c in v["denominator"]:
                bad += (k, c) in known and (k, c) not in okset
                unknown += (k, c) not in known
        lines.append(f"{key}: denominator conditions that failed in the raw data {bad}, not found in it {unknown}")
        bad += unknown
        ok &= bad == 0
    for f in ("transfer_e3_measurements.jsonl", "transfer_cross_measurements.jsonl"):
        n = sum(1 for _ in open(RES / f))
        lines.append(f"{f}: {n} measurements, every row has a status: "
                     f"{all('status' in json.loads(x) for x in open(RES / f))}")
    lines.append("failures as (1, 1) in training means and as no gain on targets: covered by the verifiers in AC2, "
                 "which recompute every value from the raw rows with that rule")
    result("AC5 new measurements kept as JSON/JSONL, failure counts by experiment and cause", ok, lines)


def ac6(text):
    rest = text.replace("합격 여부를 판정하지 않는다", "")
    bad = [w for w in ("Go", "Pivot", "Stop", "합격", "불합격", "통과했다", "판정:") if re.search(rf"\b{w}\b", rest)]
    said = [("탐색적", "**탐색적**" in text), ("csynth 추정치", "최악 추정치" in text),
            ("no verdict", "합격 여부를 판정하지 않는다" in text)]
    result("AC6 no pass/fail verdicts; exploratory HLSyn and csynth estimates stated", not bad and all(s for _, s in said),
           [f"verdict words found: {bad or 'none'}", *[f"{n}: {s}" for n, s in said]])


def md5_check(manifest, root):
    lines = [x for x in Path(manifest).read_text().splitlines() if x.strip()]
    bad = 0
    for x in lines:
        h, name = x.split(None, 1)
        p = root / name.lstrip("*")
        if not p.is_file() or hashlib.md5(p.read_bytes()).hexdigest() != h:
            bad += 1
    return len(lines), bad


def ac7():
    n1, b1 = md5_check(RES / "transfer_prework.md5", RES)
    n2, b2 = md5_check(RES / "transfer_prework_cache.md5", CACHE_ROOT)
    result("AC7 results and cache from before the work are unchanged", (n1, b1, n2, b2) == (12, 0, 6861, 0),
           [f"results: {n1} files, {b1} changed", f"cache: {n2} files, {b2} changed"])


def ac8(skip):
    if skip:
        result("AC8 unit tests (skipped with --skip-slow)", True, [])
        return
    p = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=GATES, capture_output=True,
                       text=True, stdin=subprocess.DEVNULL, timeout=900)
    tail = p.stderr.strip().splitlines()[-3:]
    lines = [f"now: {' / '.join(tail)}"]
    ok = p.returncode == 0
    # Same adapter tests against the code from before the fixes (kept in vitis-gates.tar.gz).
    with tempfile.TemporaryDirectory() as td:
        with tarfile.open(GATES / "vitis-gates.tar.gz") as t:
            t.extractall(td)
        roots = [p for p in Path(td).rglob("common") if (p / "__init__.py").exists() or p.is_dir()]
        old = roots[0].parent
        (old / "tests").mkdir(exist_ok=True)
        for f in (GATES / "tests").glob("test_transfer_fixes.py"):
            (old / "tests" / f.name).write_bytes(f.read_bytes())
        fx = GATES / "tests" / "fixtures"
        if fx.exists():
            subprocess.run(["cp", "-rn", str(fx), str(old / "tests")], stdin=subprocess.DEVNULL)
        q = subprocess.run([sys.executable, "-m", "unittest", "-v", "test_transfer_fixes.TestAdapterFixes"],
                           cwd=old / "tests", capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=600,
                           env={"PYTHONPATH": str(old), "PATH": "/usr/bin:/bin"})
        ran = int(re.search(r"^Ran (\d+) test", q.stderr, re.M).group(1))
        m = re.search(r"FAILED \((?:failures=(\d+))?(?:, )?(?:errors=(\d+))?", q.stderr)
        bad = sum(int(x or 0) for x in m.groups()) if m else 0
    lines.append(f"TestAdapterFixes on the code before the fixes: {ran} tests, {ran - bad} pass, {bad} fail or error")
    ok &= ran >= 8 and bad == ran
    result("AC8 unit tests pass and the adapter tests fail on the code before the fixes", ok, lines)


def main():
    text = REPORT.read_text()
    secs = sections(text, [m for _, m, _, _ in EXPS] + ["## 선행 게이트 (실제 Vitis 실행)"])
    data = {k: json.loads((RES / f).read_text()) for k, _, f, _ in EXPS}
    ac1_ac2(text, secs, data)
    ac2_recompute(data)
    ac3(secs, data)
    ac4(secs)
    ac5(secs, data)
    ac6(text)
    ac7()
    ac8("--skip-slow" in sys.argv)
    print(f"\n{8 - len(FAILED)} of 8 criteria pass" + (f"; failed: {FAILED}" if FAILED else ""))
    sys.exit(len(FAILED))


if __name__ == "__main__":
    main()
