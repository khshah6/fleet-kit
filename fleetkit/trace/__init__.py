"""fleetkit.trace: local ask-level tracing (Phase 1: model, store, stitcher, summary). Standard library only.

A trace is one ask: its id is `trace_id(repo, ask)`, the first 32 hex characters of sha256("ask:<repo>#<n>"), so any process can name the
trace of an ask without a lookup. The spans are OTel-shaped (trace id, span id, parent, name, start and end in unix nanoseconds, a status,
an open `attributes` mapping and a reserved `events` list), one JSON line per span state, in state/traces/<repo>_<ask>.jsonl.

Modules: `model` (ids, span records, the line codec), `store` (buffered private append, bounded read, retention), `stitch` (lines -> a tree),
`summary` (the CLI text and JSON), `reader` (`list_traces`, `load_trace`: read-only, for a UI). Nothing here calls `gh`, OpenCode or the network, and nothing here knows the daemon: the caller hands over
what it has already read, a clock, and the redaction function.
Phase 2: `enrich` (turn and token figures as `attributes` keys of existing spans, read from OpenCode v2 lazily and cached when a worker retires) and `waterfall` (the
standalone HTML renderer over `stitch`); neither changes the schema.
"""
from __future__ import annotations

__all__ = ["enrich", "model", "reader", "store", "stitch", "summary", "waterfall"]
