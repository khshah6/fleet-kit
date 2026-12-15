"""Cloud switchboard: per-user mailbox namespacing in cloud_channel.handle and cloud_hub.Inbox."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

mbxc_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(mbxc_REPO / "bin"))
import cloud_channel as mbxc_cc  # noqa: E402
import cloud_hub as mbxc_hub  # noqa: E402

mbxc_spec = importlib.util.spec_from_file_location("mbxc_core_ns", mbxc_REPO / "fleetkit" / "core" / "mailbox_ns.py")
mbxc_core = importlib.util.module_from_spec(mbxc_spec)
sys.modules["mbxc_core_ns"] = mbxc_core
mbxc_spec.loader.exec_module(mbxc_core)

mbxc_NS = "agents"


def mbxc_reviewer(token, audience):
    return {"authenticated": True, "audiences": [audience],
            "user": {"username": "system:serviceaccount:%s:%s" % (mbxc_NS, token)}}


def mbxc_rec(ns=None):
    r = {"url": "http://127.0.0.1:1", "session": "ses_example1", "password_file": "/nonexistent"}
    if ns:
        r["namespace"] = ns
    return r


class TestMailboxNsCloud(unittest.TestCase):
    def mk(self, agents, legacy=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Path(tmp.name) / "agents.json"
        p.write_text(json.dumps(agents))
        inbox = mbxc_hub.Inbox(str(p), legacy_namespace=legacy)
        self.posted = []
        inbox._post = lambda parts, session, record, item: self.posted.append((record, item))
        self.lines = []
        return inbox

    def send(self, inbox, sender, recipient, key="k1"):
        body = {"sender": sender, "recipient": recipient, "key": key, "text": "hi"}
        return mbxc_cc.handle({"authorization": "Bearer " + sender, "body": body}, mbxc_reviewer, inbox, self.lines.append, namespace=mbxc_NS)

    def world(self):
        a, b = mbxc_rec("alice"), mbxc_rec("bob")
        a2, b2 = dict(a, session="ses_alice"), dict(b, session="ses_bob")
        return {"alice-orch": a, "bob-orch": b, "alice:cos": a2, "bob:cos": b2}

    def test_bob_cos_notice_never_reaches_alice_cos(self):
        inbox = self.mk(self.world())
        r = self.send(inbox, "bob-orch", "cos")
        self.assertEqual(r["status"], 200)
        self.assertEqual([x[0]["session"] for x in self.posted], ["ses_bob"])

    def test_bob_cannot_reach_alice_bare_legacy_cos(self):
        w = {"bob-orch": mbxc_rec("bob"), "cos": mbxc_rec()}
        inbox = self.mk(w)
        r = self.send(inbox, "bob-orch", "cos")
        self.assertEqual(r["status"], 503)   # resolves to bob:cos, absent; the hub answers 404
        self.assertEqual(self.posted, [])

    def test_cloud_cross_namespace_scoped_refused_403(self):
        inbox = self.mk(self.world())
        r = self.send(inbox, "bob-orch", "alice:cos")
        self.assertEqual((r["status"], r["error"]), (403, "cross-namespace recipient"))
        self.assertEqual(self.posted, [])
        self.assertTrue(any("cross-namespace recipient" in l for l in self.lines))

    def test_scoped_recipient_in_own_namespace_delivers(self):
        inbox = self.mk(self.world())
        self.assertEqual(self.send(inbox, "bob-orch", "bob:cos")["status"], 200)
        self.assertEqual(len(self.posted), 1)

    def test_bare_recipient_resolves_in_sender_namespace(self):
        inbox = self.mk(self.world())
        self.assertEqual(inbox.resolve("alice-orch", "cos"), "alice:cos")
        self.assertEqual(inbox.resolve("bob-orch", "cos"), "bob:cos")

    def test_bare_recipient_unscoped_sender_refused_without_legacy(self):
        inbox = self.mk({"old-orch": mbxc_rec(), "cos": mbxc_rec()})
        r = self.send(inbox, "old-orch", "cos")
        self.assertEqual((r["status"], r["error"]), (403, "unscoped sender and recipient"))
        self.assertEqual(self.posted, [])
        self.assertTrue(self.lines)

    def test_legacy_namespace_sender_reaches_bare_entry_with_warning(self):
        inbox = self.mk({"old-orch": mbxc_rec(), "cos": mbxc_rec()}, legacy="alice")
        with self.assertLogs("cloud_hub", "WARNING") as cm:
            r = self.send(inbox, "old-orch", "cos")
        self.assertEqual(r["status"], 200)
        self.assertEqual(len(self.posted), 1)
        self.assertIn("DEPRECATED", cm.output[0])

    def test_legacy_fallback_not_for_other_namespace_sender(self):
        inbox = self.mk({"bob-orch": mbxc_rec("bob"), "cos": mbxc_rec()}, legacy="alice")
        r = self.send(inbox, "bob-orch", "cos")
        self.assertEqual(self.posted, [])
        self.assertEqual(r["status"], 503)

    def test_dedupe_key_includes_namespace(self):
        inbox = self.mk(self.world())
        self.assertEqual(self.send(inbox, "alice-orch", "cos", "same")["delivered"], True)
        self.assertEqual(self.send(inbox, "alice-orch", "cos", "same").get("duplicate"), True)
        self.assertEqual({k[0] for k in inbox.seen}, {"alice:cos"})
        w = self.world()
        w["bob-orch2"] = mbxc_rec("bob")
        inbox2 = self.mk(w)
        self.send(inbox2, "alice-orch", "cos", "same")
        self.send(inbox2, "bob-orch2", "cos", "same")
        self.assertEqual({k[0] for k in inbox2.seen}, {"alice:cos", "bob:cos"})

    def test_same_namespace_delivery_unchanged(self):
        inbox = self.mk(self.world())
        r = self.send(inbox, "alice-orch", "alice:cos")
        self.assertEqual((r["status"], r["delivered"]), (200, True))

    def test_malformed_recipient_is_400_not_503(self):
        inbox = self.mk(self.world())
        for bad in ("a:b:c", ":cos", "Bad Name", "alice:"):
            self.assertEqual(self.send(inbox, "alice-orch", bad)["status"], 400, bad)

    def test_invalid_namespace_in_record_is_400_not_503(self):
        w = self.world()
        w["alice-orch"]["namespace"] = "Bad Ns!"
        inbox = self.mk(w)
        r = self.send(inbox, "alice-orch", "cos")
        self.assertEqual(r["status"], 400)
        self.assertTrue(r["error"].startswith("invalid namespace"))

    def test_blank_or_non_string_record_namespace_is_refused_not_legacy(self):
        for bad in ("  ", 5):
            w = {"x": dict(mbxc_rec(), namespace=bad), "cos": mbxc_rec()}
            inbox = self.mk(w, legacy="alice")
            with self.assertRaises(mbxc_cc.NamespaceError):
                inbox.sender_namespace("x")

    def test_unknown_agent_still_refused_by_inbox(self):
        inbox = self.mk(self.world())
        self.assertEqual(self.send(inbox, "alice-orch", "ghost")["status"], 503)   # the hub maps Refused to 404

    def test_agents_file_entry_namespace_reader(self):
        inbox = self.mk(self.world(), legacy="carol")
        self.assertEqual(inbox.sender_namespace("bob-orch"), "bob")
        inbox2 = self.mk({"x": mbxc_rec()}, legacy="carol")
        self.assertEqual(inbox2.sender_namespace("x"), "carol")
        self.assertIsNone(self.mk({"x": mbxc_rec()}).sender_namespace("x"))

    def test_no_token_in_audit_lines(self):
        inbox = self.mk(self.world())
        self.send(inbox, "bob-orch", "alice:cos")
        self.assertFalse(any("Bearer" in l for l in self.lines))

    def test_inline_helper_equals_core_helper(self):
        for ns in ("alice", " Bob ", "a_b.c-d", "1x", "", "a:b", "A" * 33, None, "-x"):
            self.assertEqual(self.run_h(mbxc_cc.normalize, ns), self.run_h(mbxc_core.normalize, ns), repr(ns))
        for name, ns in (("cos", "alice"), ("bob:cos", "alice"), ("Bob:cos", "x"), ("cos", ""), (" ", "a"), ("a:", "a"), ("cos", "A b")):
            self.assertEqual(self.run_h(mbxc_cc.scope, name, ns), self.run_h(mbxc_core.scope, name, ns), (name, ns))
        for sc, ns in (("alice:cos", "alice"), ("cos", "alice"), ("bob:cos", "alice"), ("Alice:cos", " alice")):
            self.assertEqual(self.run_h(mbxc_cc.belongs, sc, ns), self.run_h(mbxc_core.belongs, sc, ns), (sc, ns))

    @staticmethod
    def run_h(fn, *a):
        try:
            return fn(*a)
        except ValueError as e:
            return ("err", type(e).__name__.replace("Namespace", "N"), str(e))
