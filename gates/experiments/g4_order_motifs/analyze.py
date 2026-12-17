"""G-motif analysis: within-set order sensitivity, selection share, additivity/masking, scfg-later rule."""
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common import stats
from common.expkit import PREREG_NOTE, noise_threshold, verdict_md
from common.results_io import group_by, load_results, md_table, write_csv

M5 = ("latency", "lut", "ff", "dsp", "bram")
NOISE = ROOT / "experiments" / "g3_noise_floor" / "results" / "noise.json"
KNOWN_PAIR = {"adpcm": ("-jump-threading", "-simplifycfg"), "dfadd": ("-gvn", "-simplifycfg")}


def outcome(r):
    return tuple(r[m] for m in M5)


def is_subseq(sub, seq):
    it = iter(seq)
    return all(x in it for x in sub)


def part_a(R, tau, out):
    krows, trows, fig = [], [], []
    for k, rs in sorted(group_by([r for r in R if r.get("part") == "a"], "kernel").items()):
        ok = {r["passes"]: r for r in rs if r["status"] == "ok"}
        base = next((r for r in rs if r["group"] == "m_base" and r["status"] == "ok"), None)
        if not base:
            continue
        solo = {r["passes"]: r for r in rs if r["group"] == "m_solo" and r["status"] == "ok"}
        subs = {p: r for p, r in ok.items() if r["group"] in ("m_solo", "m_pair")}
        tri = [r for r in rs if r["group"] == "m_triple" and r["status"] == "ok"]
        sets = group_by(tri, "set_id")
        sens = sum(1 for g in sets.values() if stats.n_unique(g, M5) >= 2)
        noinl = {s: g for s, g in sets.items() if "inline" not in s.split("+")}
        sens_noinl = sum(1 for g in noinl.values() if stats.n_unique(g, M5) >= 2)
        eta = stats.eta_squared([[r["latency"] for r in g] for g in sets.values()])
        eta_noinl = stats.eta_squared([[r["latency"] for r in g] for g in noinl.values()])
        cls = {"additive": 0, "masked(subseq)": 0, "novel": 0}
        for r in tri:
            seq = r["passes"].split()
            pred = base["latency"] + sum((solo[p]["latency"] - base["latency"]) for p in seq if p in solo)
            if abs(r["latency"] - pred) <= tau * base["latency"]:
                c = "additive"
            elif any(outcome(s) == outcome(r) for p, s in subs.items() if is_subseq(p.split(), seq)):
                c = "masked(subseq)"
            else:
                c = "novel"
            cls[c] += 1
            trows.append(dict(kernel=k, passes=r["passes"], set_id=r["set_id"], latency=r["latency"], lut=r["lut"],
                              ff=r["ff"], solo_additive_pred=pred, cls=c))
            fig.append(dict(kernel=k, set_id=r["set_id"], passes=r["passes"], latency_rel=r["latency"] / base["latency"],
                            lut_rel=r["lut"] / base["lut"] if base["lut"] else None, cls=c))
        keep = float("nan")
        if k in KNOWN_PAIR:
            a, b = KNOWN_PAIR[k]
            pair = ok.get(f"{a} {b}")
            cand = [r for r in tri if is_subseq([a, b], r["passes"].split()) and "-inline" not in r["passes"].split()]
            if pair and cand:
                keep = sum(1 for r in cand if r["latency"] == pair["latency"]) / len(cand)
        krows.append(dict(kernel=k, n_triples=len(tri), sets=len(sets), order_sensitive_sets=sens,
                          order_sensitive_sets_no_inline=sens_noinl, eta2_selection=eta,
                          eta2_selection_no_inline=eta_noinl, **cls, known_pair_retained=keep,
                          best_latency=min((r["latency"] for r in tri), default=None),
                          best_pair_latency=min((r["latency"] for r in subs.values()), default=None)))
    write_csv(out / "a_per_kernel.csv", krows)
    write_csv(out / "a_triples.csv", trows)
    write_csv(out / "fig_motif_triples.csv", fig)
    return krows


