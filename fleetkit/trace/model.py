"""The span model of ask tracing: ids, kinds, the one record shape and its line codec. Pure: no file, clock or process.

A span record (schema version SCHEMA) is a JSON object:

    v, trace_id (32 hex), span_id (16 hex), parent_span_id (16 hex or null), name, kind,
    start_unix_nano (int), end_unix_nano (int or null while open), status ("open" | "ok" | "error"),
    attributes (a mapping of string keys to JSON values; the place to add figures later), events (a list; reserved).

A span may be written more than once (once when it opens, once when it closes): the stitcher keeps the newest record of a span id.
A reader ignores keys it does not know, so a later version adds keys without breaking an older reader.
"""
from __future__ import annotations

import hashlib
import json

SCHEMA = 1
LINE_MAX = 16 * 1024   # a longer encoded line is cut down to its identity fields: a span is never an essay

ASK, ORCHESTRATOR, WORKER = "ask", "orchestrator", "worker"
ACTIVE = "active"
BLOCKED_JUDGE, BLOCKED_HUMAN, BLOCKED_ENDED = "blocked.judge", "blocked.human", "blocked.ended_turn"
WAIT_CI, WAIT_ENV = "wait.ci", "wait.env"
STALL_KINDS = (BLOCKED_JUDGE, BLOCKED_HUMAN, BLOCKED_ENDED, WAIT_CI, WAIT_ENV)
PHASE_KINDS = (ACTIVE,) + STALL_KINDS
KINDS = (ASK, ORCHESTRATOR, WORKER) + PHASE_KINDS
STATUSES = ("open", "ok", "error")


def ask_key(repo, ask):
    return "%s#%d" % (repo, int(ask))


def trace_id(repo, ask):
    """The first 32 hex characters of sha256("ask:<repo>#<n>")."""
    return hashlib.sha256(("ask:" + ask_key(repo, ask)).encode("utf-8")).hexdigest()[:32]


def span_id(trace, key):
    """A deterministic 16-hex span id from the trace and a caller key (an agent name, or an agent, a kind and a start)."""
    return hashlib.sha256(("%s/%s" % (trace, key)).encode("utf-8")).hexdigest()[:16]


def nanos(seconds):
    return int(round(float(seconds) * 1_000_000_000))


def make_span(trace, key, name, kind, start, parent=None, end=None, status=None, attributes=None):
    """A span record. `start` and `end` are epoch seconds (end None: open). `key` makes the span id."""
    if kind not in KINDS:
        raise ValueError("unknown span kind %r" % (kind,))
    return {"v": SCHEMA, "trace_id": trace, "span_id": span_id(trace, key), "parent_span_id": parent, "name": str(name), "kind": kind,
            "start_unix_nano": nanos(start), "end_unix_nano": None if end is None else nanos(end),
            "status": status or ("open" if end is None else "ok"), "attributes": dict(attributes or {}), "events": []}


def closed(record, end, status="ok"):
    """A copy of `record` ended at `end` (epoch seconds)."""
    out = dict(record)
    out["end_unix_nano"] = nanos(end)
    out["status"] = status
    return out


def encode(record):
    """One JSON line (no newline). A line over LINE_MAX keeps the identity fields and the status and drops the attributes."""
    line = json.dumps(record, sort_keys=True, separators=(",", ":"), default=str)
    if len(line) > LINE_MAX:
        keep = {k: record.get(k) for k in ("v", "trace_id", "span_id", "parent_span_id", "name", "kind", "start_unix_nano", "end_unix_nano", "status")}
        keep["attributes"], keep["events"] = {"truncated": True}, []
        line = json.dumps(keep, sort_keys=True, separators=(",", ":"), default=str)
    return line


def decode(line):
    """The record of one line, or None when the line is not a well-formed span (corrupt, truncated, wrong shape). Never raises."""
    try:
        record = json.loads(line)
    except (ValueError, TypeError, RecursionError):
        return None
    if not isinstance(record, dict):
        return None
    trace, sid, start, end = record.get("trace_id"), record.get("span_id"), record.get("start_unix_nano"), record.get("end_unix_nano")
    if not (isinstance(trace, str) and isinstance(sid, str) and trace and sid and isinstance(record.get("name"), str)):
        return None
    if isinstance(start, bool) or not isinstance(start, int) or (end is not None and (isinstance(end, bool) or not isinstance(end, int))):
        return None
    if not isinstance(record.get("attributes", {}), dict):
        return None
    parent = record.get("parent_span_id")
    if parent is not None and not isinstance(parent, str):
        return None
    out = dict(record)
    out.setdefault("attributes", {})
    out.setdefault("kind", "")
    out.setdefault("events", [])
    out["status"] = record.get("status") if record.get("status") in STATUSES else ("open" if end is None else "ok")
    return out
