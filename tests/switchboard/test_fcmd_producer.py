"""Fleet Command producer (fpr_check mirrors the Rust reader rules in Python; it is not the reader): Floor sessions JSON -> snapshot JSON (fixtures only; the Rust reader is not compiled here)."""
import importlib.util
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

fpr_ROOT = Path(__file__).resolve().parents[2]
fpr_TOOL = fpr_ROOT / "tools" / "fleetcmd_snapshot.py"
fpr_FIX = fpr_ROOT / "tests" / "fixtures" / "fleetcmd" / "floor-sessions.json"
fpr_NOW = 2000
fpr_spec = importlib.util.spec_from_file_location("fpr_fleetcmd_snapshot", fpr_TOOL)
fpr_mod = importlib.util.module_from_spec(fpr_spec)
fpr_spec.loader.exec_module(fpr_mod)

fpr_BEATS, fpr_ACTS, fpr_SEVS = ("fresh", "stale", "gone"), ("busy", "idle", "blocked"), ("ok", "silent", "dead")


def fpr_nat(v):
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def fpr_check(snap):
    """The Rust state_from_json rules, per module; returns None or raises AssertionError."""
    assert list(snap) == list(fpr_mod.KEYS), "keys"
    life = snap["life"]
    assert isinstance(life["status"], str)
    for k in ("drafts", "held", "ledger", "queue", "workers"):
        assert isinstance(life[k], list)
    assert fpr_nat(life["rev"]) and fpr_nat(life["note"])
    p = snap["progress"]
    assert fpr_nat(p["filled"]) and fpr_nat(p["verified"]) and isinstance(p["blocked"], bool)
    q = snap["queue"]
    for i in q["queue"]:
        assert fpr_nat(i["cid"]) and fpr_nat(i["prio"]) and i["target"] in fpr_mod.REPOS
    assert all(fpr_nat(n) for n in q["seen"])
    d = snap["decisions"]
    for k in ("cos", "caretaker", "worker"):
        assert k in d
    assert isinstance(d["orders"], list)
    lv = snap["liveness"]
    assert lv["pill"] in fpr_SEVS
    for r in lv["rows"]:
        assert fpr_nat(r["id"]) and r["beat"] in fpr_BEATS and r["act"] in fpr_ACTS and isinstance(r["owner"], bool)
    assert isinstance(snap["thread"]["drafts"], list)
    lg = snap["ledger"]
    for e in lg["ledger"]:
        assert fpr_nat(e["id"]) and fpr_nat(e["at"]) and e["repo"] in fpr_mod.REPOS
    assert all(fpr_nat(n) for n in lg["live"])


def fpr_load():
    return json.loads(fpr_FIX.read_text())


