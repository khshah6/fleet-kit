# InitiativeFsm: interpretation (hybrid revision)

The owner's design file was not available; only the two orders below were. Every meaning they do not state is an
ASSUMED line, not the owner's rule. Hybrid order: "Hybrid model locked in: default 1 Caretaker per repo driven by
ephemeral per-epic OKRs (lane-split only when concurrent P0 epics touch disjoint areas; dedicated lanes auto-retire
when done; repo Caretakers enter Sleep(None) with timer_seconds=0 when all KRs are done/blocked_human)." Kernel order
(`the owner's kernel architecture order`): compile InitiativeFsm directly from Lean into the native fleet-kernel
(JSON-RPC over stdin/stdout), unify all Lean FSMs in that binary, Rust thins to a UI/IO shell.

Files: `fsm/FleetKitFsm/InitiativeFsm.lean`, `fleetkit/fsm4/initiative.py` (executable oracle for the differential gate,
not a policy to grow), `fsm/FleetKitFsm/vectors/InitiativeFsm.json` (written by `tools/fsm_vectors_initiative.py`),
`tests/switchboard/test_fleetkit_initiative_fsm.py`.

## State, events, effects

| State field | Meaning |
|---|---|
| `role` | `repo` or `lane`, fixed for the life of the record (default repo) |
| `krs` | KR name -> `open`, `done` or `blocked_human` (marker `[!]`) |
| `deps` | sorted open dependencies |
| `phase` | Active, Waiting, Escalated, Sleeping, Retired |
| `strikes`, `budget_used`, `pending` | stall count, self wakes used in the window, a future wake exists |

Events: KrDone, KrReopened, KrBlocked (open to blocked_human), KrUnblocked (blocked_human to open), KrAdded (new open
KR), DepAdded, DepResolved, SelfWakeFired, ProgressObserved(bool), WindowRolled, PersonReplied. Effects (`kind` tag, lower
case): wake(channel Targeted|SelfScheduled|Progress), schedule_self_wake, escalate, retire, noop, and
`{"kind":"sleep","until":null,"timer_seconds":0}`. Parameters: SELF_WAKE_BUDGET 3, STRIKE_LIMIT 2.

| KR set (at least one KR) | role lane | role repo |
|---|---|---|
| all done | Retired, effect retire | Sleeping, effect sleep |
| none open, one blocked_human | Sleeping, effect sleep | Sleeping, effect sleep |
| some open | normal rules | normal rules |

Sleeping wakes (Active, or Waiting if deps remain, with a Targeted wake) on KrReopened, KrUnblocked, KrAdded, a
KrDone/KrBlocked that leaves an open KR, DepAdded, DepResolved (known dep), PersonReplied. SelfWakeFired,
ProgressObserved, WindowRolled (budget reset) are NoOp there. Retired is absorbing.

## The seven properties

1. no_silent_idle_when_unblocked: Active, a KR open, no dependency: a wake is produced or pending. Sleeping is excluded (the deliberate quiet state).
2. auto_retire_when_all_krs_done: role lane, all KRs done (at least one): Retired with retire.
3. bounded_self_wake_budget: SelfScheduled wakes never exceed SELF_WAKE_BUDGET inside a window.
4. escalation_terminates_stall_loop: the second strike escalates once; no self wake follows until PersonReplied or a releasing DepResolved.
5. dep_event_unblocks_automatically: resolving the last dependency makes Waiting Active with a Targeted wake.
6. repo_sleeps_when_all_done_or_blocked: role repo, at least one KR, none open: Sleeping with the sleep effect, never Retired.
7. sleeping_has_no_scheduled_wake: in Sleeping nothing is pending and no self wake is produced.

## Assumptions

ASSUMED: Retired is absorbing, KrReopened included (reason: the order says auto-retire; reopening is a new initiative).
ASSUMED: SELF_WAKE_BUDGET is 3 per window (reason: the order gives no number; it is a named parameter).
ASSUMED: with the budget spent, SelfWakeFired falls back to a Progress wake (reason: a wake must not vanish silently).
ASSUMED: a KrDone for an unknown KR adds it as done (reason: the KR list is open-ended).
ASSUMED: KrReopened, KrBlocked, KrUnblocked for an unknown KR or a KR in the wrong status change nothing, still a Targeted wake (reason: nothing to transition).
ASSUMED: KrReopened turns done or blocked_human back to open (reason: reopening means work remains).
ASSUMED: a Targeted event while Escalated wakes but does not leave Escalated, except DepResolved which resets strikes (reason: only a person or a dependency change ends a stall).
ASSUMED: ProgressObserved(true) resets strikes and schedules the next self wake (reason: progress restarts the loop).
ASSUMED: WindowRolled only resets budget_used (reason: it is the window reset of the order).
ASSUMED: events that make no sense in a phase are NoOp, e.g. SelfWakeFired while Waiting (reason: no wake while blocked).
ASSUMED: Escalate carries the reason "stalled" (reason: the only escalation cause is the strike loop).
ASSUMED: PersonReplied clears Escalated to Active, or Waiting if dependencies remain (reason: "clears Escalated").
ASSUMED: role is a parameter of the instance, fixed for the record's life, default repo (reason: the order names roles but no role change).
ASSUMED: a lane with none open and one blocked_human Sleeps, it does not retire (reason: a lane waits for a human).
ASSUMED: no scheduled wake exists while Sleeping, so SelfWakeFired and ProgressObserved are NoOp there (reason: timer_seconds=0 means no timer).
ASSUMED: Sleeping beats Escalated and Waiting, and entering Sleeping resets strikes (reason: all KRs done or blocked outranks a stall).
ASSUMED: DepAdded or PersonReplied waking from Sleeping do not re-sleep in the same step; the next event re-evaluates (reason: the wake must reach the agent).
ASSUMED: DepResolved for an unknown dep and DepAdded of a known dep leave Sleeping asleep (reason: nothing changed).
ASSUMED: the old boolean KR form is removed and the old vectors are replaced (reason: nobody consumes them yet).

## Next slices

- The Rust port is CANCELLED by the owner's kernel architecture order: no hand port of InitiativeFsm.
- A Lean JSON adapter `fsm/FleetKernel/Json/InitiativeFsm.lean` for the fleet-kernel (a later slice, after the kernel skeleton lands).
- The kernel differential gate: replay the vectors and compare with the Python oracle; then Python stops deciding.
- Wiring the wake decision into the daemon (authority path: the owner's go on exact sites).

## NOT verified

Lean was never run: the file may not compile and every proof is a `-- PENDING PROOF` stub. The tests check the
properties by bounded search (sequences up to 6 events) on the Python oracle, not by proof.
