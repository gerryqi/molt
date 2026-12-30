"""World-supply plan D: intrinsic detectors mine the ledger for evidence-backed cards."""

import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from molt import intrinsic
from molt.ledger import Ledger


def _ago(seconds: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()


class IntrinsicBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.state = Path(self._tmp.name)
        self.led = Ledger(str(self.state / "ledger.sqlite"))

    def tearDown(self) -> None:
        self.led.close()
        self._tmp.cleanup()

    def add_req(self, req_id: str, status: str, updated_at: str) -> None:
        self.led.conn.execute(
            "INSERT INTO requirements(req_id,title,source,priority,status,md_path,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (req_id, f"t-{req_id}", "test", "medium", status, "x.md", updated_at, updated_at),
        )
        self.led.conn.commit()

    def add_failed(self, cls: str, n: int) -> None:
        existing = self.led.rows("SELECT id FROM requirements WHERE req_id=?", (f"REQ-T-{cls}",))
        if existing:
            rid = existing[0]["id"]
        else:
            rid = self.led.add_requirement({
                "req_id": f"REQ-T-{cls}",
                "title": "t",
                "source": "test",
                "priority": "medium",
                "status": "deployed",
                "md_path": "x.md",
                "motivation": "",
                "acceptance": [],
                "change_points": [],
            })
        for i in range(n):
            self.led.conn.execute(
                "INSERT INTO tasks(requirement_id,title,instructions,status,failure_class,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?)",
                (rid, f"task-{cls}-{i}", "", "failed", cls, _ago(100), _ago(100)),
            )
        self.led.conn.commit()

    def add_llm_err(self, purpose: str, n: int, age_s: float = 3600) -> None:
        for _ in range(n):
            self.led.conn.execute(
                "INSERT INTO llm_trace(ts,role,task_id,purpose,model,tokens,elapsed_s,ok,error)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (_ago(age_s), "scout", "", purpose, "m", 0, 1, 0, "HTTP 400 bad param"),
            )
        self.led.conn.commit()

    def add_events(self, action: str, n: int, age_s: float = 3600) -> None:
        for _ in range(n):
            self.led.audit("anchor", action, "version:v-x", {"i": n})


class TestDetectors(IntrinsicBase):
    def test_blocked_stagnant_fires_with_ids(self) -> None:
        self.add_req("REQ-A", "blocked", _ago(72 * 3600))
        self.add_req("REQ-B", "blocked", _ago(60 * 3600))
        self.add_req("REQ-C", "blocked", _ago(1 * 3600))  # too fresh
        found = intrinsic.detect_blocked_stagnant(self.led, time.time())
        self.assertEqual(len(found), 1)
        fp, draft = found[0]
        self.assertIn("REQ-A", fp)
        self.assertNotIn("REQ-C", fp)
        self.assertEqual(draft["source"], "intrinsic")
        self.assertIn("REQ-A", draft["motivation"])

    def test_failure_cluster_threshold(self) -> None:
        self.add_failed("tests_failed", intrinsic.FAILURE_CLUSTER_MIN - 1)
        self.assertEqual(intrinsic.detect_failure_clusters(self.led, time.time()), [])
        self.add_failed("tests_failed", 1)
        found = intrinsic.detect_failure_clusters(self.led, time.time())
        self.assertEqual(len(found), 1)
        self.assertIn("tests_failed", found[0][1]["title"])

    def test_rejected_tasks_count_in_failure_cluster(self) -> None:
        rid = self.led.add_requirement({
            "req_id": "REQ-T-REJ", "title": "t", "source": "test", "priority": "medium",
            "status": "deployed", "md_path": "x.md", "motivation": "", "acceptance": [], "change_points": [],
        })
        for i in range(intrinsic.FAILURE_CLUSTER_MIN):
            self.led.conn.execute(
                "INSERT INTO tasks(requirement_id,title,instructions,status,failure_class,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?)",
                (rid, f"rej-{i}", "", "rejected", "review_rejected", _ago(100), _ago(100)),
            )
        self.led.conn.commit()
        found = intrinsic.detect_failure_clusters(self.led, time.time())
        self.assertTrue(any("review_rejected" in d["title"] for _fp, d in found))

    def test_llm_error_cluster(self) -> None:
        self.add_llm_err("planner", intrinsic.LLM_ERROR_MIN)
        found = intrinsic.detect_llm_error_clusters(self.led, time.time())
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0][1]["priority"], "high")
        # old errors outside the window do not count
        self.led.conn.execute("DELETE FROM llm_trace")
        self.led.conn.commit()
        self.add_llm_err("planner", 10, age_s=40 * 86400)
        self.assertEqual(intrinsic.detect_llm_error_clusters(self.led, time.time()), [])

    def test_deploy_instability(self) -> None:
        self.add_events("deploy_failed", 2)
        found = intrinsic.detect_deploy_instability(self.led, time.time())
        self.assertEqual(len(found), 1)
        self.assertIn("部署失败", found[0][1]["title"])


