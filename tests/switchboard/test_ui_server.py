"""`fleet-switchboard ui` (ask #4, phase 1): the loopback local web app. Real server on a throwaway state directory and a free port, a recording fake for
the answer command. Scenarios S2 to S7, U1 and U3 of the plan; the input and outside-call table is in docs/ui.md."""
import ast
import http.client
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "bin"))
from support.core import Base  # noqa: E402
import ui_server  # noqa: E402
import ui_view  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
ENTRY = REPO / "bin" / "fleet-switchboard"
PERM = {"id": "acme-perm-1", "kind": "permission", "tier": "human", "title": "run the widget tests", "agent": "coder-1", "session": "ses_example1", "request": "req1"}
CARD = {"lanes": [{"id": "coder-1", "state": "working", "etag": "x"}]}


def scrub(value, limit):
    return " ".join(value.split())[:limit]


class UiWorld(Base):
    decisions = None

    def setUp(self):
        super().setUp()
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.state = Path(self.dir.name)
        self.write("decisions.json", {"decisions": self.decisions if self.decisions is not None else [dict(PERM), {"id": "q1", "kind": "question", "tier": "human", "title": "which?"}]})
        self.write("cockpit.json", {"produced_at": "t0", "cards": CARD})
        self.replies = []
        self.fail = None
        self.server = ui_server.Server(str(self.state), scrub, self.answer, port=0, tick=0.1, **self.server_extra())
        self.port = self.server.port
        self.thread = threading.Thread(target=self.server.serve, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)

    def server_extra(self):
        return {}

    def stop(self):
        self.server.httpd.shutdown()
        self.thread.join(5)

    def write(self, name, doc, raw=None):
        path = self.state / name
        tmp = self.state / (name + ".tmp")
        tmp.write_text(raw if raw is not None else json.dumps(doc))
        os.replace(tmp, path)

    def answer(self, ident, value):
        if self.fail:
            return False, self.fail
        self.replies.append((ident, value))
        return True, "answered %s: %s" % (ident, value)

    def request(self, method, path, body=None, headers=None, host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or "127.0.0.1:%d" % self.port}
        h.update(headers or {})
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for k, v in h.items():
            if v is not None:
                conn.putheader(k, v)
        data = body if isinstance(body, bytes) else (json.dumps(body).encode() if body is not None else None)
        if data is not None:
            conn.putheader("Content-Length", str(len(data)))
        conn.endheaders(data)
        resp = conn.getresponse()
        out = resp.status, resp.read(), resp
        conn.close()
        return out

    def good_headers(self, **over):
        h = {"Origin": "http://127.0.0.1:%d" % self.port, "Content-Type": "application/json", "X-Fleet-Token": self.server.token}
        h.update(over)
        return h

    def post(self, ident="acme-perm-1", value="allow", headers=None, body=None, host=None):
        return self.request("POST", "/api/answer", body if body is not None else {"id": ident, "value": value},
                            self.good_headers() if headers is None else headers, host)


class TestUiAnswer(UiWorld):
    def test_allow_is_delivered_once_and_a_second_click_is_settled(self):          # S2, S3
        status, body, _ = self.post(value="allow")
        self.assertEqual(status, 200, body)
        self.assertEqual(self.replies, [("acme-perm-1", "allow")])
        status, _, _ = self.post(value="allow")
        self.assertEqual(status, 409)
        status, _, _ = self.post(value="deny")
        self.assertEqual(status, 409)
        self.assertEqual(len(self.replies), 1)

    def test_deny_is_delivered_as_deny(self):
        self.assertEqual(self.post(value="deny")[0], 200)
        self.assertEqual(self.replies, [("acme-perm-1", "deny")])

    def test_two_clicks_at_once_settle_once(self):
        results = []
        threads = [threading.Thread(target=lambda: results.append(self.post()[0])) for _ in range(4)]
        [t.start() for t in threads]
        [t.join(20) for t in threads]
        self.assertEqual(sorted(results), [200, 409, 409, 409])
        self.assertEqual(len(self.replies), 1)

    def test_a_failed_delivery_is_502_and_the_prompt_stays_open(self):
        self.fail = "the service did not answer"
        status, body, _ = self.post()
        self.assertEqual(status, 502)
        self.assertEqual(self.replies, [])
        self.fail = None
        self.assertEqual(self.post()[0], 200)   # still open: a retry delivers

    def test_only_an_open_human_permission_is_answered(self):                       # S4 scope
        for ident in ("q1", "no-such-id"):
            status, _, _ = self.post(ident)
            self.assertIn(status, (403, 409), ident)
        self.assertEqual(self.replies, [])


