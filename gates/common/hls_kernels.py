"""Vitis HLS port of the 8 interim proxy template families (phaseord-minexp/phaseord/kernels.py).

Differences from the proxy version (documented in experiments/g2_proxy_validity/README.md):
  * globals -> top-function array arguments (Vitis needs an interface); no pragmas (preset P0);
  * a software reference copy `ref_<top>` lives in the testbench, the tb compares RTL output
    with it (exact for integers, rel. 1e-5 for floats) and returns non-zero on mismatch, so
    cosim PASS == functional equivalence;
  * the same input generator VAL(x, s) as the proxy harness.
Kernel id: tpl_<family>_<dtype>_<S|M>  (prefix avoids clashing with PolyBench `gemm`).
"""
from __future__ import annotations

import json
from pathlib import Path

INT_T = {"u8": "uint8_t", "u16": "uint16_t", "u32": "uint32_t"}
FP_T = {"f32": "float", "f64": "double"}
TOP = "kernel_top"

# name -> (dtypes, sizes, arrays(n), body, needs_mac)
FAMILIES = {
    "gemm": (("u16", "u32"), (8, 12),
             lambda n: [("A", [n, n], "in"), ("B", [n, n], "in"), ("C", [n, n], "out")],
             """  for (int i = 0; i < N; i++)
    for (int j = 0; j < N; j++) {
      DT acc = 0;
      for (int k = 0; k < N; k++) acc = mac(A[i][k], B[k][j], acc);
      C[i][j] = acc;
    }""", True),
    "gemv": (("u16", "u32"), (16, 24),
             lambda n: [("A", [n, n], "in"), ("x", [n], "in"), ("y", [n], "out")],
             """  for (int i = 0; i < N; i++) {
    DT acc = 0;
    for (int j = 0; j < N; j++) acc = ADD(acc, MUL(A[i][j], x[j]));
    y[i] = acc;
  }""", False),
    "fir": (("u16", "u32"), (32, 48),
            lambda n: [("h", [8], "in"), ("x", [n + 8], "in"), ("y", [n], "out")],
            """  for (int i = 0; i < N; i++) {
    DT acc = 0;
    for (int t = 0; t < T; t++) acc = mac(h[t], x[i + t], acc);
    y[i] = acc;
  }""", True),
    "syrk": (("u16", "u32"), (8, 12),
             lambda n: [("A", [n, n], "in"), ("C", [n, n], "io")],
             """  for (int i = 0; i < N; i++)
    for (int j = 0; j <= i; j++) {
      DT acc = C[i][j];
      for (int k = 0; k < N; k++) acc = ADD(acc, MUL(A[i][k], A[j][k]));
      C[i][j] = acc;
    }""", False),
    "clip": (("u8", "u16"), (48, 64),
             lambda n: [("x", [n], "in"), ("y", [n], "out"), ("z", [1], "out")],
             """  DT m = 0;
  for (int i = 0; i < N; i++) {
    DT v = x[i];
    DT t;
    if (v > (DT)100) t = (DT)(v - (DT)100); else t = 0;
    y[i] = t;
    if (t > m) m = t;
  }
  z[0] = m;""", False),
    "jacobi1d": (("f32", "f64"), (32, 48),
                 lambda n: [("A", [n], "io"), ("B", [n], "out")],
                 """  const DT c0 = (DT)0.33333;
  for (int t = 0; t < TS; t++) {
    for (int i = 1; i < N - 1; i++) B[i] = c0 * (A[i - 1] + A[i] + A[i + 1]);
    for (int i = 1; i < N - 1; i++) A[i] = B[i];
  }""", False),
    "conv2d": (("f32", "f64"), (10, 14),
               lambda n: [("W", [3, 3], "in"), ("In", [n, n], "in"), ("Out", [n - 2, n - 2], "out")],
               """  for (int i = 0; i < N - 2; i++)
    for (int j = 0; j < N - 2; j++) {
      DT acc = 0;
      for (int a = 0; a < 3; a++)
        for (int b = 0; b < 3; b++) acc = acc + W[a][b] * In[i + a][j + b];
      Out[i][j] = acc;
    }""", False),
    "dotnorm": (("f32", "f64"), (64, 96),
                lambda n: [("a", [n], "in"), ("b", [n], "in"), ("r", [2], "out")],
                """  DT s = 0, q = 0;
  for (int i = 0; i < N; i++) {
    s = s + a[i] * b[i];
    q = q + a[i] * a[i];
  }
  r[0] = s; r[1] = q;""", False),
}
def _mac(name="mac"):
    return f"static inline DT {name}(DT a, DT b, DT c) {{ return ADD(MUL(a, b), c); }}\n"


def all_kernels() -> list[dict]:
    out = []
    for fam, (dts, sizes, *_rest) in FAMILIES.items():
        for dt in dts:
            for lab, n in zip("SM", sizes):
                out.append(dict(kernel=f"tpl_{fam}_{dt}_{lab}", family=fam, dtype=dt, size=lab, n=n,
                                proxy_kernel=f"{fam}_{dt}_{lab}"))
    return out


LEVEL_SUFFIXES = ("@L1", "@L2")       # round3 pragma variants (preset P1 = L1, P2 = L2); no suffix = P0


