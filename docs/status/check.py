#!/usr/bin/env python3
"""Check docs/status.html against docs/status/nodes.yaml, the result files, git and the READMEs.

    python3 docs/status/check.py

Python 3 standard library only. Prints one line per failure, each starting with its rule
(NUM, LINK, NODE, EDGE, STATUS, TEXT, PANEL, STYLE, README, STALE, PR), and exits 1 if there is any.

It builds the page twice in memory and requires both builds and the working-tree and committed
docs/status.html to be byte-identical, then parses docs/status.html, README.md and README.ko.md and
checks the page itself: the 38 nodes, statuses, numbers (recomputed here from the JSON), edges, panels,
bilingual text, GitHub links and the Soople Design tokens.
"""
import html.parser
import importlib.util
import json
import math
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PAGE = ROOT / "docs" / "status.html"
REPO_URL = "https://github.com/kevinlim17/hw-rapo"
ROUND3_ORDER = ["r3_c3", "r3_c4", "r3_c2", "r3_c1", "r3_n2", "r3_pilot", "r3_sweep"]
ROUND3_RESULTS = {"r3_c3": ["results/c3_feasible.json"], "r3_c4": ["results/impl_check.json"],
                  "r3_c2": ["results/seeds_stencil.json"], "r3_c1": ["results/genome_probe.json"],
                  "r3_n2": ["results/perm_control.json"],
                  "r3_pilot": ["results/pragma_pilot.json", "results/pragma_placement.json"],
                  "r3_sweep": ["results/pragma_sweep.json", "results/pragma_sweep_measurements.jsonl"]}
R3_PREFIX = {"c3": "r3_c3", "c4": "r3_c4", "c2": "r3_c2", "c1": "r3_c1", "n2": "r3_n2", "pragma": "r3_pilot"}
PANEL_KEYS = ["status", "date", "pr", "numbers", "question", "links"]
STATUSES = {"done", "stub", "not run", "planned", "in progress"}
VERDICT_RE = re.compile(r"\b(Go|GO|Stop|STOP|Pivot|PIVOT|No-Go)\b")
STALE_HINT = ("rebuild with `python3 docs/status/build.py` and commit docs/status.html. Every round 3 PR must "
              "update docs/status/nodes.yaml (status planned -> done, its PR number, numbers) and rebuild the page")
FAIL = []


def fail(rule, msg):
    FAIL.append(f"{rule}: {msg}")