class TestUiOtherTiers(UiWorld):
    decisions = [dict(PERM, id="cos-perm", tier="cos"), dict(PERM, id="batch", kind="issue")]

    def test_another_tier_or_kind_is_refused(self):
        for ident in ("cos-perm", "batch"):
            self.assertEqual(self.post(ident)[0], 403, ident)
        self.assertEqual(self.replies, [])


class TestUiRefusals(UiWorld):
    def test_every_forged_request_is_refused_and_sends_nothing(self):                # S4
        cases = {
            "wrong origin": dict(headers=self.good_headers(Origin="http://evil.example")),
            "missing origin": dict(headers=self.good_headers(Origin=None)),
            "wrong host": dict(host="evil.example:%d" % self.port),
            "no token": dict(headers=self.good_headers(**{"X-Fleet-Token": None})),
            "wrong token": dict(headers=self.good_headers(**{"X-Fleet-Token": "nope"})),
            "form content type": dict(headers=self.good_headers(**{"Content-Type": "application/x-www-form-urlencoded"})),
            "bad value": dict(value="always"),
            "upper value": dict(value="ALLOW"),
            "extra key": dict(body={"id": "acme-perm-1", "value": "allow", "x": 1}),
            "not json": dict(body=b"{nope"),
            "list body": dict(body=b"[]"),
            "too large": dict(body=b'{"id":"%s","value":"allow"}' % (b"a" * (ui_view.BODY_MAX + 1))),
        }
        for name, kwargs in cases.items():
            status, _, _ = self.post(**kwargs)
            self.assertTrue(400 <= status <= 403 or status == 409, "%s: %s" % (name, status))
        self.assertEqual(self.replies, [])

    def test_a_wrong_host_is_refused_for_a_read_too(self):
        self.assertEqual(self.request("GET", "/api/snapshot", host="evil.example:%d" % self.port)[0], 403)
        self.assertEqual(self.request("GET", "/", host="127.0.0.1")[0], 403)

    def test_no_other_write_route_or_method(self):
        self.assertEqual(self.request("POST", "/api/other", {}, self.good_headers())[0], 404)
        self.assertEqual(self.request("PUT", "/api/answer", {}, self.good_headers())[0], 405)
        self.assertEqual(self.request("GET", "/api/answer")[0], 404)

    def test_the_page_carries_the_hardening_headers_and_no_outside_address(self):
        status, body, resp = self.request("GET", "/")
        self.assertEqual(status, 200)
        csp = resp.getheader("Content-Security-Policy")
        self.assertIn("default-src 'none'", csp)
        self.assertEqual(resp.getheader("X-Content-Type-Options"), "nosniff")
        self.assertIsNone(resp.getheader("Access-Control-Allow-Origin"))
        self.assertIn('const TOKEN = "%s";' % self.server.token, body.decode())   # the script names its token constant and holds the token
        self.assertNotIn("@@", body.decode())
        self.assertNotRegex(body.decode(), r"https?://")


