"""Artisan prompt: only the editable files a card names are sent in full; the rest as an outline."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from molt import artisan


def _big(name: str, lines: int) -> str:
    defs = "\n".join(f"def {name}_fn{i}(a, b=1):\n    return {i}\n" for i in range(lines))
    return f"UNIQUE_MARKER_{name.upper()} = 1\n{defs}"


class ArtisanPromptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-prompt-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / "src" / "molt").mkdir(parents=True)
        (self.tmp / "src" / "molt" / "alpha.py").write_text(_big("alpha", 120), encoding="utf-8")
        (self.tmp / "src" / "molt" / "beta.py").write_text(_big("beta", 6), encoding="utf-8")
        self.rels = ["src/molt/alpha.py", "src/molt/beta.py"]
        self.patcher = mock.patch.object(artisan.sandbox, "EDITABLE_FILES", tuple(self.rels))
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def _build(self, acceptance, title="t", instructions="do it"):
        req = {
            "req_id": "REQ-X",
            "title": title,
            "motivation": "m",
            "acceptance": list(acceptance),
            "change_points": [],
        }
        return artisan.build_artisan_user(self.tmp, self.tmp, req, {"instructions": instructions}, [], "")

    def test_only_named_file_is_sent_in_full(self):
        prompt = self._build(["modify src/molt/beta.py to add a guard"])
        self.assertIn("UNIQUE_MARKER_BETA", prompt)
        self.assertNotIn("UNIQUE_MARKER_ALPHA", prompt)  # outline only
        self.assertIn("=== src/molt/alpha.py (outline) ===", prompt)
        self.assertIn("def alpha_fn0(a, b=1)", prompt)
        full = (self.tmp / "src" / "molt" / "beta.py").read_text(encoding="utf-8")
        self.assertIn(full, prompt)
        both = len(full) + len((self.tmp / "src" / "molt" / "alpha.py").read_text(encoding="utf-8"))
        self.assertLess(len(prompt), both * 0.8)

    def test_card_without_file_names_falls_back_to_smallest_full(self):
        prompt = self._build(["add a test under tests/auto/test_x.py"])
        self.assertIn("(full)", prompt)
        self.assertIn("UNIQUE_MARKER_BETA", prompt)  # beta.py is the smallest
        self.assertNotIn("UNIQUE_MARKER_ALPHA", prompt)
        self.assertIn("=== src/molt/alpha.py (outline) ===", prompt)

    def test_outline_lists_signatures_and_lines(self):
        outline = artisan._module_outline(self.tmp / "src" / "molt" / "beta.py")
        self.assertIn("def beta_fn0(a, b=1)", outline)
        self.assertRegex(outline, r"L\d+ def beta_fn0")


if __name__ == "__main__":
    unittest.main()
