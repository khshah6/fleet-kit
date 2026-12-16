"""Ask #2002, scenarios S2 and S8: the token service's handler with a fake GitHub (loopback) and a fake review. No cluster, no network."""
import contextlib
import http.client
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
SERVICE = os.path.join(os.path.dirname(HERE), "token_service.py")
MANIFEST = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), "cloud", "k8s", "token-mint.yaml")
import test_app_token as base  # noqa: E402  (the stored fake GitHub: Stub, TOKEN, PERMS, iso)
import token_service  # noqa: E402

ALLOWED = "acme-org/widget-service,acme-org/other-repo"
OPERATOR = "caller-synthetic-operator"
OTHER = "caller-synthetic-worker"
OPERATOR_USER = "system:serviceaccount:cw:cw-operator"
ORCH_PERMS = {"issues": "write", "pull_requests": "read", "checks": "read", "metadata": "read"}
CHECK_BLOCK = ('    if scheme != "Bearer" or not token:\n'
               '        return 401, None, "no caller token"\n'
               '    try:\n'
               '        authenticated, user = review(token)\n'
               '    except ReviewUnavailable:\n'
               '        return 502, None, "the caller review could not be asked"\n'
               '    if authenticated is not True:\n'
               '        return 401, None, "the caller token is not accepted"\n'
               '    if user not in (controller_sa, "system:serviceaccount:%s:cw-operator" % (env.get("CW_CLOUD_NAMESPACE") or "cw"), env.get("CW_HEAVY_EXECUTOR_SA") or ("system:serviceaccount:%s:floor-heavy-executor" % (env.get("CW_CLOUD_NAMESPACE") or "cw"))):\n'
               '        return 403, None, "the caller is not the operator account"\n')


def fake_review(token):
    if token == OPERATOR:
        return True, OPERATOR_USER
    if token == OTHER:
        return True, "system:serviceaccount:cw:cw-worker"
    return False, None


def apply_mutation(original, old, new):
    """The changed text, with the mutation proved applied from the two texts."""
    assert original.count(old) == 1, "the text to change does not occur exactly once"
    changed = original.replace(old, new)
    assert changed != original, "the mutation was not applied"
    assert old in original and old not in changed, "the mutation was not applied"
    return changed


def load(text):
    ns = {"__file__": SERVICE, "__name__": "token_service_copy"}
    exec(compile(text, "token_service_copy", "exec"), ns)
    return ns


