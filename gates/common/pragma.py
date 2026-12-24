"""Round3 pragma levels L1/L2 (results/round3.seed.yaml v1.0.0): loop placement and source rewriting. No synthesis.

L1: for the parent P of an innermost loop: when every loop directly under P is an innermost loop with a constant trip
    count, one PIPELINE II=1 on P (its child loops are then fully unrolled by Vitis, one level only, also with several
    sibling children); otherwise PIPELINE II=1 on each innermost loop under P. An innermost loop with no parent loop is
    pipelined itself.
L2: L1 plus, for every loop that L1 unrolls (a child of a pipelined P), ARRAY_PARTITION cyclic factor=min(trip, 16) on
    each dimension of each array it indexes with its loop variable (a flattened 1-D array: that array, dim 1). Arrays that
    are top-level arguments are allowed; pointers are not partitioned and are listed as skipped.
L-1 (config_compile -pipeline_loops 0) and L0 (unchanged source) do not touch the source.

A small C statement parser (comments, strings and preprocessor lines skipped; #define constants resolved) finds every
for / while / do loop with its body, nesting, loop variable and constant trip count. Placement entries carry the loop's
line in the original source and in the variant (Vitis names unlabelled loops VITIS_LOOP_<line>_<n>).
"""
from __future__ import annotations

import math
import re

PIPELINE = "#pragma HLS PIPELINE II=1"
MAX_FACTOR = 16
TYPE_WORDS = {"int", "unsigned", "signed", "long", "short", "char", "float", "double", "const", "static", "volatile",
              "uint8_t", "uint16_t", "uint32_t", "uint64_t", "int8_t", "int16_t", "int32_t", "int64_t", "DT", "bool",
              "size_t", "register", "struct"}
KEYWORDS = {"for", "while", "do", "if", "else", "switch", "case", "default", "return", "break", "continue", "goto",
            "sizeof"} | TYPE_WORDS

_TOK = re.compile(r"""
    (?P<ws>\s+) | (?P<lc>//[^\n]*) | (?P<bc>/\*.*?\*/) | (?P<str>"(?:\\.|[^"\\])*") | (?P<chr>'(?:\\.|[^'\\])*') |
    (?P<num>\d[\w.]*) | (?P<id>[A-Za-z_]\w*) | (?P<op>::|\+\+|--|\+=|-=|\*=|/=|<<=|>>=|<=|>=|==|!=|&&|\|\||->|<<|>>|.)
""", re.S | re.X)


class Tok:
    __slots__ = ("kind", "text", "start", "end")

    def __init__(self, kind, text, start, end):
        self.kind, self.text, self.start, self.end = kind, text, start, end

    def __repr__(self):
        return f"{self.kind}:{self.text}"


def tokenize(src: str):
    """-> (tokens, directives); a directive is (start, end, text) of a preprocessor line."""
    toks, dirs, i, n = [], [], 0, len(src)
    bol = True
    while i < n:
        if bol:
            m = re.match(r"[ \t]*#", src[i:])
            if m:
                j = i
                while True:                      # a directive ends at a newline without a backslash before it
                    k = src.find("\n", j)
                    if k < 0:
                        k = n
                        break
                    if src[k - 1] == "\\":
                        j = k + 1
                        continue
                    break
                dirs.append((i, k, src[i:k]))
                i = k
                continue
        m = _TOK.match(src, i)
        kind = m.lastgroup
        if kind not in ("ws", "lc", "bc"):
            toks.append(Tok(kind, m.group(), m.start(), m.end()))
        text = m.group()
        bol = ("\n" in text) if kind in ("ws", "bc") else False
        i = m.end()
    return toks, dirs


def macros_of(*texts) -> dict:
    """Object-like #define NAME value from source texts (function-like macros are left out)."""
    out = {}
    for t in texts:
        for m in re.finditer(r"^[ \t]*#[ \t]*define[ \t]+([A-Za-z_]\w*)[ \t]+([^\n]+)$", t, re.M):
            out[m.group(1)] = m.group(2).strip()
    return out


