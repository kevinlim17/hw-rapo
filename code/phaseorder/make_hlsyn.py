#!/usr/bin/env python3
"""Generate benchmarks_hlsyn/ (33 kernels) from the HLSyn archive.

Kept as in HLSyn: code, problem sizes, data types.
Changed: '#pragma ACCEL' lines removed (Merlin templates such as auto{__PIPE__L0}, no Vitis meaning);
stencil-3d's sol[32768] widened to sol[39304], because the kernel writes up to index 38112.
Testbench: the same source compiled for x86 under another name is the golden model.
Every array the kernel writes is compared exactly; NaN/Inf in the golden output is an error.
"""
import json, pathlib, re, shutil, tarfile

HERE = pathlib.Path(__file__).resolve().parent
ARCHIVE = HERE.parent.parent / "benchmark/HLSyn/data/HLSyn_data.tar.gz"
OUT = HERE / "benchmarks_hlsyn"
SIZE_VARIANTS = {"atax-medium", "bicg-medium", "bicg-large", "fdtd-2d-large", "gemm-p-large", "gemver-medium",
                 "gesummv-medium", "mvt-medium", "symm-opt-medium"}
RENAME = {"stencil_stencil2d": "stencil-2d"}
TOP = {"aes": "aes256_encrypt_ecb"}

# Scalars by name; integer size arguments are unused by the kernels.
SCALAR = {"alpha": "1.5", "beta": "1.2", "float_n": "100.0", "C0": "2", "C1": "3"}
# Inputs that must satisfy a precondition. "idx" is the flat index, RND a value in (0, 1].
INIT = {
    ("md", "position_x"): "(idx % 8) * 1.5 + 0.5 * RND", ("md", "position_y"): "(idx / 8 % 8) * 1.5 + 0.5 * RND",
    ("md", "position_z"): "(idx / 64) * 1.5 + 0.5 * RND",          # no two atoms coincide
    ("md", "NL"): "(idx / 16 + 1 + (idx % 16) * 5) % 256",           # never the atom itself
    ("spmv-crs", "cols"): "(int)(RND * 493)", ("spmv-ellpack", "cols"): "(int)(RND * 493)",
    ("spmv-crs", "rowDelimiters"): "idx * 1666 / 494",             # increasing, ends at 1666
    ("nw", "SEQA"): '"ACGT"[(int)(RND * 3.99)]', ("nw", "SEQB"): '"ACGT"[(int)(RND * 3.99)]',
}
# Cells the kernel writes, where it leaves part of an output array untouched.
WRITTEN = {
    ("nw", "ptr"): "idx / 129 >= 1 && idx % 129 >= 1",
    ("stencil-2d", "sol"): "idx / 64 < 126 && idx % 64 < 62",
    ("stencil-3d", "sol"): "idx / 1156 >= 1 && idx / 1156 <= 32 && idx / 34 % 34 >= 1 && idx / 34 % 34 <= 32 && idx % 34 >= 1 && idx % 34 <= 32",
}

def params(src, top):
    sig = re.search(rf"^void {top}\(([^)]*)\)", src, re.M).group(1)
    for p in sig.split(","):
        t, n, dims = re.fullmatch(r"\s*(.+?)\s*(\w+)\s*((?:\[\d+\])*)\s*", p).groups()
        yield t, n, [int(x) for x in re.findall(r"\d+", dims)]

