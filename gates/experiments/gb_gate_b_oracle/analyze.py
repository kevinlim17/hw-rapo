"""Gate B analysis: oracle fronts O_f, HV trajectories, adequacy audit (marginal gain, seed agreement)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.expkit import verdict_md
from common.pareto import hypervolume, pareto_front
from common.results_io import md_table, write_csv

BAD = 1e8


def main():
    out = HERE / "results"
    fams = {}
    for f in sorted(out.glob("nsga_*_s*.json")):
        d = json.loads(f.read_text())
        fams.setdefault(d["family"], []).append(d)
    rows, traj, fronts = [], [], []
    for fam, runs in sorted(fams.items()):
        allpts = [tuple(o) for d in runs for g, pairs in d["history"] for s, o in pairs if o and o[0] < BAD]
        allpts.append((1.0,) * 5)       # Vitis default (BASE) is part of O_f (method plan §1.8)
        ref = tuple(max(p[i] for p in allpts) * 1.1 for i in range(5))
        union = pareto_front(allpts)
        hv_u = hypervolume(union, ref)
        seed_hv = []
        for d in runs:
            seen = [(1.0,) * 5]
            for g, pairs in d["history"]:
                seen += [tuple(o) for s, o in pairs if o and o[0] < BAD]
                traj.append(dict(family=fam, seed=d["seed"], gen=g, evals=len(seen) - 1, hv=hypervolume(seen, ref) / hv_u if hv_u else 0))
            seed_hv.append(hypervolume(seen, ref) / hv_u if hv_u else 0)
        last = [t for t in traj if t["family"] == fam]
        gmax = max(t["gen"] for t in last)
        gain = max((max(t["hv"] for t in last if t["gen"] == gmax and t["seed"] == s) -
                    max(t["hv"] for t in last if t["gen"] == max(gmax - 3, 0) and t["seed"] == s)) for s in {t["seed"] for t in last})
        rows.append(dict(family=fam, target=runs[0]["kernel"], seeds=len(runs), front_size=len(union), hv_union=hv_u,
                         min_seed_hv_ratio=min(seed_hv), marginal_gain_last3=gain, nonzero=len(union) >= 2))
        fronts += [dict(family=fam, lut=p[0], ff=p[1], dsp=p[2], bram=p[3], latency=p[4]) for p in union]
    write_csv(out / "oracle_summary.csv", rows)
    write_csv(out / "fig_gate_b_hv_trajectory.csv", traj)
    write_csv(out / "oracle_fronts.csv", fronts)
    nz = sum(r["nonzero"] for r in rows)
    ok_gain = all(r["marginal_gain_last3"] < 0.02 for r in rows)
    ok_seed = all(r["min_seed_hv_ratio"] >= 0.9 for r in rows)
    v = [("모든 계열 target에 비자명 전면(서로 다른 비지배점 ≥ 2, HV>0) → Go; 다수 계열이 단일점 → Stop", f"{nz}/{len(rows)}",
          "Go" if rows and nz == len(rows) else ("Stop" if nz < len(rows) / 2 else "Pivot(목적/참조점 수정 후 재동결)")),
         ("적정성: 마지막 3세대 HV 증가 < 2% (모든 계열)", "충족" if ok_gain else "미충족", "OK" if ok_gain else "Pivot(B_oracle 증액)"),
         ("시드 일치: 각 시드 HV ≥ 합집합 HV의 90%", "충족" if ok_seed else "미충족", "OK" if ok_seed else "시드 추가")]
    md = ["# Gate B — 계열별 oracle 전면 (개발 계열 파일럿)\n\n",
          "주의: 확증 corpus(P2)가 아직 없으므로 8개 템플릿 계열에서 oracle 절차를 시험한다. 확증용 B_oracle은 이 결과로 정해 동결한다.\n\n",
          verdict_md("사전 등록 판정", v), md_table(rows, ["family", "target", "seeds", "front_size", "hv_union",
                                                       "min_seed_hv_ratio", "marginal_gain_last3"]),
          "\n반례: 전면이 넓어 보여도 한 목적(DSP·BRAM)이 거의 상수면 HV가 다른 축 하나로 결정된다 → oracle_fronts.csv에서 목적별 "
          "변동 비율을 확인하고, 확증 전에 목적 집합을 동결한다(proposal §4.4).\n"]
    (out / "summary.md").write_text("".join(md))
    print("".join(md[:3]))


if __name__ == "__main__":
    main()
