import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from molt import world  # noqa: E402


class TestReportProvenance(unittest.TestCase):
    def test_sources_verbatim_and_rejected_grouped(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "good.jsonl").write_text('{"q": 1}\n', encoding="utf-8")
            (base / "bad.jsonl").write_text('{"q": 2}\n', encoding="utf-8")
            good_hash = world.content_hash((base / "good.jsonl").read_bytes())
            manifest = {
                "entries": [
                    {"id": "item-good", "path": "good.jsonl", "content_hash": good_hash, "source": "gh:org/repo@v1"},
                    {"id": "item-bad", "path": "bad.jsonl", "content_hash": "deadbeef", "source": "arxiv:2401.00001"},
                ]
            }
            mpath = base / "manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            entries = world.load_manifest(mpath)
            report = world.build_provenance_report(entries, base)
            self.assertEqual(report["total"], 2)
            self.assertEqual(len(report["entries"]), 1)
            self.assertEqual(report["entries"][0]["source"], "gh:org/repo@v1")
            self.assertEqual(report["entries"][0]["id"], "item-good")
            self.assertEqual(len(report["rejected"]), 1)
            self.assertEqual(report["rejected"][0]["source"], "arxiv:2401.00001")
            self.assertEqual(report["rejected"][0]["id"], "item-bad")
            self.assertIn("hash mismatch", report["rejected"][0]["reason"])
            self.assertIn("item-bad", report["rejected"][0]["reason"])

    def test_missing_file_is_rejected_with_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            manifest = {
                "entries": [
                    {"id": "gone", "path": "missing.jsonl", "content_hash": "abc", "source": "src/gone"},
                ]
            }
            mpath = base / "manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            entries = world.load_manifest(mpath)
            report = world.build_provenance_report(entries, base)
            self.assertEqual(report["entries"], [])
            self.assertEqual(len(report["rejected"]), 1)
            self.assertEqual(report["rejected"][0]["source"], "src/gone")
            self.assertTrue(report["rejected"][0]["reason"])


if __name__ == "__main__":
    unittest.main()
