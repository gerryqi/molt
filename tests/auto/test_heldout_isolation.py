"""Tests for the isolated held-out evaluation set and its exclusion from self-modification paths."""

from __future__ import annotations

import copy
import inspect
import unittest

from molt import __main__ as cli_main
from molt import heldout, planner, scout, world


def _string_values(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for value in obj.values():
            yield from _string_values(value)
    elif isinstance(obj, (list, tuple, set, frozenset)):
        for value in obj:
            yield from _string_values(value)


class HeldoutIsolationTest(unittest.TestCase):
    def test_heldout_constants_and_path_check(self) -> None:
        self.assertEqual(heldout.HELDOUT_ROOT, "heldout")
        self.assertTrue(heldout.HELDOUT_CONFIG)
        self.assertNotEqual(heldout.HELDOUT_CONFIG, heldout.MAIN_CONFIG)
        self.assertTrue(heldout.EXCLUDED_PATH_PREFIXES)
        self.assertTrue(heldout.is_heldout_path("heldout/cases.json"))
        self.assertTrue(heldout.is_heldout_path("./heldout/x.json"))
        self.assertTrue(heldout.is_heldout_path("heldout"))
        self.assertFalse(heldout.is_heldout_path("src/molt/world.py"))
        self.assertFalse(heldout.is_heldout_path("evaluation/hidden_audit/a.json"))
        self.assertFalse(world.is_path_whitelisted("heldout/cases.json"))

    def test_self_modification_path_sets_exclude_heldout(self) -> None:
        for module in (scout, planner, world):
            for name in dir(module):
                if name.startswith("__"):
                    continue
                value = getattr(module, name)
                if callable(value) or inspect.ismodule(value):
                    continue
                for text in _string_values(value):
                    normalized = text.replace("\\", "/").strip()
                    if "/" not in normalized and normalized.lower() != heldout.HELDOUT_ROOT:
                        continue
                    self.assertFalse(
                        heldout.is_heldout_path(normalized),
                        f"{module.__name__}.{name} must not include held-out path: {text!r}",
                    )
            source = inspect.getsource(module)
            self.assertNotIn(heldout.HELDOUT_ROOT, source)

    def test_eval_manifest_switch_keeps_main_unchanged(self) -> None:
        main_before = heldout.eval_manifest()
        main_copy = copy.deepcopy(main_before)
        self.assertEqual(main_before["config"], heldout.MAIN_CONFIG)
        held = heldout.eval_manifest(use_heldout=True)
        self.assertEqual(held["config"], heldout.HELDOUT_CONFIG)
        self.assertEqual(held["root"], heldout.HELDOUT_ROOT)
        self.assertTrue(held["heldout"])
        self.assertNotEqual(held["config"], main_before["config"])
        held["entries"].append({"id": "isolated-only"})
        self.assertEqual(heldout.eval_manifest(), main_copy)
        self.assertIsNot(heldout.eval_manifest(), heldout.eval_manifest())

    def test_cli_exposes_eval_set_switch(self) -> None:
        source = inspect.getsource(cli_main)
        self.assertIn("--eval-set", source)
        self.assertIn("heldout", source)
        self.assertIn("eval_manifest", source)


if __name__ == "__main__":
    unittest.main()
