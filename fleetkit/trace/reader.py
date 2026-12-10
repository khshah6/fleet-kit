"""Two read-only readers of the trace directory for a consumer such as a UI: `list_traces` and `load_trace`. Standard library only.

Both take the traces directory itself (`<state>/traces`), refuse links and anything that is not a regular file, skip corrupt lines, and are bounded:
at most MAX_FILES files, ASK_CAP_BYTES per file (a `.gz` is expanded up to READ_CAP_BYTES) and READ_SECONDS of time per call. They make no write.
`scrub` (a function of a string or a mapping, the caller's redaction) is applied to every string handed back, over what the writer already redacted.
They never raise: an unreadable directory or file is an empty answer.
"""
from __future__ import annotations

import os
import stat
import time

from . import model, stitch, store

MAX_FILES = 500
READ_SECONDS = 2.0


def _identity(value):
    return value


def _names(directory):
    """The regular trace files of `directory` (a `.jsonl` or `.jsonl.gz`), newest first, at most MAX_FILES; a link or other kind of entry is left out."""
    found = []
    try:
        for name in os.listdir(directory):
            if not (name.endswith(".jsonl") or name.endswith(".jsonl.gz")):
                continue
            info = os.lstat(os.path.join(directory, name))
            if stat.S_ISREG(info.st_mode):
                found.append((info.st_mtime, name))
    except OSError:
        return []
    return [name for _, name in sorted(found, reverse=True)[:MAX_FILES]]


def _ask_of(records, stem):
    for record in records:
        attrs = record.get("attributes") or {}
        if record.get("kind") == model.ASK and isinstance(attrs.get("repo"), str) and isinstance(attrs.get("ask"), int):
            return model.ask_key(attrs["repo"], attrs["ask"])
    return stem


def list_traces(directory, scrub=_identity, now=None):
    """[{ask, trace_id, start, duration, stalls}], newest file first. `start` is epoch seconds, `duration` the wall seconds (an open span ends at `now`),
    `stalls` is {"count": n, "seconds": s} over the stall spans. An ask with a plain file and an archive appears once."""
    now = time.time() if now is None else now
    deadline, seen, out = time.monotonic() + READ_SECONDS, {}, []
    for name in _names(directory):
        if time.monotonic() > deadline:
            break
        stem = name[:-len(".jsonl.gz")] if name.endswith(".gz") else name[:-len(".jsonl")]
        got = store.read_path_records(os.path.join(directory, name))
        if got is None or not got[0]:
            continue
        seen.setdefault(stem, []).extend(got[0])
    for stem, records in seen.items():
        trace = stitch.stitch(records, now)
        if not trace["spans"]:
            continue
        stalls = [s for s in trace["spans"] if s.get("kind") in model.STALL_KINDS]
        out.append({"ask": scrub(_ask_of(records, stem)), "trace_id": trace["trace_id"], "start": trace["start"], "duration": round(trace["end"] - trace["start"], 3),
                    "stalls": {"count": len(stalls), "seconds": round(sum(s["seconds"] for s in stalls), 3)}})
    return out


def load_trace(directory, ask, scrub=_identity, now=None):
    """The spans of one ask (`owner/repo#N`) as a list of dicts ordered by start: each is the span record (see docs/trace.md) with `start`, `end` and `seconds`
    (epoch seconds) and `open` added, strings scrubbed. [] when the ask has no readable trace."""
    now = time.time() if now is None else now
    try:
        repo, _, number = str(ask).rpartition("#")
        stem = store.file_stem(repo, int(number))
    except (ValueError, TypeError):
        return []
    records = []
    for name in (stem + ".jsonl.gz", stem + ".jsonl"):
        path = os.path.join(directory, name)
        try:
            if not stat.S_ISREG(os.lstat(path).st_mode):
                continue
        except OSError:
            continue
        got = store.read_path_records(path)
        if got is not None:
            records += got[0]
    spans = stitch.stitch(records, now)["spans"]
    return [dict(span, name=scrub(span["name"]), attributes=scrub(span.get("attributes") or {})) for span in spans]