def load_build():
    spec = importlib.util.spec_from_file_location("status_build", HERE / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(*args, ok=False):
    try:
        r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        raise SystemExit(f"NODE: git {' '.join(args[:2])} took longer than 30 s")
    if r.returncode != 0 and not ok:
        raise SystemExit(f"NODE: git {' '.join(args)} failed: {r.stderr.strip()[:200]}")
    return r.stdout if r.returncode == 0 else None


# --------------------------------------------------------------------------- a small DOM

VOID = {"meta", "link", "br", "hr", "img", "input", "source", "wbr", "area", "base", "col", "embed", "param", "track"}


class El:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.kids = tag, dict(attrs), parent, []

    def cls(self):
        return (self.attrs.get("class") or "").split()

    def text(self):
        return "".join(k if isinstance(k, str) else k.text() for k in self.kids)

    def iter(self):
        for k in self.kids:
            if isinstance(k, El):
                yield k
                yield from k.iter()

    def find(self, pred):
        return [e for e in self.iter() if pred(e)]

    def elems(self):
        return [k for k in self.kids if isinstance(k, El)]


class Tree(html.parser.HTMLParser):
    SVG_SELF = {"path", "line", "rect", "circle", "polyline", "polygon", "stop", "use"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = El("#root", {}, None)
        self.cur = self.root
        self.errors = []

    def handle_starttag(self, tag, attrs):
        e = El(tag, attrs, self.cur)
        self.cur.kids.append(e)
        if tag not in VOID:
            self.cur = e

    def handle_startendtag(self, tag, attrs):
        self.cur.kids.append(El(tag, attrs, self.cur))

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        e = self.cur
        while e is not self.root and e.tag != tag:
            e = e.parent
        if e is self.root:
            self.errors.append(f"stray </{tag}>")
            return
        if e is not self.cur:
            self.errors.append(f"unclosed <{self.cur.tag}> before </{tag}>")
        self.cur = e.parent

    def handle_data(self, data):
        self.cur.kids.append(data)


def parse_html(text):
    t = Tree()
    t.feed(text)
    t.close()
    if t.cur is not t.root:
        t.errors.append(f"unclosed <{t.cur.tag}> at end")
    return t.root, t.errors


# --------------------------------------------------------------------------- independent number reader

def resolve(data, path):
    cur = data
    for seg in path.split("/"):
        if seg.startswith("[") and seg.endswith("]"):
            conds = [c.split("=", 1) for c in seg[1:-1].split(",")]
            if not isinstance(cur, list) or any(len(c) != 2 for c in conds):
                raise KeyError(seg)

            def sv(v):
                return "null" if v is None else ("true" if v is True else "false" if v is False else str(v))
            hits = [e for e in cur if isinstance(e, dict) and all(k.strip() in e and sv(e[k.strip()]) == v.strip()
                                                                   for k, v in conds)]
            if len(hits) != 1:
                raise KeyError(f"{seg} matches {len(hits)}")
            cur = hits[0]
        elif isinstance(cur, list) and seg.isdigit() and int(seg) < len(cur):
            cur = cur[int(seg)]
        elif isinstance(cur, dict) and seg in cur:
            cur = cur[seg]
        else:
            raise KeyError(seg)
    return cur


def read_number(rel, path, op, cache):
    if rel not in cache:
        text = (ROOT / rel).read_text(encoding="utf-8")
        cache[rel] = ([json.loads(x) for x in text.splitlines() if x.strip()] if rel.endswith(".jsonl")
                      else json.loads(text))
    v = resolve(cache[rel], path)
    if op == "len":
        if not isinstance(v, (list, dict)):
            raise ValueError("len of a non-list")
        v = len(v)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"not a finite number: {str(v)[:40]}")
    return v


def fmt(v, f):
    if f == "int":
        if v != int(v):
            raise ValueError(f"{v} is not an integer")
        return str(int(v))
    return f"{v:.{int(f[1])}f}"


# --------------------------------------------------------------------------- checks

def check_stale(B):
    try:
        a = B.build()
        b = B.build()
    except B.BuildError as e:
        fail(e.rule, f"build failed: {e.args[0].split(': ', 1)[1]}")
        return None
    if a != b:
        fail("STALE", "two builds in a row differ: the build is not deterministic")
    if not PAGE.exists():
        fail("STALE", f"docs/status.html is missing: {STALE_HINT}")
        return a
    cur = PAGE.read_text(encoding="utf-8")
    if cur != a:
        fail("STALE", f"docs/status.html differs from a fresh build: {STALE_HINT}")
    committed = git("show", "HEAD:docs/status.html", ok=True)
    if committed is None:
        fail("STALE", f"docs/status.html is not committed: {STALE_HINT}")
    elif committed != cur:
        fail("STALE", f"docs/status.html has uncommitted changes: {STALE_HINT}")
    return a


def tree_paths(ref):
    files = set(git("ls-tree", "-r", "--name-only", ref).splitlines())
    dirs = {"/".join(f.split("/")[:i]) for f in files for i in range(1, f.count("/") + 1)}
    return files, dirs


def section(text, start_re):
    m = re.search(start_re, text, re.M)
    if not m:
        return None
    rest = text[m.end():]
    n = re.search(r"^## ", rest, re.M)
    return rest[: n.start()] if n else rest


def stub_dirs():
    t = (ROOT / "gates" / "README.md").read_text(encoding="utf-8")
    sec = section(t, r"^## 1\. ") or ""
    out = {}
    for line in sec.splitlines():
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) > 1:
                m = re.match(r"^`([a-z0-9_]+)`$", cells[1])
                if m:
                    out[m.group(1)] = "stub" in line
    return out


def mermaid(text):
    m = re.search(r"^## 2\..*?```mermaid\n(.*?)```", text, re.S | re.M)
    if not m:
        return None
    edges = []
    for line in m.group(1).splitlines():
        e = re.match(r"^\s*(\w+)(?:\[[^\]]*\])?\s*(-->|-\.[^.]*\.->)\s*(\w+)", line)
        if e:
            edges.append((e.group(1), e.group(3), e.group(2) != "-->"))
    return edges


