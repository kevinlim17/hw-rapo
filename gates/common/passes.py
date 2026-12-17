"""Pass alphabets for the Vitis-bundled LLVM 7 (legacy pass manager, `-name` syntax).

Sources
  * Σ_cand (38) = Tier A/B/C of hw-rapo-phase-design-space-lock.md §5.2
  * excluded-but-probed passes (P / L tags) so E-0a records *why* they are out
  * REPORT.md appendix A (the 10 shuffle passes) + `-inline` (11-pass pair set)
  * REPORT.md §7 #1 candidate set for length-3 motifs
  * LLVM 18 new-PM -> LLVM 7 legacy mapping for the interim 24-pass proxy pool
"""
from __future__ import annotations

TIER_A = ["simplifycfg", "jump-threading", "sccp", "early-cse", "adce", "reassociate", "instcombine",
          "sroa", "gvn", "globalopt", "loop-simplify", "lcssa", "loop-rotate", "loop-idiom", "indvars",
          "loop-deletion", "licm", "dse", "mem2reg", "memcpyopt"]
TIER_B = ["speculative-execution", "bdce", "instsimplify", "aggressive-instcombine", "float2int",
          "argpromotion", "loop-simplifycfg", "loop-sink", "mldst-motion", "loop-load-elim",
          "callsite-splitting"]
TIER_C = ["correlated-propagation", "ipsccp", "functionattrs", "globaldce", "tailcallelim", "sink",
          "loop-unswitch"]
SIGMA_CAND = TIER_A + TIER_B + TIER_C            # 38, bare names
assert len(SIGMA_CAND) == 38 and len(set(SIGMA_CAND)) == 38

# probed in E-0a but not part of Σ_cand (tag -> passes)
PROBE_EXCLUDED = {
    "P": ["inline", "partial-inliner", "loop-unroll"],              # pragma-dominated
    "L": ["chr", "typepromotion", "vector-combine"],                # expected absent in LLVM 7
    "G": ["break-crit-edges"],                                      # grammar-only prerequisite
}

TIER_OF = {p: "A" for p in TIER_A} | {p: "B" for p in TIER_B} | {p: "C" for p in TIER_C}
for tag, ps in PROBE_EXCLUDED.items():
    for p in ps:
        TIER_OF[p] = "x" + tag


def flag(p: str) -> str:
    """bare name -> legacy opt flag."""
    return p if p.startswith("-") else "-" + p


def flags(ps) -> list[str]:
    return [flag(p) for p in ps]


# REPORT.md appendix A: the 10 passes shuffled in shuffle0..5
SHUFFLE10 = ["loop-unroll", "reassociate", "instcombine", "loop-rotate", "licm", "gvn", "simplifycfg",
             "sroa", "jump-threading", "indvars"]
PAIR11 = SHUFFLE10 + ["inline"]                   # experiment_pairs.py set (REPORT §3)
# REPORT.md §7 recommendation #1
MOTIF6 = ["inline", "jump-threading", "simplifycfg", "gvn", "instcombine", "loop-rotate"]

# ---- LLVM 18 new PM (interim proxy, setup.json 'wrapped') -> LLVM 7 legacy ----------------
# 'exact'   : same pass, same default behaviour expected
# 'approx'  : nearest legacy equivalent; behaviour differs (documented in g2 README)
# 'probe'   : exists only in some LLVM 7 snapshots; E-0a decides
NEWPM_TO_LEGACY = {
    "mem2reg": (["-mem2reg"], "exact"),
    "sroa": (["-sroa"], "exact"),
    "instcombine": (["-instcombine"], "approx"),          # LLVM18 used <no-verify-fixpoint>; LLVM7 has no fixpoint verifier
    "simplifycfg": (["-simplifycfg"], "exact"),
    "early-cse": (["-early-cse"], "exact"),
    "gvn": (["-gvn"], "exact"),
    "licm": (["-licm"], "approx"),                       # LLVM18 loop-mssa(licm) (MemorySSA); LLVM7 AST-based
    "loop-rotate": (["-loop-rotate"], "exact"),
    "indvars": (["-indvars"], "exact"),
    "loop-simplify": (["-loop-simplify"], "exact"),
    "loop-instsimplify": (["-loop-instsimplify"], "exact"),
    "loop-unroll-full": (["-loop-unroll"], "approx"),     # legacy -loop-unroll = full+runtime by thresholds
    "loop-unroll-partial": (["-loop-unroll"], "approx"),  # partial needs global cl::opt -unroll-allow-partial (affects whole cmd) -> not used
    "inline": (["-inline"], "exact"),
    "jump-threading": (["-jump-threading"], "exact"),
    "correlated-propagation": (["-correlated-propagation"], "exact"),
    "reassociate": (["-reassociate"], "exact"),
    "sccp": (["-sccp"], "exact"),
    "adce": (["-adce"], "exact"),
    "dse": (["-dse"], "exact"),
    "loop-deletion": (["-loop-deletion"], "exact"),
    "bdce": (["-bdce"], "exact"),
    "aggressive-instcombine": (["-aggressive-instcombine"], "probe"),
    "loop-load-elim": (["-loop-load-elim"], "exact"),
}


def map_newpm_order(names: list[str], drop: set[str] | None = None) -> list[str]:
    """Map an interim (LLVM 18 bare-name) order to LLVM 7 legacy flags.

    `drop` = bare names rejected by E-0a on LLVM 7 (removed, not substituted)."""
    out = []
    for n in names:
        if drop and n in drop:
            continue
        out.extend(NEWPM_TO_LEGACY[n][0])
    return out


def mapping_table_md() -> str:
    rows = ["| LLVM 18 (new PM, interim) | LLVM 7 legacy flag | 대응 |", "|---|---|---|"]
    for k, (v, kind) in NEWPM_TO_LEGACY.items():
        rows.append(f"| `{k}` | `{' '.join(v)}` | {kind} |")
    return "\n".join(rows) + "\n"
