import sqlite3
import unittest

from molt.memory_links import lineage, record_link


class MemoryLinksTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")

    def tearDown(self):
        self.conn.close()

    def test_lineage_upstream_and_downstream(self):
        record_link(self.conn, "a", "b", "derived_from")
        record_link(self.conn, "b", "c", "caused_by")
        edges = lineage(self.conn, "b")
        self.assertEqual({e["direction"] for e in edges}, {"in", "out"})
        self.assertEqual({e["peer_id"] for e in edges}, {"a", "c"})
        self.assertEqual(len(edges), 2)

    def test_duplicate_link_idempotent(self):
        record_link(self.conn, "a", "b", "rel")
        record_link(self.conn, "a", "b", "rel")
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM knowledge_links").fetchone()[0], 1
        )

    def test_unknown_id_empty(self):
        record_link(self.conn, "a", "b", "rel")
        self.assertEqual(lineage(self.conn, "missing"), [])


if __name__ == "__main__":
    unittest.main()
