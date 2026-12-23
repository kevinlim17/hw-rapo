"""Command line front end; prints JSON on stdout."""
import argparse
import json
import sys

from . import convergence, evaluate, evaluate_many, list_kernels


def main():
    ap = argparse.ArgumentParser(prog="phaseorder")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ev = sub.add_parser("eval", help="measure one pass order",
                        epilog="example: phaseorder eval gemm -- -mem2reg -licm -gvn")
    ev.add_argument("kernel")
    ba = sub.add_parser("batch", help="measure many: JSON lines of {kernel, pass_seq} on stdin")
    ba.add_argument("--workers", type=int, default=8)
    for p in (ev, ba):
        p.add_argument("--clock-ns", type=float, default=10.0)
        p.add_argument("--timeout-s", type=float, default=1800)
        p.add_argument("--no-cosim", dest="cosim", action="store_false")
        p.add_argument("--impl", action="store_true", help="resources from Vivado synthesis")
        p.add_argument("--no-cache", dest="use_cache", action="store_false")
        p.add_argument("--no-hook", dest="use_hook", action="store_false")
        p.add_argument("--keep-project", action="store_true")
        p.add_argument("--pipeline-loops", type=int, default=None,
                       help="config_compile -pipeline_loops N (0 turns automatic loop pipelining off)")
    sub.add_parser("kernels", help="list bundled kernels")
    sub.add_parser("convergence", help="distinct IRs and results per kernel in the cache")

    argv = sys.argv[1:]
    cut = argv.index("--") if "--" in argv else len(argv)
    passes = argv[cut + 1:]
    a = vars(ap.parse_args(argv[:cut]))
    cmd = a.pop("cmd")
    if cmd == "kernels":
        print(json.dumps(list_kernels()))
    elif cmd == "convergence":
        print(json.dumps(convergence(), indent=2))
    elif cmd == "eval":
        r = evaluate(a.pop("kernel"), passes, **a)
        print(json.dumps(r.to_dict(), indent=2))
        return r.status != "ok"
    else:
        jobs = [json.loads(l) for l in sys.stdin if l.strip()]
        rs = evaluate_many([(j["kernel"], j["pass_seq"]) for j in jobs], **a)
        for r in rs:
            print(json.dumps(r.to_dict()))
        return any(r.status != "ok" for r in rs)


if __name__ == "__main__":
    sys.exit(main())