_CAST = re.compile(r"\(\s*(?:(?:unsigned|signed|const|int|long|short|char|size_t|u?int(?:8|16|32|64)_t)\s*)+\)")


def const_eval(expr: str, macros: dict):
    """Integer value of a constant expression (casts dropped, macros resolved), else None."""
    e = expr
    for _ in range(10):
        e2 = re.sub(r"[A-Za-z_]\w*", lambda m: f"({macros[m.group()]})" if m.group() in macros else m.group(), e)
        if e2 == e:
            break
        e = e2
    e = _CAST.sub("", e)
    e = re.sub(r"(\d+)[uUlL]+\b", r"\1", e)
    if not re.fullmatch(r"[\d\s+\-*/%()]+", e) or not e.strip():
        return None
    try:
        v = eval(e.replace("/", "//"), {"__builtins__": {}})
    except Exception:
        return None
    return v if isinstance(v, int) else None


class Loop:
    def __init__(self, kind, kw, func):
        self.kind, self.kw, self.func = kind, kw, func      # kw: index of the keyword token
        self.hdr = None              # (open, close) token indices of the header parentheses
        self.body = None             # (first, last) token indices of the body statement, inclusive
        self.block = False
        self.children = []
        self.parent = None
        self.var = None
        self.trip = None

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()


