"""Independent check of results/genome_probe.json (round3 C1). No synthesis; reads the JSON, results.jsonl and E3 rows.

python3 experiments/r3_c1_genome/verify.py
"""
import hashlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.r3verify import V, common_checks, run, strict  # noqa: E402

RES = ROOT.parent / "results"
KERNELS = ("tpl_gemv_u32_S", "tpl_fir_u32_M", "tpl_fir_u32_S", "tpl_syrk_u32_S")


def jid(k, passes):
    return hashlib.sha1(f"{k}||{' '.join(passes)}".encode()).hexdigest()[:12]


def main():
    t0 = time.time()
    v = V("r3_c1_genome")
    out = json.loads((RES / "genome_probe.json").read_text())
    rows, excluded = common_checks(v, RES, out, HERE)
    st = {r["id"]: r for r in rows}
    o2 = {r["kernel"]: r for r in strict(RES / "transfer_e3_measurements.jsonl")
          if r["kernel"] in KERNELS and r["order_id"] == "O2" and r["status"] == "ok"}
    v.check("four kernels", sorted(out["kernels"]) == sorted(KERNELS))
    conv, dropped = out["settings"]["converted"], out["settings"]["dropped"]
    v.check("33 converted, 20 dropped, disjoint", len(conv) == 33 and len(dropped) == 20 and not set(conv) & set(dropped))
    o2list = None
    for k, kk in out["kernels"].items():
        v.check(f"{k}: excluded kernels are not here", k not in excluded)
        ids = [s["set_id"] for s in kk["sets"]]
        v.check(f"{k}: 22 sets in order", ids == ["O2-expanded", "S33"] + [f"S33+{p}" for p in dropped], str(ids[:3]))
        o2list = o2list or kk["sets"][0]["passes"].split()
        v.check(f"{k}: O2-expanded is the 89-pass list", kk["sets"][0]["passes"].split() == o2list and len(o2list) == 89)
        o = o2[k]
        v.check(f"{k}: -O2 point", (kk["o2_point"]["area"], kk["o2_point"]["latency"]) == (o["area"], o["latency"]))
        wit = None
        for s in kk["sets"]:
            ps = s["passes"].split()
            if s["set_id"] != "O2-expanded":
                want = set(conv) | ({s["set_id"][4:]} if s["set_id"].startswith("S33+") else set())
                v.check(f"{k} {s['set_id']}: pass set", set(ps) == want and len(ps) == len(want))
            r = st.get(jid(k, ps))
            v.check(f"{k} {s['set_id']}: measured", r is not None)
            if r is None:
                continue
            reach = r["status"] == "ok" and r["area"] <= o["area"] and r["latency"] <= o["latency"]
            v.check(f"{k} {s['set_id']}: reaches_o2", s["reaches_o2"] == reach)
            v.check(f"{k} {s['set_id']}: numbers", (s["status"], s.get("area"), s.get("latency")) ==
                    (r["status"], r.get("area"), r.get("latency")))
            if reach and wit is None:
                wit = s["set_id"]
        v.check(f"{k}: explained", kk["explained"] == (wit is not None))
        v.check(f"{k}: witness", kk["witness"] == wit, f"{kk['witness']} != {wit}")
        v.check(f"{k}: ddmin only when not explained", (kk["ddmin"] is None) == kk["explained"])
    v.check("n_explained", out["n_explained"] == sum(x["explained"] for x in out["kernels"].values()))
    return v.close(t0)


if __name__ == "__main__":
    run(main)
