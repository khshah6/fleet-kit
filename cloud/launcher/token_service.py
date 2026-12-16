#!/usr/bin/env python3
"""token-service: a small HTTP service that mints the GitHub App installation token for the operator account (ask #2002).

POST /mint with the JSON body {"repo": "OWNER/NAME", "role": "worker"|"orchestrator"|"lander"|"reader"|"switchboard"} or, for orchestrator, reader and switchboard, {"repos": ["OWNER/NAME", ...up to 20, one owner, each allowed], "role": ...} and the header X-Caller-Token: Bearer <cluster token> (the API server removes Authorization of a proxied request).
Unless TOKEN_MINT_BEARER is set (see below), the caller is REVIEWED (the cluster's TokenReview API): system:serviceaccount:<namespace>:cw-operator is served for worker, orchestrator, reader and switchboard; floor-controller / CW_FLOOR_CONTROLLER_SA only for orchestrator, reader and switchboard (any other role is refused); floor-heavy-executor / CW_HEAVY_EXECUTOR_SA only for lander.
The repository must be on CW_ALLOWED_REPOS (the launcher's own check), the role in PERMISSIONS_BY_ROLE, the body at most 4096 bytes,
and the body carries no other key. The answer is GitHub's own: the token, the repositories, the permissions and the expiry.
The App id and key are read by the commands CW_APP_ID_CMD and CW_APP_KEY_CMD (default: cat of the files mounted from the cluster Secret).
Refusals: 400 bad body or role, 401 no usable caller token, 403 repository or caller not allowed, 413 body too large, 502 GitHub or the
review could not be asked. Each has ONE line naming the reason and no value. The log has the method, the status and the reason only.
GET /healthz (query string ignored) is the one unauthenticated route: 200 {"ok": true}, never logged, no review or mint; every other GET and PUT/DELETE/PATCH is 405.
Static bearer (ACA): when TOKEN_MINT_BEARER is set, a shared secret replaces the TokenReview (operator account only, no lander); the full contract is in cloud/launcher/README.md, section "Static bearer (ACA)".
No file is written. Python standard library only.
"""
import datetime as dt
import hashlib
import hmac
import http.server
import json
import os
import re
import ssl
import sys
import threading
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app_token  # noqa: E402
import cloud_worker  # noqa: E402  (check_repo_allowed: the launcher's one allow-list check; importing it has no side effect)

MAX_BODY = 4096
KEYS = {"repo", "role"}
KEYS_MULTI = {"repos", "role"}
MULTI_ROLES = ("orchestrator", "reader", "switchboard")
MAX_REPOS = 20
_PROJECT_MINT_SCOPE = {}   # token -> (project_id, repos, role): a token is never served under two project_ids
_SCOPE_LOCK = threading.Lock()
MAX_SCOPE_ENTRIES = 4096   # installation tokens expire within the hour: the oldest bindings are dropped past this bound


def valid_project_id(value):
    return (isinstance(value, str) and 0 < len(value) <= 128 and ".." not in value
            and "/" not in value and "\x00" not in value and not any(c.isspace() for c in value)
            and bool(re.fullmatch(r"[A-Za-z0-9_.-]+", value)))
SA_DIR = "/var/run/secrets/kubernetes.io/serviceaccount"
REVIEW_URL = "https://kubernetes.default.svc/apis/authentication.k8s.io/v1/tokenreviews"


