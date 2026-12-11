# Lean 4 FSM adoption plan for fleet-kit (planning only; nothing is landed by this document)

> Superseded in part (2025-01): `fleetkit/fsm4 stays the source of truth` is the TODAY state; see docs/plans/lean-first-policy.md.

Status: APPROVED DIRECTION (owner decision below); task list is the plan of record. Scope: planning and architecture. No runtime module is modified, no `_legacy_*` fallback is touched, no machine other than the owner's own is touched. Public-clean: generic names only.

## 0. Owner decisions (recorded)
- **Option A**: the Lean 4 specs live CO-LOCATED in this repository under `fsm/` (public-clean, zero corporate names, `bin/check-public-names` stays green); generated stdlib-only Python transition tables live under `fleetkit/fsm/tables/`.
- **Standing rule**: Lean covers STATEFUL lifecycles, contracts and invariants; it does not cover stateless UI, docs or refactors.
- **GO** to start the `fsm/` scaffold, the CI/land proof and drift-check wiring, and the Phase 1 pilot, in parallel with the Phase 3 legacy deletion and the test split.
- **Pilot named: the decision / escalation machine (FSM 4).**
- Note on the toolchain: Floor workers are offline and cannot compile Lean, so the first compile of every spec happens in the repository CI job (the CI job's gating is recorded once, in docs/plans/lean-fsm-pilot-report.md section 4; the job only gates once the owner installs the workflow).

## 1. What this buys, in one paragraph
Today the operational state machines of the kit live as scattered pure functions and tables (the decision engine, the launch queue, reminder delivery, plan review, the heartbeat pane tick, the merge gate, the worker lifecycle). Their invariants ("only the executive escalates", "an awaiting-user decision is never silently dropped", "no merge without the required gates", "a queued launch is never stuck without an exit") are enforced by convention, by parity tests against recorded vectors, and by councils. The plan adds (a) machine-checked Lean 4 specifications of the highest-impact machines, proved at build time; (b) transition tables GENERATED from those specifications and checked in as plain Python data; (c) a tiny stdlib-only runtime engine that enforces the tables at the existing write sites, first in shadow, then in enforce mode. Lean never runs at runtime.

## 2. Inventory: candidate state machines (ranked by impact x tractability)
Evidence is from the code and from this project's own Phase 2 findings (docs/fsm4-hook-points.md and the landed fleetkit/ modules).

| # | Machine | Where it lives today | What goes wrong without a formal model | Tractability |
|---|---|---|---|---|
| 1 | Decision / escalation / human-tier gating (FSM 4) | fleetkit/fsm4 (pure, 840 pinned vectors), fleetkit/decisions, bin/switchboard/answer_delivery.py + decisions_a/b | an awaiting-user decision refused or dropped without a record; a non-executive escalation accepted; an owner-tier decision resolved by the wrong actor | VERY HIGH: finite (840 inputs), already pure, has a vector oracle |
| 2 | Launch queue lifecycle (queued, waiting, launched, refused, stale, superseded, finished; cancel and priority ops; last line of an id decides) | bin/switchboard/launch_queue.py + fleetkit/switchboard/launch_queue.py | a queued launch that never leaves `queued`/`waiting`; an id resurrected after `finished`; a refused entry retried forever | HIGH: pure fold over an append-only log |
| 3 | Reminder delivery and retry (pending, due, delivered, dropped-by-ttl, rearmed for `--every`, repeat-suppressed, condition-gated) | bin/switchboard/reminders.py + fleetkit/switchboard/{reminders*,wake_merge,delivery_judge,ci_queue}.py | a reminder silently dropped, delivered twice, or a recurring chain that drifts or dies | HIGH |
| 4 | Plan review (rounds cap, escalation target, consensus, may-start / may-open-round) | bin/plan_review.py, bin/switchboard/plan_review.py, bin/plan_ledger.py | an escalation with no owner, a round opened past the cap, a consensus recorded twice | MEDIUM-HIGH: small, but the ledger carries data |
| 5 | Heartbeat pane supervision (gate, claim slot, outcome, backoff 30/60/120 s, chronic-failure verdict, not-wakeable) | fleetkit/floor/tick.py, fleetkit/floor/health.py, bin/fleet-heartbeat | a pane that stops being supervised, a wake storm, a chronic failure never reported | HIGH: five pure decisions already extracted |
| 6 | PR hold / clear / merge gate (owner hold, delegated clear, required gates, merge-ready) | bin/merge_gate.py, bin/impact_hold.py, bin/delegated_clear.py (authority area) | a merge without a required gate; a clear by the wrong role | HIGH value, LOW freedom: owner-reviewed, authority area |
| 7 | Worker / session lifecycle (launch, running, stalled, lost, retired, finished) | cloud/launcher (stall_watch, end_hook, run_record), fleetkit/switchboard/lost_worker.py, the Floor controller states | a silent stall; a lost worker never classified; a retired session still counted as active | MEDIUM: partly outside this repository (the controller), partly in the launcher |
| (8) | Daemon / relay health | bin/host_liveness.py, bin/endpoint_liveness.py, fleetkit/floor/liveness.py | an outage that is "retried forever in silence" | MEDIUM: small, can follow #5 |
| (9) | Cloud switchboard connection, offline queue and migration phases | specified in docs/plans/cloud-switchboard.md (## Lean FSM); not yet built | a stream gap or a double writer at cut-over | MEDIUM: after the service exists |

For machine #3 the derived phases, transition table and open owner questions are in docs/plans/reminders-lifecycle.md (it finds no reminder state in `ci_queue`, which is a CI measurement module and out of scope for #3).

Pilot recommendation: machine #1 (the decision machine). Reasons: it is finite, already pure and already specified by 840 recorded vectors (so the Lean model has an independent oracle and the Python table has a parity test on day one); its invariants are exactly the ones the council and the owner cared about in Phase 2 (executive-only escalation, tier gating, no silent drop); it needs no edit of any `bin/` file; it touches nothing on the owner-hold list.

## 3. Architecture

### 3.1 Repository layout (all new, additive)
```
fsm/                         # build/CI-time only; never imported at runtime
  lean-toolchain              # pinned version
  lakefile.toml               # Lean core only (no external packages): offline-friendly
  FleetKitFsm.lean            # library root
  FleetKitFsm/Core.lean       # Machine, Reachable, Invariant, DeadlockFree, Terminal
  FleetKitFsm/Decisions.lean  # pilot: the FSM-4 decision machine (theorems pending)
  Main.lean                   # `fsm-export` entry point; a stub until lean-t06
fleetkit/fsm/                 # NEW layer below fsm4: stdlib only
  __init__.py
  table.py                    # immutable Table (states, events, delta, outputs, checksum)
  engine.py                   # Machine.step(state, event) -> Step | Refused; modes off|shadow|enforce
  tables/decisions.py         # GENERATED, checked in, header carries the spec hash
docs/plans/lean-fsm-adoption.md   # this plan, committed once the owner approves
tests/switchboard/test_fleetkit_fsm_*.py
```
Layer DAG (tests/switchboard/test_fleetkit_layers.py ALLOWED): `fsm` sits below `fsm4`: `cli -> {switchboard, hud} -> {decisions, floor, swarm} -> fsm4 -> fsm -> core`. `fsm4` may import `fsm` once the pilot is wired (later phase); until then the new layer is imported by tests only.

### 3.2 What Lean proves (per machine)
Each spec is a finite inductive `Phase`, an `Event` type and a total `step : State -> Event -> Result` (a refusal is a value, not an exception). Theorem families, written once in Core.lean and instantiated:
1. **Totality and determinism**: `step` is a function; every (state, event) pair has exactly one result (by construction, and `decide` over the finite space).
2. **Closed-world reachability**: from the initial state every phase listed is reachable (so the table has no dead rows) and nothing outside the listed phases is reachable.
3. **No deadlock / no stall**: every non-terminal reachable phase has at least one enabled event and a path to a terminal phase (the formal form of "no silent stall"); machines with timers add an explicit `Timeout` event on every non-terminal phase and prove it leads towards an exit.
4. **Terminal invariants**: terminal phases are absorbing (`finished`, `superseded`, `closed`), and no event revives them.
5. **Safety properties, machine by machine**. Decisions: only the executive actor can escalate; a refused command always leaves a recorded decision owned by the correct tier; an awaiting-user decision can leave `pending` only by a human-tier resolve or a supersede (never by a drop); budget is monotone non-increasing. Queue: an id never leaves `finished` or `superseded`; a `refused` entry is not selectable. Reminders: delivered or dropped items never reappear; an `--every` item re-arms exactly once per delivery. Merge gate: `merge` is enabled only when every required gate holds (authority area: owner-reviewed spec).
For finite spaces (the decision machine: 840 inputs) most theorems are closed by `decide` (kernel-checked, no `native_decide`, no `sorry`; CI greps for both). For machines with unbounded data (ids, timestamps) the spec abstracts to the PHASE machine per item and quantifies over items; data stays in Python.

### 3.3 Generated Python tables and the runtime engine (stdlib only)
- (Interim: until lean-t06 lands, `tools/fsm_table_decisions.py` generates the committed table from `fleetkit.fsm4`; the Lean exporter is the planned producer.) `lake exe fsm-export decisions` prints a Python module: `STATES`, `EVENTS`, `DELTA` (a dict keyed by (state, event)), `OUTPUT`, `SPEC_SHA256` and a banner "GENERATED from fsm/..., do not edit". The file is checked in so that the Floor land gate (which is offline and has no Lean) verifies only the hash, the parity vectors and the negative tests.
- `fleetkit/fsm/engine.py`: `Machine(table).step(state, event)` returns `Step(next_state, output)` or a typed `Refused(reason)`. Three modes read from a mapping passed by the caller (the same idiom as the FSM-4 shadow hook): `off` (default, no work), `shadow` (compute, record a divergence record through an injected sink, never act), `enforce` (an illegal transition raises the host's own error at the existing write site, with a one-line audit record). Fallback to legacy is one flag, as in the cutovers.
- Python 3.8-safe, no I/O in `table.py`/`engine.py`, each function under 30 lines, the engine under about 150 lines.

### 3.4 Verification pipeline
1. **GitHub CI job** (new workflow step, Lean installed with the pinned toolchain): `lake build` (all theorems), then `lake exe fsm-export` for every machine and `git diff --exit-code fleetkit/fsm/tables/` (a hand edit of a table, or a spec change without regeneration, fails CI). Greps forbid `sorry`, `native_decide`, `axiom` in `fsm/`.
2. **Floor land gate (offline, no Lean)**: a new test class checks each generated table's `SPEC_SHA256` against the hash stored next to the Lean sources (a committed `fsm/specs.sha256` written by the exporter), replays the machine's recorded vectors through the table (for the pilot: the 840 vectors vs the table and vs fleetkit.fsm4.step: three-way parity) and runs the negative tests below.
3. **Negative tests**: for each machine, every (state, event) pair NOT in the table must be refused (complement enumeration), every terminal phase must refuse every event, and a mutation test flips one table cell in a copy and asserts the parity suite fails.
4. **Trace conformance (shadow data)**: shadow-mode divergence records are JSON lines; a small replay tool re-runs a recorded trace through the table and reports the first divergence (this is how the daemon's real behaviour, which does not yet match the engine's shape for decisions, becomes visible without acting).

### 3.5 Public-clean guarantee
Only generic words in specs, tables, docs and tests; the same bin/check-public-names rules apply to `fsm/` and `fleetkit/fsm/` (add both trees to the checker's scan list in a docs-only/tooling task). Lean file headers carry no author or organisation text. Generated tables are plain ASCII.

### 3.6 Constraints the plan must respect (found in this project)
- **Offline sandboxes**: Floor workers cannot download a Lean toolchain. Therefore Lean is NOT part of the land gate; the land gate checks hashes, parity and negative tests (3.4 step 2). Whether to bake Lean into the worker image is an owner decision that this plan does not require (it only avoids a dependency on the pending worker-image rebuild).
- **Size and role ceilings**: `docs/architecture.md` rows (size ceilings, exact-count tables, Units rows) change with every new module: every task below budgets for its Units row and keeps files small. `bin/test-switchboard` may not grow: new tests live in tests/switchboard/test_fleetkit_fsm_*.py and register inside existing lines.
- **Moved names**: new test files prefix every module-level name (the TestSupportRebinding rule).
- **Authority area**: the merge-gate/clear machine (#6) and any spec touching who may clear are owner-reviewed diffs and are scheduled last.

### 3.7 Sequencing with the pending owner-hold work (zero merge churn)
- The pending legacy deletions (`fk-t69`..`fk-t71`, `fk-t92`..`fk-t95`) edit `bin/switchboard/*.py`, `bin/*.py` and `tools/*.py`. Phases 0-1 of this plan create ONLY new files under `fsm/`, `fleetkit/fsm/`, `tests/switchboard/test_fleetkit_fsm_*.py` and docs, plus one-line edits of hot files (docs/architecture.md rows, tests/ci-test-files.txt, the registration line in bin/test-switchboard): no shared spine file with any deletion task.
- The worker-image change already stages the whole `fleetkit/` directory at build time, so `fleetkit/fsm/` ships with the next image roll without any change; `fsm/` is not shipped (build/CI only).
- Wiring a machine to a host (calling `Machine.step` at a daemon write site) edits `bin/` parts that the deletion tasks also edit: those tasks are therefore sequenced AFTER the deletions (Phase 3), never in parallel with them.
- fleetkit.fsm4 stays authoritative until the owner decides: the pilot adds the generated table beside `step.py` and proves the two agree; it does not replace `step.py`.

## 4. Phases and task breakdown (Swarm-ready once approved)
Conventions as in the existing swarm manifest: id, domain, deps, exact spine (new files unless stated), recipe; each task runs the standing guard set.

### Phase 0: decisions and groundwork (2 tasks, docs/tooling only)
| Id | Domain | Task | Deps |
|---|---|---|---|
| lean-t01 | docs | Commit this plan as docs/plans/lean-fsm-adoption.md (owner-approved text) + one pointer line in docs/architecture.md | owner approval |
| lean-t02 | tools | Add `fsm/` and `fleetkit/fsm/` to the public-names scan list; add a CI workflow job skeleton (Lean install, `lake build`, regenerate-and-diff) that is a no-op until lean-t05 | lean-t01 |

### Phase 1: pilot, the decision machine end to end (8 tasks)
| Id | Domain | Task | Deps |
|---|---|---|---|
| lean-t03 | fsm | `fleetkit/fsm/{__init__,table,engine}.py`: stdlib engine + Table + Refused + modes, with unit tests and the layer-table row (`fsm` below `fsm4`) | lean-t02 |
| lean-t04 | lean | `fsm/` skeleton: toolchain pin, lakefile, `Fsm/Core.lean` (Machine, Reachable, DeadlockFree, Terminal) with the generic theorems | lean-t02 |
| lean-t05 | lean | `Fsm/Decisions.lean`: the FSM-4 model transcribed from fleetkit/fsm4/{model,step}.py (the derived rules in docs/fsm4-hook-points.md), proofs: totality, determinism, executive-only escalate, terminal absorption, budget monotone, no silent drop, every refused command records a cos-owned decision | lean-t04 |
| lean-t06 | lean | `Fsm/Export.lean` + `Main.lean`: `lake exe fsm-export decisions` -> Python literal and the committed `fsm/specs.sha256` | lean-t05 |
| lean-t07 | fsm | Commit the generated `fleetkit/fsm/tables/decisions.py` (+ header with the spec hash) and its three-way parity test: table vs `fleetkit.fsm4.step` vs the 840 vectors | lean-t03, lean-t06 |
| lean-t08 | fsm | Negative and mutation tests for the decision table (complement enumeration, terminal refusal, one-cell mutation fails parity) | lean-t07 |
| lean-t09 | tools | CI job body: proofs + regenerate-and-diff + forbidden-token grep (`sorry`, `native_decide`, `axiom`) | lean-t06 |
| lean-t10 | docs | Pilot report: what the proofs found (any spec/implementation disagreement is a finding, not a fix: the owner decides), updated plan | lean-t08, lean-t09 |

### Phase 2: pure-fold machines (5 tasks, parallel after the pilot)
| Id | Domain | Task | Deps |
|---|---|---|---|
| lean-t11 | lean+fsm | Launch queue lifecycle: spec (phases + ops cancel/priority + last-line-wins), proofs (absorbing finished/superseded, refused not selectable, no stall: every non-terminal has an exit via stale/cancel), table, tests; parity against fleetkit/switchboard/launch_queue.py's fold on generated logs | lean-t10 |
| lean-t12 | lean+fsm | Reminder delivery lifecycle (per-item phases: pending, due, delivered, dropped, rearmed, suppressed): spec, proofs (no revive, re-arm once per delivery), table, parity against fleetkit/switchboard/{delivery_judge,reminders_rearm,...} | lean-t10 |
| lean-t13 | lean+fsm | Heartbeat pane supervision: spec of the five decisions, proofs (backoff bounded by the interval, chronic verdict monotone in failures, not-wakeable never counted as an error), table, parity against fleetkit/floor/tick.py + health.py | lean-t10 |
| lean-t14 | lean+fsm | Plan review: rounds cap, escalation target, consensus (spec + proofs: no round past the cap, an escalation always has an owner, consensus recorded once) | lean-t10 |
| lean-t15 | lean+fsm | Daemon/relay liveness (small): phases and the 'retried forever in silence' liveness theorem | lean-t13 |

### Phase 3: wiring, authority area, rollout (7 tasks)
| Id | Domain | Task | Deps |
|---|---|---|---|
| lean-t16 | wiring | Shadow wiring of the decision table at the existing FLEET_FSM4_SHADOW sites (record-only, behind a flag, default off): AFTER the legacy deletions land | lean-t10 + owner deletions done |
| lean-t17 | wiring | Shadow wiring for queue, reminders, heartbeat (one task each, flags default off) | lean-t11..lean-t13, lean-t16 |
| lean-t18 | wiring | `enforce` mode for the machines whose shadow traces show zero unexplained divergences over an owner-chosen window (per machine, owner go) | lean-t16, lean-t17, owner go |
| lean-t19 | lean+fsm | Merge-gate / clear machine (AUTHORITY AREA, owner-reviewed): spec 'no merge without the required gates', table, parity against bin/merge_gate.py predicates | lean-t10, owner go |
| lean-t20 | lean+fsm | Worker/session lifecycle for the launcher-side states (the Floor controller's own states are out of repository: the spec covers only what this repo owns, and lists the interface assumptions) | lean-t10 |
| lean-t21 | tools | Trace-replay tool: re-run recorded shadow JSON-lines traces through a table and print the first divergence | lean-t16 |
| lean-t22 | docs | Final rollout report, operator doc (flags, how to read a divergence), plan retrospective | all |

## 5. Risks and open decisions for the owner
1. **Lean toolchain availability**: CI-only is the recommendation (Floor land gates stay offline). Decision: accept CI-only, or bake Lean into the worker image (not required).
2. **Spec fidelity**: a Lean model transcribed from the Python can encode the same mistake twice. Mitigation: the pilot's independent oracle (840 vectors), and any disagreement found is reported, not silently fixed (the daemon's real governance does not have the engine's shape: docs/fsm4-hook-points.md).
3. **Proof maintenance cost** is real: keep specs small (phase machines, not data), one theorem family per machine, no clever tactics; a failing proof blocks CI, so specs only change in deliberate tasks.
4. **Table drift**: closed by regenerate-and-diff in CI plus a hash check in the offline gate.
5. **Authority area**: lean-t19 and any enforce mode on decisions need the owner's explicit go; enforce is per machine and reversible by one flag.
6. **Fallback rule (P15)**: the engine's `enforce` mode is a stricter regime than the current stderr-then-legacy fallback; the owner's earlier open decision on that rule must be settled before lean-t18.

## 6. Executive summary (five bullets)
- The seven machines worth formalising, by impact: decisions/escalation (FSM 4), launch queue, reminder delivery, plan review, heartbeat pane supervision, merge gate/clear (authority), worker/session lifecycle; liveness is a small eighth.
- Pilot recommendation: the FSM-4 decision machine: finite (840 inputs), already pure, already pinned by vectors, invariants match what councils and the owner enforced in Phase 2, and no `bin/` file is touched.
- Architecture: Lean 4 specs under `fsm/` (build/CI only, core library, no external packages) -> generated Python tables checked in under `fleetkit/fsm/tables/` -> a stdlib-only engine in a new `fsm` layer with off/shadow/enforce modes; offline land gates verify spec hashes, three-way parity and negative tests; Lean proofs run in a CI job with regenerate-and-diff.
- Sequencing: Phases 0-2 are purely additive (new files plus one-line hot-file edits) and do not collide with the owner-hold legacy deletions or the worker-image roll (the image already stages all of `fleetkit/`); wiring and enforce (Phase 3) happen after the deletions, per machine, behind flags, with the merge-gate machine last and owner-reviewed.
- Size: 22 tasks (2 + 8 + 5 + 7), launchable as a parallel Swarm after approval; Phase 1 is the only critical path and is about eight sequential-ish tasks, two of which (lean-t03 and lean-t04) run in parallel.
