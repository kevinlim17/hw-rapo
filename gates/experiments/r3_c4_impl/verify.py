"""Independent check of results/impl_check.json (round3 C4). No synthesis.

Every point has two impl runs in results.jsonl (ids from kernel, passes and variant impl_r1 / impl_r2); pair outcomes,
the kept share and the HVR on csynth and impl area are recomputed with an exact hypervolume.

python3 experiments/r3_c4_impl/verify.py
"""
import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from common.r3verify import V, area, close, common_checks, hv, run  # noqa: E402

RES = ROOT.parent / "results"


def jid(k, passes, variant):
    return hashlib.sha1(f"{k}|{variant}|{passes}".encode()).hexdigest()[:12]


def impl_area(r):
    v = [r.get(f"impl_{x}") for x in ("lut", "ff", "dsp", "bram")]
    return None if None in v else v[0] / 63400 + v[1] / 126800 + v[2] / 240 + v[3] / 270


def main():
    t0 = time.time()
    v = V("r3_c4_impl")
    out = json.loads((RES / "impl_check.json").read_text())
    rows, excluded = common_checks(v, RES, out, HERE)
    st = {r["id"]: r for r in rows}
    v.check("aes and other excluded kernels are left out", not set(out["kernels"]) & set(excluded))
    want = {"tpl_gemv_u32_S", "tpl_fir_u32_M", "tpl_fir_u32_S", "tpl_syrk_u32_S", "hlsyn-stencil-2d",
            "hlsyn-stencil-3d", "hlsyn-2mm", "hlsyn-nw", "hlsyn-mvt"}
    v.check("kernels", set(out["kernels"]) == want)
    tot = Counter()
    for k, kk in out["kernels"].items():
        pts = kk["points"]
        if k.startswith("hlsyn"):
            roles = sorted(r for p in pts for r in p["roles"])
            v.check(f"{k}: roles", roles == sorted(["baseline", "area_min", "latency_min", "knee"]), str(roles))
        for p in pts:
            runs = [st.get(jid(k, p["passes"], f"impl_r{i}")) for i in (1, 2)]
            v.check(f"{k} {p['roles']}: two impl runs", all(runs), str([bool(r) for r in runs]))
            v.check(f"{k} {p['roles']}: both runs measured (no cache answer)", all(r and not r.get("cached") for r in runs))
            if not all(runs):
                continue
            ia = [impl_area(r) if r["status"] == "ok" else None for r in runs]
            m = sum(ia) / 2 if None not in ia else None
            v.check(f"{k} {p['roles']}: impl area mean", close(p["impl_area_mean"], m))
            v.check(f"{k} {p['roles']}: csynth area", close(p["csynth_area"], area(runs[0]) if runs[0].get("lut") is not None
                                                            else None))
            v.check(f"{k} {p['roles']}: impl numbers present", all(r["status"] != "ok" or r.get("impl_lut") is not None
                                                                   for r in runs))
        n = Counter()
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                x, y = pts[i], pts[j]
                if x["csynth_area"] is None or y["csynth_area"] is None or x["csynth_area"] == y["csynth_area"]:
                    continue
                if x["impl_area_mean"] is None or y["impl_area_mean"] is None:
                    n["missing"] += 1
                    continue
                dc, di = x["csynth_area"] - y["csynth_area"], x["impl_area_mean"] - y["impl_area_mean"]
                tol = max(x["impl_spread"], y["impl_spread"])
                n["tie" if abs(di) <= tol else "kept" if (di > 0) == (dc > 0) else "flipped"] += 1
        v.check(f"{k}: outcomes", dict(n) == kk["outcomes"], f"{dict(n)} vs {kk['outcomes']}")
        tot += n
        bl = [p for p in pts if "baseline" in p["roles"]]
        if bl and kk["hvr"]:
            b = bl[0]
            for basis, key, bb in (("csynth", "csynth_area", b["csynth_area"]), ("impl", "impl_area_mean",
                                                                                  b["impl_area_mean"])):
                P = [(p[key] / bb, p["latency"] / b["latency"]) for p in pts]
                den = hv([*P, (1.0, 1.0)])
                for p, q in zip(pts, P):
                    got = kk["hvr"][basis]["+".join(p["roles"])]
                    v.check(f"{k} {basis} {p['roles']}: HVR", close(got, float(hv([q, (1.0, 1.0)]) / den)))
    s = out["summary"]
    v.check("summary counts", (s["kept"], s["flipped"], s["tie"]) == (tot["kept"], tot["flipped"], tot["tie"]))
    n = tot["kept"] + tot["flipped"] + tot["tie"]
    v.check("kept share", close(s["share_kept"], tot["kept"] / n if n else None))
    v.check("no missing pair", s["missing"] == 0, str(s["missing"]))
    return v.close(t0)


if __name__ == "__main__":
    run(main)
