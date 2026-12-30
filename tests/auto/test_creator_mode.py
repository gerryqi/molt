import tempfile
import unittest
from pathlib import Path

from molt.world import make_world


class TestCreatorMode(unittest.TestCase):
    def test_creator_output_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed_dir = Path(tmp)
            w = make_world("creator", seed_dir)
            expected = seed_dir / "creator"
            self.assertEqual(w.output_dir, expected)
            self.assertTrue(w.ledger_path.exists())

    def test_creator_ledger_is_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed_dir = Path(tmp)
            w = make_world("creator", seed_dir)
            self.assertTrue(w.ledger_path.is_file())
            self.assertEqual(w.ledger_path.read_text(encoding="utf-8"), "")

    def test_artisan_not_creator(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed_dir = Path(tmp)
            w = make_world("artisan", seed_dir)
            self.assertNotEqual(w.output_dir, seed_dir / "creator")
            self.assertEqual(w.output_dir, seed_dir)

    def test_creator_inside_seed_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed_dir = Path(tmp)
            w = make_world("creator", seed_dir)
            self.assertTrue(str(w.output_dir).startswith(str(seed_dir)))


if __name__ == "__main__":
    unittest.main()
