# LLVM 18 new-PM → LLVM 7 legacy 매핑

| LLVM 18 (new PM, interim) | LLVM 7 legacy flag | 대응 |
|---|---|---|
| `mem2reg` | `-mem2reg` | exact |
| `sroa` | `-sroa` | exact |
| `instcombine` | `-instcombine` | approx |
| `simplifycfg` | `-simplifycfg` | exact |
| `early-cse` | `-early-cse` | exact |
| `gvn` | `-gvn` | exact |
| `licm` | `-licm` | approx |
| `loop-rotate` | `-loop-rotate` | exact |
| `indvars` | `-indvars` | exact |
| `loop-simplify` | `-loop-simplify` | exact |
| `loop-instsimplify` | `-loop-instsimplify` | exact |
| `loop-unroll-full` | `-loop-unroll` | approx |
| `loop-unroll-partial` | `-loop-unroll` | approx |
| `inline` | `-inline` | exact |
| `jump-threading` | `-jump-threading` | exact |
| `correlated-propagation` | `-correlated-propagation` | exact |
| `reassociate` | `-reassociate` | exact |
| `sccp` | `-sccp` | exact |
| `adce` | `-adce` | exact |
| `dse` | `-dse` | exact |
| `loop-deletion` | `-loop-deletion` | exact |
| `bdce` | `-bdce` | exact |
| `aggressive-instcombine` | `-aggressive-instcombine` | probe |
| `loop-load-elim` | `-loop-load-elim` | exact |

LLVM 7에서 거부되어 제거한 패스: ['aggressive-instcombine', 'chr', 'typepromotion', 'vector-combine']
