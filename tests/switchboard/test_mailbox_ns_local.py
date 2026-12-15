"""Per-user mailbox namespaces on the LOCAL switchboard paths: send, report, pending and decisions refuse or hide another user's names."""
import json
import os
from unittest import mock

from support.core import Base
from support.herdr_world import World
from support.loader import captured, sb
from support.wire_fakes import FAKE_HERDR, FAKE_OPENCODE


class mbxl_TestLocalNamespace(Base):
    def setUp(self):
        super().setUp()
        self.world = World(self, agents=("cos", "coder"))
        self.write_config({"opencode": FAKE_OPENCODE, "herdr": FAKE_HERDR})
        patch = mock.patch.dict(os.environ, {"CW_USER_NAMESPACE": "bob"})
        patch.start()
        self.addCleanup(patch.stop)

    def run_verb(self, *argv):
        with captured() as (out, err):
            code = sb.main(list(argv), runner=self.world.route, now=self.world.clock.now,
                           wait=lambda sock, seconds: False, socket_call=self.world.herdr.socket)
        return code, out.getvalue(), err.getvalue()

    def send(self, name):
        return self.run_verb("send", "--from", "coder", name, "merge", "captain", "notice")

    def test_send_cross_namespace_refused_named_error(self):
        code, _, err = self.send("alice:cos")
        self.assertEqual(code, sb.EXIT_USAGE)
        self.assertIn("CrossNamespaceRefused", err)
        self.assertIn("cross-namespace recipient refused: alice:cos is not in namespace bob", err)

    def test_bob_cos_notice_never_reaches_alice_cos(self):
        code, _, _ = self.send("alice:cos")
        self.assertNotEqual(code, 0)
        self.assertEqual(self.world.admissions("cos"), [])
        self.assertEqual(sb.held_rows(self.world.state, None), [])

    def test_refused_send_writes_no_state(self):
        self.send("alice:cos")
        self.assertEqual(sb.held_rows(self.world.state, None), [])

    def test_report_cross_namespace_refused(self):
        code, _, err = self.run_verb("report", "--from", "alice:coder", "done", "finished")
        self.assertEqual(code, sb.EXIT_USAGE)
        self.assertIn("cross-namespace recipient refused", err)

    def test_pending_cross_namespace_refused(self):
        code, _, err = self.run_verb("pending", "alice:cos")
        self.assertEqual(code, sb.EXIT_USAGE)
        self.assertIn("CrossNamespaceRefused", err)

    def test_pending_own_namespace_name_accepted(self):
        code, out, err = self.run_verb("pending", "bob:cos")
        self.assertNotIn("refused", err)
        self.assertNotEqual(code, sb.EXIT_USAGE)

    def test_pending_and_decisions_filtered_to_caller(self):
        env = {"CW_USER_NAMESPACE": "bob"}
        names = ["cos", "bob:cos", "alice:cos", "alice:coder"]
        self.assertEqual([n for n in names if sb._visible_to_caller(n, env)], ["cos", "bob:cos"])

    def test_decisions_listing_hides_other_users_agents(self):
        report = {"stale": False, "message": "", "decisions": [
            {"id": "d1", "agent": "alice:cos", "title": "x", "tier": "human"},
            {"id": "d2", "agent": "coder", "title": "y", "tier": "human"}]}
        with mock.patch.object(sb, "decisions_listing", return_value=report):
            code, out, err = self.run_verb("decisions", "--json")
        ids = [d["id"] for d in json.loads(out)["decisions"]]
        self.assertEqual(ids, ["d2"])

    def test_single_user_install_unchanged(self):
        env = {}
        self.assertEqual(sb.recipient_for_caller("platform", env | {"CW_USER_NAMESPACE": "alice"}), "platform")
        self.assertEqual(sb.recipient_for_caller("platform", {"CW_USER_NAMESPACE": "bob"}), "platform")
        code, _, err = self.send("coder")
        self.assertNotIn("namespace", err)

    def test_bare_name_returned_unchanged(self):
        self.assertEqual(sb.recipient_for_caller("cos", {"CW_USER_NAMESPACE": "bob"}), "cos")

    def test_same_namespace_scoped_name_accepted(self):
        self.assertEqual(sb.recipient_for_caller("bob:cos", {"CW_USER_NAMESPACE": "bob"}), "cos")

    def test_other_namespace_raises(self):
        with self.assertRaises(sb.CrossNamespaceRefused) as ctx:
            sb.recipient_for_caller("alice:cos", {"CW_USER_NAMESPACE": "bob"})
        self.assertEqual(str(ctx.exception), "cross-namespace recipient refused: alice:cos is not in namespace bob")

    def test_invalid_namespace_env_errors_not_falls_back(self):
        ns = sb._mailbox_ns()
        for name in ("cos", "alice:cos"):
            with self.assertRaises(ns.NamespaceError):
                sb.recipient_for_caller(name, {"CW_USER_NAMESPACE": "Bad Name!"})

    def test_invalid_namespace_env_verb_exits_usage(self):
        with mock.patch.dict(os.environ, {"CW_USER_NAMESPACE": "bad:ns"}):
            code, _, err = self.send("coder")
        self.assertEqual(code, sb.EXIT_USAGE)
        self.assertIn("NamespaceError", err)

    def test_non_string_name_raises_type_error(self):
        for bad in (None, 3, ["a"]):
            with self.assertRaises(TypeError):
                sb.recipient_for_caller(bad, {"CW_USER_NAMESPACE": "bob"})
            with self.assertRaises(TypeError):
                sb._visible_to_caller(bad, {"CW_USER_NAMESPACE": "bob"})
