"""SQLite state store for the cloud switchboard: versioned key/value rows and per-namespace append logs.

Reused: nothing. The file-based helpers (core/safe_io atomic_write, reminders_store lock) guard whole files, not rows.
New: SqliteStateStore (get/put/delete with optimistic versions; append/read_from logs) and VersionConflict.
Stdlib only; JSON values only; no I/O at import time; WAL mode; one connection guarded by a lock.
"""
import json
import logging
import sqlite3
import threading


_LOG = logging.getLogger(__name__)


class VersionConflict(Exception):
    """The stored version differs from expected_version."""


def _dump(value):
    try:
        return json.dumps(value, allow_nan=False, sort_keys=True)
    except (TypeError, ValueError) as exc:
        raise TypeError("value is not JSON-serialisable") from exc


class SqliteStateStore:
    def __init__(self, path):
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA busy_timeout=5000")
            self._db.execute("CREATE TABLE IF NOT EXISTS kv (ns TEXT NOT NULL, k TEXT NOT NULL,"
                             " v TEXT NOT NULL, ver INTEGER NOT NULL, dead INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (ns, k))")
            self._db.execute("CREATE TABLE IF NOT EXISTS log (ns TEXT NOT NULL, seq INTEGER NOT NULL,"
                             " rec TEXT NOT NULL, PRIMARY KEY (ns, seq))")

    def _rollback(self):
        try:
            self._db.execute("ROLLBACK")
        except sqlite3.Error as exc:
            _LOG.warning("state store ROLLBACK failed: %s", type(exc).__name__)

    def _txn(self, fn):
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                result = fn()
                self._db.execute("COMMIT")
                return result
            except BaseException:
                self._rollback()
                raise

    def get(self, ns, key):
        with self._lock:
            row = self._db.execute("SELECT v, ver FROM kv WHERE ns=? AND k=? AND dead=0", (ns, key)).fetchone()
        return None if row is None else (json.loads(row[0]), row[1])

    def put(self, ns, key, value, expected_version=None):
        text = _dump(value)

        def work():
            row = self._db.execute("SELECT ver FROM kv WHERE ns=? AND k=?", (ns, key)).fetchone()
            current = 0 if row is None else row[0]
            dead = self._db.execute("SELECT dead FROM kv WHERE ns=? AND k=?", (ns, key)).fetchone()
            visible = 0 if dead is not None and dead[0] else current
            if expected_version is not None and expected_version != visible:
                raise VersionConflict("version conflict")
            self._db.execute("INSERT OR REPLACE INTO kv (ns, k, v, ver, dead) VALUES (?,?,?,?,0)",
                             (ns, key, text, current + 1))
            return current + 1
        return self._txn(work)

    def delete(self, ns, key):
        # a tombstone keeps the version counter, so a stale expected_version never matches a recreated key
        self._txn(lambda: self._db.execute(
            "UPDATE kv SET v='null', ver=ver+1, dead=1 WHERE ns=? AND k=? AND dead=0", (ns, key)))

    def append(self, ns, record):
        text = _dump(record)

        def work():
            row = self._db.execute("SELECT MAX(seq) FROM log WHERE ns=?", (ns,)).fetchone()
            seq = (row[0] or 0) + 1
            self._db.execute("INSERT INTO log (ns, seq, rec) VALUES (?,?,?)", (ns, seq, text))
            return seq
        return self._txn(work)

    def read_from(self, ns, seq, limit):
        with self._lock:
            rows = self._db.execute("SELECT seq, rec FROM log WHERE ns=? AND seq>=? ORDER BY seq LIMIT ?",
                                    (ns, seq, limit)).fetchall()
        return [(s, json.loads(r)) for s, r in rows]

    def close(self):
        with self._lock:
            self._db.close()
