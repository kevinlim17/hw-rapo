"""G0 / E-0a analysis -> results/summary.md, alphabet.json, pass_table.csv, fig_alphabet.csv"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import config, passes as P
from common.expkit import PREREG_NOTE, verdict_md
from common.results_io import group_by, load_results, md_table, write_csv

METRICS = ("latency", "lut", "ff", "dsp", "bram")


def main():
    R = load_results(HERE)
    out = HERE / "results"
    base = {r["kernel"]: r for r in R if r["group"] == "baseline" and r["status"] == "ok"}
    solo = [r for r in R if r["group"] == "solo"]
    opt = json.loads((out / "opt_sweep.json").read_text()) if (out / "opt_sweep.json").exists() else None
    rows = []
    for p, rs in sorted(group_by(solo, "pass_name").items(), key=lambda kv: (P.TIER_OF.get(kv[0], "z"), kv[0])):
        st = {}
        for r in rs:
            st[r["status"]] = st.get(r["status"], 0) + 1
        eff = [r["kernel"] for r in rs if r["status"] == "ok" and r["kernel"] in base
               and any(r[m] != base[r["kernel"]][m] for m in METRICS)]
        o = opt["per_pass"].get(p) if opt else None
        rows.append(dict(pass_name=p, tier=P.TIER_OF.get(p, "?"), in_sigma_cand=p in P.SIGMA_CAND,
                         opt_accepted=(f"{o['accepted']}/{o['n_ir']}" if o else "n/a"),
                         opt_ir_changed=(f"{o['changed']}/{o['n_ir']}" if o else "n/a"),
                         n_kernels=len(rs), ok=st.get("ok", 0),
                         fail=sum(v for k, v in st.items() if k != "ok"), statuses=json.dumps(st),
                         n_effect=len(eff), effect_kernels=" ".join(sorted(eff))))
    write_csv(out / "pass_table.csv", rows)
    write_csv(out / "fig_alphabet.csv", [dict(pass_name=r["pass_name"], tier=r["tier"], ok=r["ok"],
                                               fail=r["fail"], n_effect=r["n_effect"]) for r in rows])
    nk = len(config.BENCH_KERNELS)
    sigma_final = [r["pass_name"] for r in rows if r["in_sigma_cand"] and r["ok"] == r["n_kernels"] == nk]
    rejected = {r["pass_name"]: r["statuses"] for r in rows if r["in_sigma_cand"] and r["pass_name"] not in sigma_final}
    missing = [p for p in P.SIGMA_CAND if p not in {r["pass_name"] for r in rows}]
    for p in missing:
        rejected[p] = "opt rejected on every IR (opt_sweep) or not run"
    (out / "alphabet.json").write_text(json.dumps({
        "sigma_final": sigma_final, "rejected": rejected,
        "m_solo_effect": {r["pass_name"]: r["effect_kernels"] for r in rows if r["n_effect"]},
        "note": "Σ_final = Σ_cand ∩ (opt accepts ∧ csynth+cosim ok on all 8 kernels). Passes without solo "
                "effect stay in Σ (REPORT §5.4: -gvn/-simplifycfg act only as a pair). Survival mask M is E-1's job."},
        indent=1))
    rep = [r for r in R if r["group"] == "repro"]
    pairs = group_by(rep, "kernel", "order_name")
    rep_rows, n_same, n_tot = [], 0, 0
    for (k, name), rs in sorted(pairs.items()):
        sig = {(r["status"], r.get("backend_ir_hash"), *(r[m] for m in METRICS)) for r in rs}
        same = len(sig) == 1 and len(rs) >= 2
        n_tot += 1; n_same += same
        rep_rows.append(dict(kernel=k, order=name, n=len(rs), identical=same,
                             backends=" ".join(sorted({r["backend"] for r in rs})),
                             latency=" / ".join(str(r["latency"]) for r in rs)))
    write_csv(out / "repro.csv", rep_rows)
    ok_cosim = all(r["status"] not in ("cosim_fail", "cosim_mismatch") for r in R)
    v = [
        ("Σ_cand 중 opt 수용 + 8개 커널 csynth/cosim 통과 ≥ 30/38 → Go, 미만 → Pivot(alphabet 축소)",
         f"{len(sigma_final)}/38", "Go" if len(sigma_final) >= 30 else "Pivot"),
        ("재현성: 캐시 우회 2회 실행의 수치·백엔드 IR 해시 100% 일치 (하나라도 불일치 → Stop)",
         f"{n_same}/{n_tot}", "Go" if n_tot and n_same == n_tot else ("미실행" if not n_tot else "Stop")),
        ("성공한 실행은 cosim 통과 (불일치 0)", "cosim_fail 없음" if ok_cosim else "cosim_fail 있음",
         "Go" if ok_cosim else "Stop"),
        ("version manifest 존재", str((out / "version_manifest.json").exists()),
         "Go" if (out / "version_manifest.json").exists() else "manifest.sh 실행 필요"),
    ]
    md = ["# G0 / E-0a — Vitis 주입 호환성 재검증\n\n", PREREG_NOTE + "\n\n",
          verdict_md("사전 등록 판정", v),
          f"## Σ_final ({len(sigma_final)})\n\n`{' '.join(sigma_final)}`\n\n",
          "## 패스별 표 (pass_table.csv)\n\n",
          md_table(rows, ["pass_name", "tier", "opt_accepted", "opt_ir_changed", "ok", "fail", "n_effect",
                          "effect_kernels"]),
          "\n## 재현성 (repro.csv)\n\n", md_table(rep_rows, ["kernel", "order", "n", "identical", "backends", "latency"]),
          "\n반례 점검: 재현 100%가 캐시 재사용 때문일 수 있다 → repro 그룹은 no_cache(기본: direct 백엔드)로 돌렸는지 "
          "`backends` 열로 확인한다.\n"]
    (out / "summary.md").write_text("".join(md))
    print("".join(md[:3]))


if __name__ == "__main__":
    main()