class Parser:
    def __init__(self, src: str, macros: dict | None = None):
        self.src = src
        self.toks, self.dirs = tokenize(src)
        self.macros = dict(macros or {})
        self.macros.update(macros_of(src))
        self.match = self._matches()
        self.funcs = []              # (name, open brace idx, close brace idx, params text)
        self.loops = []              # top-level loops of every function, in source order
        self._parse()

    def line(self, pos: int) -> int:
        return self.src.count("\n", 0, pos) + 1

    def _matches(self):
        m, st = {}, []
        pairs = {")": "(", "]": "[", "}": "{"}
        for i, t in enumerate(self.toks):
            if t.text in "([{" and t.kind == "op":
                st.append(i)
            elif t.text in pairs and t.kind == "op":
                j = st.pop()
                assert self.toks[j].text == pairs[t.text], f"unbalanced {t.text} at {t.start}"
                m[j], m[i] = i, j
        assert not st, "unbalanced brackets"
        return m

    def _parse(self):
        T, i, depth = self.toks, 0, 0
        while i < len(T):
            t = T[i]
            if t.text == "{":
                # a function body: ')' before '{' and an identifier before the matching '('
                if i and T[i - 1].text == ")":
                    o = self.match[i - 1]
                    if o and T[o - 1].kind == "id" and T[o - 1].text not in KEYWORDS:
                        name = T[o - 1].text
                        close = self.match[i]
                        params = self.src[T[o].end:T[i - 1].start]
                        self.funcs.append((name, i, close, params))
                        self.cur = name
                        self.loops += self._block(i + 1, close, None)
                        i = close + 1
                        continue
                i = self.match[i] + 1           # initialiser of a global, struct body, ...
                continue
            i += 1

    def _block(self, a, b, parent):
        out, i = [], a
        while i < b:
            i, ls = self._stmt(i, parent)
            out += ls
        return out

    def _stmt(self, i, parent):
        T = self.toks
        t = T[i]
        if t.text == "{":
            j = self.match[i]
            return j + 1, self._block(i + 1, j, parent)
        if t.text == ";":
            return i + 1, []
        if t.kind == "id" and t.text in ("for", "while"):
            L = Loop(t.text, i, self.cur)
            L.parent = parent
            o = i + 1
            c = self.match[o]
            L.hdr = (o, c)
            end, inner = self._stmt(c + 1, L)
            L.body = (c + 1, end - 1)
            L.block = T[c + 1].text == "{"
            L.children = inner
            self._trip(L)
            return end, [L]
        if t.kind == "id" and t.text == "do":
            L = Loop("do", i, self.cur)
            L.parent = parent
            end, inner = self._stmt(i + 1, L)
            L.body = (i + 1, end - 1)
            L.block = T[i + 1].text == "{"
            L.children = inner
            assert T[end].text == "while", "do without while"
            c = self.match[end + 1]
            L.hdr = (end + 1, c)
            return c + 2, [L]                    # ... while ( ... ) ;
        if t.kind == "id" and t.text in ("if", "switch"):
            c = self.match[i + 1]
            end, ls = self._stmt(c + 1, parent)
            if t.text == "if" and end < len(T) and T[end].text == "else":
                end, l2 = self._stmt(end + 1, parent)
                ls = ls + l2
            return end, ls
        if t.kind == "id" and t.text not in KEYWORDS and i + 1 < len(T) and T[i + 1].text == ":":
            return self._stmt(i + 2, parent)     # label
        if t.kind == "id" and t.text in ("case", "default"):
            j = i
            while T[j].text != ":":
                j += 1
            return j + 1, []
        j = i                                    # expression or declaration statement
        while T[j].text != ";":
            j = self.match[j] + 1 if T[j].text in "([{" and T[j].kind == "op" else j + 1
        return j + 1, []

    def text(self, a, b):
        """Source text of tokens a..b inclusive."""
        return self.src[self.toks[a].start:self.toks[b].end] if b >= a else ""

    def _trip(self, L):
        if L.kind != "for":
            return
        o, c = L.hdr
        parts, depth, cur = [], 0, []
        for k in range(o + 1, c):
            t = self.toks[k]
            if t.text in "([{":
                depth += 1
            elif t.text in ")]}":
                depth -= 1
            if t.text == ";" and depth == 0:
                parts.append(cur)
                cur = []
            else:
                cur.append(k)
        parts.append(cur)
        if len(parts) != 3:
            return
        txt = [self.text(p[0], p[-1]) if p else "" for p in parts]
        strip = lambda s: _CAST.sub("", s).strip()
        init, cond, inc = (strip(x) for x in txt)
        mi = re.fullmatch(r"(?:[A-Za-z_]\w*\s+)*([A-Za-z_]\w*)\s*=\s*(.+)", init)
        mc = re.fullmatch(r"\(*\s*([A-Za-z_]\w*)\s*\)*\s*(<=|<|>=|>|!=)\s*(.+)", cond)
        var = mi.group(1) if mi else None
        mvar = re.match(r"(?:\+\+|--)?\s*([A-Za-z_]\w*)", inc)
        L.var = var or (mvar.group(1) if mvar else None)
        if not (mi and mc) or mc.group(1) != var:
            return
        step = None
        for pat, sgn in ((rf"(?:\+\+\s*{var}|{var}\s*\+\+)", 1), (rf"(?:--\s*{var}|{var}\s*--)", -1)):
            if re.fullmatch(pat, inc):
                step = sgn
        m = re.fullmatch(rf"{var}\s*(\+=|-=)\s*(.+)", inc) or re.fullmatch(rf"{var}\s*=\s*{var}\s*([+-])\s*(.+)", inc)
        if m:
            k = const_eval(m.group(2), self.macros)
            step = None if k is None else (k if m.group(1) in ("+=", "+") else -k)
        c1, c2 = const_eval(mi.group(2), self.macros), const_eval(mc.group(3), self.macros)
        op = mc.group(2)
        if None in (c1, c2, step) or step == 0:
            return
        if step > 0 and op in ("<", "<=", "!="):
            span = c2 - c1 + (1 if op == "<=" else 0)
        elif step < 0 and op in (">", ">=", "!="):
            span = c1 - c2 + (1 if op == ">=" else 0)
        else:
            return
        if op == "!=" and span % abs(step):
            return
        L.trip = max(0, math.ceil(span / abs(step)))

    def all_loops(self):
        for L in self.loops:
            yield from L.walk()


