"""Per-user mailbox namespaces on the local wake, notice, rider and held-send state paths."""
import os
import tempfile
from types import SimpleNamespace
from unittest import mock

from support.core import Base
from support.loader import captured, sb


class mbxw_TestWakeNamespace(Base):
    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ, {"CW_USER_NAMESPACE": "bob"})
        patch.start()
        self.addCleanup(patch.stop)
        self.dir = tempfile.mkdtemp()

    def test_state_helper_refusal_raises_not_returns_none(self):
        with self.assertRaises(sb.CrossNamespaceRefused):
            sb.record_last_send(self.dir, "coder", "alice:cos", 1)
        with self.assertRaises(sb.CrossNamespaceRefused):
            sb.record_last_report(self.dir, "alice:coder", "done", 1)

    def test_non_string_name_raises(self):
        for fn in (lambda: sb.record_last_send(self.dir, "coder", None, 1),
                   lambda: sb.hold_send(self.dir, 5, "coder", "t", None, None, 1, "x"),
                   lambda: sb.release_held_sends(self.dir, None, [])):
            with self.assertRaises(TypeError):
                fn()

    def test_invalid_namespace_raises(self):
        with mock.patch.dict(os.environ, {"CW_USER_NAMESPACE": "bad name!"}):
            with self.assertRaises(sb._mailbox_ns().NamespaceError):
                sb.hold_send(self.dir, "cos", "coder", "t", None, None, 1, "x")

    def test_held_send_state_not_shared_across_namespaces(self):
        with self.assertRaises(sb.CrossNamespaceRefused):
            sb.hold_send(self.dir, "alice:cos", "coder", "hi", None, None, 1, "x")
        self.assertEqual(sb.held_rows(self.dir), [])
        key, _ = sb.hold_send(self.dir, "bob:cos", "coder", "hi", None, None, 1, "x")
        self.assertEqual([r for _, r in sb.held_rows(self.dir)][0]["key"], key)
        with self.assertRaises(sb.CrossNamespaceRefused):
            sb.release_held_sends(self.dir, "alice:cos", [key])
        self.assertEqual(len(sb.held_rows(self.dir)), 1)
        sb.release_held_sends(self.dir, "bob:cos", [key])
        self.assertEqual(sb.held_rows(self.dir), [])

    def test_own_scoped_name_keys_bare(self):
        sb.hold_send(self.dir, "bob:cos", "coder", "hi", None, None, 1, "x")
        self.assertEqual([r for r, _ in sb.held_rows(self.dir)], ["cos"])

    def test_note_held_send_refuses_foreign(self):
        with self.assertRaises(sb.CrossNamespaceRefused):
            sb.note_held_send(self.dir, "alice:cos", "coder", 1, None)

    def test_bare_names_unchanged(self):
        self.assertTrue(sb.record_last_send(self.dir, "coder", "cos", 1))
        self.assertTrue(sb.record_last_report(self.dir, "coder", "done", 2))
        key, _ = sb.hold_send(self.dir, "cos", "coder", "hi", None, None, 1, "x")
        self.assertEqual([r for r, _ in sb.held_rows(self.dir)], ["cos"])
        self.assertIn("send_to", sb._read_small(self.dir, sb.LAST_REPORT_FILE)["coder"])
        self.assertIn("cos", sb._read_small(self.dir, sb.LAST_REPORT_FILE)["coder"]["send_to"])
        sb.release_held_sends(self.dir, "cos", [key])
        self.assertEqual(sb.held_rows(self.dir), [])

    def test_last_send_scoped_own_namespace(self):
        self.assertTrue(sb.record_last_send(self.dir, "bob:coder", "bob:cos", 1))
        self.assertIn("coder", sb._read_small(self.dir, sb.LAST_REPORT_FILE))

    def test_rider_refused_and_filtered(self):
        fact = SimpleNamespace(key="k", recipient="alice:cos", created=1, summary="s", issue=None, sender="coder", repo=None)
        engine = SimpleNamespace(sources=[], audit=None, actor="a")
        with mock.patch.object(sb, "_report_rider_source", return_value=lambda: [fact, SimpleNamespace(key="j", recipient="cos")]):
            with captured() as (out, err):
                got = sb.report_rider_facts(engine)
        self.assertEqual([f.key for f in got], ["j"])
        self.assertIn("another namespace", err.getvalue())
        with mock.patch.object(sb, "_report_rider_source", return_value=object()):
            with self.assertRaises(sb.CrossNamespaceRefused):
                sb.record_report_rider(engine, fact)

    def _tick_engine(self, audit):
        cfg = {"undelivered_wake_minutes": 1, "undelivered_wake_tell_minutes": 1, "undelivered_wake_per_pass": 1}
        return SimpleNamespace(state_dir=self.dir, light=False, config=cfg, now=lambda: 1000, audit=audit, actor="sb")

    def _discovery(self, *names):
        agents = {n: SimpleNamespace(status="idle", fleet={}, conflict=None, problem=None, session_id="s") for n in names}
        return SimpleNamespace(agents=agents)

    def test_tick_skip_is_logged_audited_and_counted(self):
        events = []
        audit = SimpleNamespace(append=lambda *a: events.append(a))
        with captured() as (out, err):
            done = sb.undelivered_wake_tick(self._tick_engine(audit), self._discovery("alice:cos", "coder"))
        self.assertEqual(done, [("alice:cos", "skip-namespace")])
        self.assertIn("alice:cos", err.getvalue())
        self.assertEqual(events[0][1], "undelivered.skip_namespace")

    def test_tick_non_string_name_raises(self):
        with self.assertRaises(TypeError):
            sb.undelivered_wake_tick(self._tick_engine(None), self._discovery(5))

    def test_tick_invalid_namespace_raises(self):
        with mock.patch.dict(os.environ, {"CW_USER_NAMESPACE": "bad name!"}):
            with self.assertRaises(sb._mailbox_ns().NamespaceError):
                sb.undelivered_wake_tick(self._tick_engine(None), self._discovery("coder"))

    def test_tick_same_namespace_not_skipped(self):
        looked = []
        with mock.patch.object(sb, "queued_wakes", side_effect=lambda e, seen, now, fresh=False: looked.append(seen) or {}):
            with captured():
                done = sb.undelivered_wake_tick(self._tick_engine(None), self._discovery("bob:cos", "coder", "alice:cos"))
        self.assertEqual(len(looked), 2)   # the two agents of the caller are read; alice's is not
        self.assertEqual([d[0] for d in done], ["alice:cos"])

    def test_wake_delivery_same_namespace_only(self):
        looked = []
        with mock.patch.object(sb, "queued_wakes", side_effect=lambda e, seen, now, fresh=False: looked.append(seen.session_id) or {}):
            with captured():
                done = sb.undelivered_wake_tick(self._tick_engine(None), self._discovery("alice:coder", "bob:coder"))
        self.assertEqual(looked, ["s"])   # only bob:coder reaches the wake read
        self.assertEqual(done, [("alice:coder", "skip-namespace")])

    def test_bob_notice_never_reaches_alice_cos(self):
        with self.assertRaises(sb.CrossNamespaceRefused):
            sb.hold_send(self.dir, "alice:cos", "bob:merge-captain", "notice", None, None, 1, "x")
        self.assertEqual(sb.held_rows(self.dir), [])
