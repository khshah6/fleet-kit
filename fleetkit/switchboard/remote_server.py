"""Server for the cloud switchboard: bearer-authenticated JSON calls and a resumable SSE event stream.

Reused: remote_auth.TokenStore (token check) and state_store.SqliteStateStore, both imported lazily by main(). bin/cloud_channel_server.py is a bin/ module the layer rule keeps out; tests inject any append/read_from object.
New: make_server (POST /v1/call/<op>, GET /v1/events, GET /healthz), the ping handler and main. It speaks what remote_client.py sends and reads.
A token is never logged, put in an exception text or shown in a repr; a failing handler answers a generic 500 body.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = 100  # records read from the store per poll of the event stream
MAX_BODY = 1 << 20


def _make_handler_class(handlers, authenticate, store):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # no access log: it would carry request lines
            pass

        def _send(self, status, obj):
            data = json.dumps(obj).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _principal(self):
            """The principal, or None after answering: 401 for a bad credential, 500 when authenticate itself fails."""
            try:
                principal = authenticate(self.headers)
            except Exception as exc:  # the type only: never the headers or the token
                sys.stderr.write("remote_server: authenticate failed (%s)\n" % type(exc).__name__)
                self._send(500, {"error": "internal error"})
                return None
            if principal is None:
                self._send(401, {"error": "unauthorized"})
            return principal

        def _body(self):
            try:
                n = min(int(self.headers.get("Content-Length") or 0), MAX_BODY)
                value = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            except (ValueError, UnicodeDecodeError):
                return None
            return value

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if not path.startswith("/v1/call/"):
                return self._send(404, {"error": "not found"})
            principal = self._principal()
            if principal is None:
                return None
            handler = handlers.get(path[len("/v1/call/"):])
            if handler is None:
                return self._send(404, {"error": "unknown op"})
            body = self._body()
            if body is None:
                return self._send(400, {"error": "invalid json"})
            try:
                result = handler(principal, body)
            except Exception as exc:  # the type only: the body stays generic
                sys.stderr.write("remote_server: handler %s failed (%s)\n" % (path[len("/v1/call/"):], type(exc).__name__))
                return self._send(500, {"error": "internal error"})
            return self._send(200, result)

        def do_GET(self):
            path, _, query = self.path.partition("?")
            if path == "/healthz":
                return self._send(200, {"ok": True})
            if path != "/v1/events":
                return self._send(404, {"error": "not found"})
            if self._principal() is None:
                return None
            return self._events(_since(query))

        def _events(self, since):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                rows = store.read_from("events", since, PAGE)
                for seq, rec in rows:
                    self.wfile.write(("id: %d\ndata: %s\n\n" % (seq, json.dumps(rec))).encode("utf-8"))
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass  # the client went away
            except Exception as exc:  # headers are sent: log the type and end the stream
                sys.stderr.write("remote_server: event stream failed (%s)\n" % type(exc).__name__)

    return Handler


def _since(query):
    for part in query.split("&"):
        key, _, value = part.partition("=")
        if key == "since" and value.lstrip("-").isdigit():
            return max(int(value), 0)
    return 0


def make_server(host, port, handlers, authenticate, store):
    """A ThreadingHTTPServer (not started); `server.server_address[1]` is the bound port."""
    server = ThreadingHTTPServer((host, port), _make_handler_class(handlers, authenticate, store))
    server.daemon_threads = True
    return server


def _ping(principal, body):
    return {"pong": True}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="remote_server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--db", required=True)
    args = ap.parse_args(argv)
    from fleetkit.switchboard.remote_auth import TokenStore
    from fleetkit.switchboard.state_store import SqliteStateStore
    try:
        tokens = TokenStore.from_env(os.environ)
    except ValueError as exc:  # the text names the entry position only, never a token
        sys.stderr.write("remote_server: %s\n" % exc)
        return 2
    if not tokens._entries:
        sys.stderr.write("remote_server: FLEET_SWITCHBOARD_TOKENS holds no name:sha256hex entry\n")
        return 2
    store = SqliteStateStore(args.db)
    authenticate = tokens.authenticate
    server = make_server(args.host, args.port, {"ping": _ping}, authenticate, store)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
