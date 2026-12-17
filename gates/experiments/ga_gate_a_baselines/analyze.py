"""Gate A analysis: every representation plugs into the SAME retrieval backend (k, M, ranking, budgets)."""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import stats
from common.expkit import verdict_md
from common.qor import build_obj, load_features
from common.results_io import group_by, load_results, md_table, write_csv
from common.retrieval import lofo

QOR_SOURCES = [ROOT / "experiments" / d for d in ("e3_transfer", "g2_proxy_validity")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qor", default=None, help="experiment dir with tpl_* results (default: e3 then g2)")
    a = ap.parse_args()
    out = HERE / "results"
    info = json.loads((out / "features_info.json").read_text()) if (out / "features_info.json").exists() else {}
    feats = {}
    for f in sorted(out.glob("features_*.csv")):
        F, fam = load_features(f)
        feats[f.stem.replace("features_", "")] = (F, fam)
    src = Path(a.qor) if a.qor else next((d for d in QOR_SOURCES if (d / "results" / "results.jsonl").exists()), None)
    rows_out, v = [], []
    if feats and src:
        R = [r for r in load_results(src) if r["kernel"].startswith("tpl_")]
        obj = build_obj(R)
        orders = sorted({o for k in obj for o in obj[k] if o.startswith("R")})
        kernels = sorted(k for k in obj if all(k in F for F, _ in feats.values()))
        fam = feats["hw"][1] if "hw" in feats else next(iter(feats.values()))[1]
        fsets = {name: F for name, (F, _) in feats.items()}
        rows = lofo(kernels, fam, None, obj, orders, budgets=(1, 2, 4), ks=(3,), feature_sets=fsets,
                    n_rand_cluster=10, n_rand_pick=50)
        write_csv(out / "smoke_hvr_by_kernel.csv", rows)
        for (m, b), rs in sorted(group_by(rows, "method", "b").items()):
            rows_out.append(dict(method=m, b=b, n_targets=len(rs), hvr_mean=stats.median([r["hvr"] for r in rs])))
        write_csv(out / "fig_gate_a_smoke.csv", rows_out)
        n_t = len(kernels)
        ok_all = all(r["n_targets"] == n_t for r in rows_out if r["method"].startswith("cache_"))
        v.append(("모든 표현이 같은 retrieval backend(k=3, 같은 캐시 규칙·순위 규칙·예산)에서 모든 target에 순위 목록을 낸다",
                  f"표현 {len(fsets)}개, target {n_t}개, QoR={src.name}", "Go" if ok_all and n_t else "Fallback 점검"))
    else:
        v.append(("표현 계산 + backend 연결", f"features={list(feats)}, QoR={'있음' if src else '없음'}",
                  "미실행(build_features.py, 그리고 g2 또는 e3 결과 필요)"))
    lv = info.get("levels", {})
    v.append(("DAPO-SR 재현 수준 명시 (L1 공개 코드 / L2 HARP / L3 IR2Vec / L4 structure-lite). L1이 아니면 'DAPO reproduction'이라 부르지 않는다",
              lv.get("struct_lite", "n/a"), "기록됨" if lv else "미실행"))
    md = ["# Gate A — RAPO-style · DAPO-SR baseline 재현 수준\n\n", verdict_md("판정", v),
          "## 표현과 재현 수준\n\n" + "".join(f"- `{k}`: {x}\n" for k, x in lv.items()) + "\n",
          "## 스모크 HVR (개발용, 결론 아님 — 판정은 E3)\n\n", md_table(rows_out, ["method", "b", "n_targets", "hvr_mean"]),
          "\n반례: 모든 표현이 비슷한 HVR을 낸다면 backend가 표현을 거의 쓰지 않는 것(예: 캐시가 군집과 무관하게 같은 순서)일 수 "
          "있다 → `cache_size`와 `picks` 열(smoke_hvr_by_kernel.csv)이 표현마다 달라지는지 본다.\n"]
    (out / "summary.md").write_text("".join(md))
    print("".join(md[:2]))


if __name__ == "__main__":
    main()