def check_nodes(man, page_nodes, B):
    ids = [n["id"] for n in man["nodes"]]
    got = [e.attrs.get("data-node") for e in page_nodes]
    if len(got) != 38 or len(set(got)) != 38:
        fail("NODE", f"the page has {len(got)} node boxes ({len(set(got))} distinct), not 38")
    if set(got) != set(ids):
        fail("NODE", f"page nodes differ from nodes.yaml: missing {sorted(set(ids) - set(got))}, "
                     f"extra {sorted(set(got) - set(ids))}")
    if len(ids) != 38:
        fail("NODE", f"nodes.yaml has {len(ids)} nodes, not 38")
    tops = [n for n in man["nodes"] if n["parent"] is None]
    if len(tops) != 9:
        fail("NODE", f"{len(tops)} top-level nodes, not 9 (stages 0-7 and round 3)")
    r3 = [n["id"] for n in man["nodes"] if n["parent"] == "r3"]
    if r3 != ROUND3_ORDER and sorted(r3) != sorted(ROUND3_ORDER):
        fail("NODE", f"round 3 items are {r3}, not {ROUND3_ORDER}")
    for e in page_nodes:
        n = man["ids"].get(e.attrs.get("data-node"))
        if n and (e.attrs.get("data-parent") or None) != n["parent"]:
            fail("NODE", f"{n['id']}: page parent {e.attrs.get('data-parent')!r} != nodes.yaml {n['parent']!r}")
    # node table in docs/status/README.md
    readme = (HERE / "README.md").read_text(encoding="utf-8")
    if B.node_table(man) not in readme:
        fail("NODE", "docs/status/README.md node table differs from nodes.yaml "
                     "(print it with python3 docs/status/build.py --node-table)")
    # directories vs git ls-tree HEAD gates/experiments/
    exp_nodes = {n["dir"].split("/")[-1]: n for n in man["nodes"] if n["dir"] and n["dir"].startswith("gates/experiments/")}
    for ref in ("HEAD",):
        listing = git("ls-tree", ref, "gates/experiments/")
        dirs = [l.split("\t", 1)[1].split("/")[-1] for l in listing.splitlines() if l.split()[1] == "tree"]
        plain_dirs = [d for d in dirs if not d.startswith("r3_")]
        if len(plain_dirs) != 21:
            fail("NODE", f"{ref} has {len(plain_dirs)} gates/experiments directories other than r3_*, the page expects 21")
        for d in dirs:
            if d in exp_nodes:
                continue
            if d == "r3_acceptance":
                continue  # maps to the round 3 parent
            m = re.match(r"^r3_([a-z0-9]+)_", d)
            if m and m.group(1) in R3_PREFIX:
                continue  # maps to that round 3 item
            fail("NODE", f"gates/experiments/{d} ({ref}) has no node in nodes.yaml or docs/status/README.md")
        for d, n in exp_nodes.items():
            if d not in dirs:
                fail("NODE", f"{n['id']}: {n['dir']} is not in {ref}")
        if True:
            missing = [d for d in plain_dirs if d not in exp_nodes]
            if missing:
                fail("NODE", f"directories without a node: {missing}")
    if "probe" not in man["ids"] or man["ids"]["probe"]["parent"] is None:
        fail("NODE", "the probe node is missing")
    acc = man["ids"].get("acceptance")
    if not acc or acc["parent"] != "s5":
        fail("NODE", "acceptance must sit under stage 5")


def check_status(man, page_nodes, sections):
    stubs = stub_dirs()
    for e in page_nodes:
        n = man["ids"].get(e.attrs.get("data-node"))
        if n and e.attrs.get("data-status") != n["status"]:
            fail("STATUS", f"{n['id']}: page box says {e.attrs.get('data-status')!r}, nodes.yaml says {n['status']!r}")
    for nid, s in sections.items():
        n = man["ids"].get(nid)
        if n and s.attrs.get("data-status") != n["status"]:
            fail("STATUS", f"{nid}: panel says {s.attrs.get('data-status')!r}, nodes.yaml says {n['status']!r}")
        pills = s.find(lambda x: "pill" in x.cls())
        if n and (not pills or pills[0].attrs.get("data-status") != n["status"]):
            fail("STATUS", f"{nid}: panel status pill does not show {n['status']!r}")
    items = [man["ids"][i] for i in ROUND3_ORDER if i in man["ids"]]
    for n in man["nodes"]:
        nid, st = n["id"], n["status"]
        d = ROOT / n["dir"] if n["dir"] else None
        if st not in STATUSES:
            fail("STATUS", f"{nid}: unknown status {st!r}")
        if st in ("stub", "not run", "planned") and n["numbers"]:
            fail("STATUS", f"{nid}: a {st} node shows numbers")
        if nid == "r3":
            want = "done" if all(i["status"] == "done" for i in items) else "in progress"
            if st != want:
                fail("STATUS", f"r3: round 3 is {st!r} but its six items make it {want!r}")
            continue
        if st == "in progress":
            fail("STATUS", f"{nid}: only the round 3 parent may be in progress")
        elif st == "done":
            if not n["results"]:
                fail("STATUS", f"{nid}: done but lists no result files")
            for f in n["results"]:
                if not (ROOT / f).exists():
                    fail("STATUS", f"{nid}: done but {f} does not exist")
        elif st == "stub":
            name = n["dir"].split("/")[-1] if n["dir"] else None
            if not name or not stubs.get(name):
                fail("STATUS", f"{nid}: stub but its gates/README.md §1 row does not say stub")
            if d and (d / "results").exists():
                fail("STATUS", f"{nid}: stub but {n['dir']}/results exists")
        elif st == "not run":
            if not d or not (d / "gen_jobs.py").exists():
                fail("STATUS", f"{nid}: not run but {n['dir']}/gen_jobs.py does not exist")
            if d and (d / "results").exists():
                fail("STATUS", f"{nid}: not run but {n['dir']}/results exists")
            if not n["note"]:
                fail("STATUS", f"{nid}: not run needs a ko/en note with the reason")
        elif st == "planned":
            if n["parent"] != "r3":
                fail("STATUS", f"{nid}: only a round 3 item may be planned")
            want = ROUND3_RESULTS.get(nid)
            if sorted(n["results"]) != sorted(want or []):
                fail("STATUS", f"{nid}: planned result files {n['results']} != {want}")
            for f in n["results"]:
                if (ROOT / f).exists():
                    fail("STATUS", f"{nid}: planned but {f} exists: set it to done, add its numbers and rebuild")
        if n["parent"] == "r3" and sorted(n["results"]) != sorted(ROUND3_RESULTS.get(nid, [])):
            fail("STATUS", f"{nid}: result files {n['results']} != {ROUND3_RESULTS.get(nid)}")
    if man["ids"].get("r3_c3", {}).get("status") != "done" and (ROOT / "results/c3_feasible.json").exists():
        fail("STATUS", "r3_c3: results/c3_feasible.json exists, so C3 is done")


