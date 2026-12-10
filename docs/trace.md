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

## Turns, tokens and the HTML waterfall (Phase 2)

`fleet-switchboard trace <owner/repo#N> --html [PATH]` writes ONE self-contained HTML file (inline CSS and a small inline script, no outside address, no CDN) to `PATH` (default `trace-<repo>-<n>.html` in the current directory, mode 0600) and prints its path. It shows a waterfall of the spans with the stalls in red and a "stalls only" toggle. Every text in it is redacted and HTML-escaped; span data is laid out as markup, never embedded as script. The renderer is `fleetkit.trace.waterfall.render_html(trace, ask_name, scrub)`: it takes a `stitch.stitch` result and returns the document as a string, so a UI can reuse it.

Worker spans gain two attributes when a figure is known (an open mapping key, so the schema is unchanged and `v` stays 1):

| Attribute | Meaning |
|---|---|
| `turns` | the number of assistant messages of the worker's session |
| `usage` | `input`, `output`, `reasoning`, `cache_read`, `cache_write` and `total` token counts (named `usage` because the redaction replaces any key named like a credential) |

They are read from OpenCode v2 only off the hot path:

- once when a worker retires, cached in `state/traces/<repo>_<ask>.enrich.json` (mode 0600, kept 30 days). A worker in that file is never asked about again; when v2 could not answer, an `unavailable` entry is written so a retired worker is not retried either;
- lazily by `trace` (not with `--fast`) for a worker that is neither cached nor retired: one `message_list` call per worker, for that command only, not cached.

With no reachable client the output carries one line saying the figures are not shown. The daemon pass still makes no v2 call for tracing.
