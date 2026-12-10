# Fleet Command Phase 0 status

The eight Lean modules under `fsm/FleetCommandFsm/` and their golden vectors. Table and lists copied from the files; checked against them by `tests/switchboard/test_fcmd_integration.py`.

| module | vectors | theorems declared | PENDING PROOF | design choices | unify |
|---|---|---|---|---|---|
| InitiativeLifecycle | 45 | 11 | none | 9 | 1 |
| InitiativeProgress | 35 | 5 | none | 5 | 1 |
| DispatchQueue | 30 | 5 | none | 4 | 1 |
| FleetLiveness | 35 | 10 | none | 5 | 1 |
| DecisionCustody | 35 | 14 | none | 5 | 1 |
| ScopedCosThread | 30 | 3 | `draft_edit_never_launches_without_owner_approve` `multiple_drafts_isolated` | 4 | 1 |
| CompletedLedger | 30 | 8 | none | 5 | 1 |
| CanonicalViewModel | 35 | 8 | none | 4 | 1 |

## Design choices for the owner to review

### InitiativeLifecycle
-- DESIGN CHOICE: one state holds the status, `rev` (the ETag of the charter), `note` (the
-- DESIGN CHOICE: a refusal is a value (an effect such as `readOnly` or `badStatus`) and the
-- DESIGN CHOICE: Done and Cancelled are terminal: every action is refused with `badStatus`.
-- DESIGN CHOICE: drafts are added and approved only in Draft; `markReady` needs an approved
-- DESIGN CHOICE: `rev` goes up by one on every addDraft, approveDraft and successful edit; an
-- DESIGN CHOICE: Discovery refuses (`readOnly`) every action that changes content or work
-- DESIGN CHOICE: `pause` parks the queue in `held` and empties `queue`; `resume` puts `held` back.
-- DESIGN CHOICE: `finish` needs an empty queue and no workers. `cancel` works from any
-- DESIGN CHOICE: a Standing Order is a word; only the exact words "pause", "resume" and

### InitiativeProgress
-- DESIGN CHOICE: the bar has 4 segments. The state keeps `verified`, the number of facts
-- DESIGN CHOICE: a segment is lit only by `advance`, and only when a verified fact stands
-- DESIGN CHOICE: `retract` withdraws one fact (a regression) and clamps `filled` down so the
-- DESIGN CHOICE: blocking never changes the segments and is always reported (`blockedShown`),
-- DESIGN CHOICE: the invariant is `filled <= verified` and `verified <= 4`.

### DispatchQueue
-- DESIGN CHOICE: a dispatch is identified by a client id (a Nat). The state keeps the queue
-- DESIGN CHOICE: a refusal is a value: `duplicate` for a repeated client id, `notFound` for a
-- DESIGN CHOICE: the reorder is `setPriority id p`: the item leaves the queue and is inserted
-- DESIGN CHOICE: targets are a closed local set of three fixture repositories.

### FleetLiveness
-- DESIGN CHOICE: one telemetry row per worker joins three signals: the heartbeat (`beat`:
-- DESIGN CHOICE: a row is DEAD when it is not busy and its heartbeat is not fresh. Activity is
-- DESIGN CHOICE: a row is SILENT when it is busy with a lapsed heartbeat, or blocked without an
-- DESIGN CHOICE: the Health Pill is the worst verdict over all rows (ok for an empty fleet). It
-- DESIGN CHOICE: a refusal is a value: `notFound` for an owner label or removal of an unknown

### DecisionCustody
-- DESIGN CHOICE: three tiers (cos, caretaker, worker) each hold at most one open exception (a
-- DESIGN CHOICE: `submit tier ver` is an optimistic commit: it succeeds only on an open exception
-- DESIGN CHOICE: a refusal is a value and leaves the whole state unchanged. Every action answers
-- DESIGN CHOICE: `preventRepeat tier` ("Never ask this again") applies to a SUBMITTED exception:
-- DESIGN CHOICE: `raise` on an occupied slot (open or submitted) is `occupied`: the slot is

### ScopedCosThread
-- DESIGN CHOICE: a thread is one draft. A draft is bound to one entity (an initiative id) when
-- DESIGN CHOICE: the only way a draft launches is the owner's `ownerApprove`; there is no
-- DESIGN CHOICE: a refusal is a value: the state is unchanged and one `refused` effect is returned.
-- DESIGN CHOICE: `retarget` (move a thread to another entity) is always refused with threadBound.

### CompletedLedger
-- DESIGN CHOICE: a landed entry is (worker id, repo, landing tick); the ledger is a list, newest last.
-- DESIGN CHOICE: landing an id that is already in the ledger is refused (effect `duplicate`, state kept),
-- DESIGN CHOICE: a worker may land while not live (for example just after a cancel): it is still recorded.
-- DESIGN CHOICE: the Just Landed strip lists entries with tick <= now <= tick + window (both ends
-- DESIGN CHOICE: cancel and cancelAll only drain `live`; no action ever removes a ledger entry.

### CanonicalViewModel
-- DESIGN CHOICE: the five facts of a Home card are: initiative id, worker count, blocked
-- DESIGN CHOICE: a Caretaker is 1:1 with its Initiative (field `cid`); the Repo graph shown is
-- DESIGN CHOICE: the UI state is the shown view and the focused initiative; UI actions
-- DESIGN CHOICE: repositories are a closed local set of three fixture repositories.

## Names to unify

### InitiativeLifecycle
-- UNIFY: draft ids, worker ids and the status names with the other FleetCommandFsm modules.

### InitiativeProgress
-- UNIFY: the initiative this bar belongs to (an id) is owned by another module.

### DispatchQueue
-- UNIFY: Target (the repository a dispatch aims at) and the client id with other modules.

### FleetLiveness
-- UNIFY: the worker id (a Nat) and the severity scale with the other modules.

### DecisionCustody
-- UNIFY: Tier (the three levels) and topic (a Nat) with the escalation and thread modules.

### ScopedCosThread
-- UNIFY: entity is a Nat standing for the initiative id owned by another module.

### CompletedLedger
-- UNIFY: worker id (Nat) and repo (three-value enum) are local stand-ins for the shared types.

### CanonicalViewModel
-- UNIFY: Repo, Stage (worker state) and the initiative and caretaker ids with other modules.

## What is NOT verified

- Nothing in these modules has been compiled by Lean (no lake in the Floor sandboxes).
- The 275 vectors are hand-derived and unchecked against the Lean step.
- The proofs were written blind.

Phase 0 is NOT exited until `lake build` is green with zero warnings, the Lean-side regeneration diff of the vectors is empty and the PENDING list is empty.

## Next steps

1. The owner installs the CI workflow `docs/plans/fsm-proofs.workflow.yml.txt`.
2. An `ExportVectors` exporter.
3. Phase 1: the Rust core crate with the 275-vector conformance suite.
