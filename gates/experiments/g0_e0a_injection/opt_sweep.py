"""G0 part A — opt-only acceptance sweep on LLVM 7 (no synthesis; seconds).

For every candidate pass: run the Vitis-bundled `opt -<pass>` on each frontend IR file and record
accepted / failed / timeout and whether the IR changed. Frontend IR source, in order:
  1. VG_FRONTEND_IR glob (e.g. phaseorder's stored frontend IR; probe prints candidates)
  2. phaseorder's stored frontend IR (logs/phaseorder/frontend/*.bc)
  3. fallback: compile the 32 tpl_* kernels with the Vitis clang (-O0 -emit-llvm), then -mem2reg
     is NOT applied (the hook sees memory-form IR, REPORT §3).
"""
import glob
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, hls_kernels, passes as P

TIMEOUT = 60


def frontend_irs(work: Path) -> list[Path]:
    g = os.environ.get("VG_FRONTEND_IR")
    if g:
        return [Path(p) for p in sorted(glob.glob(g))]
    stored = sorted((config.PHASEORDER_DATA / "frontend").glob("*.bc"))   # exactly what the hook sees
    if stored:
        return stored
    clang = Path(config.VITIS_OPT).with_name("clang")
    out = []
    for k in hls_kernels.all_kernels()[::4]:          # one variant per family+dtype -> 8 files
        d = hls_kernels.write_kernel(k["kernel"], work / "src")
        bc = work / f"{k['kernel']}.bc"
        r = subprocess.run([str(clang), "-O0", "-emit-llvm", "-c", str(d / "kernel.c"), "-I", str(d), "-o", str(bc)],
                           capture_output=True, text=True, env=config.tool_env())
        if r.returncode == 0:
            out.append(bc)
        else:
            print("clang failed", k["kernel"], r.stderr[:300])
    return out


def sha(p: Path) -> str:
    return hashlib.sha1(p.read_bytes()).hexdigest()[:16] if p.exists() else ""


def main():
    work = HERE / "results" / "opt_sweep_work"
    work.mkdir(parents=True, exist_ok=True)
    irs = frontend_irs(work)
    if not irs:
        sys.exit("no frontend IR found (set VG_FRONTEND_IR)")
    sweep = P.SIGMA_CAND + [p for ps in P.PROBE_EXCLUDED.values() for p in ps]
    plain = {}                # opt with no pass: rewriting alone already changes the file
    for ir in irs:
        o = work / "plain.bc"
        o.unlink(missing_ok=True)
        subprocess.run([config.VITIS_OPT, str(ir), "-o", str(o)], capture_output=True, env=config.tool_env())
        plain[ir] = sha(o)
    rows, per = [], {}
    for p in sweep:
        acc = changed = 0
        for ir in irs:
            o = work / "out.bc"
            try:
                r = subprocess.run([config.VITIS_OPT, P.flag(p), str(ir), "-o", str(o)], capture_output=True,
                                   text=True, timeout=TIMEOUT, env=config.tool_env())
                st = "accepted" if r.returncode == 0 else "failed"
                err = r.stderr.strip().splitlines()[-1][:160] if r.returncode and r.stderr.strip() else ""
            except subprocess.TimeoutExpired:
                st, err = "timeout", ""
            ch = st == "accepted" and sha(o) != plain[ir]
            acc += st == "accepted"; changed += ch
            rows.append(dict(pass_name=p, tier=P.TIER_OF[p], ir=ir.name, status=st, ir_changed=ch, err=err))
        per[p] = dict(tier=P.TIER_OF[p], n_ir=len(irs), accepted=acc, changed=changed, accepted_any=acc > 0)
    ver = subprocess.run([config.VITIS_OPT, "--version"], capture_output=True, text=True, env=config.tool_env()).stdout
    (HERE / "results" / "opt_sweep.json").write_text(json.dumps(
        {"opt": config.VITIS_OPT, "opt_version": ver, "irs": [str(i) for i in irs], "per_pass": per, "rows": rows},
        indent=1))
    print(json.dumps(per, indent=1))


if __name__ == "__main__":
    main()