class Served(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = cls.tmp.name
        cls.keyfile = os.path.join(d, "k.pem")
        subprocess.run(["openssl", "genrsa", "-out", cls.keyfile, "2048"], check=True, capture_output=True)
        os.chmod(cls.keyfile, 0o600)
        with open(cls.keyfile) as f:
            cls.keymark = [l for l in f.read().splitlines() if l and "-----" not in l][1]
        cls.before = sorted(os.listdir(d))
        cls.github = base.http.server.HTTPServer(("127.0.0.1", 0), base.Stub)
        cls.gt = threading.Thread(target=cls.github.serve_forever, daemon=True)
        cls.gt.start()
        cls.patch = mock.patch.dict(os.environ, {
            "CW_APP_ID_CMD": "echo 12345", "CW_APP_KEY_CMD": "cat '%s'" % cls.keyfile, "CW_OPENSSL": "openssl",
            "CW_GITHUB_API_BASE": "http://127.0.0.1:%d" % cls.github.server_port, "CW_ALLOWED_REPOS": ALLOWED})
        cls.patch.start()

    @classmethod
    def tearDownClass(cls):
        cls.patch.stop()
        cls.github.shutdown()
        cls.gt.join(5)
        cls.tmp.cleanup()

    def setUp(self):
        base.Stub.seen, base.Stub.gets, base.Stub.deletes = [], [], []
        base.Stub.installs = {"acme-org": 678}
        base.Stub.lookup = base.Stub.raw = base.Stub.pad_to = base.Stub.redirect = None
        self.answer = {"token": base.TOKEN, "expires_at": base.iso(3500), "permissions": dict(base.PERMS),
                       "repositories": [{"name": "widget-service", "full_name": base.REAL, "owner": {"id": 9}}]}
        base.Stub.answer = self.answer
        self.log = []

    def serve(self, module=None, review=fake_review):
        mod = module or vars(token_service)
        srv = mod["make_server"](review, port=0, host="127.0.0.1", log=self.log.append)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        def stop():
            srv.shutdown()
            srv.server_close()
            t.join(5)
        self.addCleanup(stop)
        return srv.server_port

    def post(self, port, body, token=OPERATOR, raw=None, header="X-Caller-Token"):
        data = raw if raw is not None else json.dumps(body).encode()
        h = {"Content-Type": "application/json"}
        if token:
            h[header] = "Bearer " + token
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        try:
            c.request("POST", "/mint", data, h)
            r = c.getresponse()
            return r.status, r.read().decode()
        finally:
            c.close()

    def requests(self, port):
        """The eight requests (a) to (h): name to (status, text)."""
        ok = {"repo": base.REAL, "role": "worker"}
        out = {}
        out["a"] = self.post(port, ok)
        base.Stub.answer = dict(self.answer, permissions=dict(ORCH_PERMS))
        out["b"] = self.post(port, {"repo": base.REAL, "role": "orchestrator"})
        out["c"] = self.post(port, {"repo": "evil-org/other", "role": "worker"})
        out["d"] = self.post(port, {"repo": base.REAL, "role": "admin"})
        out["e"] = self.post(port, ok, token=None)
        out["f"] = self.post(port, ok, token=OTHER)
        out["g"] = self.post(port, None, raw=json.dumps({"repo": base.REAL, "role": "worker", "pad": "x" * 5000}).encode())
        out["h"] = self.post(port, {"repo": base.REAL, "role": "worker", "expires_in": 7200})
        out["h2"] = self.post(port, {"repo": base.REAL, "role": "worker", "permissions": {"administration": "write"}})
        return out

    def test_s2_the_eight_requests(self):
        port = self.serve()
        r = self.requests(port)
        a, b = json.loads(r["a"][1]), json.loads(r["b"][1])
        self.assertEqual((r["a"][0], r["b"][0]), (200, 200))
        self.assertEqual((a["token"], a["permissions"], a["expires_at"], a["repositories"]),
                         (base.TOKEN, base.PERMS, self.answer["expires_at"], self.answer["repositories"]))
        self.assertEqual((b["token"], b["permissions"]), (base.TOKEN, ORCH_PERMS))
        want = {"c": 403, "d": 400, "e": 401, "f": 403, "g": 413, "h": 400, "h2": 400}
        for k, status in want.items():
            self.assertEqual(r[k][0], status, k)
            self.assertEqual(len(r[k][1].strip().splitlines()), 1, k)
            self.assertNotIn(base.TOKEN, r[k][1])
        refused = [k for k in "cdefgh" if r[k][0] >= 400]
        self.assertEqual(len(refused), 6)
        self.assertEqual([p for p in base.Stub.seen if p[0].endswith("access_tokens")].__len__(), 2)  # nothing was minted for a refusal
        print("S2: 2 of 2 allowed served, %d of 6 refused with one line each" % len(refused))
        # S8: no key, token or caller token in a log line; the token only in the two answers; no file written
        text = "\n".join(self.log)
        for secret in (self.keymark, base.TOKEN, OPERATOR, OTHER, "Bearer"):
            self.assertNotIn(secret, text)
        self.assertEqual(len(self.log), 9)
        self.assertEqual(sum(v[1].count(base.TOKEN) for v in r.values()), 2)
        self.assertEqual(sorted(os.listdir(self.tmp.name)), self.before)
        print("S8: 0 key or token occurrences in %d log lines, the token in 2 answers only, 0 files written" % len(self.log))

    def test_s11_a_request_with_only_authorization_is_refused(self):
        port = self.serve()
        self.assertEqual(self.post(port, {"repo": base.REAL, "role": "worker"}, header="Authorization")[0], 401)
        self.assertEqual(self.post(port, {"repo": base.REAL, "role": "worker"})[0], 200)
        print("S11 (a): a request with only Authorization is refused 401: 1 of 1")

    def test_review_or_github_unavailable_is_502(self):
        def broken(token):
            raise token_service.ReviewUnavailable()
        port = self.serve(review=broken)
        self.assertEqual(self.post(port, {"repo": base.REAL, "role": "worker"})[0], 502)
        port2 = self.serve()
        base.Stub.lookup = (500, {"message": "x"})
        self.assertEqual(self.post(port2, {"repo": base.REAL, "role": "worker"})[0], 502)

    def test_lander_role_is_executor_only_and_refreshes_across_hour_expiry(self):
        executor_token = "k8s-sa-token-heavy-executor-synthetic"
        executor_user = "system:serviceaccount:cw:floor-heavy-executor"
        lander_perms = {"contents": "write", "statuses": "write", "metadata": "read"}

        def review_with_executor(token):
            if token == executor_token:
                return True, executor_user
            return fake_review(token)

        port = self.serve(review=review_with_executor)
        self.assertEqual(self.post(port, {"repo": base.REAL, "role": "lander"}, token=OTHER)[0], 403)
        self.assertEqual(self.post(port, {"repo": base.REAL, "role": "lander"}, token=OPERATOR)[0], 403)
        self.assertEqual(self.post(port, {"repo": base.REAL, "role": "worker"}, token=executor_token)[0], 403)
        self.assertEqual(self.post(port, {"repo": base.REAL, "role": "orchestrator"}, token=executor_token)[0], 403)
        clock = [1000]
        minted = []

        def fake_github_step(operation):
            now_s = clock[0]
            tok = "ghs_lander_%d" % len(minted)
            exp = now_s + 3600
            base.Stub.answer = dict(
                self.answer,
                token=tok,
                expires_at="2026-11-18T%02d:00:00Z" % (len(minted) % 24),
                permissions=dict(lander_perms),
            )
            status, raw = self.post(port, {"repo": base.REAL, "role": "lander"}, token=executor_token)
            self.assertEqual(status, 200, raw)
            ans = json.loads(raw)
            self.assertEqual(ans["permissions"], lander_perms)
            minted.append({"op": operation, "token": ans["token"], "minted_at": now_s, "exp": exp})
            self.assertLess(now_s, exp, "expired token must never be used")
            return ans["token"]

        t1 = fake_github_step("push-temp-ref")
        clock[0] += 2000
        t2 = fake_github_step("post-statuses")
        clock[0] += 2000
        self.assertGreater(clock[0], minted[0]["exp"], "fake clock passed the 1-hour expiry of the first token")
        t3 = fake_github_step("push-main-and-verify")
        self.assertEqual([t1, t2, t3], ["ghs_lander_0", "ghs_lander_1", "ghs_lander_2"])
        base.Stub.answer = dict(self.answer, permissions={"contents": "write", "metadata": "read"})
        self.assertEqual(self.post(port, {"repo": base.REAL, "role": "lander"}, token=executor_token)[0], 502)

    def test_s2_mutant_without_the_caller_check(self):
        with open(SERVICE) as f:
            original = f.read()

        def check(module):
            port = self.serve(module)
            status, _ = self.post(port, {"repo": base.REAL, "role": "worker"}, token=None)
            if status == 200:
                raise AssertionError("a request without a caller token was served: status %d" % status)
            return status
        self.assertEqual(check(load(original)), 401)  # the control, run first
        mutant = load(apply_mutation(original, CHECK_BLOCK, ""))
        with self.assertRaisesRegex(AssertionError, "a request without a caller token was served:"):
            check(mutant)
        with self.assertRaisesRegex(AssertionError, "the mutation was not applied"):
            apply_mutation(original, CHECK_BLOCK, CHECK_BLOCK)
        print("S2 mutant: control 1 of 1, the copy fails 1 of 1, the no-op mutation fails 1 of 1")


class MultiRepo(unittest.TestCase):
    """Issue #34: the reader role and the repos list."""
    ENV = {"CW_ALLOWED_REPOS": ALLOWED, "CW_CLOUD_NAMESPACE": "cw"}

    def call(self, body, user=OPERATOR_USER):
        raw = json.dumps(body).encode()
        minted = []
        status = token_service.handle({"X-Caller-Token": "Bearer t"}, len(raw), lambda n: raw[:n], lambda t: (True, user),
                                      dict(self.ENV), lambda target, role: minted.append((target, role)) or {"token": "x"})[0]
        return status, minted

    def test_repos_list_is_minted_for_orchestrator_and_reader(self):
        both = ["acme-org/widget-service", "acme-org/other-repo"]
        for body in ({"repos": both, "role": "orchestrator"}, {"repos": both[:1], "role": "reader"}):
            status, minted = self.call(body)
            self.assertEqual((status, minted), (200, [(body["repos"], body["role"])]))
        status, minted = self.call({"repos": both[:1], "role": "reader"}, "system:serviceaccount:cw:floor-controller")
        self.assertEqual(status, 200)
        for user in (OPERATOR_USER, "system:serviceaccount:cw:floor-controller"):
            body = {"repos": both, "role": "switchboard"}
            self.assertEqual(self.call(body, user), (200, [(both, "switchboard")]))
        ctl = "system:serviceaccount:cw:floor-controller"
        for role in ("worker", "lander"):
            self.assertEqual(self.call({"repo": "acme-org/widget-service", "role": role}, ctl)[0], 403)

    def mint(self, body, user=OPERATOR_USER, token="x"):
        raw = json.dumps(body).encode()
        return token_service.handle({"X-Caller-Token": "Bearer t"}, len(raw), lambda n: raw[:n], lambda t: (True, user),
                                    dict(self.ENV), lambda target, role: {"token": token})

    def test_project_id_is_optional_and_validated(self):
        repo = "acme-org/widget-service"
        status, ans, _ = self.mint({"repo": repo, "role": "worker", "project_id": "fleetkit"}, token="tok-a")
        self.assertEqual((status, ans["project_id"]), (200, "fleetkit"))
        status, ans, _ = self.mint({"repo": repo, "role": "lander", "project_id": "fleetkit"}, "system:serviceaccount:cw:floor-heavy-executor", "tok-b")
        self.assertEqual((status, ans["project_id"]), (200, "fleetkit"))
        status, ans, _ = self.mint({"repos": [repo], "role": "reader", "project_id": "p2"}, token="tok-c")
        self.assertEqual((status, ans["project_id"]), (200, "p2"))
        status, ans, _ = self.mint({"repo": repo, "role": "worker"}, token="tok-d")
        self.assertEqual((status, ans), (200, {"token": "tok-d"}))
        for bad in ("", "../evil", "a/b", "a b", "a\x00b", "x" * 129, 123, None):
            status, ans, reason = self.mint({"repo": repo, "role": "worker", "project_id": bad})
            self.assertEqual((status, ans), (400, None), bad)
            self.assertNotIn("\n", reason)

    def test_a_token_bound_to_another_project_is_refused(self):
        # A defensive path: a real mint gives a fresh token each time, so the stub replays one to drive the guard.
        repo = "acme-org/widget-service"
        self.assertEqual(self.mint({"repo": repo, "role": "worker", "project_id": "one"}, token="tok-shared")[0], 200)
        self.assertEqual(self.mint({"repo": repo, "role": "worker", "project_id": "one"}, token="tok-shared")[0], 200)
        self.assertEqual(self.mint({"repo": repo, "role": "worker", "project_id": "two"}, token="tok-shared")[0], 502)

    def test_the_project_scope_record_is_bounded(self):
        repo = "acme-org/widget-service"
        for i in range(token_service.MAX_SCOPE_ENTRIES + 10):
            self.mint({"repo": repo, "role": "worker", "project_id": "p"}, token="tok-%d" % i)
        self.assertLessEqual(len(token_service._PROJECT_MINT_SCOPE), token_service.MAX_SCOPE_ENTRIES)

    def test_bad_repos_mint_nothing(self):
        for repos, want in ((["acme-org/widget-service", "evil-org/other"], 400), ([], 400), (["acme-org/not-allowed"], 403),
                            ("acme-org/widget-service", 400), ([1], 400)):
            status, minted = self.call({"repos": repos, "role": "orchestrator"})
            self.assertEqual((status, minted), (want, []), repos)
        self.assertEqual(self.call({"repos": ["acme-org/widget-service"], "role": "worker"}), (400, []))
        self.assertEqual(self.call({"repo": "acme-org/widget-service", "role": "worker"}, "system:serviceaccount:cw:floor-controller"), (403, []))

    def test_github_gets_the_repository_names(self):
        seen = []
        with mock.patch.object(token_service.app_token, "vault", lambda n, s: "1" if "ID" in n else "k"), \
             mock.patch.object(token_service.app_token, "sign", lambda k, d: b"s"), \
             mock.patch.object(token_service.app_token, "find_installation", lambda t, j: (7, 1)), \
             mock.patch.object(token_service.app_token, "check_permissions", lambda p, r: None), \
             mock.patch.object(token_service.app_token, "github_json",
                               lambda m, path, jwt, body=None, **k: seen.append(body) or {"token": "x"}):
            token_service.mint_answer(["acme-org/widget-service", "acme-org/other-repo"], "orchestrator")
        self.assertEqual(seen[0]["repositories"], ["widget-service", "other-repo"])


class Mutants(unittest.TestCase):
    """Ask #2002, scenarios S10 and S11 (e): the handler called directly (no socket), a scratch copy for each of six mutations."""
    ENV = {"CW_ALLOWED_REPOS": ALLOWED, "CW_CLOUD_NAMESPACE": "cw"}
    GOOD = {"repo": "acme-org/widget-service", "role": "worker"}

    @staticmethod
    def call(ns, body=None, header="Bearer " + OPERATOR, review=fake_review, length=None, raw=None):
        raw = raw if raw is not None else json.dumps(body if body is not None else Mutants.GOOD).encode()
        headers = {"X-Caller-Token": header} if header is not None else {}
        return ns["handle"](headers, len(raw) if length is None else length, lambda n: raw[:n].ljust(n, b" "), review, dict(Mutants.ENV),
                            lambda repo, role: {"token": "synthetic-not-a-token"})[0]

    def test_s10_six_mutants_each_caught_by_its_own_text(self):
        with open(SERVICE) as f:
            original = f.read()

        def check_authenticated(ns):
            if self.call(ns, review=lambda t: ("true", OPERATOR_USER)) == 200:
                raise AssertionError("a review that answered the string true was accepted:")

        def check_scheme(ns):
            if self.call(ns, header="bearer " + OPERATOR) == 200:
                raise AssertionError("a header with the word bearer was accepted:")

        def check_role(ns):
            if self.call(ns, {"repo": self.GOOD["repo"], "role": "Worker"}) == 200:
                raise AssertionError("a role of another case was accepted:")

        def check_limit(ns):
            if self.call(ns, raw=b"{}", length=token_service.MAX_BODY + 1) != 413:
                raise AssertionError("a body one byte over the limit was read:")

        def check_account(ns):
            if self.call(ns, header="Bearer " + OTHER) == 200:
                raise AssertionError("a request of another account was served:")

        def check_allowed(ns):
            if self.call(ns, {"repo": "evil-org/other", "role": "worker"}) == 200:
                raise AssertionError("a repository not on the allowed list was served:")

        cases = [
            ("    if authenticated is not True:\n", "    if not authenticated:\n", check_authenticated),
            ('    if scheme != "Bearer" or not token:\n', "    if not token:\n", check_scheme),
            ("    if not isinstance(role, str) or role not in app_token.PERMISSIONS_BY_ROLE:\n", "    if not isinstance(role, str):\n", check_role),
            ("    if body_length > MAX_BODY:\n", "    if False:\n", check_limit),
            ('    if user not in (controller_sa, "system:serviceaccount:%s:cw-operator" % (env.get("CW_CLOUD_NAMESPACE") or "cw"), env.get("CW_HEAVY_EXECUTOR_SA") or ("system:serviceaccount:%s:floor-heavy-executor" % (env.get("CW_CLOUD_NAMESPACE") or "cw"))):\n', "    if False:\n", check_account),
            ("        for r in checks:\n            cloud_worker.check_repo_allowed(r, env)\n", "        for r in checks:\n            pass\n", check_allowed),
        ]
        texts = set()
        for old, new, check in cases:
            check(load(original))   # the control, run first
            try:
                check(load(apply_mutation(original, old, new)))
            except AssertionError as e:
                texts.add(str(e))
            else:
                self.fail("the mutant survived: " + old.strip())
            with self.assertRaisesRegex(AssertionError, "the mutation was not applied"):
                apply_mutation(original, old, old)
        self.assertEqual(len(texts), 6)
        print("S10: %d of 6 mutants fail with %d different anchored texts, 6 controls pass, the no-op fails the computation" % (len(texts), len(texts)))

    def test_s11_e_a_stalled_request_is_dropped_and_nothing_is_reported(self):
        with open(SERVICE) as f:
            original = f.read()

        def serve(ns):
            srv = ns["make_server"](fake_review, port=0, host="127.0.0.1", log=lambda line: None, timeout=1)
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            return srv, t

        def stop(srv, t):
            srv.shutdown()
            srv.server_close()
            t.join(5)

        def check_timeout_is_set(ns):
            seen = []
            srv, t = serve(ns)
            try:
                cls = srv.RequestHandlerClass
                cls.handle = lambda self: seen.append(self.connection.gettimeout())
                with socket.create_connection(("127.0.0.1", srv.server_port), timeout=20) as c:
                    c.recv(1)   # the server closes after recording
            finally:
                stop(srv, t)
            if seen != [1]:
                raise AssertionError("a connection has no timeout: %r" % seen)

        check_timeout_is_set(load(original))   # the control, run first
        old = "            self.connection.settimeout(timeout)   # a request that promises more than it sends is dropped\n"
        with self.assertRaisesRegex(AssertionError, "a connection has no timeout:"):
            check_timeout_is_set(load(apply_mutation(original, old, "            pass\n")))
        with self.assertRaisesRegex(AssertionError, "the mutation was not applied"):
            apply_mutation(original, old, old)
        # a request that promises 100 bytes and sends 5 is dropped (EOF, no answer) and the service stays usable; nothing reaches stderr
        err = io.StringIO()
        srv, t = serve(vars(token_service))
        try:
            with contextlib.redirect_stderr(err):
                with socket.create_connection(("127.0.0.1", srv.server_port), timeout=30) as c:
                    c.sendall(b"POST /mint HTTP/1.1\r\nHost: x\r\nContent-Length: 100\r\nX-Caller-Token: Bearer " + OPERATOR.encode() + b"\r\n\r\nabcde")
                    self.assertEqual(c.recv(100), b"")
                with socket.create_connection(("127.0.0.1", srv.server_port), timeout=30) as c:
                    c.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
                    self.assertTrue(c.recv(100).startswith(b"HTTP/1.0 405"))
        finally:
            stop(srv, t)
        self.assertEqual(err.getvalue(), "")
        print("S11 (e): the stalled request is dropped 1 of 1, the service answers after it, 0 bytes on stderr, the copy without a timeout fails 1 of 1")


RESOURCES = ("          resources:\n            requests:\n              cpu: 50m\n              memory: 64Mi\n"
             "            limits:\n              cpu: 500m\n              memory: 256Mi\n")
MANIFEST_CHECKS = (   # name, a pattern that must be found in the Deployment's text
    ("a fixed non-root user and group", r"runAsUser: 10001\n\s+runAsGroup: 10001\n"),
    ("a group for the Secret's files", r"fsGroup: 10001\n"),
    ("the seccomp profile RuntimeDefault", r"seccompProfile:\n\s+type: RuntimeDefault\n"),
    ("no privilege escalation", r"allowPrivilegeEscalation: false\n"),
    ("a read-only root filesystem", r"readOnlyRootFilesystem: true\n"),
    ("resource requests and limits", r"requests:\n(\s+\w+: \S+\n)+\s+limits:\n(\s+\w+: \S+\n)+"),
)


def manifest_check(text, name):
    deployment = [d for d in text.split("\n---\n") if "kind: Deployment" in d]
    if len(deployment) != 1:
        raise AssertionError("the manifest lacks its Deployment:")
    pattern = dict(MANIFEST_CHECKS)[name]
    if not re.search(pattern, deployment[0]):
        raise AssertionError("the manifest lacks %s:" % name)


class Healthz(Served):
    def get(self, port, path, method="GET"):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        try:
            c.request(method, path)
            r = c.getresponse()
            return r.status, r.read().decode(), r.getheader("Content-Type")
        finally:
            c.close()

    def counted(self):
        calls = []
        def review(*a, **k):
            calls.append("review")
            return fake_review(*a, **k)
        srv = token_service.make_server(review, port=0, host="127.0.0.1", log=self.log.append,
                                        mint_fn=lambda *a, **k: calls.append("mint"))
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close(), t.join(5)))
        return srv.server_port, calls

    def test_ok(self):
        st, body, ct = self.get(self.serve(), "/healthz")
        self.assertEqual((st, json.loads(body), ct), (200, {"ok": True}, "application/json"))

    def test_query_string(self):
        self.assertEqual(self.get(self.serve(), "/healthz?probe=1")[0], 200)

    def test_never_calls_review_or_mint(self):
        port, calls = self.counted()
        self.get(port, "/healthz")
        self.get(port, "/healthz?x=1")
        self.assertEqual(calls, [])

    def test_not_logged(self):
        port = self.serve()
        self.get(port, "/healthz")
        self.get(port, "/healthz?probe=1")
        self.assertEqual(self.log, [])

    def test_other_get_405(self):
        port = self.serve()
        for p in ("/other", "/", "/mint", "/healthz/", "/healthz2"):
            self.assertEqual(self.get(port, p)[0], 405, p)

    def test_other_methods_405(self):
        port = self.serve()
        for m in ("PUT", "DELETE", "PATCH"):
            self.assertEqual(self.get(port, "/healthz", m)[0], 405, m)

    def test_post_healthz_404(self):
        self.assertEqual(self.get(self.serve(), "/healthz", "POST")[0], 404)


