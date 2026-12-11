# Plan: the cloud switchboard (plan format 2)

Status: spec only. No code ships with this document.

## Goals and non-goals

Goals:
- The fleet-switchboard daemon can run as a service in a container (Kubernetes or similar), backed by a durable store, while the local chief-of-staff session and the CLI clients reach it over authenticated HTTPS, with SSE for events.
- Zero workflow disruption: with no remote configured, every command behaves exactly as today.
- Unblocks a comms plugin and a cloud chief of staff, which need a reachable, authenticated endpoint.

Non-goals:
- No rewrite of decision logic; the operations keep their meaning and their JSON shape.
- No multi-tenant hosting and no user accounts: one fleet, a few tokens.
- No replacement of the terminal multiplexer integration: the pane-bound parts stay local (see Open questions).
- No Lean or Python code in this change.

## Current transport and state

Found by reading the code (file:function), not by running it. "unknown" marks what was not established.

Transport today:
- The CLI and the daemon are the same program, `bin/fleet-switchboard`. `main` (bin/fleet-switchboard:main) dispatches a command in-process; it does not call a daemon over a network. No HTTP server or HTTP client for the daemon was found: unknown whether any command asks the running daemon rather than reading state itself (the working assumption: commands read and write the state directory directly, and the daemon reads the same files).
- A local wake channel: a unix datagram socket `poke.sock` in the state directory (bin/fleet-switchboard: POKE_SOCKET, the poke server and the poke sender; mode 0600). The payload is the bytes `poke`; it carries no operation.
- The multiplexer link: `unix_socket_call` and `herdr_socket_path` (bin/fleet-switchboard) speak to the pane multiplexer over its unix stream socket. This is local by nature.
- The environment names `FLEET_SWITCHBOARD_STATE` (the state directory) and `KEPT_SOCKET_ENV` select state and the multiplexer socket.
- `daemon.json` (DAEMON_RECORD) records the daemon's pid and where its key came from. unknown: how a second host would find it.

State today: plain files in one state directory, written by the daemon and by CLI commands, some under `.lock` files:
- Registry and agents: the registry (bin/registry.py, `registry.read`/`upsert`), `retired.json` (RETIRED_FILE), `last-reports.json`, `pane-health.json`, `pane-exit.json`, `bare-panes.json`, `pane-undecidable.json`.
- Message delivery: `sent-keys.json` (bin/switchboard/engine.py: SENT_KEYS_FILE, the delivery ledger), `held-sends.json`, `blocked-held-sends.json`, `undelivered-wake.json`, `resumes.json`, `stream-resumes.json`.
- Decisions and gates: `decisions.json` (DECISIONS_FILE), `escalated-requests.json` (+ lock), `order-notices.json` (+ lock), `pr-notices.json` (+ lock), `impact-hold.json` (+ lock), `clear-notified.json`, `clear-reminded.json`, `clear-notice-pending.json`, `clear-heads.json`, `land-gate.json`, `plan-gates-state.json`, `policy-verdicts.json`.
- Queues and reminders: `launch-queue.jsonl` and `launch-queue.status.jsonl` (bin/switchboard/launch_queue.py, append-only, the last line of an id decides), `reminders.json` (+ lock; bin/switchboard/handoff.py), `reminder-repeats.json`, `report-riders.json` (+ lock), `gate-failopen.jsonl` (gate_spool.py).
- Observation caches and cursors: `github-read.json`, `github-watch.json`, `github-calls.json`, `pr-state.json`, `ci-record-status.json`, the `cloud-*` cursors, `alert-wake.json`, `red-ci.json`.
- Audit: `audit.jsonl` in each state directory (bin/fleet-switchboard around line 520).
- Cluster-local and not to be moved: `poke.sock`, the multiplexer socket, `docker-reap.json`, `temp-janitor-*.json`, `disk-guard.json`, `scratch-bound.json` (they describe one host).
- unknown: the complete list (the code names well over fifty state files; this inventory is the ones read, and the first server task must produce the exact table with a script).

## Target architecture

### Remote transport
- `POST /v1/call/<op>`: body is the JSON arguments of the operation `<op>` (the same name and arguments the CLI uses); the reply is the JSON the CLI would print, with an HTTP status (200 ok, 400 bad arguments, 401/403 auth, 409 version conflict, 429 rate limit, 5xx server). A request may carry `Idempotency-Key`; the server remembers it for a day and returns the first answer.
- `GET /v1/events?since=<seq>`: Server-Sent Events. Each event has `id: <seq>` (the append-log sequence number) and a JSON `data`. `since` (or `Last-Event-ID`) resumes after that sequence. A `retry:` field and a comment heartbeat every 15 s keep proxies from cutting the stream. A `since` older than the retained log answers 410 and the client re-reads state, then resumes from the head.
- `GET /healthz`: unauthenticated, 200 with `{"ok":true}` when the store answers; it never returns state.
- The server is a thin layer over the existing operation handlers; the handlers see a store instead of a directory (see the store).

