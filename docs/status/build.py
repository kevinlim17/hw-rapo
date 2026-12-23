#!/usr/bin/env python3
"""Build docs/status.html, the hw-rapo experiment-status page, from docs/status/nodes.yaml.

    python3 docs/status/build.py            write docs/status.html
    python3 docs/status/build.py --stdout   print the page instead
    python3 docs/status/build.py --node-table   print the node table for docs/status/README.md

Python 3 standard library only. Fails closed: any problem with the manifest, a result file, a JSON
path or git prints one line naming its rule and exits 1. Numbers come only from the JSON fields named
in nodes.yaml; PR numbers are written in nodes.yaml; dates come only from commits on HEAD (each git call
has a 30 s timeout; no remote ref is read). The output depends on nothing else, so two builds give identical bytes.
"""
import html
import json
import math
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "docs" / "status" / "nodes.yaml"
PAGE = ROOT / "docs" / "status.html"
GATES_README = ROOT / "gates" / "README.md"
REPO_URL = "https://github.com/kevinlim17/hw-rapo"
FONT_SANS_CSS = "https://hangeul.pstatic.net/hangeul_static/css/nanum-square-neo.css"
FONT_MONO_CSS = "https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;700&display=swap"
GIT_TIMEOUT = 30

STATUSES = ["done", "in progress", "planned", "stub", "not run"]
STATUS_CLASS = {"done": "done", "in progress": "progress", "planned": "planned", "stub": "stub", "not run": "notrun"}
STATUS_TEXT = {"done": ("완료", "done"), "in progress": ("진행 중", "in progress"), "planned": ("계획", "planned"),
               "stub": ("stub", "stub"), "not run": ("돌리지 않음", "not run")}
EDGE_KINDS = ["dag", "round3", "extra"]
FORMATS = {"int", "f2", "f3", "f4"}
NUMBER_FILE_RE = re.compile(r"^(results/[^/]+\.jsonl?|gates/experiments/[^/]+/results/[^/]+\.jsonl?)$")
ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
DASH = "—"
SEP = ' <span data-plain>·</span> '


class BuildError(Exception):
    """One failure line: RULE: message."""

    def __init__(self, rule, msg):
        super().__init__(f"{rule}: {msg}")
        self.rule = rule


# --------------------------------------------------------------------------- strict YAML subset parser

class Str(str):
    line = 0


class Map(dict):
    def __init__(self, line):
        super().__init__()
        self.line = line
        self.lines = {}


class Seq(list):
    def __init__(self, line):
        super().__init__()
        self.line = line


KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):(?: (.*))?$")


def _scalar(text, line):
    text = text.strip()
    if not text:
        raise BuildError("NODE", f"nodes.yaml:{line}: empty value")
    if text[0] == '"':
        if len(text) < 2 or text[-1] != '"':
            raise BuildError("NODE", f"nodes.yaml:{line}: unterminated double-quoted string")
        try:
            v = json.loads(text)
        except ValueError:
            raise BuildError("NODE", f"nodes.yaml:{line}: bad double-quoted string") from None
        if not isinstance(v, str):
            raise BuildError("NODE", f"nodes.yaml:{line}: bad double-quoted string")
        s = Str(v)
    elif text[0] == "[":
        if text[-1] != "]":
            raise BuildError("NODE", f"nodes.yaml:{line}: unterminated inline list")
        seq = Seq(line)
        inner = text[1:-1].strip()
        for part in (inner.split(",") if inner else []):
            seq.append(_scalar(part, line))
        return seq
    else:
        if text[0] in "'{&*!|>%@`" or ": " in text or " #" in text or text.endswith(":"):
            raise BuildError("NODE", f"nodes.yaml:{line}: unsupported plain scalar {text!r} (quote it)")
        s = Str(text)
    s.line = line
    return s


def parse_yaml(text):
    """Parse the subset used by nodes.yaml into Map/Seq/Str with line numbers."""
    toks = []  # (line, indent, kind, key, value) kind in {"key", "item"}
    for no, raw in enumerate(text.split("\n"), 1):
        if "\t" in raw:
            raise BuildError("NODE", f"nodes.yaml:{no}: tab character")
        line = raw.rstrip()
        stripped = line.lstrip(" ")
        if not stripped or stripped.startswith("#"):
            continue
        ind = len(line) - len(stripped)
        if stripped == "-" or stripped.startswith("- "):
            rest = stripped[2:].strip() if stripped != "-" else ""
            m = KEY_RE.match(rest) if rest else None
            if m:
                toks.append((no, ind, "item", None, None))
                toks.append((no, ind + 2, "key", m.group(1), m.group(2)))
            else:
                toks.append((no, ind, "item", None, rest or None))
        else:
            m = KEY_RE.match(stripped)
            if not m:
                raise BuildError("NODE", f"nodes.yaml:{no}: cannot parse {stripped!r}")
            toks.append((no, ind, "key", m.group(1), m.group(2)))

    pos = 0

    def block(ind):
        nonlocal pos
        if toks[pos][2] == "item":
            return seq(ind)
        return mapping(ind)

    def mapping(ind):
        nonlocal pos
        m = Map(toks[pos][0])
        while pos < len(toks) and toks[pos][1] == ind and toks[pos][2] == "key":
            no, _, _, key, val = toks[pos]
            if key in m:
                raise BuildError("NODE", f"nodes.yaml:{no}: duplicate key {key!r}")
            pos += 1
            if val is None:
                if pos >= len(toks) or toks[pos][1] <= ind:
                    raise BuildError("NODE", f"nodes.yaml:{no}: key {key!r} has no value")
                v = block(toks[pos][1])
            else:
                v = _scalar(val, no)
            m[key] = v
            m.lines[key] = no
        if pos < len(toks) and toks[pos][1] > ind:
            raise BuildError("NODE", f"nodes.yaml:{toks[pos][0]}: unexpected indentation")
        return m

    def seq(ind):
        nonlocal pos
        s = Seq(toks[pos][0])
        while pos < len(toks) and toks[pos][1] == ind and toks[pos][2] == "item":
            no, _, _, _, val = toks[pos]
            pos += 1
            if val is not None:
                s.append(_scalar(val, no))
            else:
                if pos >= len(toks) or toks[pos][1] <= ind:
                    raise BuildError("NODE", f"nodes.yaml:{no}: empty list item")
                s.append(block(toks[pos][1]))
        if pos < len(toks) and toks[pos][1] > ind:
            raise BuildError("NODE", f"nodes.yaml:{toks[pos][0]}: unexpected indentation")
        return s

    if not toks:
        raise BuildError("NODE", "nodes.yaml: empty manifest")
    if toks[0][1] != 0:
        raise BuildError("NODE", f"nodes.yaml:{toks[0][0]}: top level must not be indented")
    doc = mapping(0)
    if pos != len(toks):
        raise BuildError("NODE", f"nodes.yaml:{toks[pos][0]}: unexpected content")
    return doc


# --------------------------------------------------------------------------- manifest schema

TOP_KEYS = {"version", "round3_order", "nodes", "edges"}
NODE_KEYS = {"id", "parent", "row", "col", "status", "pr", "dir", "mermaid", "label", "question", "note",
             "results", "files", "numbers", "links"}
NODE_REQUIRED = {"id", "status", "label", "question", "files", "links"}
NUMBER_KEYS = {"file", "path", "op", "format", "label"}
LINK_KEYS = {"path", "label"}
EDGE_KEYS = {"from", "to", "reason"}