class TestUiPolishPage(UiWorld):
    def page(self):
        return self.request("GET", "/")[1].decode()

    def test_the_page_is_themeable_with_a_viewport_a_color_scheme_a_dark_rule_and_a_toggle(self):    # S2
        page = self.page()
        self.assertEqual(len(re.findall(r'<meta name="viewport"', page)), 1)
        self.assertEqual(len(re.findall(r'<meta name="color-scheme" content="light dark">', page)), 1)
        self.assertIn("prefers-color-scheme:dark", page.replace(" ", ""))
        toggles = re.findall(r'<button id="theme"[^>]*>', page)
        self.assertEqual(len(toggles), 1)
        self.assertIn("aria-label=", toggles[0])
        self.assertIn("localStorage", page)
        self.assertIn("try {", page)   # a blocked storage never breaks the page

    def test_the_page_keeps_the_strict_csp_and_adds_nothing_inline_without_the_nonce(self):         # S12
        status, body, resp = self.request("GET", "/")
        page, csp = body.decode(), resp.getheader("Content-Security-Policy")
        nonce = re.search(r"script-src 'nonce-([^']+)'", csp).group(1)
        self.assertNotIn("unsafe-inline", csp)
        self.assertNotIn("unsafe-eval", csp)
        tags = re.findall(r"<(?:script|style)\b[^>]*>", page)
        self.assertTrue(tags)
        for tag in tags:
            self.assertIn('nonce="%s"' % nonce, tag)
        self.assertNotIn("innerHTML", page)
        self.assertNotIn("insertAdjacentHTML", page)
        self.assertNotIn("document.write", page)
        self.assertNotRegex(page, r"https?://")
        self.assertNotRegex(page, r"\son[a-z]+=\"")   # no inline event handler attribute
        self.assertNotRegex(page, r"\sstyle=")           # no inline style attribute (the CSP would refuse it)

    # Source-presence checks only: the repo runs no JavaScript, so the browser behaviour is measured by a tester's headless run, not here.
    def test_the_page_keeps_a_settled_card_with_one_result_note_and_states_each_empty_section_once(self):   # S5, S11
        page = self.page()
        self.assertIn("Answered: ", page)                 # the result note a settled card shows
        self.assertIn("doneAt", page)                     # a settled card is kept for a while after the snapshot drops it
        self.assertIn("No local documents in the state docs directory yet", page)   # the docs message when only the repo lists documents
        self.assertIn("No lanes are reported yet", page)
        self.assertRegex(page, r"\.wfdur\{[^}]*white-space:nowrap")

    def test_the_only_write_route_is_the_answer_route(self):                                       # S12
        tree = ast.parse(Path(ui_server.__file__).read_text())
        post = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "do_POST")
        routes = {c.value for c in ast.walk(post) if isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value.startswith("/")}
        self.assertEqual(routes, {"/api/answer"})
        for path in ("/api/docs", "/api/traces", "/api/snapshot", "/docs/x.md", "/"):
            self.assertEqual(self.request("POST", path, {}, self.good_headers())[0], 404, path)


class TestUiCommand(Base):
    def shape(self, command):
        snap = ui_view.shape_snapshot({"decisions": [{"id": "p1", "kind": "permission", "tier": "human", "title": "bash", "command": command, "agent": "a", "since": "t"}]},
                                      "ok", None, "ok", scrub)
        return snap["prompts"][0]

    def test_a_command_below_the_bound_keeps_its_length_and_newlines(self):                         # S4
        command = "\n".join(["y" * 213] * 7)[:1500]
        got = self.shape(command)
        self.assertEqual(len(got["command"]), len(command))
        self.assertEqual(got["command"].count("\n"), command.count("\n"))
        self.assertIs(got["truncated"], False)
        self.assertGreater(len(got["command"]), ui_view.TEXT_MAX)   # it is not cut at the old 200

    def test_a_longer_command_is_cut_at_the_bound_with_an_explicit_flag(self):                      # S4
        command = "\n".join(["z" * 99] * 25)
        self.assertGreater(len(command), ui_view.COMMAND_MAX)
        got = self.shape(command)
        self.assertLessEqual(len(got["command"]), ui_view.COMMAND_MAX)
        self.assertGreater(len(got["command"]), ui_view.TEXT_MAX)
        self.assertIs(got["truncated"], True)
        self.assertIs(self.shape("a" * (ui_view.COMMAND_MAX + 500))["truncated"], True)

    def test_a_command_goes_through_the_scrub_line_by_line(self):                                     # S4
        got = self.shape("echo ok\nTOKEN=secret-value\nls")
        seen = []
        ui_view.shape_command("echo ok\nTOKEN=secret-value\nls", lambda text, limit: seen.append(text) or text.replace("secret-value", "[removed]"))
        self.assertEqual(seen, ["echo ok", "TOKEN=secret-value", "ls"])
        self.assertEqual(ui_view.shape_command("a\nTOKEN=secret-value", lambda t, n: t.replace("secret-value", "[removed]"))[0], "a\nTOKEN=[removed]")
        self.assertEqual(got["command"].count("\n"), 2)

    def test_the_line_bound_crlf_blank_lines_and_a_shortening_scrub(self):                         # S4
        many, cut = ui_view.shape_command("\n".join(["x"] * (ui_view.COMMAND_LINES_MAX + 20)), scrub)
        self.assertIs(cut, True)
        self.assertLessEqual(many.count("\n") + 1, ui_view.COMMAND_LINES_MAX)
        text, cut = ui_view.shape_command("a\r\n\nb", scrub)
        self.assertEqual((text, cut), ("a\n\nb", False))
        text, cut = ui_view.shape_command("x" * 50, lambda t, n: t[:10])   # a scrub that returns less than it was given
        self.assertEqual(text, "x" * 10)

    def test_a_prompt_without_a_command_field_shows_its_title_as_the_command_and_odd_types_are_empty(self):
        self.assertEqual(self.shape(None)["command"], "bash")
        self.assertEqual(self.shape(5)["command"], "bash")
        self.assertEqual(ui_view.shape_command(None, scrub), ("", False))