MERGE_RE = re.compile(r"^Merge pull request #(\d+) ")


def check_prs(man, sections):
    """A written PR is checked only once its merge is in HEAD's first-parent history."""
    merged = {int(m.group(1)) for m in (MERGE_RE.match(x) for x in
                                         git("log", "--first-parent", "--format=%s", "HEAD").splitlines()) if m}
    for n in man["nodes"]:
        out = git("log", "--first-parent", "--diff-filter=A", "--format=%s", "HEAD", "--", *n["files"])
        adds = [int(m.group(1)) for m in (MERGE_RE.match(x) for x in out.splitlines()) if m]
        earliest = adds[-1] if adds else None
        if n["pr"] is not None and n["pr"] in merged and n["pr"] != earliest:
            fail("PR", f"{n['id']}: nodes.yaml says PR #{n['pr']}, but the earliest merge on HEAD adding its files is "
                       f"{'#' + str(earliest) if earliest else 'none (leave pr out)'}")
        if n["pr"] is None and earliest is not None:
            fail("PR", f"{n['id']}: nodes.yaml has no pr, but merge PR #{earliest} on HEAD adds its files")
        s = sections.get(n["id"])
        if s is not None:
            kv = [k for k in s.find(lambda x: x.tag == "div" and x.attrs.get("data-key") == "pr")]
            dd = [x for x in kv[0].elems() if x.tag == "dd"] if kv else []
            shown = dd[0].text().strip() if dd else None
            want = f"#{n['pr']}" if n["pr"] else "—"
            if shown != want:
                fail("PR", f"{n['id']}: the panel shows PR {shown!r}, nodes.yaml says {want!r}")


def check_panels(man, sections, info_dates):
    for n in man["nodes"]:
        s = sections.get(n["id"])
        if s is None:
            fail("PANEL", f"{n['id']}: no side-panel section")
            continue
        kvs = [k for k in s.find(lambda x: x.tag == "div" and "kv" in x.cls())]
        keys = [k.attrs.get("data-key") for k in kvs if k.attrs.get("data-key") in PANEL_KEYS]
        if keys != PANEL_KEYS:
            fail("PANEL", f"{n['id']}: panel keys {keys} != {PANEL_KEYS}")
        for k in kvs:
            key = k.attrs.get("data-key")
            dd = [x for x in k.elems() if x.tag == "dd"]
            dt = [x for x in k.elems() if x.tag == "dt"]
            if not dd or not dt or not dd[0].text().strip():
                fail("PANEL", f"{n['id']}: panel key {key!r} is empty (use —)")
                continue
            val = dd[0].text().strip()
            if key == "date" and not re.match(r"^(\d{4}-\d{2}-\d{2}|—)$", val):
                fail("PANEL", f"{n['id']}: date {val!r}")
            if key == "pr" and not re.match(r"^(#\d+|—)$", val):
                fail("PANEL", f"{n['id']}: PR {val!r}")
            if key == "date":
                info_dates[n["id"]] = None if val == "—" else val


def check_numbers(man, sections):
    cache = {}
    for n in man["nodes"]:
        s = sections.get(n["id"])
        if s is None:
            continue
        rows = s.find(lambda x: x.tag == "tr" and "data-num-file" in x.attrs)
        got = [(r.attrs["data-num-file"], r.attrs["data-num-path"], r.attrs.get("data-num-op") or None,
                r.attrs["data-num-format"]) for r in rows]
        want = [(q["file"], q["path"], q["op"], q["format"]) for q in n["numbers"]]
        if got != want:
            fail("NUM", f"{n['id']}: page numbers {got} != nodes.yaml {want}")
        for r, (f, p, op, form) in zip(rows, got):
            if not re.match(r"^(results/[^/]+|gates/experiments/[^/]+/results/[^/]+)\.jsonl?$", f):
                fail("NUM", f"{n['id']}: {f} is not an allowed result file")
                continue
            try:
                v = fmt(read_number(f, p, op, cache), form)
            except (OSError, ValueError, KeyError) as e:
                fail("NUM", f"{n['id']}: {f}: {p}: {e}")
                continue
            cell = [c for c in r.elems() if "v" in c.cls()]
            shown = cell[0].text().strip() if cell else None
            if shown != v:
                fail("NUM", f"{n['id']}: {f}: {p} shows {shown!r}, the file gives {v!r}")
        if not n["numbers"] and n["dir"] and (ROOT / n["dir"] / "results" / "summary.md").exists():
            want_link = n["dir"] + "/results/summary.md"
            if want_link not in [l["path"] for l in n["links"]]:
                fail("NUM", f"{n['id']}: has no numbers, so it must link {want_link}")