def _keys(m, allowed, required, what):
    if not isinstance(m, Map):
        raise BuildError("NODE", f"nodes.yaml:{getattr(m, 'line', '?')}: {what} must be a mapping")
    for k in m:
        if k not in allowed:
            raise BuildError("NODE", f"nodes.yaml:{m.lines[k]}: unknown key {k!r} in {what}")
    for k in sorted(required - set(m)):
        raise BuildError("NODE", f"nodes.yaml:{m.line}: {what} is missing {k!r}")


def _bi(m, key, what):
    v = m[key]
    if not isinstance(v, Map):
        raise BuildError("TEXT", f"nodes.yaml:{m.lines[key]}: {what} {key!r} must have ko and en")
    for k in v:
        if k not in ("ko", "en"):
            raise BuildError("NODE", f"nodes.yaml:{v.lines[k]}: unknown key {k!r} in {what} {key!r}")
    for k in ("ko", "en"):
        if k not in v or not isinstance(v[k], str) or not v[k].strip():
            raise BuildError("TEXT", f"nodes.yaml:{v.line}: {what} {key!r} is missing a {k} string")
    return {"ko": str(v["ko"]), "en": str(v["en"])}


def _strlist(m, key, what):
    v = m[key]
    if not isinstance(v, Seq) or not all(isinstance(x, str) for x in v):
        raise BuildError("NODE", f"nodes.yaml:{m.lines[key]}: {what} {key!r} must be a list of strings")
    return [str(x) for x in v]


def _relpath(p, line, rule="NODE"):
    if p.startswith("/") or ".." in p.split("/") or "\\" in p or p.endswith("/") or not p:
        raise BuildError(rule, f"nodes.yaml:{line}: path {p!r} must be relative to the repository root")
    if p.startswith("docs/") or p in ("README.md", "README.ko.md"):
        raise BuildError(rule, f"nodes.yaml:{line}: node files may not be docs/ or the top README ({p})")
    return p


def load_manifest(text=None):
    doc = parse_yaml(MANIFEST.read_text(encoding="utf-8") if text is None else text)
    _keys(doc, TOP_KEYS, TOP_KEYS, "the manifest")
    if doc["version"] != "1":
        raise BuildError("NODE", f"nodes.yaml:{doc.lines['version']}: version must be 1")
    nodes, ids = [], {}
    if not isinstance(doc["nodes"], Seq):
        raise BuildError("NODE", f"nodes.yaml:{doc.lines['nodes']}: nodes must be a list")
    for m in doc["nodes"]:
        _keys(m, NODE_KEYS, NODE_REQUIRED, "a node")
        nid = str(m["id"])
        if not ID_RE.match(nid):
            raise BuildError("NODE", f"nodes.yaml:{m.lines['id']}: bad id {nid!r}")
        if nid in ids:
            raise BuildError("NODE", f"nodes.yaml:{m.lines['id']}: duplicate id {nid!r}")
        st = str(m["status"])
        if st not in STATUSES:
            raise BuildError("STATUS", f"nodes.yaml:{m.lines['status']}: bad status {st!r} for {nid}"
                             f" (one of {', '.join(STATUSES)})")
        n = {"id": nid, "line": m.line, "status": st, "parent": str(m["parent"]) if "parent" in m else None,
             "dir": None, "mermaid": None, "label": _bi(m, "label", nid), "question": _bi(m, "question", nid),
             "note": _bi(m, "note", nid) if "note" in m else None, "files": [], "results": [],
             "numbers": [], "links": [], "row": 0, "col": 0}
        for k in ("dir", "mermaid"):
            if k in m:
                n[k] = str(m[k])
        if n["dir"]:
            _relpath(n["dir"], m.lines["dir"])
        n["pr"] = None
        if "pr" in m:
            if not re.match(r"^[1-9][0-9]*$", str(m["pr"])):
                raise BuildError("PR", f"nodes.yaml:{m.lines['pr']}: pr must be a PR number, got {m['pr']!r}")
            n["pr"] = int(m["pr"])
        for k in ("row", "col"):
            if k in m:
                if not str(m[k]).isdigit():
                    raise BuildError("NODE", f"nodes.yaml:{m.lines[k]}: {k} must be a small integer")
                n[k] = int(m[k])
        if n["col"] > 5:
            raise BuildError("NODE", f"nodes.yaml:{m.lines['col']}: col must be 0..5")
        n["files"] = [_relpath(p, m.lines["files"]) for p in _strlist(m, "files", nid)]
        if not n["files"]:
            raise BuildError("NODE", f"nodes.yaml:{m.lines['files']}: {nid} lists no files")
        if "results" in m:
            n["results"] = [_relpath(p, m.lines["results"]) for p in _strlist(m, "results", nid)]
        if "numbers" in m:
            if not isinstance(m["numbers"], Seq):
                raise BuildError("NODE", f"nodes.yaml:{m.lines['numbers']}: numbers must be a list")
            for q in m["numbers"]:
                _keys(q, NUMBER_KEYS, {"file", "path", "format", "label"}, f"a number of {nid}")
                f = str(q["file"])
                if not NUMBER_FILE_RE.match(f):
                    raise BuildError("NUM", f"nodes.yaml:{q.lines['file']}: {nid}: {f} is not results/*.json[l]"
                                     " or gates/experiments/*/results/*.json[l]")
                if str(q["format"]) not in FORMATS:
                    raise BuildError("NUM", f"nodes.yaml:{q.lines['format']}: {nid}: bad format {q['format']!r}")
                op = str(q["op"]) if "op" in q else None
                if op not in (None, "len"):
                    raise BuildError("NUM", f"nodes.yaml:{q.lines['op']}: {nid}: bad op {op!r}")
                n["numbers"].append({"file": f, "path": str(q["path"]), "op": op, "format": str(q["format"]),
                                     "label": _bi(q, "label", f"a number of {nid}"), "line": q.line})
        if not isinstance(m["links"], Seq):
            raise BuildError("NODE", f"nodes.yaml:{m.lines['links']}: links must be a list")
        for q in m["links"]:
            _keys(q, LINK_KEYS, LINK_KEYS, f"a link of {nid}")
            n["links"].append({"path": _relpath(str(q["path"]), q.lines["path"], "LINK"),
                               "label": _bi(q, "label", f"a link of {nid}")})
        ids[nid] = n
        nodes.append(n)
    for n in nodes:
        if n["parent"] is not None:
            p = ids.get(n["parent"])
            if p is None or p["parent"] is not None:
                raise BuildError("NODE", f"nodes.yaml:{n['line']}: {n['id']}: parent {n['parent']!r} is not a top-level node")
    order = doc["round3_order"]
    if not isinstance(order, Seq) or any(str(x) not in ids for x in order):
        raise BuildError("EDGE", f"nodes.yaml:{doc.lines['round3_order']}: round3_order must list node ids")
    edges = []
    if not isinstance(doc["edges"], Seq):
        raise BuildError("EDGE", f"nodes.yaml:{doc.lines['edges']}: edges must be a list")
    for q in doc["edges"]:
        _keys(q, EDGE_KEYS, EDGE_KEYS, "an edge")
        a, b = str(q["from"]), str(q["to"])
        for x, k in ((a, "from"), (b, "to")):
            if x not in ids:
                raise BuildError("EDGE", f"nodes.yaml:{q.lines[k]}: unknown node {x!r}")
        edges.append({"from": a, "to": b, "reason": _bi(q, "reason", f"edge {a}->{b}"), "line": q.line})
    return {"nodes": nodes, "ids": ids, "round3_order": [str(x) for x in order], "extra": edges}


# --------------------------------------------------------------------------- gates/README.md §2 DAG

MERMAID_EDGE = re.compile(r"^\s*([A-Za-z0-9_]+)(?:\[[^\]]*\])?\s*(-->|-\.[^.]*\.->|-\.->)\s*([A-Za-z0-9_]+)")


