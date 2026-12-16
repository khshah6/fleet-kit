# Architecture of the switchboard
This document is the single source for the units of the switchboard: what each one is for, and what it may depend on. `tests/switchboard/test_architecture.py` reads the tables below and checks them against the code; `bin/test-switchboard` runs that test. Part of ask #1092 (split the switchboard into units of a size a person can read whole, each with one job).

A **unit** is a file: the entry `bin/fleet-switchboard`, a part under `bin/switchboard/` (assembled by the entry into one namespace, listed in `bin/fleet-switchboard.parts`), or a flat module `bin/<name>.py` (loaded by the entry with `load_module("<name>")` or imported by another module). The unit column holds the path relative to `bin/`.

## Rules

1. Every unit has a layer (the table below). A unit may depend on its own layer or a lower one, and on the units named in its **Also may use** column. Nothing else.
2. A dependency is derived, never declared. For a part or the entry it is a name the unit uses that another unit defines at its top level (the parts share one namespace); a name the entry imports and a part relies on is counted apart (kind `entry-import`). For a flat module it is an `import` of another `bin/*.py` module, or `load_module` of one from the daemon.
3. Two units of one layer may not depend on each other in a cycle.
4. No unit file is over 1,500 lines, and no test file (`bin/test-*` and `tests/switchboard/**`) over 2,500 lines.
5. A name two units define and a third reads is an ambiguous owner: which one is meant is not decided by the code, so it is a violation (kind `ambiguous`; the row's To is the owners joined by `+`).
6. Every file of `bin/*.py`, `bin/switchboard/*.py` and the entry is a row of the unit table, and every row is a file.
7. Today's code breaks some of these rules: the daemon grew as one namespace. Each break is a row of **Known violations**, with its count. A violation that is not a row fails the test; a row with no violation left fails the test (delete it); a dependency count that is not exactly its row's number fails the test (more is a new break; fewer means the row is written lower, and the message names the number). The two `size` rows (the entry and `bin/test-switchboard`) are ceilings with headroom: a file within its ceiling passes, a file over it fails with the number to write and what to do, and a row more than 3,000 lines above its file fails with the lower number to write. The list only shrinks. It must end empty. A move that lowers a count lowers its row in the same pull request.

## Where a new test goes

A new file `tests/switchboard/test_<unit>.py` is preferred, named for the unit it is about, and it is picked up by `bin/test-switchboard` like `test_architecture.py`. Every `tests/switchboard/test_*.py` must be imported and have a class bound at module level by `bin/test-switchboard`, or be listed with a reason of 20 or more characters in `tests/switchboard/test_wired_tests.py`. Appending to `bin/test-switchboard` is allowed until the test split empties it, within the size row's headroom; when a change would go past the ceiling, the test names where the new tests go (a file under `tests/switchboard/`) or which row to lower.

## Layers

The **Holds** column is descriptive: only the layer numbers are enforced.

| Layer | Name | Holds |
|---|---|---|
| 0 | base | pure rules and helpers that read nothing of the outside world |
| 1 | clients | the one client for each outside system, nothing else |
| 2 | facts | read the world into facts and records |
| 3 | engine | derive, decide, deliver |
| 4 | passes | one daemon pass each, built on the engine and the facts |
| 5 | domains | one command family each, with its parser registrar |
| 6 | entry | `bin/fleet-switchboard`: parser, dispatch and, until the move is done, what has not moved |

## Units

| Unit | Layer | Job | Also may use |
|---|---|---|---|
(The unit rows are not here: each unit is one file `docs/architecture/units/<unit>.row`, so two changes that add units never edit the same line; see `docs/architecture/units/README.md`. The test reads them as this table's rows.)

## The clear's closure follows the parts

The delegated clear refuses a pull request that changes a definition of "the clear's closure" (`bin/delegated_clear.py`, `closure`). The closure is derived over the assembled daemon: the entry plus every part of `bin/fleet-switchboard.parts`, as one namespace. `tools/derive-closure --write` lists in `docs/review-laws/impact-matrix.json` each part that holds a closure definition OR a module-level binding or import the closure reads (`closure_files`), with the definitions as `module_roots[part]` (empty for a part that holds only a binding: listing the part is what refuses an edit of it); `--check` fails in both directions (a name or part missing, a name or part extra) and names the part and the name. A new part is in by derivation, not by a hand list. The manifest is read as data and fails closed (exit 1, the entry named, nothing written): an entry that is not a file, is not `switchboard/<name>.py` (`..`, a directory, an absolute path), is listed twice, a part file the manifest does not list (it is never assembled), and a closure definition defined in two files. `--write` replaces the matrix through a temp file and a rename, and never writes after a failed derivation. `tests/switchboard/test_closure.py` runs the check and checks the property, never a number: `--check` passes (the matrix equals what the code derives), the entry's closure and every binding it reads lie inside the assembled closure, and the entry's own `closure_roots` are as they were (the owner, 4 November 2026: tests never pin an exact count). After moving a definition to another part, run `tools/derive-closure --write` in the same pull request. For a listed part, any top-level statement edit is refused, as for every module the clear loads.

## Known violations

Kinds (the number is exact, except `size`, a ceiling with headroom: see rule 7): `namespace` (a part uses names the entry defines: one namespace), `entry-import` (a part relies on an import the entry made), `size` (a file over its limit: the ceiling is in lines), `ambiguous` (a name defined by two units and read by a third), `import` (a unit reaches a higher layer by an import or `load_module`), `cycle` (units of one layer that depend on each other).

| From | To | Kind | Count | Why it is allowed today |
|---|---|---|---|---|
| `bin/test-switchboard` | `-` | size | 13,850 | the one test file; whole classes have moved to `tests/switchboard/test_cases_NN.py` (T1, T1b; S7a moved five janitor and resource-guard classes to `test_cases_14.py`; S7b moved eleven daemon, pane, restart, render and v2-read classes to `test_cases_15.py`; S7c moved nine fact, discovery, steer and approval-cost classes to `test_cases_16.py`; S7d moved ten fact-source, conversion, stash-guard, pane-program, spotlight and message-time classes to `test_cases_17.py`; S7e moved twelve decisions-panel, alert, triage-rollup and judge-eval classes to `test_cases_18.py`; S7f moved eleven heavy-wait, job-record, restart, config-reload, v2-http and event-feed classes to `test_cases_19.py`; S7g moved nine friction-wake, alert-wake, plan-wake, bootstrap, heavy-queue-logic and epic-record classes to `test_cases_20.py`; S7h moved ten ensure-on-use, install-status, write-on-change, public-names, impact-floor, CI-run, alert-config, credentials-doc, decisions-plugin and merged-label classes to `test_cases_21.py`; S7i moved ten plugin-manifest, ensure, clear-marker, hold-clearing, fleet-hooks, message-paging, policy-combiner, cutover-runbook and import-schema classes to `test_cases_22.py`; S7j moved ten herdr-client, delivery, scenario, vocabulary and message-time classes to `test_cases_23.py`; S7k moved three GitHub fakes and fourteen GitHub watch, routing, delivery and intent-edit test classes to `test_cases_24.py`; S7l moved seven intent and read-gate classes and five judge-tool classes to `test_cases_25.py`; S7m moved two two-repo fakes and ten repo-qualified, launch and orders classes to `test_cases_26.py`; S7n moved ten worker-fact, reminder and checkpoint-reminder classes to `test_cases_27.py`; S7o moved the evidence-ledger base and eleven ledger, waive, launch-gate, CI-recorder, owner-terminal, impact-floor and proof-carry classes to `test_cases_28.py`; S7p moved six service-environment, offline-scenario, charter-rig, offline-GitHub-fake, clear-notice and no-pane-judge classes to `test_cases_29.py`; S7q moved the merge-gate and gh-shim merge-gate classes to `test_cases_30.py`; S7r moved the reviewer-subagent, plan-review-core and delivery-backoff classes to `test_cases_31.py`; S7s moved eight policy-report, judge-tool, charter-edit and repo-commissioning classes to `test_cases_32.py`; S7t moved the approval-check, acting-classifier and handoff classes (thirteen with their bases) to `test_cases_33.py`; S7u moved ten report, boss-alias, cloud-pod, rider and decisions-report classes to `test_cases_34.py`; S7v moved ten forwarder, description, catch-up, reload, GitHub-read, orders-guard, v2-light, source-budget and pane-exit classes to `test_cases_35.py`; S7w moved the tier, write, batch, supersede and label-marker world and test classes (seventeen with their bases) to `test_cases_36.py`; S7x moved six captain-PR, escalation-prune, held-row and PR-notice classes and five decisions-derivation, file, command, config and early-write classes to `test_cases_37.py`; S7y moved twelve write-role, label-ensure, ledger, decisions-from-GitHub and judge-tool classes to `test_cases_38.py`; S7z moved four impact-class, plan-review-command, reassign and plan-ledger classes to `test_cases_39.py`; S7aa moved twelve orders, escalation, held-row, PR-explainer, block-table and merge-gate classes to `test_cases_40.py`; S7ab moved nine registry-endpoint, gate-floor, review-proof, claim-union, CI-record-carry, ask-issue-subject, closed-unmerged and ask-waive classes to `test_cases_41.py`; S7ac moved five import-v1 and nine per-repo farm classes to `test_cases_42.py`; S7ad moved the decision-baseline world with sixteen of its test classes and the external-decision world with two test classes (twenty in all) to `test_cases_43.py`; S7ae moved the triage world with its digest, ancestors and captain-triage classes, and the red-CI class to `test_cases_44.py`; S7ag moved nine external-sync, disk-report and temp-janitor classes to `test_cases_45.py`; S7ah moved ten status, service-template, ownerless-summary, shadow-classifier and queue-ejection classes to `test_cases_46.py`; S7ai moved seven plan-gate, CI-record, ask-done-when, closed-issue-label, shim-top-spender, resume and undelivered-wake classes to `test_cases_47.py`; S7aj moved six chat-clear-hook, charter, notice-race, busy-poll and bootstrap-brief classes to `test_cases_48.py`; S7ak moved five idle, stalled, legitimate-waiting, worker-owned and unreported-stop report classes to `test_cases_49.py`; S7al moved the launch-refused-message, daemon-command, file-key, orders-copy, orders-CLI and orders-reach-the-judge classes to `test_cases_50.py`; S7am moved the impact-rejudge and impact-release-every-pass classes with their module-level helpers to `test_cases_51.py`; S7an moved the plan-rules-worded-alike, check-runs-read and latest-run-of-workflow classes to `test_cases_91.py`; S7ao moved the PR 10 source and registrar-floor classes to `test_cases_71.py`; S7ap moved the unreachable-toast, reminder-output, judge-tool-secrets, judge-socket and budget-notice classes to `test_cases_61.py`; S7aq moved the review-post-and-dismiss, review-refusal, lanes-case, adoption, move-an-ask and pane-exit-boundary classes to `test_cases_121.py`; S7ar moved the clear-notice-order mutant, headless-presence, no-multiplexer, agent-definition, PR 8 source and stopped-news classes to `test_cases_101.py`; S7aq moved the structural-rule-in-reviewing, docker-reaper (with its fake docker), agent-block-count and carries-line classes to `test_cases_111.py`; S7as moved the whole-read, heavy-watchdog and heavy-ceilings classes to `test_cases_141.py`, with `fast_segment_reader` now in `support/source_scans.py`; S7at moved the policy-scenarios and identity-check classes to `test_cases_161.py`; S7au moved the made-up-pids, heavy-slots-readiness and the two with-the-memory-on delivery classes to `test_cases_181.py`; S7av moved the impact-hold base to `test_cases_191.py` and its recording-commands and clear-line classes with the reaper-only install base and its two platform classes to `test_cases_192.py`); the headroom rule is rule 7, and the row is the smallest ceiling it allows (see the test split inventory) |
| `switchboard/decisions_a.py switchboard/docker_reaper.py switchboard/handoff.py switchboard/job_runs.py switchboard/plan_notice.py switchboard/sweep.py` | `-` | cycle | 6 | moved from the entry unchanged: each part reads the other, one cycle to untangle |
| `switchboard/alert_labels.py` | `switchboard/docker_reaper.py` | namespace | 1 | one namespace: the part reads a name another part defines; its rewiring gives it an import |
| `switchboard/batch_decision.py` | `fleet-switchboard` | namespace | 8 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/batch_decision.py` | `switchboard/decisions_a.py` | namespace | 1 | one namespace: the part reads a name another part defines; its rewiring gives it an import |
| `switchboard/batch_decision.py` | `switchboard/handoff.py` | namespace | 4 | one namespace: the part reads a name another part defines; its rewiring gives it an import |
| `switchboard/batch_decision.py switchboard/decision.py` | `-` | cycle | 2 | moved from the entry unchanged: each part reads the other, one cycle to untangle |
| `switchboard/config_reload.py` | `fleet-switchboard` | entry-import | 2 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/config_reload.py` | `fleet-switchboard` | namespace | 3 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/daemon_restart.py` | `fleet-switchboard` | entry-import | 5 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/daemon_restart.py` | `fleet-switchboard` | namespace | 10 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/disk_prune.py` | `fleet-switchboard` | entry-import | 6 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/disk_prune.py` | `fleet-switchboard` | namespace | 8 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/docker_reaper.py` | `fleet-switchboard` | entry-import | 10 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/gate_spool.py` | `fleet-switchboard` | entry-import | 3 | the part relies on standard-library modules the entry imported (`json`, `os`, `Path`); it gets its own import lines |
| `switchboard/docker_reaper.py` | `fleet-switchboard` | namespace | 14 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/gate_spool.py` | `fleet-switchboard` | namespace | 1 | one namespace: the part reads the entry's `_plain` |
| `switchboard/merge_ready.py` | `fleet-switchboard` | namespace | 11 | one namespace: the part reads the entry's names (`read_pr_json`, `parse_pr_ref`, `build_engine`, `NoticeError`, the exit codes) |
| `switchboard/land.py` | `fleet-switchboard` | namespace | 1 | one namespace: the part reads the entry's `ConfigError` |
| `switchboard/land_gate.py` | `fleet-switchboard` | namespace | 15 | one namespace: the part reads the entry's names (`load_config`, `config_path`, `ensure_state_dir`, `agent_lock`, `AuditLog`, `gates_caller_kind`, `uses_spire_land`, `impact_state_lock`, `ImpactStateBusy`, `PROG`, the exit codes) |
| `switchboard/worktree_root.py` | `fleet-switchboard` | namespace | 1 | one namespace: the part reads the entry's `ConfigError` |
| `switchboard/facts.py` | `switchboard/docker_reaper.py` | namespace | 2 | one namespace: the part reads a name another part defines; its rewiring gives it an import |
| `switchboard/heavy_budget.py` | `cloud_worker.py` | import | 1 | a name the part reads from another unit without a declared edge |
| `switchboard/heavy_budget.py` | `fleet-switchboard` | entry-import | 9 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/heavy_budget.py` | `fleet-switchboard` | namespace | 12 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/heavy_budget.py` | `switchboard/sweep.py` | namespace | 2 | one namespace: the part reads a name another part defines; its rewiring gives it an import |
| `switchboard/labels_ensure.py` | `fleet-switchboard` | entry-import | 4 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/labels_ensure.py` | `fleet-switchboard` | namespace | 19 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/observing.py` | `fleet-switchboard` | entry-import | 3 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/observing.py` | `fleet-switchboard` | namespace | 2 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/orders_cos.py` | `fleet-switchboard` | entry-import | 1 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/orders_cos.py` | `fleet-switchboard` | namespace | 6 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/plan_notice.py` | `fleet-switchboard` | entry-import | 2 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/launch_queue.py` | `fleet-switchboard` | entry-import | 3 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/plan_notice.py` | `fleet-switchboard` | namespace | 7 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/launch_queue.py` | `fleet-switchboard` | namespace | 4 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/ui_cmd.py` | `fleet-switchboard` | namespace | 4 | one namespace: the part reads the entry's names (the loader, the state directory, the Cockpit scrub, the exit code); its rewiring gives it imports |
| `switchboard/reminders.py` | `switchboard/docker_reaper.py` | namespace | 1 | one namespace: the part reads a name another part defines; its rewiring gives it an import |
| `switchboard/sweep.py` | `fleet-switchboard` | entry-import | 6 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/sweep.py` | `fleet-switchboard` | namespace | 31 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/triage.py` | `switchboard/plan_notice.py` | namespace | 1 | one namespace: the part reads a name another part defines; its rewiring gives it an import |
| `switchboard/triage.py` | `switchboard/sweep.py` | namespace | 6 | one namespace: the part reads a name another part defines; its rewiring gives it an import |
| `switchboard/workers_report.py` | `fleet-switchboard` | namespace | 6 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/workers_report.py` | `switchboard/docker_reaper.py` | namespace | 1 | one namespace: the part reads a name another part defines; its rewiring gives it an import |
| `switchboard/workers_report.py` | `switchboard/handoff.py` | namespace | 3 | one namespace: the part reads a name another part defines; its rewiring gives it an import |
| `switchboard/alert_labels.py switchboard/triage.py` | `-` | cycle | 2 | moved together from the entry: each reads the other, one cycle to untangle |
| `switchboard/answer_delivery.py switchboard/decisions_b.py` | `-` | cycle | 2 | moved together from the entry: each reads the other, one cycle to untangle |
| `impact_hold.py` | `-` | size | 2,000 | the brief-bound clear (#1215) took it past the limit; to be split (ceiling = the test's own formula: 1510 lines, plus 500, rounded up to a multiple of 500) |
| `delegated_clear.py` | `-` | size | 1,900 | the registrar lint lives with the clear it protects; a follow-up slice moves it to its own part and lowers the ceiling |
| `cloud_worker.py` | `-` | size | 1,567 | #1619: the module loader and three call sites of bin/cloud_launch_again.py; the launch-again code itself lives there; #2135 (the inspect command, +48) and #1572 (the registry note, +26) took it from 1490 to 1564 (limit 1500); a ceiling = largest measured 1564 plus a small margin; the inspect section moved to bin/cloud_inspect.py; #2259 moved the shape-M count and the hard-deadline test to bin/cloud_lane_cap.py (1596 to 1592); #2269: one call of _load_part |
| `cloud_floor.py` | `-` | size | 1,750 | the relayed reminder receipt (#34) and the local audit of a relayed reminder and of a delivered synthetic message took it past the limit of 1500; the relay helpers are to move to their own part and the row goes; the Caretaker talk route, ACP bridge, and floor-live mirror (#2577, #2578) added about 65 lines, raised in the same diff |
| `switchboard/agents_verify.py` | `fleet-switchboard` | entry-import | 6 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/agents_verify.py` | `fleet-switchboard` | namespace | 8 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/alert_labels.py` | `fleet-switchboard` | entry-import | 5 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/alert_labels.py` | `fleet-switchboard` | namespace | 11 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/alert_labels.py` | `launch_testers.py` | import | 1 | a name the part reads from another unit without a declared edge |
| `switchboard/answer_delivery.py` | `fleet-switchboard` | entry-import | 6 | the part relies on a standard-library module the entry imported; it gets its own import line; S4b-2b: the escalate veto call site uses `os` |
| `switchboard/answer_delivery.py` | `fleet-switchboard` | namespace | 26 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/audit.py` | `fleet-switchboard` | entry-import | 12 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/audit.py` | `fleet-switchboard` | namespace | 4 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports; one of them is `refuse_real_location`, the test-run guard of the audit path, which stays in the entry beside the state and config guards it shares its locations with |
| `switchboard/bootstrap.py` | `fleet-switchboard` | entry-import | 4 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/bootstrap.py` | `fleet-switchboard` | namespace | 14 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/caches.py` | `fleet-switchboard` | entry-import | 3 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/caches.py` | `fleet-switchboard` | namespace | 4 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/installer.py` | `fleet-switchboard` | entry-import | 10 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/installer.py` | `fleet-switchboard` | namespace | 57 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/profile_pieces.py` | `fleet-switchboard` | entry-import | 8 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/profile_pieces.py` | `fleet-switchboard` | namespace | 13 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/decision.py` | `fleet-switchboard` | entry-import | 1 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/decision.py` | `fleet-switchboard` | namespace | 4 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/decision.py` | `switchboard/handoff.py` | namespace | 1 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/engine.py` | `fleet-switchboard` | entry-import | 5 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/engine.py` | `fleet-switchboard` | namespace | 1 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/facts.py` | `fleet-switchboard` | entry-import | 7 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/facts.py` | `fleet-switchboard` | namespace | 5 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/trace_cli.py` | `fleet-switchboard` | entry-import | 4 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/trace_cli.py` | `fleet-switchboard` | namespace | 7 | one namespace: the part reads the entry's names (`redact`, `redact_command_text`, `hold_kind_code`, `state_dir_path`, `build_engine`, `known_agent`, `PROG`); its rewiring gives it imports |
| `switchboard/handoff.py` | `fleet-switchboard` | entry-import | 7 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/launch_model.py` | `fleet-switchboard` | entry-import | 1 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/launch_model.py` | `fleet-switchboard` | namespace | 1 | one namespace: the part reads the entry's `LaunchError` and `_one_line` |
| `switchboard/bot_reviews.py` | `fleet-switchboard` | entry-import | 1 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/scratch_dir.py` | `fleet-switchboard` | entry-import | 5 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/bot_reviews.py` | `fleet-switchboard` | namespace | 4 | one namespace: the part reads the entry's `_is_bot`, `_login`, `_id` and `GitHubItem` |
| `switchboard/approval_gate.py` | `fleet-switchboard` | entry-import | 4 | the part relies on standard-library modules the entry imported; it gets its own import lines |
| `switchboard/approval_gate.py` | `fleet-switchboard` | namespace | 7 | one namespace: the part reads seven names the entry defines (the merge gate's, the ledger context's and the audit's helpers) |
| `switchboard/scratch_dir.py` | `fleet-switchboard` | namespace | 10 | one namespace: the part reads the entry's names (`build_engine`, `identify_caller`, `agent_scratch_dir`, `_write_small`); its rewiring gives it imports |
| `switchboard/secret_spans.py` | `fleet-switchboard` | namespace | 2 | one namespace: the finder reads the entry's `_SECRET_PATTERNS` and `redact_command_text` (it must see the very patterns the net applies) |
| `switchboard/handoff.py` | `fleet-switchboard` | namespace | 40 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/jev.py` | `fleet-switchboard` | entry-import | 6 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/jev.py` | `fleet-switchboard` | namespace | 5 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/reminders.py` | `switchboard/handoff.py` | namespace | 1 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/triage.py` | `fleet-switchboard` | entry-import | 7 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/triage.py` | `fleet-switchboard` | namespace | 27 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/triage.py` | `switchboard/decisions_a.py` | namespace | 3 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/cockpit.py` | `fleet-switchboard` | entry-import | 8 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/cockpit.py` | `fleet-switchboard` | namespace | 7 | one namespace: the part reads the entry's names (the decision file reader, the state writer, the registry); its rewiring gives it imports |
| `switchboard/claims_note.py` | `fleet-switchboard` | entry-import | 3 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/claims_note.py` | `fleet-switchboard` | namespace | 13 | one namespace: the part reads the entry's names (the pull request records, the plan link and the plan facts) |
| `switchboard/claims_note.py` | `plan_check.py` | import | 1 | a name the part reads from another unit without a declared edge |
| `switchboard/claims_note.py` | `switchboard/plan_notice.py` | namespace | 1 | one namespace: the part reads a name another part defines (`plan_wake_state`); its rewiring gives it an import |
| `switchboard/claims_note.py` | `switchboard/plan_input.py` | namespace | 2 | one namespace: the part reads `parse_plan_source` and `governing_done_when` |
| `switchboard/v2_transport.py` | `fleet-switchboard` | entry-import | 15 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/v2_transport.py` | `fleet-switchboard` | namespace | 2 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `fleet-switchboard` | `-` | size | 25,300 | the entry still holds every section not yet moved to a part; each move slice lowers the ceiling |
| `switchboard/facts.py` | `switchboard/worktree_lifecycle.py` | namespace | 1 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/faults.py` | `fleet-switchboard` | entry-import | 1 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/job_runs.py` | `fleet-switchboard` | entry-import | 11 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/job_runs.py` | `fleet-switchboard` | namespace | 9 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/judge_rule.py` | `fleet-switchboard` | entry-import | 1 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/review_laws.py` | `fleet-switchboard` | entry-import | 3 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/shadow_classifier.py` | `fleet-switchboard` | namespace | 5 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/review_laws.py` | `fleet-switchboard` | namespace | 10 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/standing_authority.py` | `fleet-switchboard` | entry-import | 1 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/verification.py` | `fleet-switchboard` | entry-import | 2 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/work_moves.py` | `fleet-switchboard` | entry-import | 4 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/work_moves.py` | `fleet-switchboard` | namespace | 17 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/worktree_lifecycle.py` | `fleet-switchboard` | entry-import | 3 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/worktree_lifecycle.py` | `fleet-switchboard` | namespace | 13 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/decisions_a.py` | `fleet-switchboard` | entry-import | 7 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/decisions_b.py` | `fleet-switchboard` | entry-import | 9 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/import_v1.py` | `fleet-switchboard` | entry-import | 7 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/judge.py` | `fleet-switchboard` | entry-import | 9 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/judge_request.py` | `fleet-switchboard` | entry-import | 7 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/plan_review.py` | `fleet-switchboard` | entry-import | 7 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/plan_input.py` | `fleet-switchboard` | entry-import | 3 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/review_laws_install.py` | `fleet-switchboard` | entry-import | 3 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/pr_explain.py` | `fleet-switchboard` | entry-import | 3 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/sent_view.py` | `fleet-switchboard` | entry-import | 6 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/branch_ff.py` | `fleet-switchboard` | entry-import | 4 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/reminders.py` | `fleet-switchboard` | entry-import | 9 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/checkpoint_reminders.py` | `fleet-switchboard` | entry-import | 4 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/decisions_a.py` | `fleet-switchboard` | namespace | 28 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/decisions_b.py` | `fleet-switchboard` | namespace | 24 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/import_v1.py` | `fleet-switchboard` | namespace | 14 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/judge.py` | `fleet-switchboard` | namespace | 11 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/judge_request.py` | `fleet-switchboard` | namespace | 16 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/plan_review.py` | `fleet-switchboard` | namespace | 23 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/plan_input.py` | `fleet-switchboard` | namespace | 14 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/review_laws_install.py` | `fleet-switchboard` | namespace | 4 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/pr_explain.py` | `fleet-switchboard` | namespace | 10 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports |
| `switchboard/sent_view.py` | `fleet-switchboard` | namespace | 5 | one namespace: the part reads the entry's names (`build_engine`, `identify_caller`, `SentLedger`, `READ_LIMIT`, `_created`); its rewiring gives it imports |
| `switchboard/branch_ff.py` | `fleet-switchboard` | namespace | 11 | one namespace: the part reads the entry's names (`build_engine`, `gates_caller_kind`, `_gh_write`, `_write_small`, `parse_pr_ref`, `load_module`, `_one_line`, `IntentError`, `NoticeError`, `PROG`, `EXIT_USAGE`); its rewiring gives it imports |
| `switchboard/reminders.py` | `fleet-switchboard` | namespace | 16 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports; two reads of untrusted JSON now go through `load_module("record_json")`, one name of the entry more (#1314); the delivery-time judgement of late and stale alerts reads one name of the entry more (#1402) |
| `switchboard/checkpoint_reminders.py` | `fleet-switchboard` | namespace | 11 | one namespace: the part was cut out of the entry unchanged and reads the entry's names; its rewiring gives it imports; two reads of untrusted JSON now go through `load_module("record_json")`, one name of the entry more (#1314); the delivery-time judgement of late and stale alerts reads one name of the entry more (#1402) |
| `switchboard/stage_event.py` | `fleet-switchboard` | entry-import | 4 | the part relies on a standard-library module the entry imported; it gets its own import line |
| `switchboard/stage_event.py` | `fleet-switchboard` | namespace | 4 | one namespace: the part reads the entry's names (`load_module`, the config checks, `datetime`); it gets its own imports |

## Dynamic imports not followed

This is a closed, conservative rule. It over-counts by design and fails closed: a use the test did not foresee is a site, not silence.

**What is a site.** Any `import` or `from ... import` of a module that can load code by name: `importlib` (and `importlib.util`, `importlib.machinery`), `pkgutil`, `runpy`, `pydoc`, `imp`, `zipimport`, `builtins`; any use of a name bound to one of them (the module object itself, however it is reached: a call, an attribute, `getattr`, a subscript, `vars(...)`, `__dict__`, `operator.attrgetter`, an argument, an alias, `m = importlib`); any use of `sys` other than its plain attributes `argv`, `executable`, `exit`, `path`, `platform`, `stderr`, `stdin`, `stdout` and `version_info` (so `sys.modules` however it is reached, `sys.__dict__`, `vars(sys)`, `getattr(sys, ...)`, `m = sys`, `from sys import modules` or `*`, `from X import sys`, `os.sys`, and the module object returned by `__import__("sys")` all count); `builtins` and `__builtins__`; the builtins `__import__`, `exec`, `eval` and `compile`, and the daemon's own `load_module` (also as `obj.load_module(...)` on any object), as a call with a non-constant, relative (leading dot) or package argument, as a reference (a default, a class attribute, a dict value, a conditional, a tuple, a walrus, an argument of `map` or `functools.partial`), or named by a string anywhere (a key, an argument, `.get("__import__")`, `itemgetter`, `getattr(x, "exec")`, `g["__builtins__"]`, a name in a list: any string that is exactly the name of a loading builtin, of `sys` or of one of these modules counts, so `globals()["sys"]` and `getattr(os, "sys")` are sites), or reached as an attribute of any object (`obj.load_module(...)`, `g["__builtins__"].__import__(...)`, `.eval(...)`; `re.compile` is not one); and a relative import of level two or more.

**Identifiers.** Every occurrence of an identifier of the import machinery (the modules above, `import_module`, `find_spec`, `spec_from_file_location`, `spec_from_loader`, `module_from_spec`, `exec_module`, `run_path`, `run_module`, `SourceFileLoader`, `SourcelessFileLoader`, `ExtensionFileLoader`, `zipimporter`, `resolve_name`, `load_source`, `load_compiled`) as a name, an attribute of any object or an import alias is a site, wherever it was imported from (`from helpers import importlib`, `from .compat import import_module`, `pkg.runpy.run_path`, `spec.loader.exec_module`). A local variable that happens to be called `imp` counts: over-counting by design.

**What is followed.** Only a direct call with a constant module name, spelled as such: `__import__("x")`, `importlib.import_module("x")`, `from importlib import import_module` then `import_module("x")`, and `load_module("x")` (also as `obj.load_module("x")` on any object); and the `load_x()` helpers. Everything else is a site, and the import statement of the module still counts as one.

**What is outside the rule**, said plainly: a name re-exported under another name (`from helpers import loader as get`), a name assembled at run time (`'sy' + 's'`, an f-string), and a way to load code that involves none of these modules or builtins, for example a module object handed in by a caller (`def f(m, n): return getattr(m, n)`), a name looked up in `globals()` with a variable key. It is not listed and not chased. Primitives that the rule does not name and the test does not list either: `ctypes`, `marshal`, `types.ModuleType`, `code` and `codeop`, `py_compile` and `compileall`, `pickle`, and `__loader__` and `sys.meta_path` reached other than through `sys`. They are limits of the stated rule, not hidden: a change that uses one is reviewed, not counted.

A site is listed by the function it sits in and its kind, with a count: `import(module)` for an import statement, the module name for a use of the module object, `sys.modules`, or the builtin with `(non-constant)`, `(relative)`, `(reference)` or `(string)`. A new site, a swapped site, a wrong count or a stale row fails the test.

| Unit | Site | Count | What |
|---|---|---|---|
| `agent_presence.py` | `<module>:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `agent_presence.py` | `<module>:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `agent_presence.py` | `<module>:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `agent_reconcile.py` | `<module>:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `agent_reconcile.py` | `_load_registry:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `agent_reconcile.py` | `_load_registry:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `charter_check.py` | `<module>:load_module(string)` | 1 | names a loading builtin by a string (a name in a list counts: over-counting by design) |
| `closed_labels.py` | `<module>:load_module(string)` | 1 | names a loading builtin by a string (a name in a list counts: over-counting by design) |
| `cloud_cluster.py` | `<module>:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `cloud_cluster.py` | `_lib:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `cloud_cluster.py` | `_lib:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `cloud_cluster.py` | `_walk:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `cloud_cluster.py` | `_walk:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `cloud_cluster.py` | `unknown_report_to:load_module(string)` | 1 | names a loading builtin by a string (a name in a list counts: over-counting by design) |
| `cloud_retired.py` | `_name_terms:exec_module` | 1 | uses an identifier of the import machinery (exec_module): `bin/check-public-names` is a script without a `.py` name, loaded by path, read-only; only its parser is used and it does nothing at import time beyond defining it |
| `cloud_retired.py` | `_name_terms:import(importlib)` | 2 | imports a module that can load code by name, or one of its identifiers (`importlib.machinery`, `importlib.util`), for the same path load |
| `cloud_retired.py` | `_name_terms:importlib` | 3 | uses the module object (a call, an attribute, an argument) for the same path load |
| `cloud_way_back_check.py` | `check:imp` | 3 | uses the module object (a call, an attribute, an argument) |
| `cloud_way_back_check.py` | `check_fixture_shape:imp` | 4 | uses the module object (a call, an attribute, an argument) |
| `cloud_worker.py` | `_load_part:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `cloud_worker.py` | `_load_part:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `cloud_worker.py` | `_load_part:sys.modules` | 1 | uses `sys` beyond its plain attributes |
| `cloud_worker.py` | `<module>:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `cloud_worker.py` | `_registry_note:load_module(string)` | 1 | names a loading builtin by a string (a name in a list counts: over-counting by design) |
| `cloud_worker.py` | `_first_push:load_module(string)` | 1 | names a loading builtin by a string (a name in a list counts: over-counting by design) |
| `cloud_worker.py` | `_retired:load_module(string)` | 1 | names a loading builtin by a string (a name in a list counts: over-counting by design) |
| `cloud_worker.py` | `bind:sys.modules` | 1 | uses `sys` beyond its plain attributes |
| `cloud_worker.py` | `model_entry:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `cloud_worker.py` | `model_entry:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `cpu_guard.py` | `slots_text:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `cpu_guard.py` | `slots_text:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `cpu_guard.py` | `slots_text:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `delegated_clear.py` | `<module>:__builtins__(string)` | 1 | the registrar lint only names this in order to refuse it in a registrar; it loads nothing |
| `delegated_clear.py` | `<module>:__import__(string)` | 1 | the registrar lint only names this in order to refuse it in a registrar; it loads nothing |
| `delegated_clear.py` | `<module>:builtins(string)` | 1 | the registrar lint only names this in order to refuse it in a registrar; it loads nothing |
| `delegated_clear.py` | `<module>:compile(string)` | 2 | the registrar lint only names this in order to refuse it in a registrar; it loads nothing |
| `delegated_clear.py` | `<module>:eval(string)` | 1 | the registrar lint only names this in order to refuse it in a registrar; it loads nothing |
| `delegated_clear.py` | `<module>:exec(string)` | 1 | the registrar lint only names this in order to refuse it in a registrar; it loads nothing |
| `delegated_clear.py` | `<module>:import_module(string)` | 1 | the registrar lint only names this in order to refuse it in a registrar; it loads nothing |
| `delegated_clear.py` | `_literal_compile:compile(string)` | 1 | the registrar lint only names this in order to refuse it in a registrar; it loads nothing |
| `delegated_clear.py` | `_registrar_unit.unsafe:builtins` | 2 | the registrar lint only names this in order to refuse it in a registrar; it loads nothing |
| `delegated_clear.py` | `_registrar_unit:__builtins__(string)` | 1 | the registrar lint only names this in order to refuse it in a registrar; it loads nothing |
| `delegated_clear.py` | `_registrar_unit:__import__(string)` | 2 | the registrar lint only names this in order to refuse it in a registrar; it loads nothing |
| `delegated_clear.py` | `_registrar_unit:builtins` | 2 | the registrar lint only names this in order to refuse it in a registrar; it loads nothing |
| `delegated_clear.py` | `_registrar_unit:import_module(string)` | 1 | the registrar lint only names this in order to refuse it in a registrar; it loads nothing |
| `epic_record.py` | `<module>:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `epic_record.py` | `_plan_ledger:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `epic_record.py` | `_plan_ledger:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `epic_record.py` | `_plan_ledger:sys.modules` | 1 | uses `sys` beyond its plain attributes |
| `external_adapter.py` | `<module>:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `external_adapter.py` | `_load_core:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `external_adapter.py` | `_load_core:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `external_adapter.py` | `_load_core:sys.modules` | 3 | uses `sys` beyond its plain attributes |
| `floor_status.py` | `_fleetkit_floor_status:__import__(relative)` | 1 | the one guarded import of the pure Floor status functions (`fleetkit.floor.status`), tried again once with the repository root on `sys.path`; a failure raises an ImportError |
| `lost_worker.py` | `_fleetkit_lost_worker:__import__(relative)` | 1 | the one guarded import of the pure lost-worker functions (`fleetkit.switchboard.lost_worker`), tried again once with the repository root on `sys.path`; a failure takes the legacy bodies |
| `host_liveness.py` | `_fleetkit_liveness:__import__(relative)` | 1 | the one guarded import of the liveness readers (`fleetkit.floor.liveness`), tried again once with the repository root on `sys.path`; a failure raises an ImportError naming the `fleetkit/` directory (cut over directly, no legacy fallback, Phase 3) |
| `endpoint_liveness.py` | `_fleetkit_liveness:__import__(relative)` | 1 | the one guarded import of the liveness readers (`fleetkit.floor.liveness`), tried again once with the repository root on `sys.path`; a failure raises an ImportError naming the `fleetkit/` directory (cut over directly, no legacy fallback, Phase 3) |
| `switchboard/judge_request.py` | `_fleetkit_judge_request:__import__(relative)` | 1 | the one guarded import of the pure judge request builders (`fleetkit.switchboard.judge_request`), tried again once with the repository root on `sys.path`; a failure raises an ImportError |
| `switchboard/v2_transport.py` | `_fleetkit_v2_transport:__import__(relative)` | 1 | the one guarded import of the pure v2 shaping functions (`fleetkit.switchboard.v2_transport`), tried again once with the repository root on `sys.path`; a failure raises an ImportError (no legacy bodies) |
| `fleet_health.py` | `_fleetkit_load:__import__(relative)` | 1 | the one guarded import of the pure load figures (`fleetkit.floor.load`), tried again once with the repository root on `sys.path`; a failure raises an ImportError naming the `fleetkit/` directory (the legacy bodies are deleted) |
| `switchboard/reminders.py` | `_fleetkit_import:__import__(non-constant)` | 1 | the one guarded import of the fleetkit modules the reminder wrappers use (`fleetkit.switchboard.reminders`, `reminders_store`, `reminders_repeat`, `reminders_rearm` and `reminders_chain`), tried again once with the repository root on `sys.path`; a failure fails loudly |
| `switchboard/reminders.py` | `_fleetkit_required:__import__(non-constant)` | 1 | the same import tried once more only to name the cause in the ImportError of a name that has no legacy body |
| `switchboard/fsm4_shadow_hook.py` | `_engine:__import__(non-constant)` | 1 | the one guarded, flag-gated import of the engine (`fleetkit.fsm4` shadow, model, step) for the shadow comparison and the escalate veto, tried again once with the repository root on `sys.path` |
| `fleet-switchboard` | `<module>:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `fleet-switchboard` | `installed_guard_module:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `fleet-switchboard` | `installed_guard_module:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `fleet-switchboard` | `installed_guard_module:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `fleet-switchboard` | `_brief_advisory:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `fleet-switchboard` | `_brief_advisory:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `fleet-switchboard` | `_brief_advisory:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `switchboard/agents_verify.py` | `_fleetkit_agents_verify:__import__(relative)` | 1 | the one guarded import of the pure agents-verify functions (`fleetkit.switchboard.agents_verify`), tried again once with the repository root on `sys.path`; a failure raises an ImportError naming the missing `fleetkit/` directory (legacy bodies deleted, Phase 3) |
| `switchboard/alert_labels.py` | `_fleetkit_alert_labels:__import__(relative)` | 1 | the one guarded import of the pure alert-line functions (`fleetkit.switchboard.alert_labels`), tried again once with the repository root on `sys.path`; a failure raises an `ImportError` (no legacy bodies) |
| `switchboard/facts.py` | `_fleetkit_facts:__import__(relative)` | 1 | the one guarded import of the pure disk-guard functions (`fleetkit.switchboard.facts`), tried again once with the repository root on `sys.path`; a failure is loud (see docs/fleetkit-cutover.md, facts) |
| `switchboard/triage.py` | `_fleetkit_triage:__import__(relative)` | 1 | the one guarded import of the pure triage functions (`fleetkit.switchboard.triage`), tried again once with the repository root on `sys.path`; a failure raises an `ImportError` (no legacy bodies) |
| `switchboard/pr_explain.py` | `_fleetkit_pr_explain:__import__(relative)` | 1 | the one guarded import of the pure explainer functions (`fleetkit.switchboard.pr_explain`), tried again once with the repository root on `sys.path`; a failure raises ImportError |
| `switchboard/docker_reaper.py` | `_fleetkit_docker_reaper:__import__(relative)` | 1 | the one guarded import of the docker reaper's pure selection (`fleetkit.switchboard.docker_reaper`), tried again once with the repository root on `sys.path`; a failure takes the legacy bodies |
| `switchboard/handoff.py` | `_fleetkit_handoff:__import__(relative)` | 1 | the one import of the pure handoff shaping (`fleetkit.switchboard.handoff`), tried again once with the repository root on `sys.path`; no legacy body exists: a missing `fleetkit/` raises an `ImportError` naming it |
| `switchboard/sweep.py` | `_fleetkit_sweep:__import__(relative)` | 1 | the one import of the pure sweep phrase functions (`fleetkit.switchboard.sweep`), tried again once with the repository root on `sys.path`; no legacy body exists: a missing `fleetkit/` raises an `ImportError` naming it |
| `switchboard/heavy_budget.py` | `_fleetkit_heavy_budget:__import__(relative)` | 1 | the one guarded import of the pure budget arithmetic (`fleetkit.switchboard.heavy_budget`), tried again once with the repository root on `sys.path`; a failure raises an `ImportError` (no legacy bodies) |
| `push_watch.py` | `_fleetkit_push_watch:__import__(relative)` | 1 | the one import of the pure push-event functions (`fleetkit.switchboard.push_watch`), tried again once with the repository root on `sys.path`; a failure raises an ImportError naming the missing `fleetkit/` directory (legacy bodies deleted, Phase 3) |
| `health_records.py` | `_fleetkit_records:__import__(relative)` | 1 | the one import of the pure health-record readers (`fleetkit.floor.records`), tried again once with the repository root on `sys.path` |
| `trace_hook.py` | `_fleetkit_trace:__import__(non-constant)` | 1 | the one guarded import of the pure trace modules (`fleetkit.trace.model`, `store`, `stitch` and `summary`), tried again once with the repository root on `sys.path`; a failure raises an ImportError naming the missing `fleetkit/` directory (tracing is fail-open: the daemon notes it once and carries on) |
| `switchboard/decision.py` | `_fleetkit_decision_facts:__import__(relative)` | 1 | the one guarded import of the pure fact readers (`fleetkit.decisions.facts`), tried again once with the repository root on `sys.path`; a failure raises ImportError (no fallback, Phase 3) |
| `switchboard/installer.py` | `Installer.reaper_command_problem:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `switchboard/installer.py` | `Installer.reaper_command_problem:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `switchboard/installer.py` | `Installer.reaper_command_problem:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `fleet-switchboard` | `_declared_module:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `fleet-switchboard` | `_declared_module:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `fleet-switchboard` | `_declared_module:load_module(non-constant)` | 1 | a dynamic load |
| `fleet-switchboard` | `_fleet_parts:compile` | 1 | compiles a part's text |
| `fleet-switchboard` | `_fleet_parts:exec` | 1 | execs text |
| `fleet-switchboard` | `_fleet_parts:exec(string)` | 1 | names a loading builtin by a string (a name in a list counts: over-counting by design) |
| `fleet-switchboard` | `_make_loader.loader:load_module(non-constant)` | 1 | a dynamic load |
| `fleet-switchboard` | `_mailbox_ns:__import__(relative)` | 2 | the one guarded import of the pure mailbox namespace helper (`fleetkit.core.mailbox_ns`), tried again once with the repository root on `sys.path`; a failure raises ImportError |
| `fleet-switchboard` | `cmd_diag:__import__(relative)` | 1 | the guarded import of the pure diagnosis module (`fleetkit.switchboard.diag`) by the read-only `diag` verb, after `_mailbox_ns()` has put the repository root on `sys.path`; a failure is an ImportError |
| `fleet-switchboard` | `cmd_emit:__import__(relative)` | 1 | the guarded import of the pure event module (`fleetkit.switchboard.emit`) by the `emit` verb, after `_mailbox_ns()` has put the repository root on `sys.path`; a failure is an ImportError |
| `fleet-switchboard` | `concise_status:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `fleet-switchboard` | `concise_status:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `fleet-switchboard` | `code_snapshot:sys.modules` | 1 | only READS the loaded modules to take the snapshot; nothing is imported |
| `fleet-switchboard` | `launcher_module:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `fleet-switchboard` | `launcher_module:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `fleet-switchboard` | `launcher_module:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `fleet-switchboard` | `load_module:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `fleet-switchboard` | `load_module:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `fleet-switchboard` | `load_module:sys.modules` | 4 | uses `sys` beyond its plain attributes |
| `fleet-switchboard` | `load_review_rule:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `fleet-switchboard` | `load_review_rule:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `fleet-switchboard` | `lost_worker_tick:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `fleet-switchboard` | `lost_worker_tick:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `fleet-switchboard` | `lost_worker_tick:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `fleet-switchboard` | `push_watch_tick:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `fleet-switchboard` | `push_watch_tick:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `fleet-switchboard` | `push_watch_tick:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `fleet-switchboard` | `validate_app_config:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `fleet-switchboard` | `validate_app_config:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `fleet-switchboard` | `validate_hold_labels_config:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `fleet-switchboard` | `validate_hold_labels_config:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `fleet-switchboard` | `record_github_calls:load_module(non-constant)` | 1 | a dynamic load (the census module, by a name kept out of the clear's closure) |
| `fleet-switchboard` | `run_daemon:sys.modules` | 1 | uses `sys` beyond its plain attributes |
| `lanes.py` | `<module>:load_module(string)` | 1 | names a loading builtin by a string (a name in a list counts: over-counting by design) |
| `merged_labels.py` | `<module>:load_module(string)` | 1 | names a loading builtin by a string (a name in a list counts: over-counting by design) |
| `orders_copy.py` | `<module>:load_module(string)` | 1 | names a loading builtin by a string (a name in a list counts: over-counting by design) |
| `queue_ejections.py` | `<module>:load_module(string)` | 1 | names a loading builtin by a string (a name in a list counts: over-counting by design) |
| `tip_watch.py` | `<module>:load_module(string)` | 1 | names a loading builtin by a string (a name in a list counts: over-counting by design) |
| `reassign.py` | `<module>:load_module(string)` | 1 | names a loading builtin by a string (a name in a list counts: over-counting by design) |
| `registry.py` | `<module>:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `registry.py` | `<module>:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `registry.py` | `<module>:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `registry.py` | `_fleetkit_registry:__import__(relative)` | 1 | the one guarded import of the pure registry record readers (`fleetkit.switchboard.registry`), tried again once with the repository root on `sys.path`; a failure raises an ImportError naming the missing `fleetkit/` directory (no legacy bodies remain) |
| `header_cache.py` | `<module>:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `header_cache.py` | `<module>:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `header_cache.py` | `<module>:importlib` | 2 | uses the module object (a call, an attribute, an argument) |
| `heavy_slots.py` | `_load_part:exec_module` | 1 | uses an identifier of the import machinery (exec_module) |
| `heavy_slots.py` | `_load_part:import(importlib)` | 1 | imports a module that can load code by name, or one of its identifiers |
| `heavy_slots.py` | `_load_part:importlib` | 2 | uses the module object (a call, an attribute, an argument) |

`herdr/layouts/fleet-hud` (JS and JSON, no Python) is a consumer of `tools/fleet_hud_view.py` output (data flow in `docs/fleet-hud.md`); it imports nothing and owns no state.

The record of which copies and legacy files were checked for removal, and why each stays, is `docs/hygiene-audit.md`.

## The fleetkit package (strangler target)

`fleetkit/` is the package the owner-approved ground-up refactor builds, as independent strangler slices: each slice adds one layer with parity tests against the code it will replace, and only then moves the production path over. `bin/` is untouched and is still the only production path: nothing in `bin/` imports `fleetkit` except the guarded, flag-gated shadow hook below, and nothing in `fleetkit` imports `bin/` or `tools/`. No `bin/` unit is changed to import `fleetkit` until its strangler slice lands with parity tests.

Layer map (a layer imports only layers to its right, or itself; siblings of one tier never import each other; `core` imports nothing else from `fleetkit`): `cli -> {switchboard, hud} -> {decisions, floor, swarm, trace} -> fsm4 -> fsm -> core` (`trace` imports only the standard library today; it sits in the middle tier so a later renderer may use `core`). `tests/switchboard/test_fleetkit_layers.py` enforces it from the syntax tree.

Who consumes each core module, and when: `fleetkit/core/clock.py` (`Clock`, `SystemClock`, `FakeClock`) and `fleetkit/core/safe_io.py` (bounded reads, atomic private writes) are consumed first by S1b (config and state) and then by S2 (`fleetkit/swarm`); S1b added `fleetkit/core/config.py` (`Settings`, `ConfigError`) and `fleetkit/core/state.py` (`StateStore`); S2 (`fleetkit/swarm`, pinned to floor-acp 0.1.4) is their first consumer: `Settings` is the one reader of the `FLOOR_*` environment contract of `docs/swarm.md`, and `tools/swarm_cli.py` is now a thin shim over `fleetkit.swarm` (it inserts the repo root into `sys.path` once, because the entry's loader does not) whose `_base` copy of the URL rule is deleted. The later slices consume the rest. `safe_io` will replace the private-file helpers of `bin/cloud_worker.py`, which keep working until that slice; `tests/switchboard/test_fleetkit_core.py` compares the writer's output with them. `fleetkit/core/kernel_client.py` (`KernelClient`, `step_checked`) is the IO client of the native fleet-kernel (a subprocess, so it sits in core and not in the pure `fsm` layers); its test is `tests/switchboard/test_fleetkit_kernel_client.py`. `fleetkit/core/mailbox_ns.py` is the pure per-user mailbox namespace helper; its consumer is the future switchboard slices and no caller exists yet; its test is `tests/switchboard/test_mailbox_namespace.py`.

fsm (lean-t03): `fleetkit/fsm/` is the generic I/O-free table engine (`table.py`: an immutable `Table` with a spec hash and totality check; `engine.py`: `Machine.step` returning `Step` or `Refused`, and the off, shadow and enforce modes read from a mapping the caller passes); it imports only `fleetkit.core` and the stdlib, and `tests/switchboard/test_fleetkit_fsm_engine.py` checks it on a toy table.

fsm4 (S3): the conformance vectors are pinned and the slice plan is in `fleetkit/fsm4/__init__.py`; the vectors' checks are in `tests/switchboard/test_fleetkit_fsm4_data.py`.

fsm4 (Lean adoption plan): the plan to check the governance FSM with Lean 4 lives in `docs/plans/lean-fsm-adoption.md`.
per-user mailbox namespacing (design only, nothing implemented): `docs/plans/per-user-mailbox-namespacing.md`.

fsm4 engine (S3a): `fleetkit/fsm4/model.py` and `step.py` are the pure governance host engine, its 840 vectors are pinned and checked for parity in `tests/switchboard/test_fleetkit_fsm4.py`; the slice plan stays in `fleetkit/fsm4/__init__.py`.

fsm4 shadow (S3b): `fleetkit/fsm4/shadow.py` is the I/O-free shadow comparator; `shadow_enabled` reads `FLEET_FSM4_SHADOW` from a mapping the caller passes, and the only call site in `bin/` is the flag-gated hook of S4b-1a (below). It records divergences only and never acts on the engine output; the slice plan stays in `fleetkit/fsm4/__init__.py`.

decisions (S4a): `fleetkit/decisions/` is the typed ledger over fsm4 (enums, `DecisionLedger`, tier rules), checked against the 840 vectors in `tests/switchboard/test_fleetkit_decisions.py`; the slice plan stays in `fleetkit/decisions/__init__.py`.

switchboard (S6a): `fleetkit/switchboard/reminders.py` is the pure reminder time grammar, extracted with parity tests against `bin/switchboard/reminders.py` in `tests/switchboard/test_fleetkit_reminders.py`; the duplicate ends when the wiring slice (S6b) points the daemon at it and deletes the daemon's copies; the status is kept in the module docstring.
switchboard (S6b): `fleetkit/switchboard/reminders_store.py` is the reminders.json store (lock, read, atomic write, add, remove, cancel, drop), extracted with parity tests in `tests/switchboard/test_fleetkit_reminders_store.py`; the status is kept in the module docstring.
switchboard (fk-t02): `fleetkit/switchboard/reminders_rearm.py` holds `rearm_item`, `note_self_wake`, `write_text_atomic` and the pure `prune_self_wakes` of the recurring-reminder rearm path, extracted with parity tests in `tests/switchboard/test_fleetkit_reminders_rearm.py` and cut over in `bin/switchboard/reminders.py` with a legacy fallback; the status is kept in the module docstring and in `docs/fleetkit-cutover.md`.
switchboard (fk-t04): `fleetkit/switchboard/wake_merge.py` holds `merge_wake`, `wake_class_of`, `merge_wake_facts`, `clean_line` and `merge_reminder_copies` (the fact constructor is injected as `make_fact`), extracted with parity tests in `tests/switchboard/test_fleetkit_wake_merge.py` and cut over in `bin/switchboard/reminders.py` with a legacy fallback; the status is kept in the module docstring and in `docs/fleetkit-cutover.md`.
switchboard (fk-t06): `fleetkit/switchboard/delivery_judge.py` holds `is_digest`, `alert_subject`, `alert_stale`, `pass_subject`, `pass_stale`, `digest_replaced`, `judge_delivery` and their regexes and tables (the fault switch and the unverified-copy builder are injected), extracted with parity tests in `tests/switchboard/test_fleetkit_delivery_judge.py` and cut over in `bin/switchboard/reminders.py` with a legacy fallback; the status is kept in the module docstring and in `docs/fleetkit-cutover.md`.
switchboard (fk-t10): `fleetkit/switchboard/ci_queue.py` holds `ci_time`, `ci_peak`, `ci_queue_measure`, `ci_queue_lines`, `ci_queue_platform_paths` and `ci_queue_workflow_jobs` (the pure CI-queue measurement; the network fetch functions stay in the daemon), extracted with parity tests in `tests/switchboard/test_fleetkit_ci_queue.py` and cut over in `bin/switchboard/reminders.py` with a legacy fallback; the status is kept in the module docstring and in `docs/fleetkit-cutover.md`.
switchboard (fk-t08): `fleetkit/switchboard/reminders_late.py` holds `reminder_bound`, `late_reminder_counts`, `late_reminder_worst` and `late_reminder_lines` (the audit-tail read is split from the pure counting over lines), extracted with parity tests in `tests/switchboard/test_fleetkit_reminders_late.py` and cut over in `bin/switchboard/reminders.py` with a legacy fallback; the status is kept in the module docstring and in `docs/fleetkit-cutover.md`.
switchboard (fk-t12): `fleetkit/switchboard/reminders_repeat.py` holds `read_record_file`, `repeat_key`, `last_send_at`, `repeat_held`, `repeat_record` and `add_repeat_reminder` (file I/O under `state_dir`, byte-identical files; the reminder writer and the JSON parser are injected), extracted with parity tests in `tests/switchboard/test_fleetkit_reminders_repeat.py` and cut over in `bin/switchboard/reminders.py` with a legacy fallback that never repeats a write; the status is kept in the module docstring and in `docs/fleetkit-cutover.md`.
switchboard (fk-t14): `fleetkit/switchboard/reminders_chain.py` holds `self_poll_chain`, `remove_delivered`, `retired_orphans` and `prune_delivered_reminders` (the daemon's readers, writers, registry reader, fact class and the look-back `since_slack` are injected), extracted with parity tests in `tests/switchboard/test_fleetkit_reminders_chain.py` and cut over in `bin/switchboard/reminders.py` with a legacy fallback that never repeats a write; the status is kept in the module docstring and in `docs/fleetkit-cutover.md`.
switchboard (S6d-1): `fleetkit/switchboard/launch_queue.py` is the launch queue store (the append-only `launch-queue.jsonl` and its status file), extracted with parity tests in `tests/switchboard/test_fleetkit_launch_queue.py`; the status is kept in the module docstring.
switchboard (fk-t48): `fleetkit/switchboard/judge_request.py` is the pure builders of the tool-call policy judge (reply, reasons, verdict key), extracted with parity tests in `tests/switchboard/test_fleetkit_judge_request.py`; the status is kept in the module docstring.
switchboard (fk-t47): `fleetkit/switchboard/handoff.py` is the pure shaping of a handoff record (brief parse, goal line, markdown, subagent prompt, reply text), extracted with parity tests in `tests/switchboard/test_fleetkit_handoff.py`; the status is kept in the module docstring.
switchboard (fk-t55): `fleetkit/switchboard/heavy_budget.py` is the pure budget arithmetic of `bin/switchboard/heavy_budget.py` (source budgets, the finished-coder and live-cloud-record tests), extracted with parity tests in `tests/switchboard/test_fleetkit_heavy_budget.py`; the cutover (fk-t86) and the copy's end are stated in `docs/fleetkit-cutover.md`; the status is kept in the module docstring.
switchboard (fk-t51): `fleetkit/switchboard/docker_reaper.py` is the pure selection of `bin/switchboard/docker_reaper.py` (labels, id shapes, `docker_reap` over an injected runner), extracted with parity tests in `tests/switchboard/test_fleetkit_docker_reaper.py`; the copy's end (the cutover task fk-t82) is stated in `docs/fleetkit-cutover.md`; the status is kept in the module docstring.
switchboard (fk-t50): `fleetkit/switchboard/agents_verify.py` is the pure part of `bin/switchboard/agents_verify.py` (the expected agents, the comment-marker and merge-ref grammar, the rehearsal plan, brief and report text functions), extracted with parity tests in `tests/switchboard/test_fleetkit_agents_verify.py`; the end condition of the copy is in `docs/fleetkit-cutover.md`.
switchboard (fk-t57): `fleetkit/switchboard/merge_gate.py` is the pure gate predicates of `bin/merge_gate.py`, extracted with parity tests in `tests/switchboard/test_fleetkit_merge_gate.py`; the duplicate and its end condition are recorded in `docs/fleetkit-cutover.md`.
switchboard (fk-t49): `fleetkit/switchboard/v2_transport.py` holds the pure shaping of `bin/switchboard/v2_transport.py` (`V2Error`, `_without` as `without`, `valid_description`), extracted with parity tests in `tests/switchboard/test_fleetkit_v2_transport.py`; the status and the end of the copy are in `docs/fleetkit-cutover.md` (v2_transport).
switchboard (fk-t60): `fleetkit/switchboard/push_watch.py` is the pure part of `bin/push_watch.py`, with parity and cutover tests in `tests/switchboard/test_fleetkit_push_watch.py`; the public functions delegate to it directly; the `_legacy_*` bodies are deleted (Phase 3; docs/fleetkit-cutover.md, push_watch).
switchboard (fk-t59): `fleetkit/switchboard/lost_worker.py` is the pure part of `bin/lost_worker.py`, proven by `tests/switchboard/test_fleetkit_lost_worker.py`; its end is in `docs/fleetkit-cutover.md`.
switchboard (fk-t82): the legacy `_docker_run`, `_docker_inspect`, `_docker_labelled` and `docker_reap` of `bin/switchboard/docker_reaper.py` delegate to `fleetkit/switchboard/docker_reaper.py` and keep their bodies as `_legacy_*`, proven by `tests/switchboard/test_fleetkit_docker_reaper_cutover.py` (docs/fleetkit-cutover.md).
switchboard (fk-t86): `bin/switchboard/heavy_budget.py` delegates to `fleetkit/switchboard/heavy_budget.py`; the names and the tests are stated in `docs/fleetkit-cutover.md`.
switchboard (fk-t53): `fleetkit/switchboard/alert_labels.py` is the pure alert-line arithmetic of `bin/switchboard/alert_labels.py` (`alert_line`, `k_unowned`, `one_line`, the ALERT_* and RED_CI_* constants), with parity and cutover tests in `tests/switchboard/test_fleetkit_alert_labels.py`; the legacy functions delegate to it and keep their bodies as `_legacy_*` (docs/fleetkit-cutover.md).
switchboard (fk-t52): `fleetkit/switchboard/facts.py` is the pure disk-guard logic of `bin/switchboard/facts.py` (`validate_disk_guard`, `disk_guard_settings`, `disk_status_line`, the DISK_GUARD_* constants), with parity and cutover tests in `tests/switchboard/test_fleetkit_facts.py`; the status and the golden fixture are in docs/fleetkit-cutover.md (facts).
switchboard (fk-t58): `fleetkit/switchboard/registry.py` is the pure record-reader arithmetic of `bin/registry.py` (`covers`, `endpoint_problem`, `no_pane_to_judge`, `route_for`, `bell_of`, `evidence_shows_absent`), with parity and cutover tests in `tests/switchboard/test_fleetkit_registry.py`; the public functions delegate to it directly; the legacy bodies are deleted (Phase 3, docs/fleetkit-cutover.md), and the parity tests compare against `tests/switchboard/golden/registry_legacy.json`.
switchboard (fk-t45): `fleetkit/switchboard/triage.py` is the pure triage arithmetic of `bin/switchboard/triage.py` (`parked_line_count`, `parked_until`, `triage_says_reviewed`, `triage_names_owner`, `triage_owner_name`, `triage_digest_text` and the expressions and kind table they read), with parity and cutover tests in `tests/switchboard/test_fleetkit_triage.py`; the legacy functions delegate to it and keep their bodies as `_legacy_*` (docs/fleetkit-cutover.md).
switchboard (fk-t56): `fleetkit/switchboard/plan_ledger.py` is the pure ledger fold of `bin/plan_ledger.py` (`record_identity`, `stale_pass`, `already_recorded`, `as_current`, `authors_of`, `known_writers`, `may_record_verdict`, `review_blocks`, `review_records_at`, `proof_of`, `evaluator_of`, `claim_of`, `ask_head` and the constants they read), with parity tests in `tests/switchboard/test_fleetkit_plan_ledger.py`; the legacy functions keep their bodies until the cutover (docs/fleetkit-cutover.md).
switchboard (fk-t46): `fleetkit/switchboard/sweep.py` is the pure phrase logic of `bin/switchboard/sweep.py` (`sweep_phrase_re`, `sweep_strong_re`, `sweep_says_waiting`, `sweep_says_waiting_strong` and the word lists and patterns they read), with golden-answer tests in `tests/switchboard/test_fleetkit_sweep.py`; the four public names of `bin/switchboard/sweep.py` delegate to it with no legacy body (docs/fleetkit-cutover.md).
switchboard (fk-t54): `fleetkit/switchboard/pr_explain.py` is the pure text arithmetic of `bin/switchboard/pr_explain.py` (`explainer_text`, `explainer_block`, `held_none`), with parity and cutover tests in `tests/switchboard/test_fleetkit_pr_explain.py`; the public functions delegate to it directly and the legacy bodies are deleted (Phase 3) (docs/fleetkit-cutover.md).

decisions (fk-t38): `fleetkit/decisions/facts.py` is the pure fact readers of `bin/switchboard/decision.py` (`superseded_by`, `sent_at`, `in_late_scope`, `delayed_since`, `compose_order`, `fact_tier`), with golden-fixture and resolver tests in `tests/switchboard/test_fleetkit_decisions_facts.py`; the status is in `docs/fleetkit-cutover.md` (decision facts).

decisions (fk-t39): `fleetkit/decisions/batch.py` is the injected-input shaping of `bin/switchboard/batch_decision.py` (`batch_body`, `github_gate`, `github_items`, `request_what`, `request_items`), extracted only, with parity tests in `tests/switchboard/test_fleetkit_decisions_batch.py`; the status is in `docs/fleetkit-cutover.md` (batch decisions).

hud (S6c-1): `fleetkit/hud/tiles.py` is the pure HUD tile model, checked in `tests/switchboard/test_fleetkit_hud_tiles.py`; the status is kept in the module docstring.
hud (S6c-2): `fleetkit/hud/view.py` is the pure HUD view builder, extracted with parity tests in `tests/switchboard/test_fleetkit_hud_view.py`; `tools/fleet_hud_view.py` delegates to it (S6f-2b, `docs/fleetkit-cutover.md`); its legacy bodies are deleted (Phase 3).
hud (inspector): `fleetkit/hud/inspector.py` is the pure Work Inspector model, extracted with parity tests in `tests/switchboard/test_fleetkit_hud_inspector.py`; `tools/fleet_hud_inspector.py` delegates to it (S6f-2d, `docs/fleetkit-cutover.md`); its legacy bodies are deleted (Phase 3).
hud (velocity): `fleetkit/hud/velocity.py` is the pure Velocity panel model, extracted with parity tests in `tests/switchboard/test_fleetkit_hud_velocity.py`; `tools/fleet_hud_velocity.py` delegates to it (S6f-2c, `docs/fleetkit-cutover.md`); its legacy bodies are deleted (Phase 3).

floor (fk-t35): `fleetkit/floor/liveness.py` is the pure-by-injection liveness readers of `bin/host_liveness.py` and `bin/endpoint_liveness.py` (`remote_names`, `default_ask`, `check_host`, `has_cloud_record`, `check`, `check_all`), with golden-fixture tests in `tests/switchboard/test_fleetkit_floor_liveness.py`; both bin files are thin wrappers over it; the status is in `docs/fleetkit-cutover.md` (liveness readers).
floor (S5a): `fleetkit/floor/health.py` is the pure pane-liveness model of the heartbeat, extracted with parity tests against `bin/fleet-heartbeat` in `tests/switchboard/test_fleetkit_floor_health.py`; the heartbeat now delegates to it and its own copy is deleted (Phase 3); the golden fixtures replace the parity reference.
floor (fk-t32): `fleetkit/floor/records.py` is the pure part of `bin/health_records.py` (`num`, `name`, `message_tokens`, `context_limit`, `tool_series`, `tool_state`), with parity and cutover tests in `tests/switchboard/test_fleetkit_floor_records.py`; the public readers delegate to it (status: docs/fleetkit-cutover.md).
floor (fk-t33): `fleetkit/floor/load.py` is the pure load and backlog figures model of `bin/fleet_health.py`; the parity tests and the cutover status are kept in `docs/fleetkit-cutover.md`.
floor (fk-t30): `fleetkit/floor/status.py` is the pure status model of `bin/floor_status.py`; the parity and cutover tests (`test_fleetkit_floor_status.py`, `test_fleetkit_floor_status_cutover.py`) and the cutover status are kept in `docs/fleetkit-cutover.md`.
floor (S5b): `fleetkit/floor/wake.py` is the pure wake message and composer detection of the heartbeat, extracted with parity tests against `bin/fleet-heartbeat` in `tests/switchboard/test_fleetkit_floor_wake.py`; the heartbeat delegates to it and its own copy is deleted (Phase 3).

floor (fk-t28): `fleetkit/floor/tick.py` is the pure decision logic of the heartbeat pane tick (`tick_pane` of `bin/fleet-heartbeat`), with transport and clock injected; the parity test and the cutover status are kept in `docs/fleetkit-cutover.md`.
floor heartbeat tick shadow: `fleetkit/floor/fsm_shadow.py`, off unless `FLEET_FSM_SHADOW_HEARTBEAT_TICK` is `1` in the environment mapping the caller passes (the sibling of `FLEET_FSM4_SHADOW`, above); `gate_shadowed` runs `tick.gate` and records a divergence of the generated `heartbeat_tick` table as one `fsm-shadow-divergence` JSON line on stderr, never changes the live answer and swallows any failure (`fsm-shadow: <type>: <msg>`). The one live-to-table name mapping is `fleetkit/floor/fsm_names.py`, imported by the generator `tools/fsm_table_heartbeat_tick.py` and by the hook.

fsm4 hook points (S4b-0): `docs/fsm4-hook-points.md` maps the engine's commands and kinds onto the daemon's real decision paths and briefs the wiring slice.

launch queue shadow: `fleetkit/switchboard/launch_queue_shadow.py`, off unless `FLEET_FSM_SHADOW_LAUNCH_QUEUE` is set to a truthy value (`shadow_enabled` in that module says which), beside `FLEET_FSM4_SHADOW`. `queue_note` compares the id's transition with the generated launch queue table through the `fleetkit.fsm` engine in shadow mode, record-only: a divergence is one `fsm-shadow-divergence <json>` line on stderr, any failure one `fsm-shadow: <type>: <msg>` line, and the write is unchanged. The live-to-table name mapping (`abstract_event`, `abstract_state_name`, `abstract_state`) is one copy in `fleetkit/switchboard/launch_queue.py`, imported by the generator `tools/fsm_table_launch_queue.py` and the hook.

fsm4 shadow wiring (S4b-1a): `bin/switchboard/fsm4_shadow_hook.py`, off unless `FLEET_FSM4_SHADOW=1`; the account (flag, call sites, what is mapped or skipped) is section 7 of `docs/fsm4-hook-points.md`.

fsm4 authoritative flag (S4b-1b): `FLEET_FSM4_AUTHORITATIVE=1` is parsed and recorded (`fsm4.authoritative_ignored`) but never changes a decision: the legacy path always decides, except that for `escalate` it is an engine veto of a non-executive actor (S4b-2b, section 9); section 8 of `docs/fsm4-hook-points.md`.

fsm4 escalate veto (S4b-2a, called since S4b-2b): `authoritative_veto` in the same part, a pure veto of a non-executive `escalate` under `FLEET_FSM4_AUTHORITATIVE=1`; called by `cmd_decision_write` after the legacy refusals; section 9 of `docs/fsm4-hook-points.md`.

### fleetkit inventory (the real state)

The packages are `fleetkit/core`, `fsm4`, `decisions`, `swarm`, `switchboard`, `hud`, `floor` and `trace`; the `cli` layer of the layer map has no package yet. The directory is the list of modules, and the slice paragraphs above name each one with its parity test.

Parity-test method: each slice has a `tests/switchboard/test_fleetkit_<module>.py` that runs the same inputs through the `bin/` or `tools/` code and the fleetkit copy and compares them; nothing moves until it passes.

Cutover pattern, what is cut over so far, the fallback design and the open items (including the removal condition of the `_legacy_` bodies): `docs/fleetkit-cutover.md` owns them.

Swarm Triage backlog: `docs/swarm/fk-triage-summary.md` and `docs/swarm/fk-triage-manifest.json` hold the backlog of the remaining refactor.

Entry inventory (fk-t75): what is left of `bin/fleet-switchboard` falls into a few cohesive groups, found by the first word of the top-level names: the `cmd_*` handlers (the largest, spread over the whole file), the `GitHubHub` class, the `Switchboard` class, the `add_*` parser builders, the `validate_*`, `pr_*`, `pane_*`, `impact_*`, `launch_*`, `epic_*`, `ci_*` and `gates_*` functions, and the `IntentReader`, `HerdrClient`, `GhAccounts` and `EventFeed` classes. The sizes are not kept here: the entry's size is the row in Known violations, `tools/arch-count-movable` says how many test classes can move whole, and `tools/arch-part-cut` without `--write` prints the size of any cut and refuses a range that splits a statement.

Test split inventory (fk-t65, closing task of the test split; no class moves): the size row is the one place the file's size is kept. `bin/test-switchboard` holds 63 top-level classes: 57 `TestCase` classes with test methods and 6 bases and fakes. `tools/arch-count-movable` finds 25 that a whole-class move could take (the fixpoint of its dry run) and 43 blocked. The 20 largest, by lines (a moved class cannot import the test file, so a blocker is a module-level name that stays):

| Class | Lines | Why it stays |
|---|---|---|
| `TestLaunch` | 2,704 | movable but alone over the 2,500-line test-file limit: needs its own cut by test method |
| `TestImpactHold` | 2,364 | blocked: the ledger base, the fake hub and the fake `gh`, herdr and opencode paths |
| `TestSweep` | 1,754 | movable; shares `Base`, `World` and the sweep fakes with other classes, which must move in the same step |
| `TestLoadAlert` | 1,465 | movable; reads the entry source through `switchboard_source` and `captured` |
| `TestRegistrarFloor` | 1,343 | moved to `tests/switchboard/test_cases_71.py` (S7ao) with its support imports; no longer in `bin/test-switchboard` |
| `TestReviewCheckout` | 948 | blocked: `LedgerBase`, the ledger heads, the fake `gh` |
| `TestHeadlessPresence` | 925 | moved to `tests/switchboard/test_cases_101.py` (S7aq) with its support imports; no longer in `bin/test-switchboard` |
| `TheReaperOnlyInstall` | 836 | movable together with its fakes and the installer tables, a group of its own |
| `TestIdentityCheck` | 812 | moved to `tests/switchboard/test_cases_161.py` (S7at); no longer in `bin/test-switchboard` |
| `TestPullFileListRead` | 810 | blocked: `LedgerBase`, `FakePullFiles`, the floor config |
| `TestReviewPostAndDismiss` | 749 | moved to `tests/switchboard/test_cases_121.py` (S7aq); no longer in `bin/test-switchboard` |
| `TestBlockedReport` | 611 | blocked: `Base`, `World` and the blocked-owner module |
| `TestAdoption` | 585 | moved to `tests/switchboard/test_cases_121.py` (S7aq); no longer in `bin/test-switchboard` |
| `TestHeavyCeilings` | 513 | moved to `tests/switchboard/test_cases_141.py` (S7as); no longer in `bin/test-switchboard` |
| `TestCharterSetGuard` | 459 | blocked: `CharterRig` and the real intent constants |
| `TestConflictCarryInTheDaemon` | 446 | blocked: `TestConflictCarry`, `FakeSweepHub` and the carry-repo builder |
| `TestAgentBlockCounts` | - | moved to `tests/switchboard/test_cases_111.py` (S7aq); no longer in `bin/test-switchboard` |
| `TestReadCheckRuns1237` | 419 | movable; reads `load_ci_runs` from the test file, so it moves with it |
| `TestCarriesLine` | - | moved to `tests/switchboard/test_cases_111.py` (S7aq); no longer in `bin/test-switchboard` |
| `TestRetireCloseHeadless` | 349 | blocked: `StandInPids`, `Base`, `World` and the fast-segment reader |

The common cause is a shared base or fake (`Base`, `LedgerBase`, `World`, the fake herdr, `gh` and opencode paths) that other classes still use: it moves to a `support` module first, then its classes follow. Those moves are for the lanes' next test tasks.

Next part cuts, in order (the sizes come from the tool): `GitHubHub`, then `GhAccounts`, then the contiguous groups `impact_*`, `gates_*`, `epic_*`, and `HerdrClient` with `EventFeed`, one part per task; the `cmd_*` handlers last, grouped by the `add_*` section that registers them, because they read the most entry names. Each cut trips `TestTheEntryGuard`, `TestArchitectureDocument` (a part row and the namespace rows), the manifest `bin/fleet-switchboard.parts`, the size ceilings, and `tools/derive-closure --write` when a closure definition moves. The other entry functions call the moved names in the one namespace, so a byte-for-byte cut needs no import change.

trace (ask #2, Phase 1): `fleetkit/trace/` is the stdlib-only model, store, stitcher and summary of ask tracing; `bin/trace_hook.py` is its one daemon-side unit (spans from what a pass already read, no `gh` or OpenCode call, private local files in `state/traces/` kept 30 days, 10 MB per ask, gzipped when the ask closes) and the `fleet-switchboard trace <owner/repo#N> [--fast] [--json]` command. Never posted to GitHub.

trace (ask #2, Phase 2): `fleetkit/trace/enrich.py` (turn and token counts as span attributes, cached once when a worker retires) and `fleetkit/trace/waterfall.py` (the pure standalone HTML renderer behind `trace --html`), both standard library only; the v2 client is handed in by `bin/trace_hook.py`, never imported.