class TestUiBind(Base):
    def test_it_listens_on_loopback_only_and_has_no_host_option(self):               # S5
        with tempfile.TemporaryDirectory() as d:
            server = ui_server.Server(d, scrub, lambda *a: (True, ""), port=0)
            try:
                self.assertEqual(server.httpd.server_address[0], "127.0.0.1")
            finally:
                server.httpd.server_close()
        tree = ast.parse((REPO / "bin" / "switchboard" / "ui_cmd.py").read_text())
        registrar = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "add_ui_parsers")
        options = [a.value for c in ast.walk(registrar) if isinstance(c, ast.Call) and getattr(c.func, "attr", "") == "add_argument"
                   for a in c.args if isinstance(a, ast.Constant)]
        self.assertIn("--port", options)
        self.assertEqual([o for o in options if re.search(r"host|bind|addr|interface", o)], [])
        self.assertEqual(ui_server.BIND, "127.0.0.1")

    def test_a_taken_port_fails_in_one_line(self):
        with socket.socket() as taken:
            taken.bind(("127.0.0.1", 0))
            taken.listen(1)
            import io
            err = io.StringIO()
            code = ui_server.serve(tempfile.gettempdir(), scrub, "unused", port=taken.getsockname()[1], err=err, out=io.StringIO())
        self.assertEqual(code, 1)
        self.assertEqual(len(err.getvalue().strip().splitlines()), 1)


class TestUiLive(UiWorld):
    def read_event(self, resp, timeout=5):
        deadline = time.time() + timeout
        buf = b""
        while time.time() < deadline:
            chunk = resp.fp.readline()
            if not chunk:
                break
            buf += chunk
            if buf.endswith(b"\n\n"):
                if buf.startswith(b"data: "):
                    return json.loads(buf[6:])
                buf = b""
        return None

    def test_a_change_reaches_a_stream_within_three_seconds(self):                  # S6
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/events")
        resp = conn.getresponse()
        first = self.read_event(resp)
        self.assertEqual(first["cards"]["lanes"][0]["id"], "coder-1")
        self.assertNotIn("etag", first["cards"]["lanes"][0])
        self.write("cockpit.json", {"produced_at": "t1", "cards": {"lanes": [{"id": "coder-2", "state": "idle"}]}})
        started = time.time()
        second = self.read_event(resp)
        self.assertLess(time.time() - started, 3)
        self.assertEqual(second["cards"]["lanes"][0]["id"], "coder-2")
        conn.close()

    def test_streams_are_bounded(self):
        conns = []
        for _ in range(ui_server.STREAMS_MAX):
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
            c.request("GET", "/events")
            c.getresponse()
            conns.append(c)
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/events")
        self.assertEqual(c.getresponse().status, 503)
        for c in conns:
            c.close()

    def snapshot(self):
        return json.loads(self.request("GET", "/api/snapshot")[1])

    def settle(self, predicate):
        for _ in range(40):
            snap = self.snapshot()
            if predicate(snap):
                return snap
            time.sleep(0.1)
        self.fail("the view did not change: %s" % self.snapshot())

    def test_an_unreadable_source_keeps_its_last_good_view_and_says_so(self):      # S7
        for kind in ("corrupt", "missing", "symlink", "large"):
            self.write("cockpit.json", {"produced_at": "ok", "cards": CARD})
            self.settle(lambda s: s["sources"]["cockpit"] == "ok" and s["produced_at"] == "ok")
            path = self.state / "cockpit.json"
            if kind == "corrupt":
                self.write("cockpit.json", None, raw="{not json")
            elif kind == "missing":
                path.unlink()
            elif kind == "symlink":
                other = self.state / "elsewhere.json"
                other.write_text(json.dumps({"cards": {}}))
                path.unlink()
                path.symlink_to(other)
            else:
                self.write("cockpit.json", None, raw=" " * (ui_server.FILE_MAX_BYTES + 10))
            snap = self.settle(lambda s: s["sources"]["cockpit"] == "unreadable")
            self.assertEqual(snap["cards"]["lanes"][0]["id"], "coder-1", kind)
            self.assertEqual(snap["sources"]["decisions"], "ok")
            if path.is_symlink() or path.exists():
                path.unlink()