class StaticBearer(unittest.TestCase):
    SECRET = "k" + "0" * 39
    ENV = {"CW_ALLOWED_REPOS": ALLOWED, "CW_CLOUD_NAMESPACE": "cw"}

    def call(self, headers, role="worker", env=None, review=None, spy=None):
        def boom(token):
            raise AssertionError("review called")
        e = dict(self.ENV, **(env if env is not None else {"TOKEN_MINT_BEARER": self.SECRET}))
        raw = json.dumps({"repo": "acme-org/widget-service", "role": role}).encode()
        return token_service.handle(headers, len(raw), lambda n: raw, review or boom, e, lambda r, ro: {"token": "t"})

    def test_valid_authorization(self):
        self.assertEqual(self.call({"Authorization": "Bearer " + self.SECRET})[0], 200)

    def test_valid_x_caller_token(self):
        self.assertEqual(self.call({"X-Caller-Token": "Bearer " + self.SECRET})[0], 200)

    def test_refusals(self):
        for h in ({"Authorization": "Bearer " + "z" * 40}, {}, {"Authorization": "Basic " + self.SECRET},
                  {"Authorization": "Bearer "}):
            self.assertEqual(self.call(h)[0], 401, h)

    def test_roles(self):
        h = {"Authorization": "Bearer " + self.SECRET}
        for role in ("worker", "reader", "switchboard", "orchestrator"):
            self.assertEqual(self.call(h, role)[0], 200, role)
        self.assertEqual(self.call(h, "lander")[0], 403)

    def test_short_value_is_503_and_not_echoed(self):
        short = "s" * 31
        st, _, reason = self.call({"Authorization": "Bearer " + short}, env={"TOKEN_MINT_BEARER": short})
        self.assertEqual(st, 503)
        self.assertNotIn(short, reason)

    def test_unset_and_empty_use_review(self):
        for env in ({}, {"TOKEN_MINT_BEARER": ""}):
            calls = []
            def review(t):
                calls.append(t)
                return fake_review(t)
            st = self.call({"X-Caller-Token": "Bearer " + OPERATOR}, env=env, review=review)[0]
            self.assertEqual((st, calls), (200, [OPERATOR]))

    def test_compare_digest_used(self):
        with mock.patch.object(token_service.hmac, "compare_digest", wraps=token_service.hmac.compare_digest) as spy:
            self.call({"Authorization": "Bearer " + self.SECRET})
        self.assertTrue(spy.called)

    def test_secret_never_logged(self):
        log = []
        srv = token_service.make_server(None, port=0, host="127.0.0.1", log=log.append,
                                        env=dict(self.ENV, TOKEN_MINT_BEARER=self.SECRET), mint_fn=lambda r, ro: {"token": "t"})
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close(), t.join(5)))
        for tok in (self.SECRET, "z" * 40):
            c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=30)
            c.request("POST", "/mint", json.dumps({"repo": "acme-org/widget-service", "role": "worker"}),
                      {"Authorization": "Bearer " + tok})
            c.getresponse().read()
            c.close()
        self.assertEqual(len(log), 2)
        self.assertFalse(any(self.SECRET in l for l in log))

    def test_main_exits_on_short_value(self):
        err = io.StringIO()
        with mock.patch.dict(os.environ, {"TOKEN_MINT_BEARER": "s" * 31}), mock.patch.object(token_service, "make_server") as ms, \
                contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as cm:
                token_service.main()
        self.assertNotEqual(cm.exception.code, 0)
        self.assertFalse(ms.called)
        self.assertEqual(err.getvalue().strip(), "token-service: TOKEN_MINT_BEARER is set but shorter than 32 characters")


