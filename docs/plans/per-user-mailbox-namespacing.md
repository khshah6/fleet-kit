# Per-user mailbox namespacing (inventory and design)

Status: the local switchboard verbs are enforced (see "Local enforcement"); the cloud, plugin and migration parts are design only. Examples use the generic users `alice` and `bob`.
Lean exemption: wiring of a name prefix and an equality check on existing paths; no new lifecycle or state machine.

Method: `bin/fleet-switchboard` is assembled from `bin/fleet-switchboard.parts`; this plan cites functions and files only, no line numbers.

## 1. Inventory

WRITE = a recipient/mailbox/agent/pane name is put into a message or store. READ = a name is used to pick what is delivered or listed.

| Where (file:function) | W/R | Note |
|---|---|---|
| `bin/fleet-switchboard:cmd_send` / `_cmd_send` / `deliver_bounded` -> `engine.send` | W | `send <name>`: `args.name` is the recipient, looked up as a pane/agent name by bare string. |
| `bin/fleet-switchboard:_send_by_registry` (+ `endpoint_send`, `cloud_client`) | W | An agent with no pane goes to its registry endpoint (cloud); recipient is `args.name`, bare. Cloud only. |
| `bin/fleet-switchboard:cmd_report` | W | Report to the sender's boss (`reports_to`, a bare name, often `cos`). |
| `bin/fleet-switchboard:record_last_send`, `record_last_report`, `hold_send`, `note_held_send`, `release_held_sends` | W/R | State files keyed by bare recipient/sender names (held and rate-limited sends). |
| `bin/fleet-switchboard:cmd_decisions`, `decisions_report`, `format_decisions` | R | Lists decisions by tier (`cos`, `human`); tier `cos` is a tier name, labels use `<user>:awaiting-cos`. |
| `bin/fleet-switchboard:report_rider_facts`, `record_report_rider`, `read_pr_notices`, `notice_senders` | W/R | Notices and report riders addressed by agent name. |
| `bin/fleet-switchboard:undelivered_wakes`, `undelivered_wake_tick` | R | Wake/notification delivery to a named agent. |
| `bin/fleet-switchboard:inbox_human_prompts` | R | Reads one session's prompts. |
| `bin/fleet-switchboard:cmd_pending` | R | Lists pending mail for a name. |
| `bin/fleet-switchboard:fleet_record`, `send_brief`, `launch_agent`, `launch_headless` | W | The agent name is chosen at launch; `COS_NAME` is a constant; `tier_map` config names the cos/orchestrator agents. |
| `bin/fleet-switchboard:cos_label`-style helpers (the label helpers that call `getpass.getuser()`) | W | Labels are ALREADY user-prefixed (`<user>:awaiting-cos`, `<user>:orchestrator`). Mailboxes are not. |
| `plugins/fleet-hooks/index.js` (agent-name checks, `cosOrdersPathOf`) | W/R | Treats `cos` and lane names as special; orders file for cos. |
| `plugins/fleet-decisions-tui/decisions.mjs` | R | Sections by tier `cos`/`human`. |
| `bin/cloud_client.py:send`, `report` | W | Pod-side client; posts `{sender, recipient, key, text}`. Cloud only. |
| `bin/cloud_channel.py:handle` | W/R | Server decision: authenticates sender, checks `recipient` against `RECIPIENT` (`name` or `<ns>:name`), resolves it through `inbox.resolve` (see Cloud enforcement), stores via `inbox.put_if_absent(resolved, ...)`. Cloud only. |
| `bin/cloud_channel_server.py:make_server` (`POST /message`) | W | Listener in front of `handle`; `RESERVED` names refused. Cloud only. |
| `bin/cloud_hub.py:Inbox.put_if_absent` | R/W | Looks the recipient up in the agents file by bare name and delivers to that session; dedupe key `(recipient, key)`. Cloud only. |
| `bin/cloud_relay.py` (`POST /relay`, `/relay/pending`, `/relay/result/<id>`) and `cloud_relay_daemon.py` | W/R | pod -> hub -> daemon calls (report, prove, verdict, gates); pod is identified by its token. Cloud only. |
| `fleetkit/switchboard/remote_server.py` (`POST /v1/call/<op>`, `GET /v1/events`), `remote_client.py`, `remote_auth.py` | W/R | The "cloud switchboard" call/event channel; principal is the bearer-token name from `TokenStore.authenticate`. Only `ping` is registered today. Cloud only. |
| `fleetkit/switchboard/registry.py` | R | Endpoint registry rows by agent name. |
| `pane-relay` (see `cloud_relay` above and `engine.send`) | R | Relays calls to the pane named by the record. |