### Authentication
- First slice: static bearer tokens. The server stores only a hash (SHA-256 of a token of at least 32 random bytes; a salted slow hash is not needed for high-entropy tokens), with a name, scopes (`read`, `call`, `admin`) and an expiry. Compare with a constant-time function (`hmac.compare_digest`). Tokens are listed, issued and revoked by an admin command; a token is shown once.
- Later slice: OIDC. A library-free validation is possible for the common case: fetch the provider's JWKS over HTTPS, cache it, verify an RS256 or ES256 signature, and check `iss`, `aud`, `exp`, `nbf`. The standard library has no RSA verification, so a small pure-Python RSA PKCS#1 v1.5 verify (modular exponentiation with `pow`) is feasible for RS256; ES256 needs elliptic-curve code, so the plan limits the library-free path to RS256 and otherwise allows one vetted dependency. Decision for the owner (open question 1).

### Durable state store interface
A narrow interface, so handlers do not care where bytes live:
- `get(key) -> (value, version)`; `put(key, value, expect_version) -> new version` or a conflict (optimistic concurrency); `delete`, `list(prefix)`.
- `append(log, record) -> seq` (monotonic per log) and `read(log, since, limit)`; the events feed and every `.jsonl` file above are logs.
- `lock(name, ttl)` is not offered: a `.lock` file becomes a `put` with a version check.
- First implementation: SQLite (one file on a persistent volume, WAL mode; a single replica). Second, later: a blob-backed implementation (object versions or ETags as the optimistic version; appends as numbered objects with a manifest); open question 2.
- A file-backed implementation over today's directory stays, so local mode is the same code path with the same bytes.
- State that must move: the registry, decisions, gates and holds, notices, the delivery ledger (sent-keys, held sends), reminders, the launch queue and its status, report riders, the audit log and the event log. State that stays local: see "Cluster-local" above.

### Local CLI client mode
- When `FLEET_SWITCHBOARD_URL` and `FLEET_SWITCHBOARD_TOKEN` are both set, a command sends the same operation to `POST /v1/call/<op>` and prints the reply as today. When either is unset, nothing changes: the local code path runs and no network call is made. Setting only one is an error that names the missing variable.
- Commands tied to a local pane (send into a pane, pane discovery) keep acting locally and call the remote for the state they need.
- The token is read from the environment or a mode-0600 file named by `FLEET_SWITCHBOARD_TOKEN_FILE`; never from a command-line argument.

### Offline resilience
- Retry with exponential backoff and jitter (1 s doubling to 60 s, a total budget per call) for network errors, 429 and 5xx; never for 4xx. Every retried call carries one Idempotency-Key.
- Fire-and-forget operations that are idempotent (a report, a note, an audit line) go to a local queue file, `~/.local/state/fleet-switchboard/outbox.jsonl`, when the remote is unreachable, and are replayed in order on the next success. Operations that need an answer fail with a clear message; they are never queued.
- The event client remembers the last sequence it handled and resumes from it; on 410 it re-syncs and says so on stderr.

### Zero-downtime migration
1. Export: a tool copies the state directory into the store (read-only on the source) and checks counts and hashes.
2. Dual-run: the local daemon stays the writer; the cloud service runs read-only against a copy, and a compare tool diffs the answers of read operations.
3. Read-through: clients with the variables set read from the cloud and still write locally, then write to both.
4. Cut-over checklist: the diff is empty for N days; a final export under a short write freeze; the cloud becomes the writer; clients get the variables; the local daemon is stopped but kept.
5. Rollback: unset the variables (local behaviour returns at once); replay the cloud append-logs written since the cut-over into the local directory with the export tool in reverse; verify with the compare tool.

## Security model
- Tokens are stored hashed, compared in constant time, shown once, and revocable; expiry is checked on each call.
- TLS ends at the ingress; the service listens on plain HTTP inside the cluster and refuses to start with a non-loopback bind and no `--behind-tls-ingress` acknowledgement. A client refuses `http://` URLs to a non-loopback host.
- No token, `Authorization` header or request body is logged; logs carry the token name, operation, status and duration. A test greps for this.
- Rate limits per token (a token bucket) and a body-size cap; failures of auth are counted and delayed.
- Scopes: `read` for GET and read operations, `call` for the rest, `admin` for token and migration operations.
- Operations that act on a host (pane, docker) are refused remotely.

## Task breakdown (parallel swarm)