def mermaid_edges(text=None):
    """Edges of the first mermaid block under '## 2.' in gates/README.md: [(from, to, optional)]."""
    text = GATES_README.read_text(encoding="utf-8") if text is None else text
    m = re.search(r"^## 2\..*?```mermaid\n(.*?)```", text, re.S | re.M)
    if not m:
        raise BuildError("EDGE", "gates/README.md: no mermaid block in section 2")
    out = []
    for line in m.group(1).splitlines():
        e = MERMAID_EDGE.match(line)
        if e:
            out.append((e.group(1), e.group(3), e.group(2) != "-->"))
    if not out:
        raise BuildError("EDGE", "gates/README.md: section 2 mermaid block has no edges")
    return out


def all_edges(man, dag=None):
    """[(from, to, kind, optional, reason)] in a fixed order: DAG, round 3 order, extra."""
    by_m = {n["mermaid"]: n["id"] for n in man["nodes"] if n["mermaid"]}
    out = []
    for a, b, opt in (mermaid_edges() if dag is None else dag):
        if a not in by_m or b not in by_m:
            raise BuildError("EDGE", f"gates/README.md: mermaid node {a if a not in by_m else b!r} has no node in nodes.yaml")
        out.append((by_m[a], by_m[b], "dag", opt, None))
    o = man["round3_order"]
    for a, b in zip(o, o[1:]):
        out.append((a, b, "round3", False, None))
    for e in man["extra"]:
        out.append((e["from"], e["to"], "extra", False, e["reason"]))
    return out


# --------------------------------------------------------------------------- git

def git(*args):
    try:
        r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=GIT_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise BuildError("NODE", f"git {' '.join(args[:2])} took longer than {GIT_TIMEOUT} s") from None
    except OSError as e:
        raise BuildError("NODE", f"git is not available: {e}") from None
    if r.returncode != 0:
        raise BuildError("NODE", f"git {' '.join(args)} failed: {r.stderr.strip()[:200]}")
    return r.stdout


def git_preflight():
    try:
        shallow = git("rev-parse", "--is-shallow-repository").strip()
    except BuildError:
        raise BuildError("NODE", "not a git checkout: node dates need a full clone") from None
    if shallow != "false":
        raise BuildError("NODE", "shallow clone: node dates need full history (git fetch --unshallow)")


def node_date(files):
    out = git("log", "-1", "--format=%cs", "HEAD", "--", *files).strip()
    if out and not re.match(r"^\d{4}-\d{2}-\d{2}$", out):
        raise BuildError("NODE", f"git log gave an unexpected date {out[:40]!r}")
    return out or None


# --------------------------------------------------------------------------- numbers

SEL_RE = re.compile(r"^\[([^\]]+)\]$")


