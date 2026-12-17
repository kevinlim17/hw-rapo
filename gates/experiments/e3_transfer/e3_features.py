"""E3-local feature loader: Gate A CSVs if present, else computed here from -O0 IR via common (no cross-import)."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import features as F, hls_kernels, irsrc  # noqa: E402
from common.qor import load_features  # noqa: E402

GA = ROOT / "experiments" / "ga_gate_a_baselines" / "results"
NAMES = ("hw", "hw_nobw", "ir_opcode", "struct_lite")


def feature_sets():
    fam = {k["kernel"]: k["family"] for k in hls_kernels.all_kernels()}
    if all((GA / f"features_{n}.csv").exists() for n in NAMES):
        return {n: load_features(GA / f"features_{n}.csv")[0] for n in NAMES}, fam
    work = HERE / "results" / "ir_o0"
    raw = {n: {} for n in NAMES}
    for k in fam:
        txt = irsrc.o0_ir(k, work)
        if not txt:
            continue
        raw["hw"][k] = F.hw_features(txt)
        raw["hw_nobw"][k] = F.hw_features(txt, drop_bitwidth=True)
        raw["ir_opcode"][k] = F.ir_semantic_features(txt)
        raw["struct_lite"][k] = F.structure_features(txt)
    return {n: F.align(d)[1] for n, d in raw.items() if d}, fam