class fpr_TestFcmdProducer(unittest.TestCase):
    def test_seven_keys_in_order(self):
        self.assertEqual(list(fpr_mod.build_snapshot(fpr_load(), fpr_NOW)), ["life", "progress", "queue", "decisions", "liveness", "thread", "ledger"])

    def test_values_match_the_mirrored_reader_rules(self):
        fpr_check(fpr_mod.build_snapshot(fpr_load(), fpr_NOW))

    def test_the_check_fails_on_a_missing_key(self):
        snap = fpr_mod.build_snapshot(fpr_load(), fpr_NOW)
        del snap["queue"]["seen"]
        with self.assertRaises((AssertionError, KeyError)):
            fpr_check(snap)

    def test_fresh_stale_and_gone_by_age(self):
        rows = {r["id"]: r for r in fpr_mod.build_snapshot(fpr_load(), fpr_NOW)["liveness"]["rows"]}
        self.assertEqual(rows[1]["beat"], "fresh")   # w-001: age 10
        self.assertEqual(rows[2]["beat"], "stale")   # w-002: age 500

    def test_thresholds_are_exact(self):
        f = fpr_mod
        self.assertEqual(f.beat_of(f.FRESH_SECONDS), "fresh")
        self.assertEqual(f.beat_of(f.FRESH_SECONDS + 1), "stale")
        self.assertEqual(f.beat_of(f.GONE_SECONDS), "stale")
        self.assertEqual(f.beat_of(f.GONE_SECONDS + 1), "gone")
        self.assertEqual(f.beat_of(None), "gone")

    def test_old_heartbeat_busy_is_silent_and_idle_is_dead(self):
        old = {"a": {"state": "running", "busy": True, "last_output_at": 0},
               "b": {"state": "idle", "busy": False, "last_output_at": 0}}
        lv = fpr_mod.build_snapshot(old, 5000)["liveness"]
        self.assertEqual([r["beat"] for r in lv["rows"]], ["gone", "gone"])
        self.assertEqual(fpr_mod.verdict("gone", "busy", False), "silent")
        self.assertEqual(fpr_mod.verdict("gone", "idle", False), "dead")
        self.assertEqual(lv["pill"], "dead")

    def test_queued_lands_in_queue(self):
        q = fpr_mod.build_snapshot(fpr_load(), fpr_NOW)["queue"]
        self.assertEqual(q["queue"], [{"cid": 3, "prio": 1, "target": "acme/data-pipe"}])

    def test_done_lands_in_ledger_and_failed_does_not(self):
        lg = fpr_mod.build_snapshot(fpr_load(), fpr_NOW)["ledger"]
        self.assertEqual(lg["ledger"], [{"at": 950, "id": 4, "repo": "acme/web-app"}])

    def test_malformed_rows_are_skipped_and_counted(self):
        bad = {"a": 5, "b": {"state": "weird"}, "c": {"state": "queued", "repo": "other/x"}, "d": {"state": "queued", "repo": "acme/web-app"}}
        snap, skipped = fpr_mod.build_snapshot_counted(bad, fpr_NOW)
        self.assertEqual(skipped, 3)
        self.assertEqual(len(snap["queue"]["queue"]), 1)

    def test_deterministic(self):
        a = json.dumps(fpr_mod.build_snapshot(fpr_load(), fpr_NOW))
        self.assertEqual(a, json.dumps(fpr_mod.build_snapshot(fpr_load(), fpr_NOW)))

    def test_empty_sessions(self):
        snap = fpr_mod.build_snapshot({"sessions": {}}, fpr_NOW)
        fpr_check(snap)
        self.assertEqual(snap["liveness"], {"pill": "ok", "rows": []})
        self.assertEqual(snap["queue"], {"queue": [], "seen": []})
        self.assertEqual(snap["ledger"], {"ledger": [], "live": []})

    def test_wrong_shape_exits_2(self):
        r = subprocess.run([sys.executable, str(fpr_TOOL), "--floor-json", "-"], input="5", capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)

    def test_unreadable_timestamp_is_skipped_and_counted(self):
        self.assertIsNone(fpr_mod.fcs_epoch(float("nan")))
        for bad in (float("nan"), float("inf"), "not a date"):
            snap, n = fpr_mod.build_snapshot_counted({"a": {"state": "running", "busy": True, "last_output_at": bad}}, fpr_NOW)
            self.assertEqual((n, snap["liveness"]["rows"]), (1, []))
        snap, n = fpr_mod.build_snapshot_counted({"a": {"state": "running", "busy": True}}, fpr_NOW)
        self.assertEqual((n, snap["liveness"]["rows"][0]["beat"]), (0, "gone"))

    def test_naive_timestamp_is_utc_and_list_payload(self):
        self.assertEqual(fpr_mod.fcs_epoch("1970-01-01T00:01:00"), 60)
        snap = fpr_mod.build_snapshot([{"work_id": "z", "state": "queued", "repo": "acme/web-app"}, {"state": "queued", "repo": "acme/api-core"}], fpr_NOW)
        self.assertEqual(len(snap["queue"]["queue"]), 2)

    def test_running_without_busy_is_idle(self):
        r = fpr_mod.build_snapshot({"a": {"state": "running", "last_output_at": fpr_NOW}}, fpr_NOW)["liveness"]["rows"][0]
        self.assertEqual(r["act"], "idle")

    def test_repos_match_the_rust_readers(self):
        """Drift tripwire: the acme/... arms of each Rust reader equal REPOS exactly (the reader itself is not run)."""
        for name in ("dispatchqueue.rs", "completedledger.rs"):
            src = (fpr_ROOT / "crates" / "fleet-command-core" / "src" / name).read_text()
            arms = set(re.findall(r'"(acme/[a-z-]+)" =>', src))
            self.assertEqual(arms, set(fpr_mod.REPOS))

    def test_cli_end_to_end_and_bad_json(self):
        run = lambda args, inp=None: subprocess.run([sys.executable, str(fpr_TOOL)] + args, input=inp, capture_output=True, text=True)
        r = run(["--floor-json", str(fpr_FIX), "--now", str(fpr_NOW)])
        self.assertEqual(r.returncode, 0)
        fpr_check(json.loads(r.stdout))
        self.assertIn("skipped: 0", r.stderr)
        self.assertEqual(r.stdout, run(["--floor-json", "-", "--now", str(fpr_NOW)], fpr_FIX.read_text()).stdout)
        self.assertEqual(run(["--floor-json", "-"], "not json").returncode, 2)


if __name__ == "__main__":
    unittest.main()
