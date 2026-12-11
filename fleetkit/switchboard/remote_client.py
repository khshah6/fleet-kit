"""Client for the cloud switchboard: bearer-authenticated calls with retry, an offline queue and resumable events.

Reused: nothing imported. fleetkit/swarm/client.py is bound to the swarm contract and Settings (one attempt, no retry, no queue, no stream), and bin/cloud_client.py is a bin/ module the layer rule keeps out; v2_transport.py only shapes bodies.
New: RemoteError, RemoteClient (call, enqueue_offline, flush, events) and client_from_env.
The token is only sent in the Authorization header; it is never logged, put in an exception text or shown in a repr.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

BACKOFF = (0.5, 1, 2)  # seconds slept before attempts 2, 3 and 4
TIMEOUT = 30


class RemoteError(Exception):
    """A call the server refused or could not answer (`status` is the HTTP status, None for a connection failure)."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class RemoteClient:
    def __init__(self, base_url, token, opener=None, sleep=None, queue_path=None):
        self._base = base_url.rstrip("/")
        self._token = token
        self._open = opener or urllib.request.urlopen
        self._sleep = sleep or time.sleep
        self._queue = queue_path

    def __repr__(self):
        return "RemoteClient(%r)" % self._base

    def _request(self, url, data=None):
        headers = {"Authorization": "Bearer " + self._token, "Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        return urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")

    def _once(self, op, body):
        req = self._request("%s/v1/call/%s" % (self._base, op), json.dumps(body).encode("utf-8"))
        try:
            with self._open(req, timeout=TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8") or "null")
        except urllib.error.HTTPError as exc:
            raise RemoteError("%s failed with status %s" % (op, exc.code), exc.code) from None
        except (urllib.error.URLError, OSError):
            raise RemoteError("%s: connection failed" % op) from None

    def call(self, op, body):
        """POST the call; retry connection errors and 5xx with backoff, never 4xx."""
        for attempt in range(len(BACKOFF) + 1):
            try:
                return self._once(op, body)
            except RemoteError as err:
                last = attempt == len(BACKOFF)
                if last or (err.status is not None and err.status < 500):
                    raise
                self._sleep(BACKOFF[attempt])

    def _need_queue(self):
        if not self._queue:
            raise RemoteError("offline queue not configured: pass queue_path")

    def enqueue_offline(self, op, body):
        self._need_queue()
        with open(self._queue, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"op": op, "body": body}) + "\n")

    def _queued(self):
        try:
            with open(self._queue, encoding="utf-8") as fh:
                return [l for l in fh.read().splitlines() if l.strip()]
        except FileNotFoundError:
            return []

    def _drop_delivered(self, done):
        """Rewrite the queue without its first `done` lines, re-read now so lines appended during the flush survive."""
        tmp = self._queue + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.writelines(l + "\n" for l in self._queued()[done:])
        os.replace(tmp, self._queue)

    def flush(self):
        """Replay the queue in order; keep the undelivered tail and raise RemoteError on the first failure. Returns the number delivered."""
        self._need_queue()
        lines = self._queued()
        done = 0
        try:  # a refused or unreachable item raises; the finally keeps it and the tail in the file
            for line in lines:
                item = json.loads(line)
                self.call(item["op"], item["body"])
                done += 1
        finally:
            if done:
                self._drop_delivered(done)
        return done

    def _stream(self, since):
        req = self._request("%s/v1/events?since=%d" % (self._base, since))
        with self._open(req, timeout=TIMEOUT) as resp:
            seq = None
            for raw in resp:
                line = raw.decode("utf-8").rstrip("\r\n")
                if line.startswith("id:"):
                    seq = int(line[3:].strip())
                elif line.startswith("data:") and seq is not None:
                    yield seq, json.loads(line[5:].strip())

    def events(self, since=0, max_reconnects=None):
        """Yield (seq, record); reconnect from the last seq, skipping anything not newer. A 4xx raises RemoteError."""
        last, failures = since, 0
        while True:
            try:
                for seq, rec in self._stream(last):
                    if seq > last:
                        last, failures = seq, 0
                        yield seq, rec
                failures += 1  # a clean end of the stream is a disconnect too
            except urllib.error.HTTPError as exc:
                if exc.code < 500:
                    raise RemoteError("event stream failed with status %s" % exc.code, exc.code) from None
                failures += 1
            except (urllib.error.URLError, OSError):
                failures += 1
            if max_reconnects is not None and failures > max_reconnects:
                raise RemoteError("event stream: connection failed") from None
            self._sleep(BACKOFF[min(failures, len(BACKOFF)) - 1])


def client_from_env(env, **kw):
    """A RemoteClient from FLEET_SWITCHBOARD_URL / _TOKEN, None when the URL is unset (local mode); RemoteError if only the token is missing."""
    url = (env.get("FLEET_SWITCHBOARD_URL") or "").strip()
    if not url:
        return None
    token = (env.get("FLEET_SWITCHBOARD_TOKEN") or "").strip()
    if not token:
        raise RemoteError("FLEET_SWITCHBOARD_URL is set but FLEET_SWITCHBOARD_TOKEN is not")
    return RemoteClient(url, token, **kw)
