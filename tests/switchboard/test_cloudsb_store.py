"""Tests of the cloud switchboard SQLite state store (temp dirs only)."""
import tempfile
import threading
import unittest
from pathlib import Path

from fleetkit.switchboard.state_store import SqliteStateStore, VersionConflict


class CbsStateStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "s.db"
        self.s = SqliteStateStore(self.path)
        self.addCleanup(self.s.close)

    def test_put_get_versions(self):
        self.assertIsNone(self.s.get("n", "k"))
        self.assertEqual([self.s.put("n", "k", {"a": i}) for i in range(3)], [1, 2, 3])
        self.assertEqual(self.s.get("n", "k"), ({"a": 2}, 3))

    def test_wrong_version_conflicts_and_keeps_value(self):
        self.s.put("n", "k", 1)
        with self.assertRaises(VersionConflict):
            self.s.put("n", "k", 2, expected_version=5)
        self.assertEqual(self.s.get("n", "k"), (1, 1))
        self.assertEqual(self.s.put("n", "k", 3, expected_version=1), 2)

    def test_create_only(self):
        self.assertEqual(self.s.put("n", "k", 1, expected_version=0), 1)
        with self.assertRaises(VersionConflict):
            self.s.put("n", "k", 2, expected_version=0)

    def test_delete(self):
        self.s.put("n", "k", 1)
        self.s.delete("n", "k")
        self.assertIsNone(self.s.get("n", "k"))
        self.s.delete("n", "k")

    def test_stale_version_conflicts_after_delete_and_recreate(self):
        self.s.put("n", "k", 1)
        self.s.delete("n", "k")
        self.assertEqual(self.s.put("n", "k", 2, expected_version=0), 3)
        with self.assertRaises(VersionConflict):
            self.s.put("n", "k", 9, expected_version=1)
        self.assertEqual(self.s.get("n", "k"), (2, 3))

    def test_append_and_read_from(self):
        self.assertEqual([self.s.append("a", {"i": i}) for i in range(3)], [1, 2, 3])
        self.assertEqual(self.s.append("b", "x"), 1)
        self.assertEqual(self.s.read_from("a", 2, 10), [(2, {"i": 1}), (3, {"i": 2})])
        self.assertEqual(self.s.read_from("a", 1, 1), [(1, {"i": 0})])

    def test_namespace_isolation(self):
        self.s.put("a", "k", 1)
        self.assertIsNone(self.s.get("b", "k"))
        self.s.append("a", 1)
        self.assertEqual(self.s.read_from("b", 0, 10), [])

    def test_non_json_raises_before_writing(self):
        with self.assertRaises(TypeError):
            self.s.put("n", "k", {"x": object()})
        with self.assertRaises(TypeError):
            self.s.append("n", {1, 2})
        self.assertIsNone(self.s.get("n", "k"))
        self.assertEqual(self.s.read_from("n", 0, 10), [])

    def test_durable_across_stores(self):
        self.s.put("n", "k", [1])
        self.s.append("n", "r")
        other = SqliteStateStore(self.path)
        self.addCleanup(other.close)
        self.assertEqual(other.get("n", "k"), ([1], 1))
        self.assertEqual(other.read_from("n", 1, 5), [(1, "r")])

    def test_threads_get_unique_contiguous_seqs(self):
        got = []

        def work():
            for _ in range(25):
                got.append(self.s.append("n", 1))
        ts = [threading.Thread(target=work) for _ in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sorted(got), list(range(1, 101)))

    def _failing_insert(self, call):
        real = self.s._db

        class Proxy:
            def execute(self, sql, *a):
                if sql.startswith("INSERT"):
                    raise RuntimeError("boom")
                return real.execute(sql, *a)
        self.s._db = Proxy()
        try:
            with self.assertRaises(RuntimeError):
                call()
        finally:
            self.s._db = real
        self.assertFalse(real.in_transaction)

    def test_put_rolls_back_and_reraises(self):
        self._failing_insert(lambda: self.s.put("n", "k", 1))
        self.assertIsNone(self.s.get("n", "k"))

    def test_append_rolls_back_and_reraises(self):
        self._failing_insert(lambda: self.s.append("n", 1))
        self.assertEqual(self.s.append("n", 1), 1)

    def test_rollback_failure_does_not_mask_original(self):
        real = self.s._db

        class Proxy:
            in_transaction = False

            def execute(self, sql, *a):
                if sql == "ROLLBACK":
                    raise __import__("sqlite3").OperationalError("no txn")
                if sql.startswith("INSERT"):
                    raise RuntimeError("boom")
                return real.execute(sql, *a)
        self.s._db = Proxy()
        try:
            with self.assertRaisesRegex(RuntimeError, "boom"), self.assertLogs(
                    "fleetkit.switchboard.state_store", "WARNING"):
                self.s.append("n", 1)
        finally:
            self.s._db = real
            real.execute("ROLLBACK")
