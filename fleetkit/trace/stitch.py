"""Stitch span records into one trace: merge the states of a span (the last line of a span id wins), link parents, order by start. Pure; tolerant of any record that decode accepted.

`stitch(records, now)` returns a dict:
    trace_id, spans (every span, ordered by start then id), children (span id -> its child spans, ordered), roots (spans with no known parent),
    start, end (epoch seconds; end is `now` while any span is open), open (the number of spans still open).
A span still open is shown ending at `now` (`end` of the span entry) and keeps `open: True`. Each span entry adds `start`, `end` and `seconds` to the record.
"""
from __future__ import annotations

from . import model


def _entry(record, now):
    start = record["start_unix_nano"] / 1e9
    open_ = record.get("end_unix_nano") is None
    end = max(now, start) if open_ else max(record["end_unix_nano"] / 1e9, start)
    out = dict(record)
    out.update(start=start, end=end, seconds=end - start, open=open_)
    return out


def stitch(records, now):
    merged = {}
    for record in records:
        merged[(record["trace_id"], record["span_id"])] = record   # the file is in write order: the newest state of a span is the last
    traces = sorted({k[0] for k in merged})
    chosen = traces[0] if traces else None   # one file holds one ask; a stray second trace id is dropped
    spans = sorted((_entry(r, now) for (t, _), r in merged.items() if t == chosen), key=lambda s: (s["start"], s["span_id"]))
    by_id = {s["span_id"]: s for s in spans}
    children, roots = {}, []
    for span in spans:
        parent = span.get("parent_span_id")
        if parent in by_id and parent != span["span_id"]:
            children.setdefault(parent, []).append(span)
        else:
            roots.append(span)
    return {"trace_id": chosen, "spans": spans, "children": children, "roots": roots,
            "start": min((s["start"] for s in spans), default=None), "end": max((s["end"] for s in spans), default=None),
            "open": sum(1 for s in spans if s["open"])}


def depth_first(trace):
    """(depth, span) rows, parents before children."""
    rows, seen = [], set()

    def walk(span, depth):
        if span["span_id"] in seen or depth > 32:   # a cycle in corrupt data ends here
            return
        seen.add(span["span_id"])
        rows.append((depth, span))
        for child in trace["children"].get(span["span_id"], ()):
            walk(child, depth + 1)

    for root in trace["roots"]:
        walk(root, 0)
    return rows


def phase_spans(trace):
    return [s for s in trace["spans"] if s.get("kind") in model.PHASE_KINDS]
