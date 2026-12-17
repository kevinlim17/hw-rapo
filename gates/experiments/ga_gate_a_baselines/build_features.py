"""Gate A step 1 — label-free representations for every kernel (from -O0 IR).

  hw          : HW-RAPO HW-behaviour features (bit-width, loop, memory, op-mix)
  hw_nobw     : same without bit-width features (interim §7 Q4 ablation)
  ir_opcode   : RAPO-style fallback L4 (opcode distribution; IR-BERT unavailable)
  ir2vec      : RAPO-style fallback L3, only if VG_IR2VEC=<ir2vec binary> is set
  struct_lite : DAPO-SR fallback L4 (CFG/def-use structure summary) — NOT a DAPO reproduction
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, features as F, hls_kernels, irsrc
from common.results_io import write_csv


def ir2vec_vec(ll: Path) -> list | None:
    b = os.environ.get("VG_IR2VEC")
    if not b:
        return None
    o = ll.with_suffix(".ir2vec.txt")
    p = subprocess.run([b, "-fa", "-level", "p", "-o", str(o), str(ll)], capture_output=True, text=True)
    if p.returncode or not o.exists():
        return None
    return [float(x) for x in o.read_text().split()[-300:]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-bench", action="store_true")
    a = ap.parse_args()
    out = HERE / "results"
    work = out / "ir_o0"
    kernels = [k["kernel"] for k in hls_kernels.all_kernels()] + ([] if a.no_bench else config.BENCH_KERNELS)
    reps = {"hw": {}, "hw_nobw": {}, "ir_opcode": {}, "struct_lite": {}, "ir2vec": {}}
    missing = []
    for k in kernels:
        txt = irsrc.o0_ir(k, work)
        if not txt:
            missing.append(k); continue
        (work / f"{k}.all.ll").write_text(txt)
        reps["hw"][k] = F.hw_features(txt)
        reps["hw_nobw"][k] = F.hw_features(txt, drop_bitwidth=True)
        reps["ir_opcode"][k] = F.ir_semantic_features(txt)
        reps["struct_lite"][k] = F.structure_features(txt)
        v = ir2vec_vec(work / f"{k}.all.ll")
        if v:
            reps["ir2vec"][k] = {f"d{i}": x for i, x in enumerate(v)}
    levels = {"hw": "HW-RAPO", "hw_nobw": "ablation", "ir_opcode": "RAPO-style L4 (opcode histogram)",
              "ir2vec": "RAPO-style L3 (IR2Vec)", "struct_lite": "DAPO-SR L4 (structure-lite, not DAPO)"}
    for name, d in reps.items():
        if not d:
            continue
        cols, M = F.align(d)
        write_csv(out / f"features_{name}.csv", [dict(kernel=k, family=hls_kernels.family_of(k), **dict(zip(cols, M[k])))
                                                 for k in sorted(M)])
    (out / "features_info.json").write_text(json.dumps({
        "clang": irsrc.clang_bin(), "kernels": len(kernels), "missing_ir": missing,
        "levels": {k: levels[k] for k, d in reps.items() if d}}, indent=1, ensure_ascii=False))
    print(f"features for {len(kernels) - len(missing)}/{len(kernels)} kernels; missing={missing}")


if __name__ == "__main__":
    main()
