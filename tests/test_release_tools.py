"""Release discipline tooling tests (E3-1): verify_release.sh, rollback_drill, version/CHANGELOG parity."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

import molt
from molt.summary import PRODUCT_VERSION

ROOT = Path(__file__).resolve().parents[1]


def _find_bash() -> str | None:
    """Prefer Git-for-Windows bash; on Windows shutil.which("bash") may resolve to the WSL relay."""
    if os.name == "nt":
        program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        for candidate in (
            program_files / "Git" / "bin" / "bash.exe",
            program_files / "Git" / "usr" / "bin" / "bash.exe",
        ):
            if candidate.is_file():
                return str(candidate)
    return shutil.which("bash")


BASH = _find_bash()


class ReleaseMetadataTest(unittest.TestCase):
    def test_product_version_is_consistent_everywhere(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        versions = {str(project["project"]["version"]), str(molt.__version__), str(PRODUCT_VERSION)}
        self.assertEqual(len(versions), 1, f"version mismatch: {versions}")
        self.assertEqual(versions.pop(), "1.7.0")

    def test_bilingual_changelogs_have_unreleased_or_version_sections(self):
        english = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        chinese = (ROOT / "CHANGELOG.zh-CN.md").read_text(encoding="utf-8")
        self.assertTrue("## [Unreleased]" in english or f"## [{PRODUCT_VERSION}]" in english)
        self.assertTrue("## [未发布]" in chinese or f"## [{PRODUCT_VERSION}]" in chinese)
        self.assertIn("CHANGELOG.zh-CN.md", english)
        self.assertIn("CHANGELOG.md", chinese)

    def test_release_tooling_files_exist(self):
        for rel in ("scripts/verify_release.sh", "scripts/rollback_drill.sh", "scripts/rollback_drill.py"):
            self.assertTrue((ROOT / rel).is_file(), rel)
        self.assertTrue((ROOT / "docs" / "runbooks" / "release.md").is_file())
        self.assertTrue((ROOT / "docs" / "runbooks" / "rollback-drill.md").is_file())


@unittest.skipUnless(BASH, "bash is required for shell scripts")
class ReleaseScriptsTest(unittest.TestCase):
    def _run(self, *args: str, env: dict[str, str] | None = None, timeout: int = 180) -> subprocess.CompletedProcess:
        merged = dict(os.environ)
        merged["PYTHON"] = sys.executable
        merged.update(env or {})
        return subprocess.run(
            list(args),
            cwd=str(ROOT),
            env=merged,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )

    def test_shell_syntax_and_help(self):
        for script in ("scripts/verify_release.sh", "scripts/rollback_drill.sh"):
            syntax = self._run(BASH, "-n", script)
            self.assertEqual(syntax.returncode, 0, syntax.stderr)
        help_proc = self._run(BASH, "scripts/verify_release.sh", "--help")
        self.assertEqual(help_proc.returncode, 0, help_proc.stderr)
        self.assertIn("Usage", help_proc.stdout)

    def test_rollback_drill_passes_and_writes_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp) / "rollback-drill.md"
            proc = self._run(BASH, "scripts/rollback_drill.sh", "--record", str(record))
            self.assertEqual(proc.returncode, 0, proc.stderr[-500:] + proc.stdout[-500:])
            summary = json.loads(proc.stdout)
            self.assertTrue(summary["ok"])
            self.assertTrue(summary["audit_ok"])
            self.assertEqual(summary["total"], 4)
            self.assertEqual(summary["passed"], 4)
            names = [step["name"] for step in summary["steps"]]
            self.assertEqual(
                names,
                ["healthy_deploy", "regression_rollback", "missing_snapshot", "manual_rollback"],
            )
            text = record.read_text(encoding="utf-8")
            self.assertIn("回滚演练记录", text)
            self.assertIn("PASS（4/4 步通过", text)
            self.assertIn("回归基线触发回滚", text)
            self.assertIn("verify_audit=True", text)
            self.assertIn("vD-PREV", text)

    def test_verify_release_fails_on_missing_snapshot_and_bad_version(self):
        proc = self._run(
            BASH,
            "scripts/verify_release.sh",
            "--skip-ci",
            "--snapshot",
            "v-does-not-exist",
            "--version",
            "9.9.9",
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("snapshot   FAIL", proc.stdout)
        self.assertIn("version    FAIL", proc.stdout)
        self.assertIn("verify-release: FAILED", proc.stderr + proc.stdout)


if __name__ == "__main__":
    unittest.main()
