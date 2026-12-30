"""Test creator mode: World(mode='creator', root_path=X) points root to X, not Molt src."""

import unittest
from pathlib import Path

from molt.world import World, make_world


class TestCreatorModeRoot(unittest.TestCase):
    def test_world_root_points_to_independent_dir(self):
        target = "/tmp/molt_target_creator_test"
        w = World(Path("/tmp/molt_any"), mode="creator", root_path=target)
        self.assertEqual(w.root, Path(target))
        molt_src = Path(__file__).resolve().parent.parent.parent / "src" / "molt"
        self.assertNotEqual(w.root, molt_src)

    def test_make_world_creator_with_root_path(self):
        target = "/tmp/molt_target_creator_test2"
        w = make_world("creator", Path("/tmp/molt_seed"), root_path=target)
        self.assertEqual(w.root, Path(target))

    def test_non_creator_mode_ignores_root_path(self):
        w = World(Path("/tmp/molt_non_creator"), mode="self", root_path="/tmp/should_not_use")
        self.assertEqual(w.root, Path("/tmp/molt_non_creator"))

    def test_creator_mode_without_root_path_uses_output_dir(self):
        w = World(Path("/tmp/molt_default_creator"), mode="creator")
        self.assertEqual(w.root, Path("/tmp/molt_default_creator"))


if __name__ == "__main__":
    unittest.main()
