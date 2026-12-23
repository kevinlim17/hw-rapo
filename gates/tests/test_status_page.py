"""The experiment-status page docs/status.html is current: build twice, compare with the committed page, check it.

Runs docs/status/check.py (standard library only, no Vitis). If this fails after adding a round 3 result,
update docs/status/nodes.yaml (status planned -> done, numbers), run python3 docs/status/build.py and commit
docs/status.html (see docs/status/README.md).
"""
import subprocess
import sys
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CHECK = REPO / "docs" / "status" / "check.py"


class TestStatusPage(unittest.TestCase):
    def test_build_check_and_staleness(self):
        t0 = time.monotonic()
        r = subprocess.run([sys.executable, str(CHECK)], cwd=REPO, capture_output=True, text=True, timeout=60)
        elapsed = time.monotonic() - t0
        self.assertEqual(r.returncode, 0, "docs/status/check.py failed:\n" + r.stdout + r.stderr)
        self.assertLess(elapsed, 60, f"the status page check took {elapsed:.1f} s")


if __name__ == "__main__":
    unittest.main()