def split_level(kid: str) -> tuple[str, str]:
    """'tpl_fir_u16_M@L2' -> ('tpl_fir_u16_M', 'L2'); no suffix -> (kid, 'L0')."""
    for s in LEVEL_SUFFIXES:
        if kid.endswith(s):
            return kid[:-len(s)], s[1:]
    return kid, "L0"


def parse_id(kid: str) -> dict:
    base, level = split_level(kid)
    for k in all_kernels():
        if k["kernel"] == base:
            return dict(k, kernel=kid, level=level) if level != "L0" else k
    raise KeyError(kid)


def family_of(kid: str) -> str:
    return parse_id(kid)["family"] if kid.startswith("tpl_") else split_level(kid)[0]


def _params(arrs):
    return ", ".join(f"DT {nm}" + "".join(f"[{d}]" for d in dims) for nm, dims, _ in arrs)


def sources(kid: str) -> dict[str, str]:
    base, level = split_level(kid)
    if level != "L0":       # P1/P2: the P0 kernel.c with the round3 pragmas; header and testbench unchanged
        from . import pragma
        out = sources(base)
        out["kernel.c"] = pragma.apply(out["kernel.c"], level, macros=pragma.macros_of(out["kernel.h"]))[0]
        return out
    k = parse_id(kid)
    dts, sizes, arrays, body, needs_mac = FAMILIES[k["family"]]
    dt, n = k["dtype"], k["n"]
    is_int = dt in INT_T
    arrs = arrays(n)
    h = ["#ifndef KERNEL_H", "#define KERNEL_H", "#include <stdint.h>",
         f"typedef {INT_T.get(dt) or FP_T[dt]} DT;", f"#define N {n}", "#define T 8", "#define TS 3"]
    if is_int:
        h += ["#define MUL(a,b) ((DT)((uint32_t)(a)*(uint32_t)(b)))",
              "#define ADD(a,b) ((DT)((uint32_t)(a)+(uint32_t)(b)))"]
    else:
        h += ["#define MUL(a,b) ((a)*(b))", "#define ADD(a,b) ((a)+(b))"]
    h += [f"void {TOP}({_params(arrs)});", f"void ref_{TOP}({_params(arrs)});", "#endif"]
    def fn(name, mac="mac"):
        b = body.replace("mac(", mac + "(")
        return (_mac(mac) if needs_mac else "") + f"void {name}({_params(arrs)}) {{\n{b}\n}}\n"
    kernel_c = '#include "kernel.h"\n' + fn(TOP)
    # testbench: separate static copy of the body as software reference
    val = ("(DT)(((x) * 2654435761u + (s) * 40503u) % 251u)" if is_int
           else "((DT)(((x) * 2654435761u + (s) * 40503u) % 251u) / (DT)251)")
    tb = ["#include <stdio.h>", "#include <string.h>", "#include <math.h>", '#include "kernel.h"',
          f"#define VAL(x, s) {val}"]
    ref = fn(f"ref_{TOP}", "mac_ref")
    tb.append(ref)
    for nm, dims, _ in arrs:
        decl = "".join(f"[{d}]" for d in dims)
        tb.append(f"static DT {nm}{decl}, {nm}_ref{decl};")
    tb.append("int main(void) {")
    for i, (nm, dims, io) in enumerate(arrs):
        tb.append(f"  {{ DT *p = (DT *){nm}, *q = (DT *){nm}_ref; for (unsigned u = 0; u < sizeof({nm}) / sizeof(DT); u++)"
                  + (f" {{ p[u] = VAL(u, {i + 1}u); q[u] = p[u]; }} }}" if io in ("in", "io")
                     else " { p[u] = 0; q[u] = 0; } }"))
    tb.append(f"  {TOP}({', '.join(nm for nm, _, _ in arrs)});")
    tb.append(f"  ref_{TOP}({', '.join(nm + '_ref' for nm, _, _ in arrs)});")
    tb.append("  int err = 0;")
    for nm, dims, io in arrs:
        if io in ("out", "io"):
            cmp = ("p[u] != q[u]" if is_int else
                   "fabs((double)p[u] - (double)q[u]) > 1e-5 * (fabs((double)q[u]) + 1e-12)")
            tb.append(f"  {{ DT *p = (DT *){nm}, *q = (DT *){nm}_ref; for (unsigned u = 0; u < sizeof({nm}) / sizeof(DT); u++)"
                      f" if ({cmp}) err++; }}")
    tb.append('  printf(err ? "TB FAIL %d mismatches\\n" : "TB PASS\\n", err);')
    tb.append("  return err ? 1 : 0;\n}")
    return {"kernel.h": "\n".join(h) + "\n", "kernel.c": kernel_c, "tb.c": "\n".join(tb) + "\n"}


def write_kernel(kid: str, dst: Path) -> Path:
    d = Path(dst) / kid
    d.mkdir(parents=True, exist_ok=True)
    for name, text in sources(kid).items():
        (d / name).write_text(text)
    (d / "top.txt").write_text(TOP + "\n")
    return d


def write_all(dst: Path) -> list[dict]:
    meta = all_kernels()
    for k in meta:
        write_kernel(k["kernel"], dst)
    (Path(dst) / "manifest.json").write_text(json.dumps(meta, indent=1))
    return meta
