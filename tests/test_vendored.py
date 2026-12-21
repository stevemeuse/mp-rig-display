# Vendored from mp-common 0.4.0 (sha256 c5dbc15cfde5d5b5): edit it there, then run `make sync-common`.
"""Files vendored from mp-common must not be edited in place.

Each vendored file starts with a header giving the mp-common version it came from and a
hash of the rest of the file. A change belongs in mp-common, then `make sync-common`
brings it here; this test catches a copy that was edited instead, so the apps don't
drift apart again.
"""

import hashlib
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEADER = re.compile(r"^(?:# |<!-- )Vendored from mp-common (\S+) \(sha256 ([0-9a-f]{16})\)")


def vendored_files() -> list[Path]:
    candidates = [*ROOT.glob("*/*.py"), *ROOT.glob("docs/*.md"), *ROOT.glob("*.toml")]
    found = []
    for path in sorted(set(candidates)):
        with path.open(encoding="utf-8") as f:
            if HEADER.match(f.readline()):
                found.append(path)
    return found


class VendoredTests(unittest.TestCase):
    def test_vendored_files_are_unedited(self):
        files = vendored_files()
        self.assertTrue(files, "no vendored files found")
        for path in files:
            with self.subTest(path=str(path.relative_to(ROOT))):
                first, _, body = path.read_text(encoding="utf-8").partition("\n")
                want = HEADER.match(first).group(2)
                got = hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
                self.assertEqual(got, want, f"{path.relative_to(ROOT)} was edited here; make the "
                                            "change in mp-common and run `make sync-common`")


if __name__ == "__main__":
    unittest.main()
