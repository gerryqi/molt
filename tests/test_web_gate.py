"""F-023 web gate: static checks (stdlib only) and node-gate orchestration (mocked)."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from molt import web_gate

DIFF_CJK = (
    "--- a/web/src/components/CostView.tsx\n+++ b/web/src/components/CostView.tsx\n@@ -1,2 +1,3 @@\n"
    "   const { t } = useI18n();\n+  const label = t(\"cost.title\");\n+  return <h1>费用</h1>;\n"
)


class _Led:
    def __init__(self):
        self.events: list[tuple] = []

    def rows(self, sql, params=()):
        return []

    def audit(self, actor, action, entity, details=None, **kwargs):
        self.events.append((actor, action, entity, details or {}))


class TouchedFilesTest(unittest.TestCase):
    def test_only_web_paths_are_returned(self):
        diff = "+++ b/src/molt/scout.py\n+++ b/web/src/components/A.tsx\n+++ b/web/package.json\n"
        self.assertEqual(web_gate.touched_web_files(diff), ["web/src/components/A.tsx", "web/package.json"])

    def test_python_only_diff_is_empty(self):
        self.assertEqual(web_gate.touched_web_files("+++ b/src/molt/scout.py\n"), [])


class CjkTest(unittest.TestCase):
    def test_cjk_literal_in_component_is_flagged(self):
        out = web_gate.cjk_violations(DIFF_CJK)
        self.assertEqual(len(out), 1)
        self.assertIn("CostView.tsx", out[0])

    def test_cjk_in_dictionaries_and_tests_is_allowed(self):
        diff = (
            '+++ b/web/src/i18n/zh-CN.json\n+  "cost.title": "费用",\n'
            '+++ b/web/src/components/A.test.tsx\n+  expect(screen.getByText("费用")).toBeTruthy();\n'
        )
        self.assertEqual(web_gate.cjk_violations(diff), [])

    def test_removed_lines_are_ignored(self):
        diff = '+++ b/web/src/components/A.tsx\n-  return <h1>旧文案</h1>;\n+  return <h1>{t("a.b")}</h1>;\n'
        self.assertEqual(web_gate.cjk_violations(diff), [])


class I18nProblemsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-webgate-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self._write("web/src/i18n/zh-CN.json", {"a.b": "甲"})
        self._write("web/src/i18n/en.json", {"a.b": "A"})
        self._write("web/src/components/A.tsx", 'const x = t("a.b");\n')
        self._write("web/src/i18n/index.tsx", "export function t(key: string) { return key; }\n")

    def _write(self, rel, payload):
        path = self.tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
        path.write_text(text, encoding="utf-8")

    def test_aligned_dictionaries_pass(self):
        self.assertEqual(web_gate.i18n_problems(self.tmp), [])

    def test_key_mismatch_is_reported(self):
        self._write("web/src/i18n/en.json", {"a.b": "A", "a.c": "C"})
        self.assertTrue(any("mismatch" in p for p in web_gate.i18n_problems(self.tmp)))

    def test_unknown_key_in_component_is_reported(self):
        self._write("web/src/components/B.tsx", 'const y = t("missing.key");\n')
        self.assertTrue(any("missing.key" in p for p in web_gate.i18n_problems(self.tmp)))

    def test_broken_json_is_reported(self):
        self._write("web/src/i18n/zh-CN.json", "{not json")
        self.assertTrue(any("unreadable" in p for p in web_gate.i18n_problems(self.tmp)))


class AddedTestShapeTest(unittest.TestCase):
    def test_new_test_needs_import_and_expect(self):
        root = Path(tempfile.mkdtemp(prefix="molt-webtest-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        (root / "web/src/components").mkdir(parents=True)
        target = root / "web/src/components/X.test.tsx"
        target.write_text('import { X } from "./X";\n', encoding="utf-8")
        problems = web_gate.added_web_test_problems(root, ["web/src/components/X.test.tsx"])
        self.assertTrue(any("expect(" in p for p in problems))
        target.write_text("expect(1).toBe(1);\n", encoding="utf-8")
        problems = web_gate.added_web_test_problems(root, ["web/src/components/X.test.tsx"])
        self.assertTrue(any("import" in p for p in problems))

    def test_added_web_test_files_parser(self):
        status = "A\tweb/src/components/X.test.tsx\nM\tweb/src/components/X.tsx\nA\ttests/auto/test_x.py\n"
        self.assertEqual(web_gate.added_web_test_files(status), ["web/src/components/X.test.tsx"])


class NodeGateTest(unittest.TestCase):
    def test_node_available_reports_missing_modules(self):
        with tempfile.TemporaryDirectory() as tmp:
            ok, why = web_gate.node_available(Path(tmp))
            self.assertFalse(ok)
            self.assertIn("node_modules", why)

    def test_node_checks_skips_when_link_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            patcher = mock.patch.object(web_gate, "link_node_modules", return_value=None)
            self.addCleanup(patcher.stop)
            patcher.start()
            report = web_gate.node_checks(Path(tmp), Path(tmp), build=True, test_files=[])
            self.assertFalse(report["ran"])
            self.assertTrue(report["ok"])

    def test_node_checks_runs_steps_and_reports_build_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "web" / "out").mkdir(parents=True)
            link = mock.patch.object(web_gate, "link_node_modules", return_value=root / "web" / "node_modules")
            runner_patch = mock.patch.object(web_gate, "_run", return_value=(True, "ok"))
            self.addCleanup(link.stop)
            self.addCleanup(runner_patch.stop)
            link.start()
            runner = runner_patch.start()
            report = web_gate.node_checks(root, root, build=True, test_files=["web/src/components/X.test.tsx"])
            self.assertTrue(report["ok"])
            self.assertTrue(report["built_out"].endswith("out"))
            names = [call.args[0] for call in runner.call_args_list]
            self.assertEqual(names[:5], ["lint", "typecheck", "vitest", "build", "bundle"])

    def test_first_failing_step_stops_the_chain(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            responses = {"lint": (True, "ok"), "typecheck": (False, "TS2322")}

            def fake_run(name, cmd, cwd, timeout):
                return responses.get(name, (True, "ok"))

            link = mock.patch.object(web_gate, "link_node_modules", return_value=root / "web" / "node_modules")
            runner_patch = mock.patch.object(web_gate, "_run", side_effect=fake_run)
            self.addCleanup(link.stop)
            self.addCleanup(runner_patch.stop)
            link.start()
            runner_patch.start()
            report = web_gate.node_checks(root, root, build=True, test_files=[])
            self.assertFalse(report["ok"])
            self.assertEqual(list(report["results"]), ["lint", "typecheck"])


class CheckOrchestrationTest(unittest.TestCase):
    def test_non_web_diff_returns_none(self):
        led = _Led()
        report = web_gate.check(led, Path("."), {"id": 1}, "auto/task-1", Path("."), "+++ b/src/molt/scout.py\n")
        self.assertIsNone(report)
        self.assertEqual(led.events, [])

    def test_static_failure_rejects_without_node(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "web/src/components").mkdir(parents=True)
            (root / "web/src/components/CostView.tsx").write_text("return <h1>费用</h1>;\n", encoding="utf-8")
            led = _Led()
            git_patch = mock.patch.object(web_gate.sandbox, "git", return_value=SimpleNamespace(stdout="", returncode=0))
            self.addCleanup(git_patch.stop)
            git_patch.start()
            report = web_gate.check(led, root, {"id": 3}, "auto/task-3", root, DIFF_CJK)
            self.assertFalse(report["ok"])
            self.assertIn("web static gate", report["reason"])
            self.assertEqual(led.events[-1][1], "web_gate")

    def test_static_pass_without_node_toolchain_is_skipped_not_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "web/src/components").mkdir(parents=True)
            (root / "web/src/i18n").mkdir(parents=True)
            (root / "web/src/components/CostView.tsx").write_text('const x = t("a.b");\n', encoding="utf-8")
            (root / "web/src/i18n/zh-CN.json").write_text(json.dumps({"a.b": "甲"}, ensure_ascii=False), encoding="utf-8")
            (root / "web/src/i18n/en.json").write_text(json.dumps({"a.b": "A"}), encoding="utf-8")
            led = _Led()
            clean = '+++ b/web/src/components/CostView.tsx\n+  const x = t("a.b");\n'
            git_patch = mock.patch.object(web_gate.sandbox, "git", return_value=SimpleNamespace(stdout="", returncode=0))
            node_patch = mock.patch.object(
                web_gate, "node_available", return_value=(False, "web/node_modules missing (run npm ci in web/)")
            )
            self.addCleanup(git_patch.stop)
            self.addCleanup(node_patch.stop)
            git_patch.start()
            node_patch.start()
            report = web_gate.check(led, root, {"id": 4}, "auto/task-4", root, clean)
            self.assertTrue(report["ok"])
            self.assertIn("node_modules", report["skipped"])
            self.assertIs(led.events[-1][3]["node_ran"], False)


class BaseFailCheckTest(unittest.TestCase):
    def test_no_new_tests_is_skipped(self):
        out = web_gate.base_fail_check(Path("."), Path("."), "abc", [])
        self.assertTrue(out["ok"])
        self.assertIn("skipped", out)

    def test_bad_git_state_skips_instead_of_blocking(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "web/src/components").mkdir(parents=True)
            (root / "web/src/components/X.test.tsx").write_text("expect(1).toBe(1);\n", encoding="utf-8")
            out = web_gate.base_fail_check(root, root, "not-a-sha", ["web/src/components/X.test.tsx"])
            self.assertTrue(out["ok"])
            self.assertTrue(out.get("skipped"))


class NodeFailureRejectsTest(unittest.TestCase):
    def test_node_gate_failure_rejects_the_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "web/src/components").mkdir(parents=True)
            (root / "web/src/i18n").mkdir(parents=True)
            (root / "web/src/components/CostView.tsx").write_text('const x = t("a.b");\n', encoding="utf-8")
            (root / "web/src/i18n/zh-CN.json").write_text(json.dumps({"a.b": "甲"}, ensure_ascii=False), encoding="utf-8")
            (root / "web/src/i18n/en.json").write_text(json.dumps({"a.b": "A"}), encoding="utf-8")
            led = _Led()
            clean = '+++ b/web/src/components/CostView.tsx\n+  const x = t("a.b");\n'
            git_patch = mock.patch.object(web_gate.sandbox, "git", return_value=SimpleNamespace(stdout="", returncode=0))
            node_available = mock.patch.object(web_gate, "node_available", return_value=(True, ""))
            node_checks = mock.patch.object(
                web_gate,
                "node_checks",
                return_value={"ran": True, "ok": False, "results": {"typecheck": {"ok": False, "output": "TS2322"}}, "built_out": ""},
            )
            for patcher in (git_patch, node_available, node_checks):
                self.addCleanup(patcher.stop)
                patcher.start()
            report = web_gate.check(led, root, {"id": 5}, "auto/task-5", root, clean)
            self.assertFalse(report["ok"])
            self.assertEqual(report["reason"], "web node gate failed: typecheck")


if __name__ == "__main__":
    unittest.main()
