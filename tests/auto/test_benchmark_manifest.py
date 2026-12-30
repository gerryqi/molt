import hashlib
import json
import sys
import tempfile
import unittest
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from molt import world


class TestBenchmarkManifest(unittest.TestCase):
    def _write_manifest(self, tmpdir, entries):
        path = Path(tmpdir) / "manifest.json"
        path.write_text(json.dumps({"entries": entries}), encoding="utf-8")
        return path

    def test_hash_mismatch_refuses_and_warns(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            (Path(tmpdir) / "bench.txt").write_text("hello", encoding="utf-8")
            manifest = self._write_manifest(
                tmpdir,
                [
                    {
                        "id": "b1",
                        "path": "bench.txt",
                        "content_hash": "deadbeef",
                        "source": "https://example.com/b",
                    }
                ],
            )
            entries = world.load_manifest(manifest)
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                result = world.load_benchmark(entries[0], tmpdir)
            self.assertFalse(result["ok"])
            self.assertTrue(any("mismatch" in str(w.message) for w in caught))

    def test_source_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            manifest = self._write_manifest(
                tmpdir,
                [
                    {"id": "b1", "path": "b1.txt", "content_hash": "x", "source": "commit:abc123"},
                    {"id": "b2", "path": "b2.txt", "content_hash": "y", "source": "https://example.com/x"},
                    {"id": "b3", "path": "b3.txt", "content_hash": "z", "source": "generator:seed-v1"},
                ],
            )
            entries = world.load_manifest(manifest)
            self.assertEqual(entries[0]["source"], "commit:abc123")
            self.assertEqual(entries[1]["source"], "https://example.com/x")
            self.assertEqual(entries[2]["source"], "generator:seed-v1")

    def test_hash_match_loads(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            (Path(tmpdir) / "bench.txt").write_text("hello", encoding="utf-8")
            digest = hashlib.sha256(b"hello").hexdigest()
            manifest = self._write_manifest(
                tmpdir,
                [{"id": "b1", "path": "bench.txt", "content_hash": digest, "source": "url"}],
            )
            entries = world.load_manifest(manifest)
            result = world.load_benchmark(entries[0], tmpdir)
            self.assertTrue(result["ok"])
            self.assertEqual(result["content"], b"hello")


if __name__ == "__main__":
    unittest.main()
