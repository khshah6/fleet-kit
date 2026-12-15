"""Cloud relay: per-user mailbox namespacing of pending calls and results (alice and bob)."""
import sys
import threading
import unittest
from pathlib import Path

mbxr_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(mbxr_REPO / "bin"))
import cloud_relay as mbxr_cr  # noqa: E402

mbxr_PR = "acme-org/widget-service#2"


def mbxr_agents(**ns):
    out = {}
    for name, space in ns.items():
        rec = {"repo": "acme-org/widget-service", "issue": 2}
        if space:
            rec["namespace"] = space
        out[name] = rec
    return out


def mbxr_body(call_id="c1"):
    return {"command": "report", "call_id": call_id, "pr": mbxr_PR}


class TestMailboxNsRelay(unittest.TestCase):
    def mk(self, agents, legacy=None, wait=0.05):
        return mbxr_cr.Relay(lambda: agents, wait=wait, legacy_namespace=legacy)

    def queue(self, relay, pod, call_id="c1"):
        t = threading.Thread(target=relay.submit, args=(pod, mbxr_body(call_id)))
        t.start()
        t.join()
        return [e for e in relay.list_pending() if e["pod"] == pod][-1]["id"]

    def test_namespace_comes_from_the_record(self):
        r = self.mk(mbxr_agents(a="alice", b="bob"))
        self.assertEqual((r.namespace_of("a"), r.namespace_of("b")), ("alice", "bob"))

    def test_missing_namespace_is_the_legacy_one(self):
        r = self.mk(mbxr_agents(a=None), legacy="alice")
        self.assertEqual(r.namespace_of("a"), "alice")

    def test_missing_namespace_without_legacy_is_none(self):
        self.assertIsNone(self.mk(mbxr_agents(a=None)).namespace_of("a"))

    def test_malformed_namespace_is_refused_403(self):
        r = self.mk({"a": {"repo": "x/y", "namespace": "A:b"}})
        with self.assertRaises(mbxr_cr.Refusal) as cm:
            r.namespace_of("a")
        self.assertEqual(cm.exception.status, 403)

    def test_entry_carries_the_pod_namespace(self):
        r = self.mk(mbxr_agents(a="alice"))
        self.queue(r, "a")
        self.assertEqual(list(r.pending.values())[0].namespace, "alice")

    def test_bob_cannot_poll_alice_pending(self):
        r = self.mk(mbxr_agents(a="alice", b="bob"))
        self.queue(r, "a")
        self.assertEqual(r.list_pending("bob", "d"), [])
        self.assertEqual(len(r.list_pending("alice", "d")), 1)

    def test_bob_cannot_read_alice_relay_result(self):
        r = self.mk(mbxr_agents(a="alice", b="bob"))
        eid = self.queue(r, "a")
        with self.assertRaises(mbxr_cr.Refusal) as cm:
            r.result(eid, {"status": 200}, "bob", "bobd")
        self.assertEqual((cm.exception.status, cm.exception.reason), (403, "cross-namespace recipient"))
        self.assertIn(eid, r.pending)   # untouched, not answered

    def test_refusal_is_logged(self):
        r = self.mk(mbxr_agents(a="alice"))
        eid = self.queue(r, "a")
        with self.assertLogs("cloud_relay", "WARNING"):
            with self.assertRaises(mbxr_cr.Refusal):
                r.result(eid, {"status": 200}, "bob", "bobd")

    def test_same_namespace_relay_unchanged(self):
        r = self.mk(mbxr_agents(a="alice"), wait=2)
        out = []
        t = threading.Thread(target=lambda: out.append(r.submit("a", mbxr_body())))
        t.start()
        for _ in range(200):
            if r.list_pending("alice", "d"):
                break
            threading.Event().wait(0.01)
        eid = r.list_pending("alice", "d")[0]["id"]
        r.result(eid, {"status": 200}, "alice", "d")
        t.join()
        self.assertEqual(out[0][0], 200)

    def test_pod_cannot_join_another_namespace_entry(self):
        agents = mbxr_agents(a="alice", b="bob")
        r = self.mk(agents)
        self.queue(r, "a")
        entry = r.pending[next(iter(r.pending))]
        self.assertFalse(r.owns(entry, "bob", "b"))
        self.assertTrue(r.owns(entry, "alice", "a"))

    def test_submit_refuses_a_join_across_namespaces(self):
        agents = mbxr_agents(a="alice")
        r = self.mk(agents)
        self.queue(r, "a")
        agents["a"]["namespace"] = "bob"   # the record moved namespace under a queued call
        with self.assertRaises(mbxr_cr.Refusal) as cm:
            r.submit("a", mbxr_body())
        self.assertEqual((cm.exception.status, cm.exception.reason), (403, "cross-namespace recipient"))

    def test_refused_result_keeps_queue_order(self):
        r = self.mk(mbxr_agents(a="alice"))
        first = self.queue(r, "a", "c1")
        self.queue(r, "a", "c2")
        with self.assertRaises(mbxr_cr.Refusal):
            r.result(first, {"status": 200}, "bob", "bobd")
        self.assertEqual(list(r.pending)[0], first)

    def test_unnamespaced_principal_owns_only_its_own(self):
        r = self.mk(mbxr_agents(a=None, b=None))
        self.queue(r, "a")
        entry = next(iter(r.pending.values()))
        self.assertTrue(r.owns(entry, None, "a"))
        self.assertFalse(r.owns(entry, None, "b"))

    def test_unscoped_daemon_does_not_see_namespaced_calls(self):
        r = self.mk(mbxr_agents(a="alice"))
        self.queue(r, "a")
        self.assertEqual(r.list_pending(None, "d"), [])

    def test_result_for_unknown_id_is_still_404(self):
        r = self.mk(mbxr_agents(a="alice"))
        with self.assertRaises(mbxr_cr.Refusal) as cm:
            r.result("0" * 32, {"status": 200}, "alice", "d")
        self.assertEqual(cm.exception.status, 404)


if __name__ == "__main__":
    unittest.main()
