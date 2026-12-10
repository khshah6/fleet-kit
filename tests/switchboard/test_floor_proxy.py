import http.server
import importlib.machinery
import importlib.util
import json
import threading
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def load():
    loader = importlib.machinery.SourceFileLoader("ics_floor", str(REPO / "tools/in-cluster-switchboard-server"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("ics_floor", loader))
    loader.exec_module(mod)
    return mod


class Denied(Exception):
    status = 401


def verify(header, secret):
    if header != "good":
        raise Denied("unauthorized")


class TestFloorProxy(unittest.TestCase):
    def setUp(self):
        seen = self.seen = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers.get("X-Switchboard-Auth"), self.headers.get("Cookie")))
                raw = b"not json" if "broken" in self.path else json.dumps({"sessions": []}).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *a):
                pass

        self.srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.mod = load()
        self.mod.FLOOR_HTTP_URL = "http://127.0.0.1:%d" % self.srv.server_port

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def call(self, method, path, auth="good"):
        return self.mod.floor_proxy(method, path, auth, "svc-secret", verify)

    def test_sessions_forwarded_with_auth_and_repo_only(self):
        code, ans = self.call("GET", "/v1/floor/sessions?repo=acme/api&x=1")
        self.assertEqual((code, ans), (200, {"sessions": []}))
        self.assertEqual(self.seen[0][0], "/v1/floor/sessions?repo=acme%2Fapi")
        self.assertEqual(self.seen[0][1:], ("good", None))

    def test_limit_forwarding_rules(self):
        for q, want in [("limit=200", "?limit=200"), ("limit=1", "?limit=1"), ("repo=a/b&limit=50", "?repo=a%2Fb&limit=50"),
                        ("limit=0", ""), ("limit=201", ""), ("limit=abc", ""), ("limit=", ""),
                        ("limit=10&limit=20", ""), ("limit=-5", ""), ("x=1", "")]:
            self.seen.clear()
            self.call("GET", "/v1/floor/sessions?" + q)
            self.assertEqual(self.seen[0][0], "/v1/floor/sessions" + want, q)

    def test_limit_not_forwarded_on_findings_or_console(self):
        for route in ("findings", "console"):
            self.seen.clear()
            self.call("GET", "/v1/floor/sessions/ses_a/%s?limit=50" % route)
            self.assertEqual(self.seen[0][0], "/v1/floor/sessions/ses_a/" + route)

    def test_incoming_auth_forwarded_verbatim(self):
        self.mod.floor_proxy("GET", "/v1/floor/sessions", "agent=a;session=s;secret=x", "svc-secret", lambda h, s: None)
        self.assertEqual(self.seen[0][1], "agent=a;session=s;secret=x")

    def test_configured_secret_is_wrapped_without_incoming_auth(self):
        self.mod.floor_proxy("GET", "/v1/floor/sessions", None, "svc-secret", lambda h, s: None)
        self.assertEqual(self.seen[0][1], "agent=switchboard;session=switchboard;secret=svc-secret")

    def test_no_auth_at_all_sends_empty_header(self):
        code, _ = self.mod.floor_proxy("GET", "/v1/floor/sessions", None, "", lambda h, s: None)
        self.assertEqual(code, 200)
        self.assertEqual(self.seen[0][1], "")

    def test_findings_route(self):
        self.assertEqual(self.call("GET", "/v1/floor/sessions/ses_a.1-b/findings")[0], 200)

    def test_console_route(self):
        code, ans = self.call("GET", "/v1/floor/sessions/ses_a.1-b/console")
        self.assertEqual((code, ans), (200, {"sessions": []}))
        self.assertEqual(self.seen[-1][:2], ("/v1/floor/sessions/ses_a.1-b/console", "good"))
        self.assertEqual(self.call("GET", "/v1/floor/sessions/a%2Fb/console")[0], 404)
        self.assertEqual(self.call("GET", "/v1/floor/sessions/x/consoles")[0], 404)
        self.assertEqual(self.call("POST", "/v1/floor/sessions/x/console")[0], 405)
        self.assertEqual(self.call("GET", "/v1/floor/sessions/x/console", auth="bad")[0], 401)

    def test_bad_paths_404_without_upstream_call(self):
        for p in ("/v1/floor/sessions/a%2Fb/findings", "/v1/floor/sessions/" + "a" * 129 + "/findings", "/v1/floor/other"):
            self.assertEqual(self.call("GET", p)[0], 404)
        self.assertEqual(self.seen, [])

    def test_oversize_body_is_a_502_saying_so(self):
        self.mod.FLOOR_BODY_CAP = 4
        code, ans = self.call("GET", "/v1/floor/sessions")
        self.assertEqual(code, 502)
        self.assertIn("over", ans["error"])

    def test_post_405(self):
        self.assertEqual(self.call("POST", "/v1/floor/sessions")[0], 405)

    def test_unauthenticated_401(self):
        self.assertEqual(self.call("GET", "/v1/floor/sessions", auth=None)[0], 401)
        self.assertEqual(self.seen, [])

    def test_non_json_and_down_upstream_502(self):
        code, ans = self.call("GET", "/v1/floor/sessions/broken/findings")
        self.assertEqual(code, 502)
        self.assertIn("non-JSON", ans["error"])
        self.srv.shutdown()
        self.srv.server_close()
        self.assertEqual(self.call("GET", "/v1/floor/sessions")[0], 502)