class ReviewUnavailable(Exception):
    """The review could not be asked (a 502)."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def cluster_review(token, url=REVIEW_URL, sa_dir=SA_DIR):
    """Ask the cluster who owns token: (authenticated, username). Raises ReviewUnavailable when it cannot be asked."""
    try:
        with open(os.path.join(sa_dir, "token")) as f:
            own = f.read().strip()
        ctx = ssl.create_default_context(cafile=os.path.join(sa_dir, "ca.crt"))
        body = json.dumps({"apiVersion": "authentication.k8s.io/v1", "kind": "TokenReview", "spec": {"token": token}}).encode()
        req = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Authorization": "Bearer " + own, "Content-Type": "application/json"})
        opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), _NoRedirect)
        with opener.open(req, timeout=15) as r:
            ans = json.loads(r.read(1_000_000))
        status = ans.get("status") or {}
        user = (status.get("user") or {}).get("username")
        return status.get("authenticated") is True, user if isinstance(user, str) else None
    except Exception:
        raise ReviewUnavailable()


class BearerMisconfigured(Exception):
    """TOKEN_MINT_BEARER is set but shorter than 32 characters."""


def static_bearer(env):
    """None when TOKEN_MINT_BEARER is unset or empty (TokenReview path); the value when len >= 32; else raises BearerMisconfigured."""
    value = env.get("TOKEN_MINT_BEARER")
    if not value:
        return None
    if len(value) < 32:
        raise BearerMisconfigured()
    return value


def mint_answer(target, role):
    """GitHub's own answer for ONE repository and the role's permissions (the steps of app_token.mint, which returns only the token).
    Exits through app_token.die() on any failure (SystemExit): the caller maps it to a 502."""
    targets = list(target) if isinstance(target, list) else [target]
    target = targets[0]
    names = [t.split("/", 1)[1] for t in targets]
    app_id = app_token.vault("CW_APP_ID_CMD", "cw-app-id").strip()
    if not app_id.isdigit():
        app_token.die("the app id must be a number")
    key = app_token.vault("CW_APP_KEY_CMD", "cw-app-key")
    now = int(dt.datetime.now(dt.timezone.utc).timestamp())
    b64 = app_token.b64
    head = b64(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    claims = b64(json.dumps({"iat": now - 30, "exp": now + 9 * 60, "iss": app_id}, separators=(",", ":")).encode())
    signing = "%s.%s" % (head, claims)
    jwt = signing + "." + b64(app_token.sign(key, signing.encode()))
    del key
    inst, _owner_id = app_token.find_installation(target, jwt)
    ans = app_token.github_json("POST", "/app/installations/%d/access_tokens" % inst, jwt,
                                {"repositories": names, "permissions": dict(app_token.PERMISSIONS_BY_ROLE[role])}, role=role)
    if not isinstance(ans, dict) or not isinstance(ans.get("token"), str) or not ans["token"]:
        app_token.die("the answer has no token")
    app_token.check_permissions(ans.get("permissions"), role)
    return ans


def handle(headers, body_length, read_body, review, env=None, mint_fn=None):
    """One request to /mint: (status, answer dict or None, reason line). `review(token)` returns (authenticated, username)."""
    env = os.environ if env is None else env
    mint_fn = mint_fn or mint_answer
    controller_sa = env.get("CW_FLOOR_CONTROLLER_SA") or ("system:serviceaccount:%s:floor-controller" % (env.get("CW_CLOUD_NAMESPACE") or "cw"))
    try:
        static = static_bearer(env)
    except BearerMisconfigured:
        return 503, None, "the static bearer is misconfigured"
    if body_length is None or body_length < 0:
        return 400, None, "the request has no usable length"
    if body_length > MAX_BODY:
        return 413, None, "the body is larger than %d bytes" % MAX_BODY
    raw = read_body(body_length)
    auth = headers.get("X-Caller-Token") or ""
    if static is not None:
        auth = headers.get("Authorization") or auth
        want = hashlib.sha256(static.encode()).digest()

        def review(token):   # replaces the cluster review: the static caller is the operator account
            ok = hmac.compare_digest(hashlib.sha256(token.encode()).digest(), want)
            return ok, "system:serviceaccount:%s:cw-operator" % (env.get("CW_CLOUD_NAMESPACE") or "cw")
    scheme, _, token = auth.partition(" ")
    token = token.strip()
    user = None
    if scheme != "Bearer" or not token:
        return 401, None, "no caller token"
    try:
        authenticated, user = review(token)
    except ReviewUnavailable:
        return 502, None, "the caller review could not be asked"
    if authenticated is not True:
        return 401, None, "the caller token is not accepted"
    if user not in (controller_sa, "system:serviceaccount:%s:cw-operator" % (env.get("CW_CLOUD_NAMESPACE") or "cw"), env.get("CW_HEAVY_EXECUTOR_SA") or ("system:serviceaccount:%s:floor-heavy-executor" % (env.get("CW_CLOUD_NAMESPACE") or "cw"))):
        return 403, None, "the caller is not the operator account"
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return 400, None, "the body is not JSON"
    if not isinstance(body, dict) or set(body) - {"project_id"} not in (KEYS, KEYS_MULTI):
        return 400, None, "the body must carry exactly repo and role, or repos and role"
    if "project_id" in body and not valid_project_id(body["project_id"]):
        return 400, None, "invalid project_id"
    multi = "repos" in body
    repo, role = (body["repos"] if multi else body["repo"]), body["role"]
    if not isinstance(role, str) or role not in app_token.PERMISSIONS_BY_ROLE:
        return 400, None, "unknown role"
    if multi and role not in MULTI_ROLES:
        return 400, None, "repos is only for the %s roles" % ", ".join(MULTI_ROLES)
    if user == controller_sa and role not in MULTI_ROLES:
        return 403, None, "the controller account may mint only the %s roles" % ", ".join(MULTI_ROLES)
    if user is not None and user != controller_sa:
        executor_sa = env.get("CW_HEAVY_EXECUTOR_SA") or ("system:serviceaccount:%s:floor-heavy-executor" % (env.get("CW_CLOUD_NAMESPACE") or "cw"))
        if (role == "lander") != (user == executor_sa):
            return 403, None, "only the heavy executor account may mint the lander role"
    if multi:
        if not isinstance(repo, list) or not 0 < len(repo) <= MAX_REPOS:
            return 400, None, "repos must be a list of 1 to %d repositories" % MAX_REPOS
        if not all(isinstance(r, str) and app_token.valid_target(r) for r in repo):
            return 400, None, "a repository is not OWNER/NAME"
        if len({r.split("/")[0].lower() for r in repo}) != 1:
            return 400, None, "the repositories must share one owner"
        checks = repo
    else:
        if not isinstance(repo, str) or not app_token.valid_target(repo):
            return 400, None, "the repository is not OWNER/NAME"
        checks = [repo]
    try:
        for r in checks:
            cloud_worker.check_repo_allowed(r, env)
    except cloud_worker.CloudError:
        return 403, None, "the repository is not on the allowed list"
    try:
        ans = mint_fn(repo, role)
    except SystemExit:
        return 502, None, "GitHub could not be asked or refused the mint"
    if "project_id" in body and isinstance(ans, dict):
        project_id, tok = body["project_id"], ans.get("token")
        with _SCOPE_LOCK:
            bound = _PROJECT_MINT_SCOPE.get(tok)
            if bound is not None and bound[0] != project_id:
                return 502, None, "token already bound to another project_id"
            _PROJECT_MINT_SCOPE.pop(tok, None)
            _PROJECT_MINT_SCOPE[tok] = (project_id, tuple(checks), role)
            while len(_PROJECT_MINT_SCOPE) > MAX_SCOPE_ENTRIES:
                del _PROJECT_MINT_SCOPE[next(iter(_PROJECT_MINT_SCOPE))]
        ans = dict(ans, project_id=project_id)
    return 200, ans, "served"


def make_server(review, port=8080, host="0.0.0.0", log=None, env=None, mint_fn=None, timeout=30):
    """A threading server (daemon threads). `log(line)` receives 'METHOD STATUS reason' and nothing else (default: stderr)."""
    emit = log or (lambda line: print(line, file=sys.stderr, flush=True))

    class Handler(http.server.BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(timeout)   # a request that promises more than it sends is dropped

        def log_message(self, *a):
            pass

        def _send(self, status, payload, reason):
            out = json.dumps(payload).encode() if payload is not None else (reason + "\n").encode()
            emit("%s %d %s" % (self.command, status, reason))   # logged before the client can see the answer
            self.send_response(status)
            self.send_header("Content-Type", "application/json" if payload is not None else "text/plain")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def do_POST(self):
            if self.path != "/mint":
                return self._send(404, None, "not found")
            try:
                n = int(self.headers.get("Content-Length"))
            except (TypeError, ValueError):
                n = None
            if n is not None and MAX_BODY < n <= 1_000_000:
                self.rfile.read(n)   # drained and dropped, so the refusal reaches the caller
            status, payload, reason = handle(self.headers, n, self.rfile.read, review, env, mint_fn)
            self._send(status, payload, reason)

        def _refuse(self):
            self._send(405, None, "method not allowed")

        def do_GET(self):
            if self.path.split("?", 1)[0] == "/healthz":
                # not logged (no emit): a platform probe hits this every few seconds
                out = b'{"ok": true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
                return
            self._refuse()

        do_PUT = do_DELETE = do_PATCH = _refuse

    class Server(http.server.ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, request, client_address):
            pass   # silences the standard library's report of an aborted connection: the service's own log line is the only one

    return Server((host, port), Handler)


def main():
    os.environ.setdefault("CW_APP_ID_CMD", "cat /etc/token-mint/app-id")
    os.environ.setdefault("CW_APP_KEY_CMD", "cat /etc/token-mint/app-key")
    try:
        static_bearer(os.environ)
    except BearerMisconfigured:
        print("token-service: TOKEN_MINT_BEARER is set but shorter than 32 characters", file=sys.stderr, flush=True)
        sys.exit(1)
    make_server(cluster_review).serve_forever()


if __name__ == "__main__":
    main()
