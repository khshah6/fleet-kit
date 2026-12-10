"""`fleet-switchboard ui`: a local web app over the files the daemon already writes. A separate process, never part of the daemon.

* It binds 127.0.0.1 only (there is no host option), checks every request's Host, and answers a write only with the right Origin, content type and token.
* It reads $STATE/decisions.json and $STATE/cockpit.json with the shared bounded reader (`cloud_worker.read_record_file`: no link, regular file, size cap),
  once a second, only when the file's size or time changed. An unreadable source keeps its last good view and says "unreadable". It never writes either file.
* Live updates are Server-Sent Events: one snapshot at connect and one per change; at most `STREAMS_MAX` streams.
* ONE write route, `POST /api/answer`: allow or deny of an open permission request of the owner's tier, checked against a fresh read, delivered by the
  existing `decisions answer` command (a human click is the owner's own decision; the command audits it before and after, with `via: ui`). Allow means once.
* No outside call, no credential, no external URL: the page is one inline asset drawn with textContent.

Python 3.9 standard library only.
"""
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import cloud_worker  # noqa: E402  (the shared bounded reader of a state file)
import ui_view  # noqa: E402

BIND = "127.0.0.1"
DEFAULT_PORT = 8765
STATE_FILES = {"decisions": "decisions.json", "cockpit": "cockpit.json"}
FILE_MAX_BYTES = 4 * 1024 * 1024
TICK_SECONDS = 1.0
STREAMS_MAX = 5
KEEPALIVE_SECONDS = 15
ANSWER_TIMEOUT = 30
ANSWER_LOCK_WAIT = 35
VIA_ENV = "FLEET_ANSWER_VIA"     # read by `decisions answer`: the audit line says `via: ui`
HEADERS = {
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store", "X-Frame-Options": "DENY",
}

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Fleet</title>
<style nonce="@@NONCE@@">
body{font:14px system-ui,sans-serif;margin:1.5rem;max-width:60rem}h2{margin-top:1.5rem}
.row{border:1px solid #888;border-radius:6px;padding:.5rem .75rem;margin:.4rem 0;display:flex;gap:.75rem;align-items:center}
.row span.t{flex:1}button{padding:.3rem .8rem;cursor:pointer}.bad{color:#b00}.dim{color:#666}
</style></head><body>
<h1>Fleet</h1><div id="sources" class="dim">connecting...</div>
<h2>Waiting on you</h2><div id="prompts"></div>
<h2>Live fleet status</h2><div id="cards"></div>
<script nonce="@@NONCE@@">
const TOKEN = "@@TOKEN@@";
const $ = (id) => document.getElementById(id);
function el(tag, text, cls) { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; }
async function answer(id, value, row) {
  row.querySelectorAll("button").forEach((b) => { b.disabled = true; });
  const note = row.querySelector(".note");
  try {
    const r = await fetch("/api/answer", {method: "POST", headers: {"Content-Type": "application/json", "X-Fleet-Token": TOKEN},
                                          body: JSON.stringify({id: id, value: value})});
    const j = await r.json();
    note.textContent = j.message || String(r.status);
    note.className = "note " + (r.ok ? "dim" : "bad");
  } catch (e) { note.textContent = "request failed"; note.className = "note bad"; }
}
function draw(s) {
  const src = Object.entries(s.sources).map(([k, v]) => k + ": " + v).join("  ");
  $("sources").textContent = src + (s.produced_at ? "  (feed " + s.produced_at + ")" : "");
  const p = $("prompts"); p.replaceChildren();
  if (!s.prompts.length) p.append(el("div", "Nothing is waiting on you.", "dim"));
  for (const x of s.prompts) {
    const row = el("div", undefined, "row");
    row.append(el("span", x.title || x.id, "t"), el("span", x.agent, "dim"));
    const a = el("button", "Allow once"), d = el("button", "Deny");
    a.onclick = () => answer(x.id, "allow", row); d.onclick = () => answer(x.id, "deny", row);
    row.append(a, d, el("span", "", "note"));
    p.append(row);
  }
  const c = $("cards"); c.replaceChildren();
  for (const [name, items] of Object.entries(s.cards)) {
    c.append(el("h3", name + " (" + items.length + ")"));
    for (const it of items) c.append(el("div", Object.values(it).filter((v) => v !== "").join("  \\u00b7  "), "row"));
  }
}
const es = new EventSource("/events");
es.onmessage = (m) => draw(JSON.parse(m.data));
es.onerror = () => { $("sources").textContent = "disconnected: reload to retry"; };
</script></body></html>
"""


class Sources:
    """The two state files: re-read only when their (size, mtime) changed, each keeping its last good document. `version` rises with every change."""

    def __init__(self, state_dir, scrub, clock=time.time):
        self.dir, self.scrub, self.clock = state_dir, scrub, clock
        self.good, self.status, self.seen = {}, {}, {}
        self.settled = set()
        self.version, self.snapshot = 0, None
        self.cond = threading.Condition()

    def _signature(self, name):
        try:
            st = os.lstat(os.path.join(self.dir, STATE_FILES[name]))
            return (st.st_size, st.st_mtime_ns)
        except OSError:
            return None

    def read_now(self, name):
        doc, problem = cloud_worker.read_record_file(os.path.join(self.dir, STATE_FILES[name]), FILE_MAX_BYTES)
        if problem is None:
            self.good[name], self.status[name] = doc, "ok"
        else:
            self.status[name] = "unreadable"
        return doc

    def refresh(self, force=False):
        """Re-read what changed and, if anything did, publish a new snapshot. Returns True when it published."""
        changed = force
        for name in STATE_FILES:
            sig = self._signature(name)
            if force or sig != self.seen.get(name) or name not in self.status:
                self.seen[name] = sig
                self.read_now(name)
                changed = True
        if not changed:
            return False
        self.publish()
        return True

    def publish(self):
        snap = ui_view.shape_snapshot(self.good.get("decisions"), self.status.get("decisions", "unreadable"), self.good.get("cockpit"),
                                      self.status.get("cockpit", "unreadable"), self.scrub, self.settled, int(self.clock()))
        with self.cond:
            if snap != self.snapshot:
                self.snapshot, self.version = snap, self.version + 1
                self.cond.notify_all()

    def fresh_decisions(self):
        """A fresh read for the write route (not the cached view): the list, or Refusal when the file cannot be read."""
        doc = self.read_now("decisions")
        decisions = doc.get("decisions") if isinstance(doc, dict) else None
        if not isinstance(decisions, list):
            raise ui_view.Refusal(503, "decisions.json is unreadable: nothing was sent")
        return decisions


def run_answer_command(entry, ident, value, env=None):
    """(ok, one line) of `decisions answer <id> <allow|deny>` run as the owner's plain shell with the audit marker `via: ui`. Bounded in time."""
    env = dict(os.environ if env is None else env)
    env[VIA_ENV] = "ui"
    try:
        done = subprocess.run([sys.executable, entry, "decisions", "answer", ident, value], capture_output=True, text=True,
                              timeout=ANSWER_TIMEOUT, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as err:
        return False, "the answer command did not finish (%s)" % type(err).__name__
    text = " ".join(((done.stdout if done.returncode == 0 else done.stderr) or "").split())
    return done.returncode == 0, text[:200] or ("exit %d" % done.returncode)


class Server:
    """The listening server and what the handlers share: the token, the sources, the answer lock and the stream count."""

    def __init__(self, state_dir, scrub, answer, port=DEFAULT_PORT, tick=TICK_SECONDS, clock=time.time):
        self.sources = Sources(state_dir, scrub, clock)
        self.answer, self.tick = answer, tick
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.streams = threading.BoundedSemaphore(STREAMS_MAX)
        self.stop = threading.Event()
        self.httpd = ThreadingHTTPServer((BIND, port), make_handler(self))   # an address in use raises OSError: the caller says it in one line
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.sources.refresh(force=True)

    def poll_loop(self):
        while not self.stop.wait(self.tick):
            try:
                self.sources.refresh()
            except Exception:   # a bad read never stops the view
                pass

    def handle_answer(self, ident, value):
        """(status, message) of one answer: a fresh read, the scope check, one delivery at a time, a repeat is 'already settled'."""
        if not self.lock.acquire(timeout=ANSWER_LOCK_WAIT):
            return 409, "another answer is in flight"
        try:
            try:
                decisions = self.sources.fresh_decisions()
                ui_view.answerable(decisions, ident, self.sources.settled)
            except ui_view.Refusal as refusal:
                return refusal.status, refusal.reason
            ok, line = self.answer(ident, value)
            if not ok:
                return 502, "not delivered, the prompt stays open: %s" % line
            self.sources.settled.add(ident)
            self.sources.publish()
            return 200, line or "answered"
        finally:
            self.lock.release()

    def serve(self):
        threading.Thread(target=self.poll_loop, daemon=True).start()
        try:
            self.httpd.serve_forever(poll_interval=0.2)
        finally:
            self.close()

    def close(self):
        self.stop.set()
        with self.sources.cond:
            self.sources.cond.notify_all()
        self.httpd.server_close()


def make_handler(server):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "fleet-ui"

        def log_message(self, *args):   # never logs a request line: no token in a log
            pass

        def _send(self, status, body, ctype="application/json", extra=None):
            raw = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            for k, v in dict(HEADERS, **(extra or {})).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def _json(self, status, message):
            self._send(status, json.dumps({"message": message}))

        def _host_ok(self):
            if not ui_view.host_ok(self.headers.get("Host"), server.port):
                self._json(403, "wrong Host")
                return False
            return True

        def do_GET(self):
            if not self._host_ok():
                return
            path = self.path.split("?", 1)[0]
            if path == "/":
                nonce = secrets.token_urlsafe(16)
                page = PAGE.replace("@@NONCE@@", nonce).replace("@@TOKEN@@", server.token)
                csp = "default-src 'none'; script-src 'nonce-%s'; style-src 'nonce-%s'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" % (nonce, nonce)
                self._send(200, page, "text/html", {"Content-Security-Policy": csp})
            elif path == "/api/snapshot":
                self._send(200, json.dumps(server.sources.snapshot))
            elif path == "/events":
                self._events()
            else:
                self._json(404, "not found")

        def _events(self):
            if not server.streams.acquire(blocking=False):
                self._json(503, "too many streams")
                return
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                for k, v in HEADERS.items():
                    self.send_header(k, v)
                self.end_headers()
                self.close_connection = True
                seen, last = -1, time.monotonic()
                cond = server.sources.cond
                while not server.stop.is_set():
                    with cond:
                        if server.sources.version == seen:
                            cond.wait(timeout=1.0)
                        version, snap = server.sources.version, server.sources.snapshot
                    if version != seen:
                        self.wfile.write(("data: %s\n\n" % json.dumps(snap)).encode("utf-8"))
                        seen, last = version, time.monotonic()
                    elif time.monotonic() - last > KEEPALIVE_SECONDS:
                        self.wfile.write(b": keepalive\n\n")
                        last = time.monotonic()
                    self.wfile.flush()
            except (OSError, ValueError):
                pass   # the client went away
            finally:
                server.streams.release()

        def do_POST(self):
            if self.path.split("?", 1)[0] != "/api/answer":
                self._json(404, "not found")
                return
            try:
                ui_view.check_write_headers(self.headers, server.port, server.token)
                try:
                    length = int(self.headers.get("Content-Length") or "")
                except ValueError:
                    raise ui_view.Refusal(400, "Content-Length is required") from None
                if length < 0 or length > ui_view.BODY_MAX:
                    raise ui_view.Refusal(400, "the body is too large")
                ident, value = ui_view.parse_answer(self.rfile.read(length))
            except ui_view.Refusal as refusal:
                self.close_connection = True
                self._json(refusal.status, refusal.reason)
                return
            status, message = server.handle_answer(ident, value)
            self._json(status, message)

        def do_PUT(self):
            self._json(405, "method not allowed")

        do_DELETE = do_PATCH = do_PUT

    return Handler


def serve(state_dir, scrub, entry, port=DEFAULT_PORT, open_browser=False, out=sys.stdout, err=sys.stderr):
    """Run until SIGINT or SIGTERM. Exit code: 0 a clean stop, 1 when the port cannot be bound (one line, no fallback to another port or address)."""
    import signal
    try:
        server = Server(state_dir, scrub, lambda ident, value: run_answer_command(entry, ident, value), port)
    except OSError as exc:
        err.write("fleet-switchboard: ui: cannot listen on %s:%d (%s): is another ui running? Use --port\n" % (BIND, port, exc.strerror or exc))
        return 1
    url = "http://%s:%d/" % (BIND, server.port)
    out.write("fleet-switchboard ui: %s (this machine only; Ctrl-C stops it)\n" % url)
    out.flush()
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.httpd.shutdown, daemon=True).start())
    if open_browser:
        import webbrowser
        webbrowser.open(url)
    try:
        server.serve()
    except KeyboardInterrupt:
        server.close()
    return 0