def check_links(root, man, files, dirs):
    prs = {n["pr"] for n in man["nodes"] if n["pr"]}
    allowed_ext = {"https://hangeul.pstatic.net/hangeul_static/css/nanum-square-neo.css",
                   "https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;700&display=swap",
                   "https://fonts.googleapis.com", "https://fonts.gstatic.com"}
    for e in root.iter():
        if "src" in e.attrs:
            fail("LINK", f"<{e.tag} src=...> is not allowed: the page has no local or remote assets besides fonts")
        href = e.attrs.get("href")
        if href is None:
            continue
        m = re.match(rf"^{re.escape(REPO_URL)}/(blob|tree)/main/(.+)$", href)
        p = re.match(rf"^{re.escape(REPO_URL)}/pull/(\d+)$", href)
        if m:
            kind, path = m.groups()
            if kind == "blob" and path not in files:
                fail("LINK", f"{href}: {path} is not a file in the committed tree")
            if kind == "tree" and path not in dirs:
                fail("LINK", f"{href}: {path} is not a directory in the committed tree")
        elif p:
            if int(p.group(1)) not in prs:
                fail("LINK", f"{href}: no node in nodes.yaml has pr {p.group(1)}")
        elif e.tag == "link" and href in allowed_ext:
            pass
        else:
            fail("LINK", f"unexpected link {href!r}")
    for n in man["nodes"]:
        if not n["links"]:
            fail("LINK", f"{n['id']}: no GitHub links")
        for l in n["links"]:
            if l["path"] not in files and l["path"] not in dirs:
                fail("LINK", f"{n['id']}: link target {l['path']} is not in the committed tree")


def check_edges(man, root, B):
    gr = (ROOT / "gates" / "README.md").read_text(encoding="utf-8")
    dag = mermaid(gr)
    if not dag:
        fail("EDGE", "gates/README.md §2 has no mermaid edges")
        return
    by_m = {}
    for n in man["nodes"]:
        if n["mermaid"]:
            if n["mermaid"] in by_m:
                fail("EDGE", f"mermaid id {n['mermaid']} is used by two nodes")
            by_m[n["mermaid"]] = n["id"]
    want = set()
    for a, b, opt in dag:
        if a not in by_m or b not in by_m:
            fail("EDGE", f"gates/README.md §2 node {a if a not in by_m else b} has no node")
            continue
        want.add((by_m[a], by_m[b], "dag", opt))
    if man["round3_order"] != ROUND3_ORDER:
        fail("EDGE", f"round3_order is {man['round3_order']}, not C3→C4→C2→C1→N2→pilot→sweep")
    for a, b in zip(ROUND3_ORDER, ROUND3_ORDER[1:]):
        want.add((a, b, "round3", False))
    base = {(a, b) for a, b, _, _ in want}
    seen = set()
    for e in man["extra"]:
        a, b = e["from"], e["to"]
        if a == b:
            fail("EDGE", f"extra edge {a} -> {b} is a loop")
        if (a, b) in base:
            fail("EDGE", f"extra edge {a} -> {b} duplicates a DAG or round 3 edge")
        if (b, a) in base:
            fail("EDGE", f"extra edge {a} -> {b} reverses a DAG or round 3 edge")
        if (a, b) in seen:
            fail("EDGE", f"extra edge {a} -> {b} is listed twice")
        seen.add((a, b))
        for k in ("ko", "en"):
            if not e["reason"].get(k, "").strip():
                fail("TEXT", f"extra edge {a} -> {b} has no {k} reason")
        want.add((a, b, "extra", False))
    got = set()
    for p in root.find(lambda x: x.tag == "path" and "data-kind" in x.attrs):
        got.add((p.attrs["data-from"], p.attrs["data-to"], p.attrs["data-kind"], p.attrs.get("data-optional") == "1"))
    for e in sorted(want - got):
        fail("EDGE", f"the page does not draw {e[0]} -> {e[1]} ({e[2]})")
    for e in sorted(got - want):
        fail("EDGE", f"the page draws {e[0]} -> {e[1]} ({e[2]}), which is not a DAG, round 3 or listed extra edge")
    # the adjacency embedded for hover highlighting equals the manifest edges
    ids = [n["id"] for n in man["nodes"]]
    want_out = {k: sorted({b for a, b, _, _ in want if a == k}) for k in sorted(ids)}
    gj = [e for e in root.iter() if e.tag == "script" and e.attrs.get("id") == "graph"]
    try:
        emb = json.loads(gj[0].text()) if gj else None
    except ValueError:
        emb = None
    if emb != {"out": want_out}:
        fail("EDGE", "the embedded adjacency (script#graph) does not equal the DAG, round 3 and listed extra edges")
    elif gj[0].text() != json.dumps(emb, sort_keys=True, separators=(",", ":")):
        fail("EDGE", "the embedded adjacency is not in sorted canonical JSON")
    inn = {k: [a for a in ids if k in want_out[a]] for k in ids}
    for n in man["nodes"]:
        members = [k["id"] for k in man["nodes"] if k["parent"] == n["id"]] or [n["id"]]

        def reach(g):
            seen, st = set(), list(members)
            while st:
                for v in g[st.pop()]:
                    if v not in seen:
                        seen.add(v)
                        st.append(v)
            return len(seen - set(members))
        sec = [x for x in root.iter() if x.tag == "section" and x.attrs.get("data-panel") == n["id"]]
        rp = sec[0].find(lambda x: "reach" in x.cls()) if sec else []
        if not rp or (rp[0].attrs.get("data-up"), rp[0].attrs.get("data-down")) != (str(reach(inn)), str(reach(want_out))):
            fail("EDGE", f"{n['id']}: panel upstream/downstream counts do not match the edges")
    # cycle check over every edge
    adj = {}
    for a, b, _, _ in want:
        adj.setdefault(a, []).append(b)
    state = {}

    def visit(u, stack):
        state[u] = 1
        for v in adj.get(u, []):
            if state.get(v) == 1:
                fail("EDGE", f"edges form a cycle: {' -> '.join(stack + [u, v])}")
            elif not state.get(v):
                visit(v, stack + [u])
        state[u] = 2
    for u in sorted(adj):
        if not state.get(u):
            visit(u, [])


