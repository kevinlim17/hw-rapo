#!/usr/bin/env python3
"""Generate the benchmark kernels from the upstream sources in ../../third_party.

PolyBench/C 4.2.1: loop nests and init formulas kept, DATA_TYPE=float, N=16,
size arguments removed (HLS needs constant bounds). Golden output: the same
source compiled natively into the testbench under another name.
CHStone: algorithm source kept; main() replaced by an HLS top function with
array ports, and the original vectors/expected outputs moved to the testbench.
"""
import json, pathlib, re, shutil

HERE = pathlib.Path(__file__).resolve().parent
CH = HERE.parent.parent / "third_party" / "CHStone"
N = 16

def emit(name, files, origin):
    d = HERE / name
    d.mkdir(exist_ok=True)
    for fn, text in files.items():
        (d / fn).write_text(text)
    (d / "kernel.json").write_text(json.dumps(
        {"top": name, "sources": [name + ".c"], "testbench": ["tb.c"], "origin": origin}, indent=2) + "\n")

def poly(name, params, body, init, outs):
    """params: list of (decl, name); outs: list of (name, element count)."""
    sig = ", ".join(p for p, _ in params)
    kernel = f"#define N {N}\nvoid {name}({sig})\n{{\n{body}}}\n"
    arrays = [(d, n) for d, n in params if "[" in d]
    scal = {n for d, n in params if "[" not in d}
    decl = "".join(f"static {d}, {re.sub(r'^float +' + n, n + '_ref', d)};\n" for d, n in arrays)
    copy = "".join(f"  memcpy({n}_ref, {n}, sizeof {n});\n" for _, n in arrays)
    a = ", ".join(n for _, n in params)
    r = ", ".join(n if n in scal else n + "_ref" for _, n in params)
    cmp_ = "".join(f"  for (i = 0; i < {c}; i++) bad += ((float *){o})[i] != ((float *){o}_ref)[i];\n" for o, c in outs)
    tb = f"""#include <stdio.h>
#include <string.h>
/* golden model: same source, compiled natively under another name */
#define {name} {name}_ref
#include "{name}.c"
#undef {name}
void {name}({sig});
{decl}int main(void)
{{
  int i, j, bad = 0;
  (void)j;
{init}{copy}  {name}_ref({r});
  {name}({a});
{cmp_}  printf("mismatches=%d\\n", bad);
  return bad != 0;
}}
"""
    emit(name, {name + ".c": kernel, "tb.c": tb}, "PolyBench/C 4.2.1 (float, N=16)")

A2 = lambda n: (f"float {n}[{N}][{N}]", n)
A1 = lambda n: (f"float {n}[{N}]", n)
S = lambda n: (f"float {n}", n)
FOR2 = "  for (i = 0; i < N; i++)\n    for (j = 0; j < N; j++) {\n"

poly("gemm", [S("alpha"), S("beta"), A2("C"), A2("A"), A2("B")], """  int i, j, k;
  for (i = 0; i < N; i++) {
    for (j = 0; j < N; j++)
      C[i][j] *= beta;
    for (k = 0; k < N; k++) {
      for (j = 0; j < N; j++)
        C[i][j] += alpha * A[i][k] * B[k][j];
    }
  }
""", "  float alpha = 1.5f, beta = 1.2f;\n" + FOR2 + """      C[i][j] = (float)((i*j+1) % N) / N;
      A[i][j] = (float)(i*(j+1) % N) / N;
      B[i][j] = (float)(i*(j+2) % N) / N;
    }
""", [("C", "N*N")])

poly("k2mm", [S("alpha"), S("beta"), A2("A"), A2("B"), A2("C"), A2("D")], """  int i, j, k;
  float tmp[N][N];
  for (i = 0; i < N; i++)
    for (j = 0; j < N; j++) {
      tmp[i][j] = 0.0f;
      for (k = 0; k < N; ++k)
        tmp[i][j] += alpha * A[i][k] * B[k][j];
    }
  for (i = 0; i < N; i++)
    for (j = 0; j < N; j++) {
      D[i][j] *= beta;
      for (k = 0; k < N; ++k)
        D[i][j] += tmp[i][k] * C[k][j];
    }
""", "  float alpha = 1.5f, beta = 1.2f;\n" + FOR2 + """      A[i][j] = (float)((i*j+1) % N) / N;
      B[i][j] = (float)(i*(j+1) % N) / N;
      C[i][j] = (float)((i*(j+3)+1) % N) / N;
      D[i][j] = (float)(i*(j+2) % N) / N;
    }
""", [("D", "N*N")])

poly("atax", [A2("A"), A1("x"), A1("y")], """  int i, j;
  float tmp[N];
  for (i = 0; i < N; i++)
    y[i] = 0;
  for (i = 0; i < N; i++) {
    tmp[i] = 0.0f;
    for (j = 0; j < N; j++)
      tmp[i] = tmp[i] + A[i][j] * x[j];
    for (j = 0; j < N; j++)
      y[j] = y[j] + A[i][j] * tmp[i];
  }
""", "  for (i = 0; i < N; i++) x[i] = 1 + (i / (float)N);\n" + FOR2 +
"      A[i][j] = (float)((i+j) % N) / (5*N);\n    }\n", [("y", "N")])