def _sel_value(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def resolve(data, path):
    """Follow a '/'-separated path; '[k=v,...]' selects the single matching list element."""
    cur = data
    for seg in path.split("/"):
        m = SEL_RE.match(seg)
        if m:
            conds = []
            for c in m.group(1).split(","):
                if "=" not in c:
                    raise KeyError(f"bad selector {seg}")
                k, v = c.split("=", 1)
                conds.append((k.strip(), v.strip()))
            if not isinstance(cur, list):
                raise KeyError(f"{seg} applied to a non-list")
            hits = [e for e in cur if isinstance(e, dict) and all(k in e and _sel_value(e[k]) == v for k, v in conds)]
            if len(hits) != 1:
                raise KeyError(f"{seg} matches {len(hits)} elements, not 1")
            cur = hits[0]
        elif isinstance(cur, list):
            if not seg.isdigit() or int(seg) >= len(cur):
                raise KeyError(f"no list index {seg}")
            cur = cur[int(seg)]
        elif isinstance(cur, dict):
            if seg not in cur:
                raise KeyError(f"no key {seg}")
            cur = cur[seg]
        else:
            raise KeyError(f"cannot descend into {type(cur).__name__} at {seg}")
    return cur


def load_json(rel, cache, nid):
    if rel not in cache:
        p = ROOT / rel
        try:
            text = p.read_text(encoding="utf-8")
            if rel.endswith(".jsonl"):
                cache[rel] = [json.loads(x) for x in text.splitlines() if x.strip()]
            else:
                cache[rel] = json.loads(text)
        except (OSError, ValueError) as e:
            raise BuildError("NUM", f"{nid}: {rel} does not parse: {str(e)[:120]}") from None
    return cache[rel]


def number_value(q, cache, nid):
    data = load_json(q["file"], cache, nid)
    try:
        v = resolve(data, q["path"])
    except KeyError as e:
        raise BuildError("NUM", f"{nid}: {q['file']}: JSON path {q['path']} does not exist ({e.args[0]})") from None
    if q["op"] == "len":
        if not isinstance(v, (list, dict)):
            raise BuildError("NUM", f"{nid}: {q['file']}: {q['path']} is not a list, so len does not apply")
        v = len(v)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise BuildError("NUM", f"{nid}: {q['file']}: {q['path']} is not a finite number ({str(v)[:40]})")
    return v


def fmt_number(v, f, nid="?", path="?"):
    if f == "int":
        if v != int(v):
            raise BuildError("NUM", f"{nid}: {path} = {v} is not an integer")
        return str(int(v))
    return f"{v:.{int(f[1])}f}"


# --------------------------------------------------------------------------- layout

X0, STAGE_W = 24, 196
CX0, COL_W, GAP_X = 244, 150, 32
BOX_H, ROW_GAP = 92, 48
PAD_T, PAD_B, BAND_GAP = 44, 36, 64
WIDTH = CX0 + 6 * COL_W + 5 * GAP_X + 32


def layout(man):
    tops = [n for n in man["nodes"] if n["parent"] is None]
    boxes, bands, y = {}, [], 24
    for t in tops:
        kids = [n for n in man["nodes"] if n["parent"] == t["id"]]
        rows = max([k["row"] for k in kids], default=0) + 1
        inner = rows * BOX_H + (rows - 1) * ROW_GAP
        h = PAD_T + inner + PAD_B
        bands.append({"id": t["id"], "y": y, "h": h})
        boxes[t["id"]] = {"x": X0, "y": y + PAD_T, "w": STAGE_W, "h": inner, "row": None, "col": None, "band": t["id"]}
        seen = set()
        for k in kids:
            if (k["row"], k["col"]) in seen:
                raise BuildError("NODE", f"nodes.yaml:{k['line']}: {k['id']} shares row/col with another node")
            seen.add((k["row"], k["col"]))
            boxes[k["id"]] = {"x": CX0 + k["col"] * (COL_W + GAP_X), "y": y + PAD_T + k["row"] * (BOX_H + ROW_GAP),
                              "w": COL_W, "h": BOX_H, "row": k["row"], "col": k["col"], "band": t["id"]}
        y += h + BAND_GAP
    return boxes, bands, y


def _blocked_v(x, y1, y2, boxes, skip):
    lo, hi = min(y1, y2), max(y1, y2)
    return any(b["x"] - 4 <= x <= b["x"] + b["w"] + 4 and b["y"] < hi and b["y"] + b["h"] > lo
               for k, b in boxes.items() if k not in skip)


def _blocked_h(y, x1, x2, boxes, skip):
    lo, hi = min(x1, x2), max(x1, x2)
    return any(b["y"] - 4 <= y <= b["y"] + b["h"] + 4 and b["x"] < hi and b["x"] + b["w"] > lo
               for k, b in boxes.items() if k not in skip)


def route(edges, boxes):
    """Orthogonal paths. Returns {(from, to): 'd' string}. Deterministic."""
    plan = []
    for a, b, kind, opt, _ in edges:
        S, T = boxes[a], boxes[b]
        if S["band"] == T["band"] and S["row"] == T["row"] and S["row"] is not None:
            if T["col"] == S["col"] + 1:
                plan.append((a, b, "side", None))
            else:
                plan.append((a, b, "arc", None))
        elif T["y"] > S["y"] + S["h"]:
            plan.append((a, b, "down", None))
        else:
            raise BuildError("EDGE", f"edge {a} -> {b} points upwards; move the nodes so it points down or right")
    # anchor offsets: spread edges leaving a bottom/top and entering a top
    slots = {}
    for a, b, how, _ in plan:
        if how == "down":
            slots.setdefault((a, "bottom"), []).append((boxes[b]["x"], b))
            slots.setdefault((b, "top"), []).append((boxes[a]["x"], a))
        elif how == "arc":
            slots.setdefault((a, "top"), []).append((boxes[b]["x"], b))
            slots.setdefault((b, "top"), []).append((boxes[a]["x"], a))
    off = {}
    for (nid, side), lst in slots.items():
        lst.sort()
        n = len(lst)
        for i, (_, other) in enumerate(lst):
            off[(nid, side, other)] = (i - (n - 1) / 2) * 12
    lanes, paths, hseq = {}, {}, {}
    for a, b, how, _ in plan:
        S, T = boxes[a], boxes[b]
        if how == "side":
            y = S["y"] + S["h"] / 2
            d = f"M{S['x'] + S['w']:.1f},{y:.1f} H{T['x']:.1f}"
        elif how == "arc":
            sx = S["x"] + S["w"] / 2 + off[(a, "top", b)]
            tx = T["x"] + T["w"] / 2 + off[(b, "top", a)]
            k = hseq[(S["band"], S["row"], "up")] = hseq.get((S["band"], S["row"], "up"), -1) + 1
            yu = S["y"] - 12 - 6 * (k % 3)
            d = f"M{sx:.1f},{S['y']:.1f} V{yu:.1f} H{tx:.1f} V{T['y']:.1f}"
        else:
            sx = S["x"] + S["w"] / 2 + off[(a, "bottom", b)]
            tx = T["x"] + T["w"] / 2 + off[(b, "top", a)]
            sb, tt = S["y"] + S["h"], T["y"]
            k1 = hseq[(a, "below")] = hseq.get((a, "below"), -1) + 1
            yb = sb + 12 + 6 * (k1 % 3)
            ya = tt - 12
            skip = {a, b}
            if not _blocked_v(sx, sb, ya, boxes, skip) and not _blocked_h(ya, sx, tx, boxes, skip):
                d = f"M{sx:.1f},{sb:.1f} V{ya:.1f} H{tx:.1f} V{tt:.1f}"
            elif not _blocked_h(yb, sx, tx, boxes, skip) and not _blocked_v(tx, yb, tt, boxes, skip):
                d = f"M{sx:.1f},{sb:.1f} V{yb:.1f} H{tx:.1f} V{tt:.1f}"
            else:
                col = T["col"] if T["col"] is not None else 0
                lane = (col, )
                k2 = lanes[lane] = lanes.get(lane, -1) + 1
                lx = CX0 + col * (COL_W + GAP_X) - GAP_X / 2 + (k2 % 4 - 1.5) * 6
                d = f"M{sx:.1f},{sb:.1f} V{yb:.1f} H{lx:.1f} V{ya:.1f} H{tx:.1f} V{tt:.1f}"
        paths[(a, b)] = d
    return paths


# --------------------------------------------------------------------------- HTML

def esc(s):
    return html.escape(str(s), quote=True)


def bi(t, tag="span"):
    return f'<{tag} class="ko" lang="ko">{esc(t["ko"])}</{tag}><{tag} class="en" lang="en">{esc(t["en"])}</{tag}>'


def bi_raw(ko, en, tag="span"):
    return bi({"ko": ko, "en": en}, tag)


def plain(s, cls="mono"):
    return f'<span class="{cls}" data-plain>{esc(s)}</span>'


def blob(path):
    kind = "tree" if (ROOT / path).is_dir() else "blob"
    return f"{REPO_URL}/{kind}/main/{path}"


def pill(status):
    ko, en = STATUS_TEXT[status]
    return f'<span class="pill st-{STATUS_CLASS[status]}" data-status="{esc(status)}">{bi_raw(ko, en)}</span>'


CSS = """
:root {
  --ink: #020024;
  --cream: #FAF9F6;
  --gray: #C4C4C4;
  --paper: #FFFFFF;
  --st-done: #16a34a;
  --st-progress: #2563eb;
  --st-planned: #7c3aed;
  --st-stub: #ca8a04;
  --st-notrun: #374151;
  --edge-dag: #020024;
  --edge-round3: #db2777;
  --edge-extra: #0891b2;
  --hl-up: #ea580c;
  --hl-down: #0d9488;
  --shadow-lg: 8px 16px 0 0 rgba(2,0,36,.30);
  --shadow-md: 6px 6px 0 0 rgba(2,0,36,.30);
  --shadow-sm: 4px 4px 0 0 rgba(2,0,36,.30);
  --font-sans: "NanumSquareNeo", "NanumSquareNeoVariable", system-ui, -apple-system, "Apple SD Gothic Neo", "Malgun Gothic", "Noto Sans KR", sans-serif;
  --font-bold: "NanumSquareNeoBold", "NanumSquareNeo", system-ui, -apple-system, "Apple SD Gothic Neo", "Malgun Gothic", "Noto Sans KR", sans-serif;
  --font-heavy: "NanumSquareNeoHeavy", "NanumSquareNeoExtraBold", "NanumSquareNeo", system-ui, -apple-system, "Apple SD Gothic Neo", "Malgun Gothic", "Noto Sans KR", sans-serif;
  --font-mono: "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
}
* { box-sizing: border-box; }
html { background: var(--cream); }
body { margin: 0; color: var(--ink); background: var(--cream); font-family: var(--font-sans); font-size: 15px; line-height: 2.1; display: flex; flex-direction: column; height: 100vh; height: 100dvh; overflow: hidden; }
body.lang-ko .en, body.lang-en .ko { display: none; }
a { color: var(--ink); text-decoration: underline; text-decoration-thickness: 1px; text-underline-offset: 3px; }
.mono { font-family: var(--font-mono); }
header.top { flex: 0 0 auto; padding: 22px 32px 6px 32px; display: flex; flex-wrap: wrap; gap: 16px 40px; align-items: flex-start; }
header.top h1 { margin: 0; font-family: var(--font-heavy); font-weight: 900; font-size: 30px; line-height: 1.4; letter-spacing: -0.01em; }
header.top .sub { margin: 4px 0 0 0; max-width: 760px; }
.meta { font-size: 13px; }
.toggle { display: flex; gap: 0; margin-left: auto; }
.toggle button { font-family: var(--font-mono); font-size: 13px; font-weight: 500; padding: 4px 14px; background: var(--paper); color: var(--ink); cursor: pointer; border: 0; border-top: 2px solid var(--ink); border-left: 2px solid var(--ink); border-radius: 0; box-shadow: var(--shadow-sm); line-height: 1.8; }
.toggle button[aria-pressed="true"] { background: var(--ink); color: var(--cream); }
.legend-box { flex: 0 0 auto; margin: 6px 32px 18px 32px; padding: 14px 18px; background: var(--paper); border-top: 2px solid var(--ink); border-left: 2px solid var(--ink); box-shadow: 4px 4px 0 0 rgba(2,0,36,.30); }
.legend-box h2 { margin: 0 0 6px 0; font-family: var(--font-bold); font-weight: 700; font-size: 14px; line-height: 1.6; }
.legend { display: flex; flex-direction: column; gap: 4px; font-size: 13px; line-height: 1.8; }
.legend .group { display: flex; flex-wrap: wrap; gap: 4px 16px; align-items: center; }
.legend .group > .ttl { flex: 0 0 96px; }
.legend .ttl { font-family: var(--font-sans); font-weight: 400; font-size: 12px; letter-spacing: .04em; text-transform: uppercase; color: rgba(2,0,36,.62); }
.swatch { display: inline-block; width: 30px; height: 0; vertical-align: middle; margin-right: 6px; border-top: 2px solid var(--edge-dag); }
.swatch.opt { border-top-style: dashed; }
.swatch.round3 { border-top: 3px solid var(--edge-round3); }
.swatch.extra { border-top: 2px dotted var(--edge-extra); }
.pill { display: inline-block; font-family: var(--font-mono); font-size: 11px; font-weight: 500; line-height: 1.6; padding: 0 7px; border-radius: 5px; color: var(--paper); white-space: nowrap; }
.pill.st-done { background: var(--st-done); }
.pill.st-progress { background: var(--st-progress); }
.pill.st-planned { background: var(--paper); color: var(--st-planned); border-top: 2px solid var(--st-planned); border-left: 2px solid var(--st-planned); }
.pill.st-stub { background: var(--st-stub); }
.pill.st-notrun { background: var(--paper); color: var(--st-notrun); border-top: 2px solid var(--st-notrun); border-left: 2px solid var(--st-notrun); }
.layout { flex: 1 1 auto; min-height: 0; display: flex; flex-direction: row; border-top: 1px solid var(--gray); }
.wrap { flex: 1 1 auto; min-width: 0; min-height: 0; overflow: auto; padding: 8px 0 0 0; }
.diagram { position: relative; margin: 8px 32px; }
.band { position: absolute; left: 0; background: rgba(196,196,196,.10); border-top: 2px solid var(--ink); border-left: 1px solid var(--gray); }
svg.edges { position: absolute; left: 0; top: 0; pointer-events: none; overflow: visible; }
svg.edges path { fill: none; stroke-width: 1.6; }
svg.edges path.k-dag { stroke: var(--edge-dag); }
svg.edges path.k-dag.opt { stroke-dasharray: 6 4; }
svg.edges path.k-round3 { stroke: var(--edge-round3); stroke-width: 2.4; }
svg.edges path.k-extra { stroke: var(--edge-extra); stroke-dasharray: 2 3; }
svg.edges path { transition: opacity .12s; }
.diagram.hl svg.edges path { opacity: .25; }
.diagram.hl svg.edges path.e-up, .diagram.hl svg.edges path.e-down, .diagram.hl svg.edges path.e-self { opacity: 1; stroke-width: 3.2; stroke-dasharray: none; }
svg.edges path.e-up { stroke: var(--hl-up); marker-end: url(#ah-up); }
svg.edges path.e-down { stroke: var(--hl-down); marker-end: url(#ah-down); }
svg.edges path.e-self { stroke: var(--ink); marker-end: url(#ah-dag); }
.diagram.hl .node { opacity: .25; transition: opacity .12s; }
.diagram.hl .node.n-up, .diagram.hl .node.n-down, .diagram.hl .node.n-self, .diagram.hl .node.n-focus { opacity: 1; }
.diagram.hl .node.n-up { border-top: 3px solid var(--hl-up); border-left: 3px solid var(--hl-up); box-shadow: 4px 4px 0 0 rgba(234,88,12,.45); }
.diagram.hl .node.n-down { border-top: 3px solid var(--hl-down); border-left: 3px solid var(--hl-down); box-shadow: 4px 4px 0 0 rgba(13,148,136,.45); }
.diagram.hl .node.n-self { border-top: 4px solid var(--ink); border-left: 4px solid var(--ink); box-shadow: var(--shadow-md); }
.diagram.hl .node.n-focus { border-top: 6px solid var(--ink); border-left: 6px solid var(--ink); box-shadow: var(--shadow-lg); }
.diagram.hl .node.stage.n-focus { border-top-color: var(--hl-up); border-left-color: var(--hl-down); }
.swatch.up { border-top: 3px solid var(--hl-up); }
.swatch.down { border-top: 3px solid var(--hl-down); }
.legend .hint { color: rgba(2,0,36,.62); }
.panel .reach { margin: 6px 0 0 0; font-size: 13px; }
.panel .reach .up { color: var(--hl-up); }
.panel .reach .down { color: var(--hl-down); }
.node { position: absolute; display: flex; flex-direction: column; justify-content: space-between; text-align: left; padding: 6px 9px; background: var(--paper); color: var(--ink); cursor: pointer; font-family: var(--font-sans); font-size: 13px; line-height: 1.45; border: 0; border-top: 3px solid var(--ink); border-left: 3px solid var(--ink); border-radius: 0; box-shadow: var(--shadow-sm); }
.node .nm { font-family: var(--font-sans); font-weight: 400; }
.node .row { display: flex; justify-content: space-between; align-items: center; gap: 6px; }
.node .nid { font-family: var(--font-mono); font-size: 11px; opacity: .62; }
.node.stage { background: var(--ink); color: var(--cream); box-shadow: var(--shadow-lg); padding: 10px 14px; font-size: 15px; justify-content: flex-start; gap: 8px; }
.node.stage .nm { font-family: var(--font-bold); font-weight: 700; font-size: 16px; }
.node.st-planned, .node.st-notrun, .node.st-stub { background: var(--cream); }
.node.st-done { border-top-color: var(--st-done); }
.node.st-progress { border-top-color: var(--st-progress); }
.node.st-planned { border-top-color: var(--st-planned); }
.node.st-stub { border-top-color: var(--st-stub); }
.node.st-notrun { border-top-color: var(--st-notrun); }
.node:hover, .node:focus-visible { outline: none; transform: translate(-2px, -2px); }
.panel { position: sticky; top: 0; flex: 0 0 0px; width: 0; height: 100%; overflow: hidden; background: var(--paper); border-left: 0 solid var(--ink); transition: flex-basis .2s ease-out, width .2s ease-out; }
.panel.open { flex-basis: 440px; width: 440px; overflow-y: auto; border-left: 3px solid var(--ink); }
.panel-inner { position: relative; width: 437px; padding: 22px 26px 40px 26px; }
.panel:focus { outline: none; }
.panel .close { position: absolute; top: 14px; right: 18px; font-family: var(--font-mono); font-size: 18px; background: var(--cream); color: var(--ink); cursor: pointer; padding: 0 10px; border: 0; border-top: 2px solid var(--ink); border-left: 2px solid var(--ink); border-radius: 0; box-shadow: var(--shadow-sm); }
.panel h2 { margin: 0 40px 4px 0; font-family: var(--font-bold); font-weight: 700; font-size: 21px; line-height: 1.5; }
.panel .pid { font-family: var(--font-mono); font-size: 12px; }
.panel .note { margin: 6px 0 0 0; padding: 2px 0 2px 12px; border-left: 3px solid var(--gray); font-size: 14px; }
.panel dl { margin: 14px 0 0 0; }
.panel .kv { padding: 8px 0 8px 0; border-top: 1px solid var(--gray); }
.panel dt { font-family: var(--font-sans); font-weight: 400; color: rgba(2,0,36,.58); font-size: 12px; letter-spacing: .04em; text-transform: uppercase; }
.panel dd { margin: 0; }
.panel table { border-collapse: collapse; width: 100%; font-size: 13px; line-height: 1.7; }
.panel td { vertical-align: top; padding: 3px 8px 3px 0; }
.panel td.v { font-family: var(--font-mono); font-weight: 400; text-align: right; white-space: nowrap; }
.panel .src { display: block; font-family: var(--font-mono); font-size: 10.5px; line-height: 1.5; word-break: break-all; }
.panel ul { margin: 0; padding: 0 0 0 18px; }
.panel li .mono { font-size: 11.5px; word-break: break-all; }
.panel .reason { font-size: 13px; line-height: 1.7; }
footer { margin: 0 32px 32px 32px; padding-top: 10px; border-top: 1px solid var(--gray); font-size: 13px; }
#panel-data { display: none; }
@media (max-width: 900px) {
  header.top { padding: 14px 18px 4px 18px; }
  header.top h1 { font-size: 22px; }
  .legend-box { margin: 4px 18px 12px 18px; padding: 10px 14px; }
  .layout { flex-direction: column; }
  .panel { flex: 0 0 0px; width: 100%; height: auto; border-left: 0; border-top: 0 solid var(--ink); }
  .panel.open { flex-basis: 55vh; width: 100%; border-left: 0; border-top: 3px solid var(--ink); }
  .panel-inner { width: 100%; padding: 16px 18px 28px 18px; }
}
@media (prefers-reduced-motion: reduce) { .panel { transition: none; } .node:hover, .node:focus-visible { transform: none; } }
"""

JS = """
/*related:begin*/
function hwRelated(out, kids, id) {
  var inn = {}, k, i;
  for (k in out) for (i = 0; i < out[k].length; i++) (inn[out[k][i]] = inn[out[k][i]] || []).push(k);
  var self = {}, members = (kids[id] && kids[id].length) ? kids[id] : [id];
  for (i = 0; i < members.length; i++) self[members[i]] = 1;
  function reach(adj) {
    var seen = {}, st = members.slice();
    while (st.length) {
      var u = st.pop(), vs = adj[u] || [];
      for (var j = 0; j < vs.length; j++) if (!seen[vs[j]]) { seen[vs[j]] = 1; st.push(vs[j]); }
    }
    for (var m in self) delete seen[m];
    return seen;
  }
  return { self: self, up: reach(inn), down: reach(out) };
}
/*related:end*/
(function () {
  var body = document.body, root = document.documentElement;
  var panel = document.getElementById('panel'), slot = document.getElementById('panel-body');
  var diagram = document.querySelector('.diagram'), svg = document.querySelector('svg.edges');
  var sc = document.getElementById('scroller'), lastNode = null, openToken = 0, quiet = false;
  var still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var G = JSON.parse(document.getElementById('graph').textContent);
  var kids = {}, pinned = null;
  var nodes = document.querySelectorAll('.node[data-node]');
  for (var i = 0; i < nodes.length; i++) {
    var par = nodes[i].getAttribute('data-parent');
    if (par) (kids[par] = kids[par] || []).push(nodes[i].getAttribute('data-node'));
  }
  function setLang(l) {
    body.classList.remove('lang-ko', 'lang-en');
    body.classList.add('lang-' + l);
    root.setAttribute('lang', l);
    var bs = document.querySelectorAll('[data-lang-btn]');
    for (var i = 0; i < bs.length; i++) bs[i].setAttribute('aria-pressed', bs[i].getAttribute('data-lang-btn') === l ? 'true' : 'false');
    try { localStorage.setItem('hw-rapo-status-lang', l); } catch (e) {}
  }
  var NC = ['n-up', 'n-down', 'n-self', 'n-focus'], EC = ['e-up', 'e-down', 'e-self'];
  function clearHl() {
    diagram.classList.remove('hl');
    for (var i = 0; i < nodes.length; i++) for (var c = 0; c < NC.length; c++) nodes[i].classList.remove(NC[c]);
    var ps = svg.querySelectorAll('path[data-kind]');
    for (var j = 0; j < ps.length; j++) for (var d = 0; d < EC.length; d++) ps[j].classList.remove(EC[d]);
  }
  function highlight(id) {
    clearHl();
    if (!id) return;
    var r = hwRelated(G.out, kids, id), top = [];
    for (var i = 0; i < nodes.length; i++) {
      var n = nodes[i], nid = n.getAttribute('data-node');
      if (nid === id) n.classList.add('n-focus');
      if (r.self[nid] && nid !== id) n.classList.add('n-self');
      if (r.up[nid]) n.classList.add('n-up');
      if (r.down[nid]) n.classList.add('n-down');
    }
    var ps = svg.querySelectorAll('path[data-kind]');
    for (var j = 0; j < ps.length; j++) {
      var a = ps[j].getAttribute('data-from'), b = ps[j].getAttribute('data-to'), c = null;
      if (r.self[a] && r.self[b]) c = 'e-self';
      else if (r.up[a] && (r.up[b] || r.self[b])) c = 'e-up';
      else if ((r.self[a] || r.down[a]) && r.down[b]) c = 'e-down';
      if (c) { ps[j].classList.add(c); top.push(ps[j]); }
    }
    for (var t = 0; t < top.length; t++) svg.appendChild(top[t]);
    diagram.classList.add('hl');
  }
  function reveal(id) {
    var n = diagram.querySelector('.node[data-node="' + id + '"]');
    if (!n) return;
    var box = sc.getBoundingClientRect(), M = 24, W = sc.clientWidth, H = sc.clientHeight;
    function rect(e) {
      var r = e.getBoundingClientRect();
      return { l: r.left - box.left + sc.scrollLeft, t: r.top - box.top + sc.scrollTop,
               r: r.right - box.left + sc.scrollLeft, b: r.bottom - box.top + sc.scrollTop };
    }
    var f = rect(n), u = { l: f.l, t: f.t, r: f.r, b: f.b };
    var hs = diagram.querySelectorAll('.node.n-self, .node.n-up, .node.n-down');
    for (var i = 0; i < hs.length; i++) {
      var g = rect(hs[i]);
      u.l = Math.min(u.l, g.l); u.t = Math.min(u.t, g.t); u.r = Math.max(u.r, g.r); u.b = Math.max(u.b, g.b);
    }
    function axis(lo, hi, flo, fhi, cur, size) {
      if (hi - lo <= size - 2 * M) return (lo + hi) / 2 - size / 2;
      if (fhi - flo > size - 2 * M) return flo - M;
      if (flo - M < cur) return flo - M;
      if (fhi + M > cur + size) return fhi + M - size;
      return cur;
    }
    var x = axis(u.l, u.r, f.l, f.r, sc.scrollLeft, W), y = axis(u.t, u.b, f.t, f.b, sc.scrollTop, H);
    sc.scrollTo({ left: Math.max(0, x), top: Math.max(0, y), behavior: still ? 'auto' : 'smooth' });
  }
  function open(id) {
    var src = document.querySelector('#panel-data [data-panel="' + id + '"]');
    if (!src) return;
    var was = panel.classList.contains('open');
    slot.innerHTML = '';
    slot.appendChild(src.cloneNode(true));
    panel.scrollTop = 0;
    panel.classList.add('open');
    panel.setAttribute('aria-hidden', 'false');
    pinned = id;
    lastNode = diagram.querySelector('.node[data-node="' + id + '"]');
    highlight(id);
    panel.focus({ preventScroll: true });
    var token = ++openToken, done = false;
    function go() { if (!done && token === openToken) { done = true; reveal(id); } }
    if (was || still) setTimeout(go, 0);
    else {
      panel.addEventListener('transitionend', function te(e) {
        if (e.target === panel) { panel.removeEventListener('transitionend', te); go(); }
      });
      setTimeout(go, 320);
    }
    if (history.replaceState) history.replaceState(null, '', '#' + id);
  }
  function close() {
    if (!panel.classList.contains('open')) return;
    panel.classList.remove('open');
    panel.setAttribute('aria-hidden', 'true');
    pinned = null;
    openToken++;
    clearHl();
    if (lastNode) { quiet = true; lastNode.focus({ preventScroll: true }); quiet = false; }
    if (history.replaceState) history.replaceState(null, '', location.pathname + location.search);
  }
  function enter() { if (!quiet) highlight(this.getAttribute('data-node')); }
  function leave() { highlight(pinned); }
  for (var q = 0; q < nodes.length; q++) {
    nodes[q].addEventListener('click', function () { open(this.getAttribute('data-node')); });
    nodes[q].addEventListener('mouseenter', enter);
    nodes[q].addEventListener('focus', enter);
    nodes[q].addEventListener('mouseleave', leave);
    nodes[q].addEventListener('blur', leave);
  }
  document.getElementById('panel-close').addEventListener('click', close);
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') close(); });
  var bs = document.querySelectorAll('[data-lang-btn]');
  for (var k = 0; k < bs.length; k++) bs[k].addEventListener('click', function () { setLang(this.getAttribute('data-lang-btn')); });
  var saved = null;
  try { saved = localStorage.getItem('hw-rapo-status-lang'); } catch (e) {}
  if (saved === 'ko' || saved === 'en') setLang(saved);
  var h = location.hash.replace('#', '');
  if (h) open(h);
})();
"""

def adjacency(man, edges):
    """{"out": {id: sorted successor ids}} over every edge kind, every node a key."""
    out = {n["id"]: set() for n in man["nodes"]}
    for a, b, *_ in edges:
        out[a].add(b)
    return {"out": {k: sorted(v) for k, v in sorted(out.items())}}


def reach_counts(man, adj):
    """id -> (upstream count, downstream count); a stage counts the union over its children."""
    out = adj["out"]
    inn = {k: [] for k in out}
    for a, vs in out.items():
        for b in vs:
            inn[b].append(a)
    res = {}
    for n in man["nodes"]:
        kids = [k["id"] for k in man["nodes"] if k["parent"] == n["id"]] or [n["id"]]

        def reach(g):
            seen, st = set(), list(kids)
            while st:
                for v in g[st.pop()]:
                    if v not in seen:
                        seen.add(v)
                        st.append(v)
            return seen - set(kids)
        res[n["id"]] = (len(reach(inn)), len(reach(out)))
    return res


PANEL_KEYS = [("status", "상태", "Status"), ("date", "날짜", "Date"), ("pr", "PR", "PR"),
              ("numbers", "수치", "Numbers"), ("question", "질문", "Question"), ("links", "링크", "Links")]


def collect(man):
    """Everything the page shows, derived from the manifest, result files and git."""
    git_preflight()
    cache, info = {}, {}
    for n in man["nodes"]:
        nums = []
        for q in n["numbers"]:
            v = number_value(q, cache, n["id"])
            nums.append({**q, "value": v, "text": fmt_number(v, q["format"], n["id"], q["path"])})
        info[n["id"]] = {"date": node_date(n["files"]), "pr": n["pr"], "numbers": nums}
    return info


def panel_html(n, inf, edges, ids, counts):
    rows = []
    for key, ko, en in PANEL_KEYS:
        if key == "status":
            val = pill(n["status"])
        elif key == "date":
            val = plain(inf["date"] or DASH)
        elif key == "pr":
            val = (f'<a href="{REPO_URL}/pull/{inf["pr"]}">{plain("#" + str(inf["pr"]))}</a>' if inf["pr"]
                   else plain(DASH))
        elif key == "numbers":
            if inf["numbers"]:
                trs = []
                for q in inf["numbers"]:
                    src = f'{q["file"]} : {q["path"]}' + (" (len)" if q["op"] else "")
                    trs.append(f'<tr data-num-file="{esc(q["file"])}" data-num-path="{esc(q["path"])}" '
                               f'data-num-op="{esc(q["op"] or "")}" data-num-format="{esc(q["format"])}">'
                               f'<td>{bi(q["label"])}<a class="src" href="{esc(blob(q["file"]))}" data-plain>{esc(src)}</a></td>'
                               f'<td class="v" data-plain>{esc(q["text"])}</td></tr>')
                val = "<table>" + "".join(trs) + "</table>"
            else:
                val = plain(DASH)
        elif key == "question":
            val = bi(n["question"])
        else:
            lis = [f'<li><a href="{esc(blob(l["path"]))}">{bi(l["label"])}</a> {plain(l["path"])}</li>' for l in n["links"]]
            val = "<ul>" + "".join(lis) + "</ul>" if lis else plain(DASH)
        rows.append(f'<div class="kv" data-key="{key}"><dt>{bi_raw(ko, en)}</dt><dd>{val}</dd></div>')
    rel = []
    for a, b, kind, opt, reason in edges:
        if kind == "extra" and n["id"] in (a, b):
            arrow = f"{a} → {b}"
            rel.append(f'<li class="reason">{plain(arrow)} {bi(reason)}</li>')
    extra = (f'<div class="kv" data-key="edges-extra"><dt>{bi_raw("추가 연결", "Extra edges")}</dt>'
             f'<dd><ul>{"".join(rel)}</ul></dd></div>') if rel else ""
    note = f'<p class="note">{bi(n["note"])}</p>' if n["note"] else ""
    up, down = counts[n["id"]]
    note += (f'<p class="reach" data-up="{up}" data-down="{down}"><span class="up">{bi_raw("상류 ", "upstream ")}'
             f'{plain(str(up))}</span>{SEP}<span class="down">{bi_raw("하류 ", "downstream ")}{plain(str(down))}</span></p>')
    parent = ids[n["parent"]]["label"] if n["parent"] else None
    ptxt = f' <span class="pid"><span data-plain>·</span> {bi(parent)}</span>' if parent else ""
    return (f'<section data-panel="{esc(n["id"])}" data-status="{esc(n["status"])}">'
            f'<div class="pid">{plain(n["id"])}{ptxt}</div><h2>{bi(n["label"])}</h2>{note}'
            f'<dl>{"".join(rows)}</dl>{extra}</section>')


def render(man, info, dag=None):
    edges = all_edges(man, dag)
    boxes, bands, height = layout(man)
    paths = route(edges, boxes)
    adj = adjacency(man, edges)
    reach = reach_counts(man, adj)
    dates = [i["date"] for i in info.values() if i["date"]]
    page_date = max(dates) if dates else DASH
    out = ["<!DOCTYPE html>", '<html lang="ko">', "<head>", '<meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width, initial-scale=1">',
           "<title>hw-rapo · 실험 상태 / experiment status</title>",
           '<link rel="preconnect" href="https://fonts.googleapis.com">',
           '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>',
           f'<link rel="stylesheet" href="{esc(FONT_SANS_CSS)}">',
           f'<link rel="stylesheet" href="{esc(FONT_MONO_CSS)}">',
           "<style>" + CSS + "</style>", "</head>", '<body class="lang-ko">']
    counts = {s: sum(1 for n in man["nodes"] if n["status"] == s) for s in STATUSES}
    out.append('<header class="top"><div>')
    out.append(f'<h1>{bi_raw("hw-rapo 실험 파이프라인", "hw-rapo experiment pipeline")}</h1>')
    out.append('<p class="sub">' + bi_raw(
        "README의 단계 0~7과 3차 계획을 실험 디렉터리까지 펼친 지도입니다. 상자를 누르면 상태, 날짜, PR, 결과 파일에서 읽은 수치, 질문, 링크가 열립니다. 판정 없이 수치만 보입니다.",
        "Stages 0–7 of the README and round 3, expanded to their experiment directories. Click a box for its status, date, PR, numbers read from the result files, question and links. Numbers only, no verdicts.") + "</p>")
    out.append('<p class="meta">' + bi_raw("마지막 노드 날짜 ", "Latest node date ")
               + f'<span class="mono" data-plain data-page-date>{esc(page_date)}</span>'
               + SEP + bi_raw("노드 ", "nodes ") + plain(str(len(man["nodes"]))) + SEP
               + f'<a href="{REPO_URL}/blob/main/results/round3.seed.yaml">{bi_raw("3차 Seed", "Round 3 Seed")}</a>'
               + "</p></div>")
    out.append('<div class="toggle" role="group" aria-label="language">'
               '<button type="button" data-lang-btn="ko" aria-pressed="true"><span data-plain>KO</span></button>'
               '<button type="button" data-lang-btn="en" aria-pressed="false"><span data-plain>EN</span></button></div>')
    out.append("</header>")
    leg = ['<section class="legend-box" aria-label="legend"><h2 class="legend-title">' + bi_raw("범례", "Legend")
           + '</h2><div class="legend"><div class="group"><span class="ttl">' + bi_raw("상태", "Status") + "</span>"]
    for s in STATUSES:
        leg.append(f'<span class="item" data-legend-status="{esc(s)}">{pill(s)} {plain(str(counts[s]))}</span>')
    leg.append('</div><div class="group"><span class="ttl">' + bi_raw("연결", "Edges") + "</span>")
    leg.append('<span class="item" data-legend-edge="dag"><span class="swatch"></span>'
               + bi_raw("gates/README §2 DAG", "gates/README §2 DAG") + "</span>")
    leg.append('<span class="item" data-legend-edge="dag-optional"><span class="swatch opt"></span>'
               + bi_raw("DAG, 있으면 쓰는 의존", "DAG, optional input") + "</span>")
    leg.append('<span class="item" data-legend-edge="round3"><span class="swatch round3"></span>'
               + bi_raw("3차 실행 순서", "Round 3 order") + "</span>")
    leg.append('<span class="item" data-legend-edge="extra"><span class="swatch extra"></span>'
               + bi_raw("추가: 결과 파일이 다음 노드로 감", "Extra: a result feeds the next node") + "</span>")
    leg.append('</div><div class="group"><span class="ttl">' + bi_raw("강조", "Highlight") + "</span>")
    leg.append('<span class="item" data-legend-hl="up"><span class="swatch up"></span>'
               + bi_raw("상류: 이 노드에 결과를 주는 노드", "Upstream: feeds this node") + "</span>")
    leg.append('<span class="item" data-legend-hl="down"><span class="swatch down"></span>'
               + bi_raw("하류: 이 노드에 의존하는 노드", "Downstream: depends on this node") + "</span>")
    leg.append('<span class="item hint">' + bi_raw("노드에 마우스를 올리면 의존 관계가 강조됩니다",
                                                  "Hover a node to highlight its dependencies") + "</span>")
    leg.append("</div></div></section>")
    out.append("".join(leg))
    out.append(f'<div class="layout" id="layout"><main class="wrap" id="scroller"><div class="diagram" style="width:{WIDTH}px;height:{height}px">')
    for b in bands:
        out.append(f'<div class="band" data-band="{esc(b["id"])}" style="top:{b["y"]}px;height:{b["h"]}px;width:{WIDTH}px"></div>')
    svg = [f'<svg class="edges" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" aria-hidden="true">',
           "<defs>"]
    for k in EDGE_KINDS + ["up", "down"]:
        col = f"var(--hl-{k})" if k in ("up", "down") else f"var(--edge-{k})"
        svg.append(f'<marker id="ah-{k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
                   f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" class="ah-{k}" fill="{col}"/></marker>')
    svg.append("</defs>")
    for a, b, kind, opt, _ in edges:
        cls = f"k-{kind}" + (" opt" if opt else "")
        svg.append(f'<path class="{cls}" data-from="{esc(a)}" data-to="{esc(b)}" data-kind="{kind}" '
                   f'data-optional="{1 if opt else 0}" d="{paths[(a, b)]}" marker-end="url(#ah-{kind})"/>')
    svg.append("</svg>")
    out.append("".join(svg))
    for n in man["nodes"]:
        b = boxes[n["id"]]
        stage = n["parent"] is None
        cls = f'node{" stage" if stage else ""} st-{STATUS_CLASS[n["status"]]}'
        style = f'left:{b["x"]}px;top:{b["y"]}px;width:{b["w"]}px;height:{b["h"]}px'
        inner = (f'<span class="nm">{bi(n["label"])}</span>'
                 f'<span class="row"><span class="nid" data-plain>{esc(n["id"])}</span>{pill(n["status"])}</span>')
        out.append(f'<button type="button" class="{cls}" data-node="{esc(n["id"])}" data-status="{esc(n["status"])}" '
                   f'data-parent="{esc(n["parent"] or "")}" style="{style}">{inner}</button>')
    out.append("</div>")
    out.append('<footer>' + bi_raw("이 파일은 생성물입니다. ", "This file is generated. ")
               + f'<a href="{REPO_URL}/blob/main/docs/status/build.py">{plain("docs/status/build.py")}</a> '
               + bi_raw("가 ", "builds it from ")
               + f'<a href="{REPO_URL}/blob/main/docs/status/nodes.yaml">{plain("docs/status/nodes.yaml")}</a>'
               + bi_raw("에서 만들고, ", "; ")
               + f'<a href="{REPO_URL}/blob/main/docs/status/check.py">{plain("docs/status/check.py")}</a>'
               + bi_raw("가 확인합니다. 3차 실험의 PR마다 nodes.yaml을 고치고 다시 빌드합니다. ",
                        " checks it. Every round 3 PR updates nodes.yaml and rebuilds. ")
               + f'<a href="{REPO_URL}/blob/main/docs/status/README.md">{bi_raw("규칙", "Rules")}</a></footer>')
    out.append("</main>")
    out.append('<aside id="panel" class="panel" aria-hidden="true" tabindex="-1"><div class="panel-inner">'
               '<button type="button" class="close" id="panel-close" aria-label="close"><span data-plain>×</span></button>'
               '<div id="panel-body"></div></div></aside></div>')
    out.append('<div id="panel-data" hidden>')
    for n in man["nodes"]:
        out.append(panel_html(n, info[n["id"]], edges, man["ids"], reach))
    out.append("</div>")

    out.append('<script type="application/json" id="graph">'
               + json.dumps(adj, sort_keys=True, separators=(",", ":")) + "</script>")
    out.append("<script>" + JS + "</script>")
    out.append("</body>")
    out.append("</html>")
    return "\n".join(out) + "\n"


def build():
    man = load_manifest()
    return render(man, collect(man))


def node_table(man):
    lines = ["| id | parent | directory or files |", "|---|---|---|"]
    for n in man["nodes"]:
        where = f"`{n['dir']}`" if n["dir"] else ", ".join(f"`{f}`" for f in n["files"])
        lines.append(f"| `{n['id']}` | {('`' + n['parent'] + '`') if n['parent'] else '—'} | {where} |")
    return "\n".join(lines)


def main(argv):
    try:
        if argv == ["--node-table"]:
            print(node_table(load_manifest()))
            return 0
        page = build()
        if argv == ["--stdout"]:
            sys.stdout.write(page)
        elif not argv:
            PAGE.write_text(page, encoding="utf-8")
            print(f"wrote {PAGE.relative_to(ROOT)} ({len(page.encode('utf-8'))} bytes)")
        else:
            print(__doc__)
            return 2
    except BuildError as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