def check_text(root, man, page_nodes, sections):
    body = [e for e in root.iter() if e.tag == "body"]
    if not body:
        fail("TEXT", "no <body>")
        return

    def walk(e, ok):
        if e.tag in ("script", "style"):
            return
        ok = ok or "ko" in e.cls() or "en" in e.cls() or "data-plain" in e.attrs
        for k in e.kids:
            if isinstance(k, str):
                if k.strip() and not ok:
                    fail("TEXT", f"text outside a ko/en pair: {k.strip()[:60]!r} in <{e.tag}>")
            else:
                walk(k, ok)
    walk(body[0], False)
    for e in body[0].iter():
        sib = e.parent.elems()
        i = sib.index(e)
        if "ko" in e.cls():
            nxt = sib[i + 1] if i + 1 < len(sib) else None
            if nxt is None or "en" not in nxt.cls() or nxt.tag != e.tag:
                fail("TEXT", f"Korean text without an English twin: {e.text()[:60]!r}")
            if not e.text().strip():
                fail("TEXT", "empty Korean text")
        if "en" in e.cls():
            prv = sib[i - 1] if i > 0 else None
            if prv is None or "ko" not in prv.cls():
                fail("TEXT", f"English text without a Korean twin: {e.text()[:60]!r}")
            if not e.text().strip():
                fail("TEXT", "empty English text")
    alltext = body[0].text()
    for m in VERDICT_RE.finditer(re.sub(r"<script.*?</script>", "", alltext, flags=re.S)):
        fail("TEXT", f"verdict word {m.group(0)!r} on the page (numbers only)")
    for e in page_nodes:
        n = man["ids"].get(e.attrs.get("data-node"))
        if not n:
            continue
        for lang in ("ko", "en"):
            spans = e.find(lambda x: lang in x.cls())
            if not spans or spans[0].text() != n["label"][lang]:
                fail("TEXT", f"{n['id']}: the box does not show the {lang} label from nodes.yaml")
        s = sections.get(n["id"])
        if s is None:
            continue
        txt = {lang: [x.text() for x in s.find(lambda x: lang in x.cls())] for lang in ("ko", "en")}
        for key in ("label", "question", "note"):
            if n[key]:
                for lang in ("ko", "en"):
                    if n[key][lang] not in txt[lang]:
                        fail("TEXT", f"{n['id']}: panel lacks the {lang} {key}")
    for tag in ("html",):
        h = [e for e in root.iter() if e.tag == tag]
        if not h or h[0].attrs.get("lang") not in ("ko", "en"):
            fail("TEXT", "<html> needs lang")
    btn = {e.attrs.get("data-lang-btn") for e in root.iter() if "data-lang-btn" in e.attrs}
    if btn != {"ko", "en"}:
        fail("TEXT", "the KO/EN toggle buttons are missing")


