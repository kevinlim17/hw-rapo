"""Label-free program features from textual LLVM IR (works for typed-pointer LLVM 3.9/7 IR
and opaque-pointer LLVM >=15 IR). Method plan §1.4: extracted from -O0 IR, before intervention.

hw_features(ir, drop_bitwidth=False)  -> HW-behaviour vector (HW-RAPO)
ir_semantic_features(ir)              -> opcode distribution (RAPO-style level-4 fallback)
Loop structure is estimated from CFG back-edges (block order), which is exact for clang -O0
output of structured C loops and an approximation otherwise.
"""
from __future__ import annotations

import math
import re
from collections import Counter

RE_DEF = re.compile(r"^define\b")
RE_LABEL = re.compile(r'^([\w.$-]+|"[^"]+"):')
RE_ASSIGN = re.compile(r"^%[\w.$\"-]+\s*=\s*(.*)$")
RE_INT = re.compile(r"\bi(\d+)\b")
SKIP_CALLS = ("llvm.dbg.", "llvm.lifetime.", "llvm.stacksave", "llvm.stackrestore")
BIN = {"add", "sub", "mul", "udiv", "sdiv", "urem", "srem", "shl", "lshr", "ashr", "and", "or", "xor",
       "fadd", "fsub", "fmul", "fdiv", "frem"}
WIDTH_BINS = ((1, 8), (9, 16), (17, 32), (33, 10 ** 6))


def _functions(text: str):
    funcs, cur = [], None
    for raw in text.splitlines():
        line = raw.split(";")[0].rstrip() if not raw.lstrip().startswith(";") else ""
        if RE_DEF.match(raw):
            cur = {"blocks": [["entry", []]]}
            funcs.append(cur)
            continue
        if cur is None:
            continue
        s = line.strip()
        if s == "}":
            cur = None
            continue
        if not s:
            continue
        m = RE_LABEL.match(s)
        if m and not s.startswith("%"):
            cur["blocks"].append([m.group(1).strip('"'), []])
            continue
        cur["blocks"][-1][1].append(s)
    for f in funcs:   # drop the synthetic empty entry when clang names the first block
        if f["blocks"] and not f["blocks"][0][1] and len(f["blocks"]) > 1:
            f["blocks"].pop(0)
    return funcs


def _opcode(inst: str) -> tuple[str, str]:
    m = RE_ASSIGN.match(inst)
    rest = m.group(1) if m else inst
    toks = rest.split()
    if not toks:
        return "", rest
    op = toks[0]
    if op in ("tail", "musttail", "notail"):
        op = toks[1] if len(toks) > 1 else op
    return op, rest


def _width(op: str, rest: str) -> int | None:
    if op in BIN or op in ("icmp", "select", "load", "store", "phi", "trunc", "zext", "sext"):
        if op in ("fadd", "fsub", "fmul", "fdiv", "frem") or " float" in rest or " double" in rest:
            if "double" in rest.split(",")[0]:
                return 64
            if "float" in rest.split(",")[0]:
                return 32
        m = RE_INT.search(rest.split(",")[0] if op != "select" else rest)
        if m:
            return int(m.group(1))
    return None


def _loops(blocks):
    """back-edges (br to an earlier block) -> n_loops, max nesting depth."""
    pos = {name: i for i, (name, _) in enumerate(blocks)}
    spans = []
    for i, (_, insts) in enumerate(blocks):
        for s in insts:
            if s.startswith("br ") or s.startswith("switch "):
                for t in re.findall(r"label %([\w.$\"-]+)", s):
                    j = pos.get(t.strip('"'))
                    if j is not None and j <= i:
                        spans.append((j, i))
    depth = 0
    for a in spans:
        depth = max(depth, sum(1 for b in spans if b[0] <= a[0] and a[1] <= b[1]))
    return len(spans), depth


def _scan(text: str):
    ops, widths, mem_bases = Counter(), [], set()
    n_loops = depth = 0
    for f in _functions(text):
        nl, dp = _loops(f["blocks"])
        n_loops += nl
        depth = max(depth, dp)
        for _, insts in f["blocks"]:
            for s in insts:
                op, rest = _opcode(s)
                if not op or op.startswith("!"):
                    continue
                if op == "call" and any(c in rest for c in SKIP_CALLS):
                    continue
                ops[op] += 1
                w = _width(op, rest)
                if w:
                    widths.append(w)
                if op in ("load", "store", "getelementptr"):
                    for g in re.findall(r"@[\w.$-]+|%[\w.$-]*(?:arg|[A-Za-z])[\w.$-]*", rest)[-1:]:
                        mem_bases.add(g)
    return ops, widths, n_loops, depth, mem_bases


