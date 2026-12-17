"""G-crash analysis -> results/summary.md (+ forbidden-pattern candidate for grammar G / FPM)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.expkit import verdict_md
from common.results_io import load_results, md_table, write_csv


def main():
    out = HERE / "results"
    R = load_results(HERE)
    rep = [r for r in R if r["group"] in ("repro_full", "repro_base")]
    write_csv(out / "evaluations.csv", [{k: r.get(k) for k in ("group", "status", "n", "passes", "backend")} for r in R])
    d = json.loads((out / "ddmin.json").read_text()) if (out / "ddmin.json").exists() else None
    full_fail = [r["status"] for r in rep if r["group"] == "repro_full"]
    v = [("O2-expanded 목록 충돌이 3/3 재현 (캐시 우회 포함)", " ".join(full_fail) or "미실행",
          "재현" if full_fail and all(s in ("crash", "csynth_fail") for s in full_fail) else "재현 안 됨/미실행")]
    if d:
        v.append(("1-minimal 부분열 길이 ≤ 5 → 문법 G의 금지 패턴 후보로 등록", f"{len(d['minimal'])}개, 1-minimal={d['one_minimal']}",
                  "등록" if len(d["minimal"]) <= 5 and d["one_minimal"] else "보류(조합이 큼 → FPM 학습 대상)"))
        v.append(("최소 집합의 순열 중 충돌 비율 (1.0 = 순서 무관, 집합 자체가 원인)", f"{d['perm_fail']}/{d['perm_total']}",
                  "순서 무관" if d["perm_fail"] == d["perm_total"] else "순서 의존"))
        v.append(("최소 목록 캐시 우회 3회 반복 충돌", " ".join(d["min_repeat_statuses"]),
                  "결정적" if all(s in ("crash", "csynth_fail") for s in d["min_repeat_statuses"]) else "비결정 → 자원/타임아웃 의심"))
    md = ["# G-crash — adpcm `-O2` 펼친 목록 충돌의 최소 패스 조합\n\n", verdict_md("판정", v)]
    if d:
        md.append(f"- 최소 부분열: `{' '.join(d['minimal'])}` (전체 {d['full_len']}개, ddmin {d['rounds']}라운드, 평가 {d['n_evaluations']}건)\n")
    md.append("\n반례: 충돌이 패스 조합이 아니라 메모리/시간 한계(병렬 실행 중 OOM)일 수 있다 → 최소 목록을 캐시 우회로 "
              "3회, 가능하면 --workers 1로 다시 돌려 확인한다.\n")
    (out / "summary.md").write_text("".join(md))
    print("".join(md))


if __name__ == "__main__":
    main()