def css_decls(css):
    """[(selector, prop, value)] for a flat stylesheet; @media blocks are flattened."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        sel = m.group(1).strip()
        sel = re.sub(r"^@media[^{]*\{", "", sel).strip()
        for d in m.group(2).split(";"):
            if ":" in d:
                p, v = d.split(":", 1)
                out.append((sel, p.strip().lower(), v.strip()))
    return out


LEN_RE = re.compile(r"^-?\d*\.?\d+(px|em|rem)?$")


def check_style(root, page_text):
    styles = [e.text() for e in root.iter() if e.tag == "style"]
    if len(styles) != 1:
        fail("STYLE", f"expected one inline <style>, found {len(styles)}")
        return
    if "@import" in styles[0] or "@font-face" in styles[0] or re.search(r"url\((?!#[\w-]+\))", styles[0]):
        fail("STYLE", "the stylesheet loads assets itself (@import, @font-face or url()); fonts come from the CDN links")
    decls = css_decls(styles[0])
    inline = []
    for e in root.iter():
        if "style" in e.attrs:
            for d in e.attrs["style"].split(";"):
                if ":" in d:
                    p, v = d.split(":", 1)
                    inline.append((f"<{e.tag} style>", p.strip().lower(), v.strip()))
                    if p.strip().lower() not in ("left", "top", "width", "height"):
                        fail("STYLE", f"inline style {p.strip()} on <{e.tag}>: only left/top/width/height are allowed")
    var = {p: v for s, p, v in decls if s == ":root" and p.startswith("--")}
    if var.get("--ink", "").lower() != "#020024":
        fail("STYLE", "--ink is not #020024")
    if var.get("--cream", "").upper() != "#FAF9F6":
        fail("STYLE", "--cream is not #FAF9F6")
    bodyd = {p: v for s, p, v in decls if s == "body"}
    if bodyd.get("color") != "var(--ink)" or bodyd.get("background") != "var(--cream)":
        fail("STYLE", "body must use color var(--ink) on background var(--cream)")
    if bodyd.get("line-height") != "2.1":
        fail("STYLE", "body line-height is not 2.1")

    def resolve_var(v):
        for _ in range(5):
            v = re.sub(r"var\((--[\w-]+)\)", lambda m: var.get(m.group(1), m.group(0)), v)
        return v
    for s, p, v in decls + inline:
        if re.match(r"^border-(right|bottom)|^border-(inline-end|block-end)", p):
            fail("STYLE", f"{s} {{ {p} }}: borders only on the top and left")
        if p in ("border", "border-width", "border-style", "border-color", "border-block", "border-inline") \
                and v not in ("0", "none"):
            fail("STYLE", f"{s} {{ {p}: {v} }} draws every side: use border-top/border-left")
        if p == "outline" and v not in ("0", "none"):
            fail("STYLE", f"{s} {{ outline: {v} }} draws every side")
        if p == "box-shadow" or (p.startswith("--shadow")):
            for sh in re.split(r",(?![^(]*\))", resolve_var(v)):
                sh = sh.strip()
                if sh in ("none", ""):
                    continue
                lens = [t for t in re.sub(r"rgba?\([^)]*\)|#[0-9a-fA-F]+|inset", " ", sh).split() if LEN_RE.match(t)]
                if len(lens) < 3 or float(re.sub(r"[a-z]+$", "", lens[2])) != 0:
                    fail("STYLE", f"{s} {{ {p}: {v} }}: shadows need a 0 blur")
        if p == "filter" and "blur" in v:
            fail("STYLE", f"{s} {{ filter: {v} }}: no blur")
        if p == "border-radius":
            for t in v.split():
                num = float(re.sub(r"(px|%)$", "", t)) if re.match(r"^\d*\.?\d+(px)?$", t) else 99
                if num > 5:
                    fail("STYLE", f"{s} {{ border-radius: {v} }}: radii stay at most 5px")
    fams = [resolve_var(v) for s, p, v in decls if p == "font-family"] + [v for p, v in var.items() if p.startswith("--font")]
    if not any("NanumSquareNeo" in f and f.rstrip().endswith("sans-serif") for f in fams):
        fail("STYLE", "no NanumSquare Neo font-family with a system sans-serif fallback")
    if not any("IBM Plex Mono" in f and f.rstrip().endswith("monospace") for f in fams):
        fail("STYLE", "no IBM Plex Mono font-family with a system monospace fallback")
    links = [e.attrs.get("href") for e in root.iter() if e.tag == "link" and e.attrs.get("rel") == "stylesheet"]
    if links != ["https://hangeul.pstatic.net/hangeul_static/css/nanum-square-neo.css",
                 "https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;700&display=swap"]:
        fail("STYLE", f"font stylesheets must be the NanumSquare Neo CDN and Google Fonts IBM Plex Mono, got {links}")
    if re.search(r"data:|base64,", page_text):
        fail("STYLE", "embedded data: URI on the page")
    scripts = [e for e in root.iter() if e.tag == "script"]
    if len([e for e in scripts if "type" not in e.attrs]) != 1 or \
            [e.attrs.get("id") for e in scripts if e.attrs.get("type") == "application/json"] != ["graph"] or \
            any(e.attrs.get("type") not in (None, "application/json") for e in scripts):
        fail("STYLE", "expected one inline <script>")
    # legend shows every status style
    for sel, prop, val in decls:
        if sel.startswith(".panel") and prop == "position" and val == "fixed":
            fail("STYLE", f"{sel} {{ position: fixed }}: the panel must dock beside the diagram, not cover it")
    lay = [e for e in root.iter() if e.attrs.get("id") == "layout"]
    if not lay or [k.attrs.get("id") for k in lay[0].elems()] != ["scroller", "panel"]:
        fail("STYLE", "the diagram (#scroller) and the panel (#panel) must sit side by side in #layout")
    if not any(s == ".wrap" and p == "overflow" and v == "auto" for s, p, v in decls):
        fail("STYLE", "the diagram area must be its own scroll container (.wrap { overflow: auto })")
    lb = [e for e in root.iter() if e.tag == "section" and "legend-box" in e.cls()]
    titles = lb[0].find(lambda x: x.tag == "h2") if lb else []
    if not titles or [x.text() for x in titles[0].elems()] != ["범례", "Legend"]:
        fail("STYLE", "the legend box with its 범례 / Legend title is missing")
    elif not lb[0].find(lambda x: "data-legend-status" in x.attrs):
        fail("STYLE", "the legend box does not hold the status legend")
    hl = {e.attrs.get("data-legend-hl") for e in root.iter() if "data-legend-hl" in e.attrs}
    if hl != {"up", "down"}:
        fail("STYLE", "the legend lacks the upstream/downstream highlight colours")
    for v in ("--hl-up", "--hl-down"):
        if v not in var:
            fail("STYLE", f"no {v} highlight colour")
    leg = {e.attrs.get("data-legend-status") for e in root.iter() if "data-legend-status" in e.attrs}
    if leg != STATUSES:
        fail("STYLE", f"the legend shows {sorted(x for x in leg if x)}, not every status")
    for st, cls in (("done", "done"), ("in progress", "progress"), ("planned", "planned"), ("stub", "stub"), ("not run", "notrun")):
        if not any(s == f".pill.st-{cls}" for s, _, _ in decls):
            fail("STYLE", f"no pill style for {st}")


def readme_status(path, head, row_name, state_word, gone):
    t = (ROOT / path).read_text(encoding="utf-8")
    sec = section(t, head)
    if sec is None:
        fail("README", f"{path}: no Status section")
        return
    rows = [[c.strip() for c in l.strip().strip("|").split("|")] for l in sec.splitlines() if l.startswith("|")]
    r3 = [r for r in rows if r and r[0] == row_name]
    if not r3:
        fail("README", f"{path}: the Status table has no {row_name!r} row")
    elif state_word not in r3[0][-1]:
        fail("README", f"{path}: the {row_name!r} row does not say {state_word!r}")
    for k in range(8):
        if not [r for r in rows if r and r[0] == str(k)]:
            fail("README", f"{path}: the Status table lost stage {k}")
    if "(docs/status.html)" not in sec:
        fail("README", f"{path}: the Status section does not link docs/status.html")
    if "(results/round3.seed.yaml)" not in sec:
        fail("README", f"{path}: the Status section does not link results/round3.seed.yaml")
    if gone in t:
        fail("README", f"{path}: still says {gone!r}")


def main():
    B = load_build()
    try:
        man = B.load_manifest()
    except B.BuildError as e:
        print(e.args[0])
        return 1
    try:
        B.git_preflight()
    except B.BuildError as e:
        print(e.args[0])
        return 1
    built = check_stale(B)
    text = PAGE.read_text(encoding="utf-8") if PAGE.exists() else (built or "")
    root, errs = parse_html(text)
    for e in errs:
        fail("PANEL", f"HTML structure: {e}")
    page_nodes = root.find(lambda e: e.tag == "button" and "data-node" in e.attrs)
    sections = {}
    for s in root.find(lambda e: e.tag == "section" and "data-panel" in e.attrs):
        if s.attrs["data-panel"] in sections:
            fail("PANEL", f"{s.attrs['data-panel']}: two panel sections")
        sections[s.attrs["data-panel"]] = s
    files, dirs = tree_paths("HEAD")
    check_nodes(man, page_nodes, B)
    check_status(man, page_nodes, sections)
    dates = {}
    check_panels(man, sections, dates)
    check_numbers(man, sections)
    check_prs(man, sections)
    check_links(root, man, files, dirs)
    check_edges(man, root, B)
    check_text(root, man, page_nodes, sections)
    check_style(root, text)
    meta = [e.text() for e in root.iter() if "data-page-date" in e.attrs]
    nd = [d for d in dates.values() if d]
    if len(meta) != 1 or (nd and meta[0] != max(nd)):
        fail("PANEL", f"the page date {meta} is not the latest node date {max(nd) if nd else None!r}")
    r3s = man["ids"]["r3"]["status"] if "r3" in man["ids"] else "in progress"
    readme_status("README.md", r"^## Status\s*$", "Round 3", "in progress" if r3s == "in progress" else "done",
                  "The next experiments have not been chosen.")
    readme_status("README.ko.md", r"^## 진행 상황\s*$", "3차", "진행 중" if r3s == "in progress" else "완료",
                  "다음 실험은 아직 정하지 않았습니다.")
    for f in FAIL:
        print(f)
    if FAIL:
        print(f"\n{len(FAIL)} failures")
        return 1
    print(f"ok: 38 nodes, {len(root.find(lambda e: e.tag == 'path' and 'data-kind' in e.attrs))} edges, "
          "panels, numbers, links, text, style, READMEs; page equals a fresh build")
    return 0


if __name__ == "__main__":
    sys.exit(main())