Pane/thread ids (herdr panes, session ids) are unique per host, not names; the leak is in NAMES.

## 2. Root cause

1. `cloud_channel.handle` proves the SENDER (`agent_of`: ServiceAccount in the pinned namespace, `sender != agent` is 403) but the RECIPIENT is only checked against the `NAME` pattern in `cloud_channel.py`. No relation to the sender's user is checked.
2. `cloud_hub.Inbox.put_if_absent(recipient, ...)` resolves the bare string in one global agents file, so `cos` is ONE mailbox for everyone sharing the hub. `cos` is not even in `RESERVED` in `cloud_channel_server.py`.
3. Locally, `engine.send`/`cmd_send` also resolve bare names; `COS_NAME` is a constant.
Path: bob's orchestrator runs `send cos <notice>` (or `report` to boss `cos`); it authenticates as bob's agent, passes `NAME`, and lands in the single `cos` entry, alice's.

## 3. Design

Namespace: `CW_USER_NAMESPACE` if set, else `getpass.getuser()`. Normalise: lowercase, only `[a-z0-9_.-]`, 1-32 chars, never `:`. Invalid (including a user name that normalises to empty) is a clear error (`NamespaceError: invalid user namespace`); never a silent fallback to another namespace.

Scoped name: `<ns>:<agent>`, e.g. `alice:cos`, `bob:cos`. A name already containing `:` is treated as already scoped and is not prefixed again (its namespace part is what the delivery rule checks).

Backwards compatibility:
- A legacy unscoped name sent or read by a caller resolves to the CALLER's namespace: `cos` from alice means `alice:cos`. A single-user install therefore works with no config change.
- Existing mailboxes, registry rows, agents-file keys and queued/held messages stored under bare names are treated as belonging to the namespace of the install's owner (the namespace resolved at first start after upgrade); readers try the scoped key first, then the bare key ONLY when the caller's namespace equals that owner namespace. They are not deleted or rewritten by the upgrade; a later migration step rewrites them (section 5).
- On the shared cloud hub there is no single owner: a bare recipient is refused (`UnscopedRecipient`) unless the server is configured with `legacy_namespace=<ns>`, which maps bare names to that one namespace.
- Config `tier_map` and `reports_to` keep bare names; they are scoped at use.