# ------------------------------------------------------------------ placement
def placement(p: Parser, level: str) -> dict:
    """Which loops get PIPELINE (and for L2 which array dimensions get ARRAY_PARTITION)."""
    assert level in ("L1", "L2"), level
    targets = []                                    # (loop, branch, unrolled children)
    for L in p.all_loops():
        if L.children:
            inner = [c for c in L.children if not c.children]
            if not inner:
                continue
            if len(inner) == len(L.children) and all(c.trip is not None for c in inner):
                targets.append((L, "parent", inner))
            else:
                targets += [(c, "innermost", []) for c in inner]
        elif L.parent is None:
            targets.append((L, "innermost_top", []))
    loops, parts, skipped = [], {}, []
    for L, branch, unrolled in targets:
        loops.append(dict(function=L.func, kind=L.kind, line=p.line(p.toks[L.kw].start), var=L.var, trip=L.trip,
                          branch=branch, pipeline="II=1",
                          unrolled=[dict(line=p.line(p.toks[c.kw].start), var=c.var, trip=c.trip) for c in unrolled]))
        if level == "L2":
            for c in unrolled:
                for name, dim, how in array_dims(p, c):
                    if how != "array":
                        skipped.append(dict(function=c.func, array=name, dim=dim, reason=how,
                                            loop_line=p.line(p.toks[c.kw].start)))
                        continue
                    key = (c.func, name, dim)
                    f = min(c.trip, MAX_FACTOR)
                    parts[key] = max(parts.get(key, 0), f)
    partitions = [dict(function=f, array=a, dim=d, factor=v, type="cyclic") for (f, a, d), v in sorted(parts.items())]
    return dict(loops=loops, partitions=partitions, skipped=skipped)


def declared_arrays(p: Parser, func: str) -> dict:
    """name -> (n_dims, scope, insertion char offset) for parameters, locals of `func` and globals; pointers -> n_dims 0."""
    out = {}
    T = p.toks
    fn = next(f for f in p.funcs if f[0] == func)
    _, ob, cb, params = fn
    # globals: declarations outside every function body
    spans = [(T[f[1]].start, T[f[2]].end) for f in p.funcs]
    for m in re.finditer(r"([A-Za-z_]\w*)\s*((?:\[[^\]]*\])+)", p.src):
        if not any(a <= m.start() < b for a, b in spans) and not _in_dir(p, m.start()):
            pre = p.src[:m.start()].rstrip()
            if re.search(r"(?:\b(?:" + "|".join(TYPE_WORDS) + r")|[,*])\s*$", pre) and m.group(1) not in out:
                out[m.group(1)] = (m.group(2).count("["), "global", T[ob].end)
    for prm in _split_top(params):
        m = re.search(r"([A-Za-z_]\w*)\s*((?:\[[^\]]*\])*)\s*$", prm)
        if m:
            nd = m.group(2).count("[")
            out[m.group(1)] = (nd, "param" if nd else "pointer" if "*" in prm else "scalar", T[ob].end)
    i = ob + 1
    while i < cb:                                   # local declarations anywhere in the body
        t = T[i]
        if t.kind == "id" and t.text in TYPE_WORDS and (i == ob + 1 or T[i - 1].text in (";", "{", "}", ")")):
            j = i
            while T[j].text != ";":
                j = p.match[j] + 1 if T[j].text in "({" and T[j].kind == "op" else j + 1
            decl = p.src[t.start:T[j].start]
            for m in re.finditer(r"([A-Za-z_]\w*)\s*((?:\[[^\]]*\])+)", decl):
                out[m.group(1)] = (m.group(2).count("["), "local", T[j].end)
            i = j + 1
            continue
        i += 1
    return out


def _in_dir(p, pos):
    return any(a <= pos < b for a, b, _ in p.dirs)


def _split_top(s):
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return [x for x in out + [cur] if x.strip()]