class TestUiAnswerCommand(Base):
    def test_the_command_runs_the_existing_answer_verb_with_the_ui_marker_and_is_bounded(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "entry"
            fake.write_text("import os, sys, json\nprint(json.dumps([sys.argv[1:], os.environ.get('FLEET_ANSWER_VIA')]))\n")
            ok, line = ui_server.run_answer_command(str(fake), "acme-perm-1", "allow", env={})
            self.assertTrue(ok)
            self.assertEqual(json.loads(line), [["decisions", "answer", "acme-perm-1", "allow"], "ui"])
            fake.write_text("import sys\nsys.stderr.write('refused: no such decision')\nsys.exit(2)\n")
            ok, line = ui_server.run_answer_command(str(fake), "x", "deny", env={})
            self.assertEqual((ok, line), (False, "refused: no such decision"))
            self.assertEqual(ui_server.run_answer_command(str(Path(d) / "missing"), "x", "deny", env={})[0], False)


class TestUiScope(Base):
    def test_the_new_source_imports_only_the_standard_library_and_names_no_url(self):   # U3
        stdlib = set(sys.stdlib_module_names) if hasattr(sys, "stdlib_module_names") else None
        for name in ("ui_view.py", "ui_server.py", "ui_docs.py"):
            tree = ast.parse((REPO / "bin" / name).read_text())
            for node in ast.walk(tree):
                mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) and node.module else []
                for mod in mods:
                    top = mod.split(".")[0]
                    self.assertTrue(top in ("cloud_worker", "ui_view", "ui_docs", "fleetkit") or (stdlib is None or top in stdlib), "%s imports %s" % (name, mod))
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    self.assertNotRegex(node.value, r"https?://(?!\S*%d)", "%s names a URL" % name) if "%d" not in node.value else None

    def test_the_daemon_never_reaches_the_ui(self):                                  # U1
        sources = {ENTRY.name: ENTRY.read_text()}
        sources.update({p.name: p.read_text() for p in (REPO / "bin" / "switchboard").glob("*.py")})
        users = []
        for name, text in sources.items():
            for fn in ast.walk(ast.parse(text)):
                if isinstance(fn, ast.FunctionDef) and any(isinstance(n, ast.Constant) and n.value in ("ui_server", "ui_view", "ui_docs") for n in ast.walk(fn)):
                    users.append((name, fn.name))
        self.assertEqual(users, [("ui_cmd.py", "cmd_ui")])

    def test_the_view_shapes_a_source_that_never_read_as_unreadable_and_empty(self):
        snap = ui_view.shape_snapshot(None, "unreadable", None, "unreadable", scrub)
        self.assertEqual((snap["prompts"], snap["cards"]), ([], {}))


if __name__ == "__main__":
    unittest.main()