| id | task | files (new unless said) | deps | acceptance |
|---|---|---|---|---|
| cs-auth | token store, hashing, scopes, constant-time check, admin commands | fleetkit/cloud_sb/auth.py, tests | none | hashes only on disk; wrong, expired and revoked tokens are refused; no token in any log line |
| cs-store | store interface, file-backed and SQLite implementations, contract tests | fleetkit/cloud_sb/store.py, store_sqlite.py | none | one contract suite passes for both; version conflict and log sequence tested |
| cs-state-map | the exact table of state files to store keys or logs, with the local-only list | docs/cloud-switchboard-state.md | none | a script lists every state file the code names; none unclassified |
| cs-server | HTTP server: /v1/call, /v1/events, /healthz, limits | fleetkit/switchboard/remote_server.py | cs-auth, cs-store | contract tests for status codes, SSE resume, idempotency key |
| cs-client | client mode and the outbox: retry, queue, event resume | fleetkit/cloud_sb/client.py | cs-server (the contract only) | unset variables change nothing; the outbox replays in order |
| cs-cli-state | wire the state commands (registry, decisions, gates, holds) | bin/fleet-switchboard (small hooks), parts | cs-client | each command gives the same output local and remote on a fixture |
| cs-cli-comms | wire send, report, notes, reminders, queue | same | cs-client | same; pane-bound parts stay local |
| cs-cli-admin | wire status, audit, config, token and migration commands | same | cs-client, cs-auth | same |
| cs-container | image, non-root user, volume, probes, example manifests | deploy/cloud-switchboard/ | cs-server | the image starts, answers /healthz, survives a restart with state |
| cs-migrate | export, compare, reverse-replay tools and the runbook | tools/cloud-switchboard-migrate, docs | cs-store, cs-state-map | a round trip is lossless on a fixture; rollback documented and tested |
| cs-observe | request metrics, structured logs without secrets, an event-lag gauge | fleetkit/cloud_sb/metrics.py | cs-server | metrics endpoint scoped `admin`; a secret-leak test |
| cs-fsm | the models and golden vectors in the Lean section | fsm/, fleetkit/fsm/tables/ | design settled | vectors match the Python implementation |

## Risks and open questions

Risks:
- The CLI and daemon share files today; hidden direct file reads would bypass the store (mitigation: cs-state-map and a test that fails on an unclassified state file).
- Lock files carry mutual exclusion today; moving to version checks can expose lost-update races (mitigation: contract tests, single replica first).
- Latency: commands that did several local reads now make several round trips (mitigation: batch reads into one call).
- Time skew between hosts affects expiry and reminders (mitigation: the server stamps time).

Open questions for the owner:
1. Which OIDC provider, and is a vetted dependency acceptable for ES256, or is RS256 only enough?
2. Blob storage or SQLite for production (SQLite needs one writer and a volume; blobs scale but make appends and versions harder)?
3. SSE or WebSocket for events (the plan chooses SSE: one direction, plain HTTP, easy resume; WebSocket only if a client needs to push).
4. Should pane-bound operations be proxied through a local agent so the cloud chief of staff can use them?
5. Retention of the event log, and the idempotency-key window.

## Lean FSM

This plan is stateful, so these machines are worth modelling (spec only; no Lean code now). The model layout and the golden-vector conventions are owned by docs/plans/lean-fsm-adoption.md (section 3.1); this section names only the cloud machines. Vectors live in `fleetkit/fsm/tables/`.

1. Connection and session lifecycle.
   - States: disconnected, connecting, authenticated, streaming, resyncing, backoff, revoked.
   - Events: connect, auth-ok, auth-denied, stream-open, event(seq), drop, gone-410, token-revoked, timeout.
   - Invariants: a stream delivers sequences in strictly increasing order with no gap unless resyncing; the last handled sequence never decreases; a revoked token never reaches streaming; backoff delay is non-decreasing until a success resets it and never exceeds the cap.
2. Offline queue lifecycle.
   - States per entry: queued, sending, acked, failed-permanent, dropped-expired.
   - Events: enqueue, replay-start, ack, network-error, 4xx, expire.
   - Invariants: entries replay in enqueue order; an entry is acked at most once (the idempotency key); a non-idempotent operation is never queued; an acked entry never returns to queued.
3. Migration phases.
   - States: local-only, exported, dual-run, read-through, cloud-writer, rolled-back.
   - Events: export-done, diff-clean, diff-dirty, cutover, rollback, freeze-begin, freeze-end.
   - Invariants: exactly one writer at any time; cut-over requires a clean diff and a freeze; rollback is possible from every phase after exported; no phase skips its predecessor.

Golden vectors: each machine gets a Lean spec under `fsm/` and its table is emitted by the shared export and regenerate-and-diff pipeline of docs/plans/lean-fsm-adoption.md (sections 3.3 and 3.4); the tables are named `cloud_connection`, `cloud_outbox` and `cloud_migration`.