class TestWaitingOnRoute(unittest.TestCase):
    def setUp(self):
        import io
        import tempfile
        self.mod = load()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.mod.STATE_DIR = Path(tmp.name)
        sb_loader = importlib.machinery.SourceFileLoader("sb_for_route", str(REPO / "bin/fleet-switchboard"))
        sb = importlib.util.module_from_spec(importlib.util.spec_from_loader("sb_for_route", sb_loader))
        sb_loader.exec_module(sb)
        self.sent = []

        class Eng:
            def send(_, sender, to, text, **kw):
                self.sent.append((to, text))
                return {}
        self.mod.ENGINE_REF.update({"engine": Eng(), "sb_mod": sb})
        self.sb = sb
        self.io = io

    def post(self, auth, raw, length=None):
        return self.mod.waiting_on_event(auth, len(raw) if length is None else length, self.io.BytesIO(raw).read, "s", verify)

    def test_unauthenticated_is_401(self):
        self.assertEqual(self.post("bad", b"{}")[0], 401)

    def test_bad_input_is_400(self):
        for body in (b'{"kind": "nope", "target": "issue:a/b#1"}', b'{"kind": "issue-closed", "target": "x"}', b"not json"):
            self.assertEqual(self.post("good", body)[0], 400, body)

    def test_wakes_subscriber(self):
        t = "issue:acme-org/widget-service#2"
        wo = self.sb.load_module("waiting_on")
        wo.save(str(self.mod.STATE_DIR / wo.FILE_NAME), {"w1": [t]}, self.sb._write_private)
        code, ans = self.post("good", json.dumps({"kind": "issue-closed", "target": t}).encode())
        self.assertEqual((code, ans), (200, {"woken": ["w1"], "failed": []}))
        self.assertEqual(self.sent[0][0], "w1")

    def test_failed_delivery_is_listed_in_a_200_answer(self):
        t = "issue:acme-org/widget-service#2"
        wo = self.sb.load_module("waiting_on")
        wo.save(str(self.mod.STATE_DIR / wo.FILE_NAME), {"w1": [t]}, self.sb._write_private)
        self.mod.ENGINE_REF["engine"].send = lambda *a, **k: 1 / 0
        code, ans = self.post("good", json.dumps({"kind": "issue-closed", "target": t}).encode())
        self.assertEqual((code, ans), (200, {"woken": [], "failed": ["w1"]}))

    def test_oversize_body_refused(self):
        self.assertEqual(self.post("good", b" " * 5000)[0], 413)


if __name__ == "__main__":
    unittest.main()
