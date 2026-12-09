# Ask tracing

`fleet-switchboard trace <owner/repo#N> [--fast] [--json]` prints one ask's phase durations, its biggest stalls and (without `--fast`) a timeline, read from a local file. The daemon writes the spans from what each pass already read: it makes no `gh` or OpenCode call for tracing and nothing is posted to GitHub. `FLEET_TRACE=off` turns the writer off.

## Files

`state/traces/<repo>_<ask>.jsonl`, mode 0600, one JSON span per line. A span is written when it opens and again when it closes; the last line of a span id is its state. Kept 30 days, at most 10 MB per ask, gzipped (`.jsonl.gz`) once the ask closes or nobody has written to it for a day.

## Span keys

| Key | Meaning |
|---|---|
| `trace_id` | the first 32 hex characters of sha256 of `ask:<repo>#<n>` |
| `span_id`, `parent_span_id` | 16 hex characters, deterministic; the parent is null for the ask root |
| `name`, `kind` | `kind` is `ask`, `orchestrator`, `worker`, `active`, `blocked.judge`, `blocked.human`, `blocked.ended_turn`, `wait.ci` or `wait.env` |
| `start_unix_nano`, `end_unix_nano` | integers; the end is null while the span is open |
| `status` | `open`, `ok` or `error` |
| `attributes` | an open mapping (agent, role, block kind, outcome today; turn and token figures later) |
| `events` | a reserved list |
| `v` | the schema version |

A reader ignores keys it does not know. Spans returned by `load_trace` also carry `start`, `end` and `seconds` (epoch seconds) and `open`.

## Readers for a UI

`fleetkit.trace.reader.list_traces(directory, scrub, now)` returns `[{ask, trace_id, start, duration, stalls}]` and `load_trace(directory, ask, scrub, now)` returns the span list. `directory` is `state/traces`. Both are read-only, bounded in files, bytes and time, refuse links, skip corrupt lines and never raise. The writer redacts before writing; pass `scrub` to redact again on the way out.