class Manifest(unittest.TestCase):
    """Ask #2002, scenario S11 (f): the text of cloud/k8s/token-mint.yaml."""

    def test_s11_f_the_deployment_names_its_security_context_and_each_undone_copy_fails(self):
        with open(MANIFEST) as f:
            original = f.read()
        for name, _ in MANIFEST_CHECKS:
            manifest_check(original, name)   # the controls, run first
        undo = {
            "a fixed non-root user and group": ("        runAsUser: 10001\n        runAsGroup: 10001\n", ""),
            "a group for the Secret's files": ("        fsGroup: 10001\n", ""),
            "the seccomp profile RuntimeDefault": ("type: RuntimeDefault", "type: Unconfined"),
            "no privilege escalation": ("allowPrivilegeEscalation: false", "allowPrivilegeEscalation: true"),
            "a read-only root filesystem": ("readOnlyRootFilesystem: true", "readOnlyRootFilesystem: false"),
            "resource requests and limits": (RESOURCES, ""),
        }
        for name, (old, new) in undo.items():
            with self.assertRaisesRegex(AssertionError, "the manifest lacks %s:" % re.escape(name)):
                manifest_check(apply_mutation(original, old, new), name)
            with self.assertRaisesRegex(AssertionError, "the mutation was not applied"):
                apply_mutation(original, old, old)
        print("S11 (f): 6 of 6 found in the manifest, 6 of 6 undone copies fail, the no-op fails the computation")


if __name__ == "__main__":
    unittest.main()
