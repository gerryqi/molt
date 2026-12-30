import tempfile
import unittest
from pathlib import Path

from molt import world


class BenchmarkGateTest(unittest.TestCase):
    def _write(self, root: Path, name: str, data: bytes) -> None:
        (root / name).write_bytes(data)

    def test_malicious_entries_rejected_and_order_stable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_a = b"alpha"
            data_b = b"beta"
            self._write(root, "a.txt", data_a)
            self._write(root, "b.txt", data_b)
            good_a = {
                "id": "a",
                "path": "a.txt",
                "content_hash": world.content_hash(data_a),
                "source": "manifest",
            }
            good_b = {
                "id": "b",
                "path": "b.txt",
                "content_hash": world.content_hash(data_b),
                "source": "manifest",
            }
            base = [good_b, good_a]
            before = world.build_provenance_report(base, root)
            self.assertEqual([e["id"] for e in before["entries"]], ["b", "a"])
            self.assertEqual(before["total"], 2)
            self.assertEqual(before["rejected"], [])

            missing_source = {
                "id": "bad-src",
                "path": "a.txt",
                "content_hash": world.content_hash(data_a),
            }
            missing_hash = {"id": "bad-hash", "path": "a.txt", "source": "manifest"}
            after = world.build_provenance_report(
                [missing_source, good_b, missing_hash, good_a], root
            )
            self.assertEqual([e["id"] for e in after["entries"]], ["b", "a"])
            self.assertEqual(after["total"], 4)
            reasons = {r["id"]: r["reason"] for r in after["rejected"]}
            self.assertEqual(set(reasons), {"bad-src", "bad-hash"})
            self.assertIn("source", reasons["bad-src"])
            self.assertIn("content_hash", reasons["bad-hash"])


if __name__ == "__main__":
    unittest.main()