def array_dims(p: Parser, L: Loop):
    """(array, dim, how) for every array access in L's body whose index in that dim uses L's variable.
    how: 'array' (partition it) or the reason it is skipped ('pointer', 'scalar', 'undeclared', 'dims')."""
    if not L.var:
        return []
    decl = declared_arrays(p, L.func)
    T, out, seen = p.toks, [], set()
    a, b = L.body
    # names assigned in the body from the loop variable (e.g. stencil-3d: long _in_ko = 1L + 1L * ko) count as it
    dep = {L.var}
    body = p.src[T[a].start:T[b].end]
    for _ in range(3):
        for m in re.finditer(r"([A-Za-z_]\w*)\s*=(?!=)([^;]*);", body):
            if set(re.findall(r"[A-Za-z_]\w*", m.group(2))) & dep and "[" not in body[max(0, m.start() - 1):m.start()]:
                dep.add(m.group(1))
    i = a
    while i <= b:
        t = T[i]
        if t.kind == "id" and i + 1 <= b and T[i + 1].text == "[" and (i == 0 or T[i - 1].text not in (".", "->")):
            name, k, idx = t.text, i + 1, []
            while k <= b and T[k].text == "[":
                c = p.match[k]
                idx.append({T[x].text for x in range(k + 1, c) if T[x].kind == "id"})
                k = c + 1
            for d, ids in enumerate(idx, 1):
                if ids & dep and (name, d) not in seen:
                    seen.add((name, d))
                    nd, scope, _ = decl.get(name, (None, "undeclared", None))
                    how = "array" if scope in ("param", "local", "global") and d <= nd else (
                        scope if scope != "param" else "dims")
                    out.append((name, d, how))
            i = k
            continue
        i += 1
    return out


# ------------------------------------------------------------------ rewriting
def apply(src: str, level: str, macros: dict | None = None):
    """-> (variant source, placement with variant line numbers). L0/L-1: the source unchanged, no placement."""
    if level in ("L0", "L-1"):
        return src, None
    p = Parser(src, macros)
    pl = placement(p, level)
    ins = []                                        # (char offset, text); applied from the end
    by_line = {}
    for L in p.all_loops():
        by_line.setdefault(p.line(p.toks[L.kw].start), []).append(L)
    for e in pl["loops"]:
        cands = [L for L in by_line[e["line"]] if L.kind == e["kind"] and L.var == e["var"]]
        assert len(cands) == 1, f"two loops of the same kind and variable on line {e['line']}"
        L = cands[0]
        first, last = L.body
        if L.block:
            ins.append((p.toks[first].end, f"\n{PIPELINE}\n"))
        else:
            ins.append((p.toks[first].start, f"{{\n{PIPELINE}\n"))
            ins.append((p.toks[last].end, "\n}"))
    for part in pl["partitions"]:
        nd, scope, pos = declared_arrays(p, part["function"])[part["array"]]
        ins.append((pos, f"\n#pragma HLS ARRAY_PARTITION variable={part['array']} type=cyclic "
                         f"factor={part['factor']} dim={part['dim']}\n"))
    out = src
    for pos, text in sorted(ins, key=lambda x: -x[0]):
        out = out[:pos] + text + out[pos:]
    # variant line of every placed loop (same loops, same order)
    q = Parser(out, macros)
    old, new = list(p.all_loops()), list(q.all_loops())
    assert len(old) == len(new), "the rewrite changed the loop structure"
    lmap = {p.line(p.toks[a.kw].start): q.line(q.toks[b.kw].start) for a, b in zip(old, new)}
    for e in pl["loops"]:
        e["variant_line"] = lmap[e["line"]]
        for u in e["unrolled"]:
            u["variant_line"] = lmap[u["line"]]
    return out, pl


def pipelined_loops(src: str, macros: dict | None = None):
    """(loop, directly holds a PIPELINE pragma) for every loop of a source; used to check that none is nested."""
    p = Parser(src, macros)
    res = []
    for L in p.all_loops():
        a, b = p.toks[L.body[0]].start, p.toks[L.body[1]].end
        kids = [(p.toks[c.body[0]].start, p.toks[c.body[1]].end) for c in L.children]
        has = any(a <= s < b and "pragma HLS PIPELINE" in t and not any(x <= s < y for x, y in kids)
                  for s, _, t in p.dirs)
        res.append((L, has))
    return p, res


def nested_pipelines(src: str, macros: dict | None = None) -> list[int]:
    """Lines of pipelined loops that sit inside another pipelined loop (must be empty)."""
    p, res = pipelined_loops(src, macros)
    piped = {id(L) for L, h in res if h}
    bad = []
    for L, h in res:
        q = L.parent
        while h and q is not None:
            if id(q) in piped:
                bad.append(p.line(p.toks[L.kw].start))
                break
            q = q.parent
    return bad
