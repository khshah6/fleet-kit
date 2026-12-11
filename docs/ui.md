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
