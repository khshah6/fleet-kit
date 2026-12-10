"""The cloud switchboard server: auth, routing, generic errors and the SSE stream."""
import json
import os
import threading
import unittest
import urllib.error
import urllib.request

from fleetkit.switchboard import remote_server as cbv_rs

cbv_TOKEN = "tok-server-456"


class cbv_Store:
    def __init__(self, records):
        self.records = records

    def append(self, ns, record):
        self.records.append(record)
        return len(self.records)

    def read_from(self, ns, seq, limit):
        return [(i + 1, r) for i, r in enumerate(self.records) if i + 1 >= seq][:limit]


def cbv_auth(headers):
    return "alice" if headers.get("Authorization") == "Bearer " + cbv_TOKEN else None


class CbvServer(unittest.TestCase):
    def setUp(self):
        self.calls = []

        def echo(principal, body):
            self.calls.append((principal, body))
            return {"got": body}

        def boom(principal, body):
            raise RuntimeError("secret-detail")

        handlers = {"echo": echo, "boom": boom}
        self.srv = cbv_rs.make_server("127.0.0.1", 0, handlers, cbv_auth, cbv_Store([{"n": 1}, {"n": 2}, {"n": 3}]))
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)

    def _stop(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.thread.join(5)

    def _req(self, path, data=None, token=cbv_TOKEN):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), data=data)
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8")

    def test_port_is_exposed(self):
        self.assertGreater(self.port, 0)

    def test_healthz_needs_no_auth(self):
        self.assertEqual(self._req("/healthz", token=None)[0], 200)

    def test_call_returns_the_result(self):
        status, body = self._req("/v1/call/echo", b'{"a": 1}')
        self.assertEqual((status, json.loads(body)), (200, {"got": {"a": 1}}))
        self.assertEqual(self.calls, [("alice", {"a": 1})])

    def test_bad_or_missing_token_is_401_and_handler_not_called(self):
        for token in (None, "wrong"):
            self.assertEqual(self._req("/v1/call/echo", b"{}", token=token)[0], 401)
        self.assertEqual(self._req("/v1/events", token="wrong")[0], 401)
        self.assertEqual(self.calls, [])

    def test_unknown_op_is_404(self):
        self.assertEqual(self._req("/v1/call/nope", b"{}")[0], 404)

    def test_invalid_json_is_400(self):
        self.assertEqual(self._req("/v1/call/echo", b"{not json")[0], 400)
        self.assertEqual(self.calls, [])

    def test_raising_handler_is_a_generic_500(self):
        status, body = self._req("/v1/call/boom", b"{}")
        self.assertEqual(status, 500)
        self.assertNotIn("secret-detail", body)
        self.assertNotIn("Traceback", body)

    def test_ping_and_malformed_since(self):
        self.assertEqual(cbv_rs._ping("alice", {}), {"pong": True})
        for bad in ("abc", "-5"):
            status, body = self._req("/v1/events?since=" + bad)
            self.assertEqual(status, 200)
            self.assertEqual(body.count("id: "), 3)
            self.assertTrue(body.startswith("id: 1\n"))

    def test_main_refuses_to_start_without_or_with_bad_tokens(self):
        old = os.environ.pop("FLEET_SWITCHBOARD_TOKENS", None)
        try:
            self.assertEqual(cbv_rs.main(["--db", os.devnull]), 2)
            os.environ["FLEET_SWITCHBOARD_TOKENS"] = "me:nothex"
            self.assertEqual(cbv_rs.main(["--db", os.devnull]), 2)
            os.environ.pop("FLEET_SWITCHBOARD_TOKENS")
        finally:
            if old is not None:
                os.environ["FLEET_SWITCHBOARD_TOKENS"] = old

    def test_a_failing_authenticator_is_a_500_and_a_failing_store_is_not_a_clean_stream(self):
        def broken(headers):
            raise RuntimeError("store down")

        class Failing:
            def read_from(self, ns, seq, limit):
                raise OSError("disk")

        for auth, store, path in ((broken, cbv_Store([]), "/v1/call/x"), (cbv_auth, Failing(), "/v1/events")):
            srv = cbv_rs.make_server("127.0.0.1", 0, {"x": lambda p, b: {}}, auth, store)
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                req = urllib.request.Request("http://127.0.0.1:%d%s" % (srv.server_address[1], path),
                                             data=b"{}" if "call" in path else None,
                                             headers={"Authorization": "Bearer " + cbv_TOKEN})
                try:
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        status, body = resp.status, resp.read().decode()
                except urllib.error.HTTPError as exc:
                    status, body = exc.code, exc.read().decode()
            finally:
                srv.shutdown()
                srv.server_close()
                th.join(5)
            if "call" in path:
                self.assertEqual(status, 500)
            else:
                self.assertEqual(body, "")

    def _events(self, since):
        status, body = self._req("/v1/events?since=%d" % since)
        self.assertEqual(status, 200)
        pairs = []
        for block in body.strip().split("\n\n"):
            lines = block.split("\n")
            pairs.append((int(lines[0][3:]), json.loads(lines[1][5:])))
        return pairs

    def test_events_stream_and_respect_since(self):
        self.assertEqual([s for s, _ in self._events(0)], [1, 2, 3])
        self.assertEqual(self._events(3), [(3, {"n": 3})])


if __name__ == "__main__":
    unittest.main()
