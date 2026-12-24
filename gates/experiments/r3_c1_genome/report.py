"""C1 section of results/ROUND3_REPORT.md from results/genome_probe.json (numbers only, exploratory)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.round3_report import f3, table, write_section  # noqa: E402

RES = ROOT.parent / "results"


def body(d):
    rows = []
    for k, kk in d["kernels"].items():
        o = kk["o2_point"]
        best = min((s for s in kk["sets"] if s["status"] == "ok"), key=lambda s: (s["area"], s["latency"]), default=None)
        n_reach = sum(s["reaches_o2"] for s in kk["sets"])
        s0 = {s["set_id"]: s for s in kk["sets"]}
        rows.append([f"`{k}`", o["lut"], f"{o['area']:.5f}", o["latency"],
                     f"{s0['O2-expanded'].get('lut', '—')} / {s0['O2-expanded'].get('latency', '—')}",
                     f"{s0['S33'].get('lut', '—')} / {s0['S33'].get('latency', '—')}",
                     f"{best['set_id']}: {best['lut']} / {best['latency']}" if best else "—",
                     f"{n_reach}/{len(kk['sets'])}", "예" if kk["explained"] else "아니오", kk["witness"] or "—",
                     "—" if kk["ddmin"] is None else ("해당 없음" if not kk["ddmin"]["applicable"]
                                                      else " ".join(kk["ddmin"]["minimal_added"]))])
    per = []
    for k, kk in d["kernels"].items():
        for s in kk["sets"][2:]:
            if s["status"] != "ok" or s["reaches_o2"] or s.get("lut") != kk["sets"][1].get("lut"):
                per.append([f"`{k}`", s["set_id"], s["status"], s.get("lut", "—"), s.get("latency", "—"),
                            "예" if s["reaches_o2"] else "아니오"])
    t1 = table(["커널", "E3 -O2 LUT", "-O2 면적", "-O2 latency", "O2-expanded LUT / latency", "S33 LUT / latency",
                "가장 작은 면적의 집합", "-O2에 닿은 집합", "explained", "witness", "ddmin"], rows)
    t2 = table(["커널", "집합", "상태", "LUT", "latency", "-O2에 닿음"], per) if per else "_(S33과 LUT가 다른 S33+ 집합 없음)_"
    return f"""## C1

**탐색적.** Gate 2 유전자(37패스) 밖의 패스가 템플릿 4커널에서 -O2와 유전자 탐색 결과 사이의 면적 차이를 설명하는지 쟀다.
-O2 펼친 목록(89개) 가운데 서로 다른 패스 53개 중 33개가 유전자 안에, 20개가 밖에 있다. 커널마다 (1) O2-expanded 평면 목록,
(2) 변환된 33패스 집합(S33)과 빠진 패스를 하나씩 더한 집합 20개를 잰 22개 측정이다(direct backend, cosim).
explained는 (1)이나 (2)의 어떤 집합이 E3의 -O2 점보다 면적과 latency가 모두 크지 않은지이고, witness는 그런 첫 집합이다.
ddmin은 explained가 거짓인 커널에만 돌린다.

{t1}

S33과 LUT가 다르거나 -O2에 닿은 S33+ 집합(실패 포함):

{t2}

수치는 `results/genome_probe.json`, 측정은 `gates/experiments/r3_c1_genome/results/results.jsonl`에 있다. 검산은
`gates/experiments/r3_c1_genome/verify.py`다. 집합 수는 커널당 {d['settings']['n_sets_per_kernel']}개이고 explained 커널은
{d['n_explained']}/{d['n_kernels']}개다."""


def main():
    d = json.loads((RES / "genome_probe.json").read_text())
    write_section(RES / "ROUND3_REPORT.md", "c1", body(d))
    print("C1 section written")


if __name__ == "__main__":
    main()