def part_b(R, out):
    rows = []
    for k, rs in sorted(group_by([r for r in R if r.get("part") == "b"], "kernel").items()):
        base = next((r for r in rs if r["group"] == "b_base" and r["status"] == "ok"), None)
        bsr = next((r for r in rs if r["group"] == "b_base_sroa" and r["status"] == "ok"), None)
        if not base:
            continue
        solo_eff = sorted({r["pass_name"] for r in rs if r["group"] == "b_solo" and r["status"] == "ok"
                           and r.get("prefix") == "" and outcome(r) != outcome(base)})
        pairs = {(r["a"], r["b"]): r for r in rs if r["group"] == "b_pair" and r["status"] == "ok"}
        sens, later_better, later_worse = [], 0, 0
        for (x, y), r in pairs.items():
            if x < y and (y, x) in pairs and outcome(r) != outcome(pairs[(y, x)]):
                sens.append(f"{x},{y}")
                if "simplifycfg" in (x, y):
                    o = y if x == "simplifycfg" else x
                    late, early = pairs[(o, "simplifycfg")], pairs[("simplifycfg", o)]
                    kl, ke = (late["latency"], late["lut"]), (early["latency"], early["lut"])
                    later_better += kl < ke
                    later_worse += kl > ke
        rows.append(dict(kernel=k, n_solo_effect=len(solo_eff), solo_effect=" ".join(solo_eff),
                         sroa_prefix_changes_base=bool(bsr and outcome(bsr) != outcome(base)),
                         order_sensitive_pairs=len(sens), pairs=" ".join(sens),
                         scfg_later_better=later_better, scfg_later_worse=later_worse))
    write_csv(out / "b_per_kernel.csv", rows)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--noise", default=str(NOISE))
    a = ap.parse_args()
    tau, tau_src = noise_threshold(0.05, Path(a.noise))
    R = load_results(HERE)
    out = HERE / "results"
    ka = part_a(R, tau, out)
    kb = part_b(R, out)
    md = ["# G-motif — 길이 3 순서의 가산성/묻힘, 단독·쌍 실험 확대\n\n", PREREG_NOTE + "\n\n", f"- 임계값: {tau_src}\n\n"]
    if ka:
        go = any(r["order_sensitive_sets_no_inline"] >= 5 and (1 - r["eta2_selection_no_inline"]) >= 0.10 for r in ka)
        sel = all(r["eta2_selection"] >= 0.9 for r in ka)
        v = [("순서 민감 3-집합(-inline 제외) ≥ 5/10 이고 집합 내 분산 비율(1-η²) ≥ 10%인 커널이 있음 → Go(탐색기 근거)",
              "; ".join(f"{r['kernel']}: {r['order_sensitive_sets_no_inline']}/10, 1-η²={1 - r['eta2_selection_no_inline']:.2f}" for r in ka),
              "Go" if go else ("Pivot(패스 선택 문제)" if sel else "보류(중간)"))]
        for r in ka:
            if r["known_pair_retained"] == r["known_pair_retained"]:
                kr = r["known_pair_retained"]
                v.append((f"{r['kernel']}: 알려진 이로운 쌍을 부분열로 포함한 길이 3 순서 중 쌍의 latency 유지 비율 "
                          "≥70% 가산적 유지 / ≤30% 묻힘", f"{kr:.0%}",
                          "유지" if kr >= 0.7 else ("묻힘" if kr <= 0.3 else "혼재")))
        md += [verdict_md("Part A 사전 등록 판정", v),
               md_table(ka, ["kernel", "n_triples", "order_sensitive_sets", "order_sensitive_sets_no_inline",
                             "eta2_selection", "eta2_selection_no_inline", "additive", "masked(subseq)", "novel",
                             "known_pair_retained", "best_latency", "best_pair_latency"])]
    if kb:
        gen = sum(r["scfg_later_better"] > r["scfg_later_worse"] for r in kb)
        md += [verdict_md("Part B 판정", [("`-simplifycfg`를 나중에 두는 편이 유리한 커널 ≥ 4/6 → 규칙 일반화",
                                          f"{gen}/{len(kb)}", "일반화" if gen >= 4 else "일반화 안 됨")]),
               md_table(kb, ["kernel", "n_solo_effect", "solo_effect", "sroa_prefix_changes_base",
                             "order_sensitive_pairs", "scfg_later_better", "scfg_later_worse"])]
    md.append("\n반례: 순서 민감 3-집합이 많아도 차이가 `-inline` 하나의 유무로 설명될 수 있다 → -inline 제외 열과 η²로 "
              "가른다. 'masked' 분류는 부분열 결과와 수치가 우연히 같을 때도 나온다 → 백엔드 IR 해시로 재확인한다.\n")
    (out / "summary.md").write_text("".join(md))
    print("".join(md[:4]))


if __name__ == "__main__":
    main()