def testbench(name, src, file, top):
    ps = list(params(src, top))
    body = re.sub(r"/\*.*?\*/|//[^\n]*", "", src[src.index(f"void {top}("):], flags=re.S)
    body = body[body.index("{"):]
    sig = ", ".join(f"{t} {n}" + "".join(f"[{d}]" for d in dims) for t, n, dims in ps)
    decl, init, copy, cmp_, outs = "", "", "", "", []
    for t, n, dims in ps:
        if t.endswith("*"):                        # aes context
            st = t[:-1].strip()
            decl += f"static {st} {n}, {n}_ref;\n"
            cmp_ += "".join(f"  for (idx = 0; idx < 32; idx++) bad += {n}.{m}[idx] != {n}_ref.{m}[idx];\n" for m in ("key", "enckey", "deckey"))
            outs.append(n)
            continue
        if not dims:
            init += f"  {t} {n} = {SCALAR.get(n, '0')};\n"
            continue
        size, ix = 1, "".join(f"[{d}]" for d in dims)
        for d in dims:
            size *= d
        decl += f"static {t} {n}{ix}, {n}_ref{ix};\n"
        value = INIT.get((name, n), "RND" if t == "double" else "(int)(RND * 255)")
        init += f"  for (idx = 0; idx < {size}; idx++) (({t} *){n})[idx] = {value};\n"
        copy += f"  memcpy({n}_ref, {n}, sizeof {n});\n"
        if re.search(rf"\b{n}\s*(\[[^=;]*?\])+\s*[-+*/^]?=[^=]", body) or (name == "aes" and n == "buf"):
            outs.append(n)
            cond = WRITTEN.get((name, n))
            test = f"(({t} *){n})[idx] != (({t} *){n}_ref)[idx]"
            if t == "double":
                test += f" || !isfinite((({t} *){n}_ref)[idx])"
            cmp_ += f"  for (idx = 0; idx < {size}; idx++) bad += {f'({cond}) && ' if cond else ''}({test});\n"
    assert outs, name
    args = lambda suf: ", ".join(("&" if t.endswith("*") else "") + n + (suf if dims or t.endswith("*") else "") for t, n, dims in ps)
    rename = "#define sbox sbox_ref\n" if "sbox" in src else ""
    unrename = "#undef sbox\n" if rename else ""
    return f"""#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
{rename}#define {top} {top}_ref
#include "{file}"
#undef {top}
{unrename}void {top}({sig});
static unsigned seed = 1;
static double rnd(void) {{ seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }}
#define RND rnd()
{decl}int main(void)
{{
  int idx, bad = 0;
{init}{copy}  {top}_ref({args('_ref')});
  {top}({args('')});
{cmp_}  printf("mismatches=%d\\n", bad);
  return bad != 0;
}}
""", outs

def main():
    made = []
    with tarfile.open(ARCHIVE) as tar:
        for m in sorted(tar.getmembers(), key=lambda m: m.name):
            if not (m.isfile() and m.name.startswith("data/sources/") and m.name.endswith("_kernel.c")):
                continue
            up = pathlib.PurePosixPath(m.name).name[:-len("_kernel.c")]
            if up in SIZE_VARIANTS:
                continue
            name = RENAME.get(up, up)
            src = tar.extractfile(m).read().decode()
            src = re.sub(r"^[ \t]*#pragma ACCEL[^\n]*\n", "", src, flags=re.M)
            origin = "HLSyn, original size and types, ACCEL pragmas removed"
            if name == "stencil-3d":
                assert src.count("sol[32768]") == 1
                src = src.replace("sol[32768]", "sol[39304]")
                origin += "; sol[32768] widened to sol[39304] (out-of-bounds write in the original)"
            top = TOP.get(name) or re.findall(r"^void (\w+)\(", src, re.M)[-1]
            file = f"{up}_kernel.c"
            tb, outs = testbench(name, src, file, top)
            d = OUT / f"hlsyn-{name}"
            shutil.rmtree(d, ignore_errors=True)
            d.mkdir(parents=True)
            (d / file).write_text(src)
            (d / "tb.c").write_text(tb)
            (d / "kernel.json").write_text(json.dumps(
                {"top": top, "sources": [file], "testbench": ["tb.c"], "origin": origin, "checked": outs}, indent=2) + "\n")
            made.append((d.name, top, outs))
    assert len(made) == 33, len(made)
    for x in made:
        print(*x)

if __name__ == "__main__":
    main()