poly("bicg", [A2("A"), A1("s"), A1("q"), A1("p"), A1("r")], """  int i, j;
  for (i = 0; i < N; i++)
    s[i] = 0;
  for (i = 0; i < N; i++) {
    q[i] = 0.0f;
    for (j = 0; j < N; j++) {
      s[j] = s[j] + r[i] * A[i][j];
      q[i] = q[i] + A[i][j] * p[j];
    }
  }
""", "  for (i = 0; i < N; i++) { p[i] = (float)(i % N) / N; r[i] = (float)(i % N) / N; }\n" + FOR2 +
"      A[i][j] = (float)(i*(j+1) % N) / N;\n    }\n", [("s", "N"), ("q", "N")])

poly("mvt", [A1("x1"), A1("x2"), A1("y_1"), A1("y_2"), A2("A")], """  int i, j;
  for (i = 0; i < N; i++)
    for (j = 0; j < N; j++)
      x1[i] = x1[i] + A[i][j] * y_1[j];
  for (i = 0; i < N; i++)
    for (j = 0; j < N; j++)
      x2[i] = x2[i] + A[j][i] * y_2[j];
""", """  for (i = 0; i < N; i++) {
    x1[i] = (float)(i % N) / N;
    x2[i] = (float)((i + 1) % N) / N;
    y_1[i] = (float)((i + 3) % N) / N;
    y_2[i] = (float)((i + 4) % N) / N;
  }
""" + FOR2 + "      A[i][j] = (float)(i*j % N) / N;\n    }\n", [("x1", "N"), ("x2", "N")])

def table(src, decl):
    """Return the '{...}' initialiser following a declaration."""
    i = src.index(decl + " =")  # the definition, not a mention in a comment
    return src[src.index("{", i):src.index("};", i) + 1]

# --- CHStone dfadd
src = (CH / "dfadd/dfadd.c").read_text(errors="replace")
d = HERE / "dfadd"; d.mkdir(exist_ok=True)
for f in ("softfloat.c", "softfloat.h", "milieu.h", "SPARC-GCC.h", "softfloat-macros", "softfloat-specialize"):
    shutil.copy(CH / "dfadd" / f, d / f)
emit("dfadd", {"dfadd.c": """/* HLS top around CHStone float64_add; loop taken from CHStone dfadd main() */
#include "softfloat.c"
void dfadd(const float64 a[46], const float64 b[46], float64 z[46])
{
  int i;
  for (i = 0; i < 46; i++)
    z[i] = float64_add(a[i], b[i]);
}
""", "tb.c": f"""#include <stdio.h>
typedef unsigned long long u64;
void dfadd(const u64 a[46], const u64 b[46], u64 z[46]);
static u64 a[46] = {table(src, 'a_input[N]')};
static u64 b[46] = {table(src, 'b_input[N]')};
static const u64 expect[46] = {table(src, 'z_output[N]')};
int main(void)
{{
  static u64 z[46];
  int i, bad = 0;
  dfadd(a, b, z);
  for (i = 0; i < 46; i++) bad += z[i] != expect[i];
  printf("mismatches=%d\\n", bad);
  return bad != 0;
}}
"""}, "CHStone dfadd")

# --- CHStone adpcm
src = (CH / "adpcm/adpcm.c").read_text(errors="replace")
cut = src.index("/*\n+-----", src.index("\nlogsch (int ih, int nbh)\n{"))
emit("adpcm", {"adpcm.c": src[:cut] + """
/* HLS top: CHStone adpcm_main() with its global buffers turned into ports */
void adpcm(const int test_data[100], int compressed[50], int result[100])
{
  int i;
  reset ();
  for (i = 0; i < 100; i += 2)
    compressed[i / 2] = encode (test_data[i], test_data[i + 1]);
  for (i = 0; i < 100; i += 2)
    {
      decode (compressed[i / 2]);
      result[i] = xout1;
      result[i + 1] = xout2;
    }
}
""", "tb.c": f"""#include <stdio.h>
void adpcm(const int test_data[100], int compressed[50], int result[100]);
static int in[100] = {table(src, 'test_data[SIZE]')};
static const int expect_c[100] = {table(src, 'test_compressed[SIZE]')};
static const int expect_r[100] = {table(src, 'test_result[SIZE]')};
int main(void)
{{
  static int c[50], r[100];
  int i, bad = 0;
  adpcm(in, c, r);
  for (i = 0; i < 50; i++) bad += c[i] != expect_c[i];
  for (i = 0; i < 100; i++) bad += r[i] != expect_r[i];
  printf("mismatches=%d\\n", bad);
  return bad != 0;
}}
"""}, "CHStone adpcm")

# --- CHStone sha
src = (CH / "sha/sha_driver.c").read_text(errors="replace")
d = HERE / "sha"; d.mkdir(exist_ok=True)
shutil.copy(CH / "sha/sha.h", d / "sha.h")
shutil.copy(CH / "sha/sha.c", d / "sha_core.c")
emit("sha", {"sha.c": """/* HLS top around CHStone sha_stream(); digest exported through a port */
#include "sha.h"
#include "sha_core.c"
void sha(INT32 digest[5])
{
  int i;
  sha_stream ();
  for (i = 0; i < 5; i++)
    digest[i] = sha_info_digest[i];
}
""", "tb.c": f"""#include <stdio.h>
void sha(unsigned int digest[5]);
static const unsigned int expect[5] = {table(src, 'outData[5]')};
int main(void)
{{
  unsigned int d[5];
  int i, bad = 0;
  sha(d);
  for (i = 0; i < 5; i++) bad += d[i] != expect[i];
  printf("mismatches=%d\\n", bad);
  return bad != 0;
}}
"""}, "CHStone sha")
