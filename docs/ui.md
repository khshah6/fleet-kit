# `fleet-switchboard ui`: the local web app

`fleet-switchboard ui [--port N] [--open]` starts a small web app on this machine. It shows the live fleet status (the Cockpit feed) and the permission
requests that wait on you, each with **Allow once** and **Deny** buttons. It is a separate process: if it is not running, the daemon costs what it
always did. It uses the Python standard library only, no npm and no outside address.

Open the address it prints (default `http://127.0.0.1:8765/`). Stop it with Ctrl-C.

## What it will and will not do

- It listens on `127.0.0.1` only. There is no host option. A port that is taken fails with one line; it never picks another address.
- It reads `decisions.json` and `cockpit.json` from the state directory with the shared bounded reader and never writes them. A source that cannot be read
  is shown as `unreadable` and keeps its last good view.
- It has ONE write route, `POST /api/answer` with `{"id": ..., "value": "allow"|"deny"}`. The server checks against a fresh read that the id is an open
  permission request of your own tier. Allow means once. It runs the existing `decisions answer` command as you (the daemon's judge applies to agents;
  your click is your own decision), and the audit line carries `via: ui`.
- Questions, issues, batches and other tiers are refused. A second click on a settled prompt answers 409.

## Traces and docs (phase 2, read-only)

- **Traces.** `GET /api/traces` lists the asks and `GET /api/trace?ask=owner/repo%23N` returns the spans of one ask; the page draws a waterfall from them
  (no outside library). Both wrap `fleetkit.trace.reader` (`list_traces`, `load_trace`) over `<state>/traces` with the fleet's trace scrub, and the
  strings are scrubbed again and cut to a length. The server never parses a trace file itself; the reader skips corrupt lines, refuses links and is bounded.
  The `ask` is exactly one `owner/repo#N`; anything else is 400.
- **Docs list.** `GET /api/docs` (GET only, no query) lists the allowed documents of the state docs directory, then the repository's: no link, pipe or other non-regular entry, only `.html .md .png .css .svg`, at most 200 entries, 4 directory levels and about a second; a missing directory gives an empty list with a `reason`. The page links each as `/docs/<path>`.
- **Docs.** `GET /docs/<path>` serves a local document from `<state>/docs/` first and the repository's `docs/` second (a name missing in the first is looked
  up in the second; a refusal never falls through). The path is decoded once; an empty segment, `.`, `..`, a backslash, a control character or an absolute
  path is 403; a link anywhere on the path, a directory, a pipe or any non-regular file is 403; a file over 2 MiB is 403; only `.html .md .png .css .svg`
  are served, anything else is 404. Each document carries `nosniff` and a CSP with `sandbox` and `default-src 'none'`: it cannot run a script or load an outside address.
- No new write route: a POST anywhere but `/api/answer` is 404.

## Protections

| Threat | Protection |
|---|---|
| Another machine | Bound to 127.0.0.1 |
| DNS rebinding | `Host` must be `127.0.0.1:<port>` or `localhost:<port>` on every request |
| Cross-site write | Own `Origin` required, `Content-Type: application/json`, a per-process random token in a custom header (constant-time compare); no CORS header, no cookie |
| Script injection | Text is inserted with `textContent`; CSP `default-src 'none'` with a per-response nonce; strings pass the Cockpit scrub |
| Overload | At most 5 streams, 4 KB bodies, one answer in flight, a 30 second bound on the answer command |

## Inputs and outside calls

| Input or call | Test | Mutant to run by hand |
|---|---|---|
| `Host` header | `TestUiRefusals.test_every_forged_request...` (wrong host), `test_a_wrong_host_is_refused_for_a_read_too` | make `host_ok` return True |
| `Origin` header | `TestUiRefusals` (wrong and missing origin) | drop the `origin_ok` line in `check_write_headers` |
| Token header | `TestUiRefusals` (none, wrong) | compare with `==` against an empty default |
| Request body (id, value) | `TestUiRefusals` (value, extra key, not JSON, too large), `TestUiOtherTiers` | accept any `value` |
| `decisions.json`, `cockpit.json` | `TestUiLive.test_an_unreadable_source...` | read with `open()` and follow links |
| The answer command (`decisions answer`) | `TestUiAnswerCommand`, `TestUiAnswer.test_a_failed_delivery...`, `TestAnswerARequest` (`via: ui`) | return success on a non-zero exit |
| The bind address | `TestUiBind` | bind `0.0.0.0` |
| `/api/trace` query `ask` | `TestUiTraces.test_no_trace_is_an_empty_answer_and_a_bad_ask_is_refused`, `TestUiPhase2Scope` | loosen `ASK_RE` to accept `..` |
| Trace files (via `fleetkit.trace.reader`) | `TestUiTraces` (corrupt line skipped, a link not read, scrub applied) | call `open()` on a `.jsonl` here instead of the reader |
| `/docs/<path>` | `TestUiDocs.test_every_path_trick...`, `test_a_file_over_the_cap...`, `test_a_link_in_the_repo_docs...` | join the path to the root without the per-part link check |
| `GET /api/docs` (listing; no input but the file names under the two docs roots) | `TestUiDocsList` (state first, no link or odd name, count and depth bound, missing root, slow clock, POST 404) | `follow_symlinks=True` in the walk, or drop `LIST_FILES_MAX` |
| A prompt's command text | `TestUiCommand` (kept to 2000 characters with newlines, `truncated` flag, scrubbed per line) | cut at `TEXT_MAX` again |
| Page script and style | `TestUiPolishPage` (nonce on every tag, no `innerHTML`, no outside address, one write route) | add an inline handler attribute |
| Docs response headers | `TestUiDocs.test_a_doc_of_each_root...` | drop the CSP header |

### Adversarial checklist, for the new routes

1. Failing branches: a missing reader is 503 with the cause; an unreadable trace or doc is an empty answer, 403 or 404, never a 500 or a partial body.
2. Stop: nothing new holds a resource across requests (each read opens, reads and closes).
3. Loops: the readers are bounded in files, bytes and 2 seconds; a doc read stops at the size cap; no retry.
4. Replay: both routes are idempotent reads.
5. Missing input: no traces directory is an empty list; no docs directory is a 404.
6. Secrets: the trace scrub runs inside the reader and again on the way out; the token is never in these routes.
7. Credentialed calls: none.
8. Untrusted parse: ask by regex, docs path by the rules above; no trace JSON parsed here.
9. Scope: GET only; every other method 405 or 404; no write route added.
10. Not touched: the daemon, the answer route, `decisions.json` and `cockpit.json`.
11. Live evidence: see the pull request.
12. Not done: no search, no docs index page, no Markdown rendering (served as plain text).
