# Fleet Command and fleet-kernel status

**Nothing described here has ever been compiled or run.** No Lean, no Rust, no kernel binary. The only checks that have run are python static tests and python cross-checks (docs/plans/fleet-command-phase1-status.md). Shas below come from `git log` on main at e7d699ee.

## 1. Inventory (what exists on main)

| layer | what | files / sha |
|---|---|---|
| Lean machines + vectors | eight FleetCommand machines, 30-45 golden vectors each | fsm/FleetCommandFsm/ (bad2bacb, d05d63c4, 4762d907, 6a7bf19a, 039c2bef, a02593c1, e13dd83f, 44c38060; root 983f7190) |
| Lean, InitiativeFsm | hybrid model plus vectors | fsm/FleetKitFsm/InitiativeFsm.lean, vectors/InitiativeFsm.json (e5362cb8, 7b2e84f5) |
| Rust ports | eight modules plus registry, `tests/all_machines.rs` | crates/fleet-command-core (3b7dc259, f8bc3329, 1c5873ad, 30d8d213, 2742aa2d) |
| Views | Overview, Dispatch, Thread, Decisions, Health view-models | crates/fleet-command-views (3a613e30 .. 664bed20); python cross-checks (e416935e .. 4863e8fb) |
| App | text app, snapshot reader and writer | crates/fleet-command-app (56f0dcbd, 58d35478, b9c533b9); board panel wired 87d98de7 |
| GUI crate | window crate, live refresh, help overlay | crates/fleet-command-gui (d4fb72a0, 14c985c8, e3d63e68) |
| Snapshot producer | Floor sessions JSON to snapshot | tools/fleetcmd_snapshot.py (9f18b47e) |
| fleet-kernel core | JSON-RPC skeleton: Rpc, Machine, Registry, Services, Main | fsm/FleetKernel/*.lean, fsm/FleetKernelMain.lean (2f69797b); Services (abb645a5) |
| Kernel adapters (nine) | CanonicalViewModel af1b2602, CompletedLedger 3f6af075, DecisionCustody 8380d75f, DispatchQueue 2f69797b, FleetLiveness 7618a448, InitiativeFsm a692fda7, InitiativeLifecycle e53d5283, InitiativeProgress d03c9921, ScopedCosThread 9f40f97e | fsm/FleetKernel/Json/; registered 3d6e29c3, 1b4ea0c1 |
| Named RPC methods (four) | wake_decision, plan_wave, schedule_next, check_disjointness | fsm/FleetKernel/Services.lean (abb645a5) |
| Python client | client, fake kernel, bench | fleetkit/core/kernel_client.py, tools/kernel_bench.py (d889f7fe) |
| Gate tool | 0-diff gate, additive | tools/kernel_gate.py (b40ba7c4) |
| Vendored modules | FeatureDagPlan, ScheduleScore, WaveProgressGate; four vbm libraries | fsm/FleetKernel/Plan/ (5a9e929c, 910f769c); third_party/vbm-lung, pin 9dad9c94 |
| Docs | plans: fleet-command-*.md, fleet-kernel-*.md, first-compile-runbook.md (e7d699ee), lean-4-36-static-review.md (73e56a28) | docs/plans/ |

## 2. Proof level

| layer | compiled? | run? | vectors replayed? |
|---|---|---|---|
| Lean machines (eight) | no | no | no |
| InitiativeFsm | no | no | no |
| Rust ports | no | no | no (python re-reading only) |
| Views, app, GUI crates | no | no | no (python cross-checks of goldens only) |
| Snapshot producer | n/a (python) | NOT VERIFIED against live Floor | n/a |
| fleet-kernel Lean + adapters + services | no | no | no |
| Python kernel client | n/a | only against a fake kernel | no real kernel |
| Vendored LungSpec modules | no | no | n/a (inert until toolchain bump, 5a9e929c) |

Python static tests run in CI. Nothing else is proven.

## 3. Known gaps

- Three FleetKit machines have no envelope vectors: Decisions, LaunchQueue, HeartbeatTick (fsm/FleetKitFsm/vectors/ holds only InitiativeFsm.json).
- InitiativeFsm theorems: the five `proved theorems` (no_silent_idle_when_unblocked, auto_retire_when_all_krs_done, bounded_self_wake_budget, escalation_terminates_stall_loop, dep_event_unblocks_automatically) end in `sorry -- PENDING PROOF`, and so do the two later theorems (repo_sleeps_when_all_done_or_blocked, sleeping_has_no_scheduled_wake): all seven are unproved (fsm/FleetKitFsm/InitiativeFsm.lean lines 168-231).
- Shadow hook parked: docs/plans/lean-fsm-adoption.md (lean-t16) schedules shadow wiring after the owner's deletions; none exists.
- Existing Python deciders are not replaced; no 0-diff gate has run against a real kernel.

## 4. How to verify

1. docs/plans/first-compile-runbook.md: first `lake build`, `cargo test`, kernel run.
2. docs/plans/lean-4-36-static-review.md: static review of the Lean sources against 4.36; expect compile errors anyway.
3. docs/plans/fleet-command-phase1-status.md for the Rust list; docs/plans/fleet-kernel-gate.md for the gate.

## 5. Next slices (dependency order)

1. Toolchains on a host (owner): Lean 4.36 and cargo.
2. Compile Lean; fix errors; discharge the five `sorry` proofs.
3. `cargo test --offline` in crates/fleet-command-core; replay all vectors.
4. Build fleet-kernel; run the python client against the real kernel; replace the fake in tests.
5. Envelope vectors for Decisions, LaunchQueue, HeartbeatTick.
6. Run tools/kernel_gate.py 0-diff; then, with owner approval, remove old Python deciders.
7. Views, app, GUI build; run the producer against live data.
8. Shadow hook (lean-t16).