def hw_features(text: str, drop_bitwidth: bool = False) -> dict:
    ops, widths, n_loops, depth, bases = _scan(text)
    ign = {"alloca", "br", "ret", "getelementptr", "phi", "bitcast", "unreachable"}
    tot = max(sum(v for k, v in ops.items() if k not in ign), 1)
    g = lambda *ks: sum(ops.get(k, 0) for k in ks) / tot
    f = {
        "frac_mem": g("load", "store"),
        "frac_mul": g("mul", "fmul"),
        "frac_div": g("udiv", "sdiv", "urem", "srem", "fdiv", "frem"),
        "frac_addsub": g("add", "sub", "fadd", "fsub"),
        "frac_fp": g("fadd", "fsub", "fmul", "fdiv", "frem", "fcmp", "fptrunc", "fpext", "sitofp", "uitofp",
                     "fptosi", "fptoui"),
        "frac_cmp_sel": g("icmp", "fcmp", "select"),
        "frac_logic_shift": g("and", "or", "xor", "shl", "lshr", "ashr"),
        "frac_cast": g("trunc", "zext", "sext"),
        "frac_call": g("call"),
        "n_loops": float(n_loops),
        "loop_depth": float(depth),
        "log_insts": math.log2(tot),
        "n_mem_bases": float(len(bases)),
    }
    if not drop_bitwidth:
        n = max(len(widths), 1)
        for lo, hi in WIDTH_BINS:
            f[f"w_{lo}_{hi if hi < 10**6 else 'inf'}"] = sum(lo <= w <= hi for w in widths) / n
        f["mean_width"] = sum(widths) / n if widths else 0.0
        f["max_width"] = float(max(widths)) if widths else 0.0
    return f


BITWIDTH_KEYS = {"w_1_8", "w_9_16", "w_17_32", "w_33_inf", "mean_width", "max_width"}


def ir_semantic_features(text: str) -> dict:
    ops, *_ = _scan(text)
    tot = max(sum(ops.values()), 1)
    return {f"op_{k}": v / tot for k, v in sorted(ops.items())}


def align(feature_dicts: dict) -> tuple[list[str], dict]:
    """union of keys -> fixed column order; missing = 0."""
    cols = sorted({k for d in feature_dicts.values() for k in d})
    return cols, {name: [d.get(c, 0.0) for c in cols] for name, d in feature_dicts.items()}


def structure_features(text: str) -> dict:
    """CFG/def-use structure summary — DAPO-SR *fallback level L4* ("structure-lite").
    NOT a DAPO reproduction (DAPO uses a heterogeneous graph + contrastive GNN)."""
    funcs = _functions(text)
    nb = ne = nphi = nbr = ninst = 0
    uses = Counter()
    defs = set()
    n_loops = depth = 0
    for f in funcs:
        nl, dp = _loops(f["blocks"])
        n_loops += nl; depth = max(depth, dp)
        nb += len(f["blocks"])
        for _, insts in f["blocks"]:
            for s in insts:
                ninst += 1
                m = RE_ASSIGN.match(s)
                if m:
                    defs.add(s.split("=")[0].strip())
                    nphi += m.group(1).startswith("phi")
                if s.startswith("br ") or s.startswith("switch "):
                    nbr += 1
                    ne += len(re.findall(r"label %", s))
                for v in re.findall(r"%[\w.$-]+", s.split("=", 1)[1] if m else s):
                    uses[v] += 1
    fan = [uses.get(d, 0) for d in defs]
    return {"n_blocks": float(nb), "n_edges": float(ne), "cyclomatic": float(ne - nb + 2 * max(len(funcs), 1)),
            "avg_block": ninst / max(nb, 1), "frac_phi": nphi / max(ninst, 1), "frac_branch": nbr / max(ninst, 1),
            "mean_fanout": (sum(fan) / len(fan)) if fan else 0.0, "max_fanout": float(max(fan) if fan else 0),
            "n_loops": float(n_loops), "loop_depth": float(depth), "n_funcs": float(len(funcs))}
