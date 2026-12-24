"""results/ROUND3_REPORT.md: one section per round3 experiment, between <!-- <name>:begin --> and <!-- <name>:end -->.

Sections keep the Seed's order (C3, C4, C2, C1, N2, pragma pilot, remaining decisions); writing one section keeps the
others byte for byte, and a missing section goes before the first later section present (else at the end).
"""
from __future__ import annotations

from pathlib import Path

HEAD = """# Round 3 보고서

측정 환경은 Vitis HLS 2024.2, xc7a100tcsg324-1, 10 ns, Vitis 번들 LLVM 7 `opt`이다. 설계는 `round3.seed.yaml`(v1.0.0)을
따르고, HVR 정의는 `transfer.seed.yaml`(v1.4.0)과 같다. 이 문서는 비교 수치만 보고하고 합격 여부를 판정하지 않는다.
모든 분석은 기존 결과를 본 뒤에 설계했으므로 탐색적이다. csynth만 잰 커널의 latency는 실측이 아니라 최악 추정치이다.
"""
ORDER = ("c3", "c4", "c2", "c1", "n2", "pragma_pilot", "remaining", "pragma_sweep")   # pragma_sweep: pragma_sweep.seed.yaml


def begin(name):
    return f"<!-- {name}:begin -->"


def end(name):
    return f"<!-- {name}:end -->"


def splice(txt: str, name: str, section: str) -> str:
    assert name in ORDER, name
    b, e = begin(name), end(name)
    if b in txt:
        a, rest = txt.split(b, 1)
        return a + section + rest.split(e, 1)[1]
    for later in ORDER[ORDER.index(name) + 1:]:
        if begin(later) in txt:
            pos = txt.index(begin(later))
            return txt[:pos] + section + "\n\n" + txt[pos:]
    return txt.rstrip() + "\n\n" + section + "\n"


def write_section(path: Path, name: str, body: str) -> Path:
    """body: the section's markdown without markers."""
    path = Path(path)
    txt = path.read_text() if path.exists() else HEAD
    path.write_text(splice(txt, name, f"{begin(name)}\n{body.rstrip()}\n{end(name)}"))
    return path


def f3(v):
    return "—" if v is None else f"{v:.3f}"


def f1(v):
    return "—" if v is None else f"{v:.1f}"


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "| " + " | ".join("---" for _ in head) + " |"]
    out += ["| " + " | ".join(map(str, r)) + " |" for r in rows]
    return "\n".join(out)
