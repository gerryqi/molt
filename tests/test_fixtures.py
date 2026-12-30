"""Redacted web fixture export tests (F2-1)."""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

from molt.config import Settings

ROOT = Path(__file__).resolve().parents[1]


def load_export_module():
    path = ROOT / "scripts" / "export_web_fixtures.py"
    spec = importlib.util.spec_from_file_location("export_web_fixtures", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules.setdefault("export_web_fixtures", module)
    spec.loader.exec_module(module)
    return module


def seed_settings(tmp: str) -> Settings:
    root = Path(tmp)
    (root / "state").mkdir(parents=True, exist_ok=True)
    (root / "requirements").mkdir(parents=True, exist_ok=True)
    settings = Settings(
        repo_root=root,
        state_dir=root / "state",
        ledger_path=str(root / "state" / "ledger.sqlite"),
    )
    md = root / "requirements" / "REQ-1.md"
    md.write_text("# Secret requirement body\n", encoding="utf-8")
    from molt.ledger import Ledger

    led = Ledger(settings.ledger_path)
    try:
        req_id = led.add_requirement(
            {
                "req_id": "REQ-1",
                "title": "Secret requirement title",
                "source": "arxiv",
                "source_url": "https://example.org/private",
                "priority": "high",
                "status": "proposed",
                "md_path": str(md),
                "motivation": "private motivation text",
                "acceptance": ["secret acceptance item"],
            }
        )
        task_id = led.add_task(req_id, "secret task title", "secret instructions")
        led.update_task(task_id, status="merged", result_summary="secret result summary")
        artifact_dir = root / "state" / "artifacts" / f"task-{task_id}"
        artifact_dir.mkdir(parents=True, exist_ok=True)
        diff = artifact_dir / "diff.patch"
        diff.write_text("+ secret artifact content\n", encoding="utf-8")
        led.add_artifact(task_id, "diff", str(diff), "a" * 40, "secret artifact summary")
        led.add_knowledge("secret knowledge body", kind="lesson", refs="REQ-1")
        led.audit("steward", "task_done", f"task:{task_id}", {"note": "secret details payload"})
    finally:
        led.close()
    return settings


class FixtureExportTest(unittest.TestCase):
    def test_export_writes_redacted_fixtures(self):
        module = load_export_module()
        with tempfile.TemporaryDirectory() as tmp:
            settings = seed_settings(tmp)
            out_dir = Path(tmp) / "fixtures"
            written = module.export_fixtures(settings, out_dir)
            expected = {
                "summary",
                "requirements",
                "requirement_detail",
                "tasks",
                "task_detail",
                "artifact",
                "events",
                "features",
                "seed",
                "versions",
                "knowledge",
                "sources",
                "ops",
            }
            self.assertEqual(set(written), expected)
            payloads = {}
            for name in expected:
                path = out_dir / f"{name}.json"
                self.assertTrue(path.is_file(), name)
                payloads[name] = json.loads(path.read_text(encoding="utf-8"))
            combined = "\n".join(json.dumps(payload, ensure_ascii=False) for payload in payloads.values())
            for secret in (
                "Secret requirement title",
                "private motivation text",
                "secret acceptance item",
                "secret task title",
                "secret instructions",
                "secret result summary",
                "secret artifact content",
                "secret knowledge body",
                "secret details payload",
                "https://example.org/private",
                tmp.replace("\\", "\\\\"),
            ):
                self.assertNotIn(secret, combined, f"leaked: {secret}")
            self.assertIn("[redacted]", combined)
            self.assertEqual(payloads["summary"]["schema_version"], 1)
            self.assertEqual(payloads["requirements"]["items"][0]["title"], "[redacted]")
            self.assertEqual(payloads["artifact"]["content"], "[redacted]")
            self.assertIn('"redacted": true', payloads["events"]["items"][0]["details"].replace(" ", " "))
            self.assertTrue(payloads["ops"]["checks"])
            self.assertEqual(payloads["task_detail"]["task"]["instructions"], "[redacted]")

    def test_committed_fixtures_are_valid_json(self):
        fixtures = ROOT / "web" / "src" / "test" / "fixtures"
        if not fixtures.is_dir():
            self.skipTest("fixtures directory not present")
        files = sorted(fixtures.glob("*.json"))
        self.assertGreaterEqual(len(files), 12)
        for path in files:
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertIsInstance(data, (dict, list), path.name)
        summary = json.loads((fixtures / "summary.json").read_text(encoding="utf-8"))
        self.assertIn("meta", summary)
        self.assertIn("roles", summary)


if __name__ == "__main__":
    unittest.main()