Delivery rule: a message is delivered only if the recipient's namespace equals the caller's (the sender's) namespace. Otherwise it is refused with `CrossNamespaceRefused` (cloud: HTTP 403 `cross-namespace recipient`; local: exit `EXIT_USAGE`), is audited, and is never rerouted to another mailbox.

Verbs/endpoints that get the check (from the inventory): `send`, `report`, the registry-endpoint send path, `pending`, `decisions` (listing filtered to the caller's namespace), pane-relay/relay commands, wake/notification delivery, report riders and PR notices, held-send state (`hold_send`, `release_held_sends`), `cloud_channel.handle`, `cloud_channel_server POST /message`, `cloud_hub.Inbox.put_if_absent`, `cloud_relay` endpoints, and any `remote_server` handler added later.

Cloud server-side enforcement: the claimed namespace must equal the authenticated identity's. Identity today: `cloud_channel.agent_of` takes the sender from a TokenReview ServiceAccount `system:serviceaccount:<k8s-namespace>:<name>` (the k8s namespace is pinned, not the user); `remote_server` takes a principal name from a sha256 token table (`TokenStore.authenticate`). Neither carries a user namespace today. OPEN QUESTION (Q1): where the user namespace of a principal comes from. Proposal: the token-table entry and the agent record gain a `namespace` field set by the operator; until then the server REFUSES scoped sends instead of trusting the client's claim.

Migration: (1) ship helper, accept both forms; (2) operator runs a one-shot rewrite of bare keys to `<owner-ns>:<name>`; (3) after one release, the hub refuses bare recipients.

Test plan (named cases):
- `test_namespace_env_wins_over_user`, `test_namespace_normalised`, `test_namespace_invalid_is_error_not_fallback`, `test_namespace_never_contains_colon`
- `test_scope_name_prefixes_bare`, `test_scope_name_keeps_scoped`
- `test_legacy_bare_resolves_to_caller_namespace`, `test_single_user_install_unchanged`, `test_legacy_stored_mail_read_only_by_owner`, `test_hub_refuses_bare_without_legacy_namespace`
- `test_send_cross_namespace_refused_named_error` (bob -> `alice:cos`), `test_bob_cos_notice_never_reaches_alice_cos`, `test_report_cross_namespace_refused`, `test_pending_and_decisions_filtered_to_caller`, `test_wake_delivery_same_namespace_only`
- `test_cloud_claimed_namespace_must_match_identity`, `test_cloud_dedupe_key_includes_namespace`
- Existing `bin/check-public-names` stays green (only `alice`/`bob`).

## 4. Slice plan

1. Pure helper (`fleetkit/switchboard/namespace.py`: `resolve_namespace`, `scope`, `split`, `check_delivery`, the error types) and its unit tests. No dependencies; lands first.
2. Local switchboard paths (`bin/fleet-switchboard.parts` parts for send/report/pending/decisions/wakes/held sends/riders, `plugins/fleet-hooks`, `plugins/fleet-decisions-tui`). Needs 1. Parallel with 3.
3. Cloud switchboard (`bin/cloud_channel.py`, `cloud_channel_server.py`, `cloud_hub.py`, `cloud_client.py`, `cloud_relay.py`, `fleetkit/switchboard/remote_*.py`, `registry.py`). Needs 1 and an answer to Q1. Parallel with 2.
4. Docs and migration (`docs/`, the rewrite tool, release note). Needs 2 and 3 designs; can be drafted in parallel.

## 5. Open questions for the owner

1. Q1: Should the user namespace of a cloud principal come from the operator-edited token table/agent record (proposed)?
2. Q2: Which namespace owns existing unscoped mail on a shared hub (a configured `legacy_namespace`, or refuse)?
3. Q3: Should the hub refuse bare recipients immediately, or after one release of grace?
4. Q4: Is a deliberate cross-namespace send ever allowed (an explicit allow-list), or never?
5. Q5: Should the `<user>:awaiting-*` labels and the new mailbox namespace share the one `CW_USER_NAMESPACE` setting?

## Local enforcement

This slice (owner-ordered, switchboard authority path) enforces the namespace on the LOCAL switchboard verbs only. `recipient_for_caller` in `bin/fleet-switchboard` calls `fleetkit/core/mailbox_ns.py`: a bare name is returned unchanged (a local fleet's records are keyed by bare names, so single-user installs need no change), a scoped name in the caller's namespace becomes its bare agent part, and a scoped name in another namespace raises `CrossNamespaceRefused`. An invalid `CW_USER_NAMESPACE` raises `NamespaceError` and never falls back. `send`, `report` and `pending` refuse with the named error on stderr and the usage-error status, before any delivery or state write (so held-send keys are always bare). `decisions` lists only entries whose agent is bare or in the caller's namespace. Nothing is rerouted.

Not in this slice: the cloud switchboard and its remote paths, plugins, the `<user>:awaiting-*` labels, a `legacy_namespace` setting and the loud warning for bare names, and any migration of existing records.

## Cloud enforcement

Ordered by the owner. This slice enforces namespaces on the cloud switchboard server side: `cloud_channel.handle`, the hub's
`POST /message` (through `cloud_channel_server`) and `cloud_hub.Inbox` (resolution and the dedupe key).

- **Sender namespace (Q1).** Read from the sender's own agents-file record, field `namespace` (operator-set). A record without
  one gets the server's `legacy_namespace` (env `FLEET_CLOUD_HUB_LEGACY_NAMESPACE`); unset means none.
- **Scoped recipient `<ns>:<agent>`.** Delivered only when `<ns>` is the sender's namespace; otherwise HTTP 403
  `cross-namespace recipient`, plus an audit line.
- **Bare recipient (Q3).** Resolved first as `<sender-namespace>:<name>`. Only a sender whose namespace equals `legacy_namespace`
  falls back to the bare key (one release, logged `DEPRECATED` warning), and never when that bare entry names another
  namespace. A sender with no namespace and no `legacy_namespace` is refused: 403 `unscoped sender and recipient`.
- **Q2/Q4.** Unscoped legacy mail belongs to `legacy_namespace` and is refused when none is set; a deliberate cross-namespace
  send does not exist. Refusals are never silent and never rerouted: named error, audit line, non-zero status.
- **Dedupe.** The `(recipient, key)` key uses the resolved scoped recipient. A bad namespace is 400 `invalid namespace: ...`, never 503.
- **Operator action.** Add a `namespace` field to every agent record, for example `"alice-orch": {..., "namespace": "alice"}`
  and a scoped entry `"alice:cos": {...}` (likewise `bob`). Until then a sender without it is refused with the 403 above and
  a log line, unless `legacy_namespace` is set.
- **Accepted exception.** `bin/cloud_channel.py` carries an inline copy of `normalize`, `scope` and `belongs` from
  `fleetkit/core/mailbox_ns.py`, because the pod image ships `bin/` only. Owner: the cloud switchboard. Removal condition: the
  image ships `fleetkit/`. `test_inline_helper_equals_core_helper` pins the two together.
- **Not done (next slices):** the cloud relay endpoints, wake and notification delivery, plugins, and migration of existing
  agents files. This slice is not the complete cloud story.

## Relay enforcement

Lookups of another principal's call or result by name or id (all in `bin/cloud_relay.py`, mirrored under `cloud/worker/bin/`):
`Relay.submit` (`by_call` join by `(pod, call_id)`), `Relay.list_pending` (`GET /relay/pending`) and `Relay.result` (`POST /relay/result/<id>`, pending id).

Enforced: a principal's namespace is its agents-file `namespace` (operator-set), else the hub's `FLEET_CLOUD_HUB_LEGACY_NAMESPACE`, else none.
Entries record the namespace of the pod that placed them. A pod joining an entry outside its namespace, or the daemon answering an id outside its
own namespace, gets 403 `cross-namespace recipient`, a warning log line, and the entry is left untouched. `GET /relay/pending` lists only the
caller's namespace. A malformed `namespace` is refused 403. A principal with no namespace reaches only its own entries (a daemon with none lists only unscoped entries).

Not enforced here: plugins, wake delivery, migration of existing agents files, and the `remote_server` token table (see open question).

Operator fields: `namespace` in each agents-file record (pods and the daemon); the hub's legacy-namespace setting.

OPEN QUESTION: `fleetkit/switchboard/remote_server.py` / `remote_client.py` / `remote_auth.py` were not changed in this slice; the token-table `namespace` field is not yet added. Remaining remote-channel paths are untouched and need a follow-up; one daemon credential serving several users needs an owner decision (today it serves exactly one namespace).

## Local wake and notice enforcement

The remaining local delivery paths use `recipient_for_caller`. State helpers (`record_last_send`, `record_last_report`, `record_report_rider`, `hold_send`, `note_held_send`, `release_held_sends`) key their state by the namespace-resolved name and RAISE `CrossNamespaceRefused`, `TypeError` or `NamespaceError` to the caller; they never return None or False for a refusal. Verb entry points turn the refusal into the named error and a usage status, as `send` does. Background ticks (`undelivered_wake_tick`) must not crash the daemon: they catch ONLY `CrossNamespaceRefused` for one item, write an audit event (`undelivered.skip_namespace`) and a stderr line, count the skip in the returned summary (`skip-namespace`), and continue; a non-string name or an invalid namespace is never a skip and raises. `report_rider_facts` leaves out riders for another namespace with a stderr line. `undelivered_wakes`, `inbox_human_prompts`, `read_pr_notices` and `notice_senders` are keyed by session or only list names, so they deliver nothing across users. The tick skip is a deliberate, audited design pending the owner's P11 ruling.