class TestDraftAssembly(IntrinsicBase):
    def test_dedupe_and_rerarm(self) -> None:
        self.add_req("REQ-A", "blocked", _ago(72 * 3600))
        now = time.time()
        first = intrinsic.build_intrinsic_drafts(self.led, self.state, now=now)
        self.assertEqual(len(first), 1)
        # fingerprint stored: nothing new until REARM window passes
        self.assertEqual(intrinsic.build_intrinsic_drafts(self.led, self.state, now=now + 60), [])
        later = now + intrinsic.REARM_SECONDS + 10
        self.assertEqual(len(intrinsic.build_intrinsic_drafts(self.led, self.state, now=later)), 1)

    def test_run_cap(self) -> None:
        # Fake detector emits three valid drafts: assembly must cap at MAX_DRAFTS_PER_RUN.
        def fake_detector(ledger: object, now: float) -> list[tuple[str, dict[str, object]]]:
            base = {
                "source": "intrinsic",
                "priority": "medium",
                "motivation": "evidence",
                "acceptance": ["behavior is verifiable"],
                "change_points": ["src/molt/planner.py"],
                "node_id": "",
            }
            return [
                (f"fake:{i}", {**base, "title": f"fake task {i}"})
                for i in range(intrinsic.MAX_DRAFTS_PER_RUN + 1)
            ]

        with mock.patch.object(intrinsic, "DETECTORS", (fake_detector,)):
            drafts = intrinsic.build_intrinsic_drafts(self.led, self.state, now=time.time())
        self.assertEqual(len(drafts), intrinsic.MAX_DRAFTS_PER_RUN)

    def test_invalid_intrinsic_drafts_are_filtered(self) -> None:
        # All three big review detectors produce oversized/doc-only cards that must not queue.
        self.add_failed("tests_failed", intrinsic.FAILURE_CLUSTER_MIN)
        self.add_llm_err("planner", intrinsic.LLM_ERROR_MIN)
        self.add_events("deploy_failed", 2)
        drafts = intrinsic.build_intrinsic_drafts(self.led, self.state, now=time.time())
        self.assertEqual(drafts, [])
        reasons = {item["reason"] for item in intrinsic.LAST_FILTERED}
        self.assertTrue(any("size_over_limit" in reason for reason in reasons))
        self.assertTrue(any("non_writable_path" in reason for reason in reasons))

    def test_valid_blocked_stagnant_card_survives_filter(self) -> None:
        self.add_req("REQ-A", "blocked", _ago(72 * 3600))
        drafts = intrinsic.build_intrinsic_drafts(self.led, self.state, now=time.time())
        self.assertEqual(len(drafts), 1)
        self.assertIn("滞留 blocked", drafts[0]["title"])
        self.assertEqual(intrinsic.LAST_FILTERED, [])

    def test_seen_file_survives_bad_json(self) -> None:
        (self.state / intrinsic.SEEN_FILE_NAME).write_text("{not json", encoding="utf-8")
        self.add_req("REQ-A", "blocked", _ago(72 * 3600))
        self.assertEqual(len(intrinsic.build_intrinsic_drafts(self.led, self.state)), 1)


if __name__ == "__main__":
    unittest.main()
