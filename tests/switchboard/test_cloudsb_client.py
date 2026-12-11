"""The cloud switchboard client: bearer + JSON, retry, offline queue, event resume (fake opener and sleep, no sockets)."""
import io
import json
import os
import tempfile
import unittest
import urllib.error

from fleetkit.switchboard import remote_client as cbc_rc

cbc_TOKEN = "tok-secret-123"


class cbc_Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def cbc_http(code):
    return urllib.error.HTTPError("http://x", code, "err", {}, io.BytesIO(b""))


class cbc_Opener:
    def __init__(self, *steps):
        self.steps, self.reqs = list(steps), []

    def __call__(self, req, timeout=None):
        self.reqs.append(req)
        step = self.steps.pop(0)
        if isinstance(step, BaseException):
            raise step
        return cbc_Resp(step if isinstance(step, bytes) else json.dumps(step).encode())


class CbcClient(unittest.TestCase):
    def mk(self, *steps, queue=None):
        self.sleeps = []
        self.op = cbc_Opener(*steps)
        return cbc_rc.RemoteClient("http://h/", cbc_TOKEN, self.op, self.sleeps.append, queue)

    def test_bearer_and_json(self):
        c = self.mk({"ok": 1})
        self.assertEqual(c.call("ping", {"a": 1}), {"ok": 1})
        r = self.op.reqs[0]
        self.assertEqual(r.full_url, "http://h/v1/call/ping")
        self.assertEqual(r.get_header("Authorization"), "Bearer " + cbc_TOKEN)
        self.assertEqual(json.loads(r.data), {"a": 1})

    def test_retries_connection_error(self):
        c = self.mk(urllib.error.URLError("x"), urllib.error.URLError("x"), {"ok": 1})
        self.assertEqual(c.call("p", {}), {"ok": 1})
        self.assertEqual(self.sleeps, [0.5, 1])

    def test_gives_up_after_four(self):
        c = self.mk(*[urllib.error.URLError("x")] * 4)
        with self.assertRaises(cbc_rc.RemoteError):
            c.call("p", {})
        self.assertEqual(len(self.op.reqs), 4)
        self.assertEqual(self.sleeps, [0.5, 1, 2])

    def test_5xx_retried_4xx_not(self):
        c = self.mk(cbc_http(503), {"ok": 1})
        self.assertEqual(c.call("p", {}), {"ok": 1})
        c = self.mk(cbc_http(403), {"ok": 1})
        with self.assertRaises(cbc_rc.RemoteError) as cm:
            c.call("p", {})
        self.assertEqual(cm.exception.status, 403)
        self.assertEqual(len(self.op.reqs), 1)

    def test_token_not_in_error_or_repr(self):
        c = self.mk(cbc_http(401))
        with self.assertRaises(cbc_rc.RemoteError) as cm:
            c.call("p", {})
        self.assertNotIn(cbc_TOKEN, str(cm.exception) + repr(cm.exception) + repr(c))

    def test_offline_queue_order_and_tail(self):
        with tempfile.TemporaryDirectory() as d:
            q = os.path.join(d, "q.jsonl")
            c = self.mk({"ok": 1}, cbc_http(400), queue=q)
            for n in range(3):
                c.enqueue_offline("op%d" % n, {"n": n})
            with self.assertRaises(cbc_rc.RemoteError) as cm:
                c.flush()
            self.assertEqual(cm.exception.status, 400)
            with open(q) as fh:
                left = [json.loads(l)["op"] for l in fh]
            self.assertEqual(left, ["op1", "op2"])
            self.assertEqual(json.loads(self.op.reqs[0].data), {"n": 0})

    def test_queue_needs_a_path_and_appends_during_flush_survive(self):
        c = self.mk()
        with self.assertRaises(cbc_rc.RemoteError):
            c.enqueue_offline("a", {})
        with self.assertRaises(cbc_rc.RemoteError):
            c.flush()
        with tempfile.TemporaryDirectory() as d:
            q = os.path.join(d, "q.jsonl")
            c = self.mk(queue=q)
            c.enqueue_offline("op0", {})
            real = self.op

            def opener(req, timeout=None):
                c.enqueue_offline("late", {})  # appended while the flush runs
                return real(req, timeout)
            c._open = opener
            self.op.steps[:] = [{"ok": 1}]
            self.assertEqual(c.flush(), 1)
            with open(q) as fh:
                self.assertEqual([json.loads(l)["op"] for l in fh], ["late"])

    def test_events_resume_without_duplicates(self):
        s1 = b"id: 1\ndata: {\"a\": 1}\n\nid: 2\ndata: {\"a\": 2}\n\n"
        s2 = b"id: 2\ndata: {\"a\": 2}\n\nid: 3\ndata: {\"a\": 3}\n\n"
        c = self.mk(s1, urllib.error.URLError("x"), s2)
        got = []
        for item in c.events(0):
            got.append(item)
            if item[0] == 3:
                break
        self.assertEqual([s for s, _ in got], [1, 2, 3])
        self.assertTrue(self.op.reqs[0].full_url.endswith("since=0"))

    def test_client_from_env(self):
        self.assertIsNone(cbc_rc.client_from_env({}))
        env = {"FLEET_SWITCHBOARD_URL": "http://h", "FLEET_SWITCHBOARD_TOKEN": "t"}
        self.assertIsNotNone(cbc_rc.client_from_env(env))
        with self.assertRaises(cbc_rc.RemoteError):
            cbc_rc.client_from_env({"FLEET_SWITCHBOARD_URL": "http://h"})

    def test_events_4xx_raises_and_reconnects_are_bounded(self):
        c = self.mk(cbc_http(401))
        with self.assertRaises(cbc_rc.RemoteError) as cm:
            list(c.events(0))
        self.assertEqual(cm.exception.status, 401)
        c = self.mk(*[urllib.error.URLError("x")] * 3)
        with self.assertRaises(cbc_rc.RemoteError):
            list(c.events(0, max_reconnects=2))
        c = self.mk(b"", b"")
        with self.assertRaises(cbc_rc.RemoteError):
            list(c.events(0, max_reconnects=1))


if __name__ == "__main__":
    unittest.main()
