/-!
InitiativeLifecycle: the life of one initiative (Draft, Discovery, Ready, Active, Paused, Done,
Cancelled) with several drafts, an ETag lock on edits and exact-word Standing Orders.
Lean not compiled in this sandbox (no `lake`): the file was written blind; the integration
slice compiles it.

-- DESIGN CHOICE: one state holds the status, `rev` (the ETag of the charter), `note` (the
-- edited content, one Nat), the drafts (id and approved flag), `queue` (approved drafts waiting
-- for a worker), `held` (the queue parked by a pause), `workers` (dispatched drafts) and
-- `ledger` (completed drafts, oldest first).
-- DESIGN CHOICE: a refusal is a value (an effect such as `readOnly` or `badStatus`) and the
-- state is returned unchanged. Every action answers with at least one effect.
-- DESIGN CHOICE: Done and Cancelled are terminal: every action is refused with `badStatus`.
-- DESIGN CHOICE: drafts are added and approved only in Draft; `markReady` needs an approved
-- draft; `enqueue` needs an approved draft and Active; `dispatchNext` moves the queue head to
-- the workers and needs Active; `complete` works in Active and Paused (running workers finish).
-- DESIGN CHOICE: `rev` goes up by one on every addDraft, approveDraft and successful edit; an
-- `edit etag note` with an etag other than `rev` is a `conflict` and changes nothing.
-- DESIGN CHOICE: Discovery refuses (`readOnly`) every action that changes content or work
-- (addDraft, approveDraft, edit, enqueue, dispatchNext, complete); it can still finish or cancel.
-- DESIGN CHOICE: `pause` parks the queue in `held` and empties `queue`; `resume` puts `held` back.
-- DESIGN CHOICE: `finish` needs an empty queue and no workers. `cancel` works from any
-- non-terminal status, empties queue, held and workers (one `drained` effect per worker) and keeps
-- the ledger.
-- DESIGN CHOICE: a Standing Order is a word; only the exact words "pause", "resume" and
-- "cancel" mean an action; any other word (other case, extra words, empty) is `notAnOrder`.
-- UNIFY: draft ids, worker ids and the status names with the other FleetCommandFsm modules.

The vectors below and vectors/InitiativeLifecycle.json are the same data; the python test
tests/switchboard/test_fcmd_InitiativeLifecycle.py fails if they differ.

JSON encoding of the golden vectors (vectors/InitiativeLifecycle.json):
* State: {"drafts": [{"approved": Bool, "id": Nat}...], "held": [Nat...], "ledger": [Nat...],
  "note": Nat, "queue": [Nat...], "rev": Nat, "status": "draft" | "discovery" | "ready" |
  "active" | "paused" | "done" | "cancelled", "workers": [Nat...]}.
* Action: {"kind": "addDraft" | "approveDraft" | "enqueue" | "complete", "id": Nat}
  | {"kind": "edit", "etag": Nat, "note": Nat} | {"kind": "standingOrder", "word": String}
  | {"kind": "startDiscovery" | "finishDiscovery" | "markReady" | "activate" | "dispatchNext"
  | "pause" | "resume" | "finish" | "cancel"}.
* Effect: {"kind": K} or {"kind": K, "n": Nat} where K with n is draftAdded, draftApproved,
  edited, conflict, queued, dispatched, completed, drained, duplicate, unknown, unapproved and K
  without n is discoveryStarted, discoveryFinished, readied, activated, halted, resumed, closed,
  stopped, readOnly, badStatus, notApproved, emptyQueue, notDrained, notAnOrder.

Theorems (plain words):
* discovery_is_read_only: in Discovery no action changes the drafts, the ETag, the note or the
  ledger.
* pause_stops_new_dispatches: in Paused, dispatchNext and enqueue change nothing.
* resume_restores_exact_queue: pause then resume on an Active initiative gives back the same
  queue (and the same workers and ledger).
* cancel_is_terminal_and_drains_workers: cancelling a live initiative leaves status Cancelled,
  no workers, no queue, no held queue, one `drained` per worker, and every later action is refused.
* cancel_preserves_completed_ledger: cancel never changes the ledger (nor the drafts).
* unapproved_draft_never_dispatches: enqueue of a draft that is not approved leaves the queue
  and the workers as they were (workers only come from the queue).
* optimistic_etag_prevents_clobber: an edit with an etag other than the current one changes nothing.
* standing_order_exact_words: the three exact words map to pause, resume, cancel and every other
  word maps to no action.
-/

namespace FleetCommandFsm.InitiativeLifecycle

inductive Status where
  | draft | discovery | ready | active | paused | done | cancelled
  deriving DecidableEq, Repr

structure Draft where
  id : Nat
  approved : Bool
  deriving DecidableEq, Repr

structure State where
  status : Status
  rev : Nat
  note : Nat
  drafts : List Draft
  queue : List Nat
  held : List Nat
  workers : List Nat
  ledger : List Nat
  deriving DecidableEq, Repr

inductive Action where
  | addDraft (id : Nat)
  | approveDraft (id : Nat)
  | edit (etag : Nat) (note : Nat)
  | startDiscovery
  | finishDiscovery
  | markReady
  | activate
  | enqueue (id : Nat)
  | dispatchNext
  | complete (id : Nat)
  | pause
  | resume
  | finish
  | cancel
  | standingOrder (word : String)
  deriving DecidableEq, Repr

inductive Effect where
  | draftAdded (n : Nat)
  | draftApproved (n : Nat)
  | edited (n : Nat)
  | conflict (n : Nat)
  | discoveryStarted
  | discoveryFinished
  | readied
  | activated
  | queued (n : Nat)
  | dispatched (n : Nat)
  | completed (n : Nat)
  | halted
  | resumed
  | closed
  | stopped
  | drained (n : Nat)
  | readOnly
  | badStatus
  | duplicate (n : Nat)
  | unknown (n : Nat)
  | notApproved
  | unapproved (n : Nat)
  | emptyQueue
  | notDrained
  | notAnOrder
  deriving DecidableEq, Repr

def isTerminal : Status -> Bool
  | .done => true
  | .cancelled => true
  | _ => false

/-- Actions that change content or work: refused in Discovery. -/
def mutates : Action -> Bool
  | .addDraft _ => true
  | .approveDraft _ => true
  | .edit _ _ => true
  | .enqueue _ => true
  | .dispatchNext => true
  | .complete _ => true
  | _ => false

def hasDraft (ds : List Draft) (i : Nat) : Bool := ds.any (fun x => x.id == i)

def approved (ds : List Draft) (i : Nat) : Bool := ds.any (fun x => x.id == i && x.approved)

def hasApproved (ds : List Draft) : Bool := ds.any (fun x => x.approved)

/-- The exact words of the Standing Orders. -/
def orderOf (w : String) : Option Action :=
  if w = "pause" then some Action.pause
  else if w = "resume" then some Action.resume
  else if w = "cancel" then some Action.cancel
  else none

def resolve : Action -> Option Action
  | .standingOrder w => orderOf w
  | a => some a

def doCancel (s : State) : Prod State (List Effect) :=
  ({ s with status := Status.cancelled, queue := [], held := [], workers := [] },
   Effect.stopped :: s.workers.map Effect.drained)

def run (s : State) (b : Action) : Prod State (List Effect) :=
  if s.status = Status.discovery /\ mutates b = true then (s, [Effect.readOnly])
  else match b with
  | .addDraft i =>
    if s.status = Status.draft then
      (if hasDraft s.drafts i = true then (s, [Effect.duplicate i])
       else ({ s with drafts := s.drafts ++ [{ id := i, approved := false }], rev := s.rev + 1 },
             [Effect.draftAdded i]))
    else (s, [Effect.badStatus])
  | .approveDraft i =>
    if s.status = Status.draft then
      (if hasDraft s.drafts i = true then
         ({ s with drafts := s.drafts.map (fun x => if x.id = i then { x with approved := true } else x),
                   rev := s.rev + 1 }, [Effect.draftApproved i])
       else (s, [Effect.unknown i]))
    else (s, [Effect.badStatus])
  | .edit e n =>
    if e = s.rev then ({ s with note := n, rev := s.rev + 1 }, [Effect.edited (s.rev + 1)])
    else (s, [Effect.conflict s.rev])
  | .startDiscovery =>
    if s.status = Status.draft then ({ s with status := Status.discovery }, [Effect.discoveryStarted])
    else (s, [Effect.badStatus])
  | .finishDiscovery =>
    if s.status = Status.discovery then ({ s with status := Status.draft }, [Effect.discoveryFinished])
    else (s, [Effect.badStatus])
  | .markReady =>
    if s.status = Status.draft then
      (if hasApproved s.drafts = true then ({ s with status := Status.ready }, [Effect.readied])
       else (s, [Effect.notApproved]))
    else (s, [Effect.badStatus])
  | .activate =>
    if s.status = Status.ready then ({ s with status := Status.active }, [Effect.activated])
    else (s, [Effect.badStatus])
  | .enqueue i =>
    if approved s.drafts i = true then
      (if s.status = Status.active then
         (if s.queue.contains i || s.workers.contains i || s.ledger.contains i then (s, [Effect.duplicate i])
          else ({ s with queue := s.queue ++ [i] }, [Effect.queued i]))
       else (s, [Effect.badStatus]))
    else (s, [Effect.unapproved i])
  | .dispatchNext =>
    if s.status = Status.active then
      (match s.queue with
       | [] => (s, [Effect.emptyQueue])
       | d :: r => ({ s with queue := r, workers := s.workers ++ [d] }, [Effect.dispatched d]))
    else (s, [Effect.badStatus])
  | .complete i =>
    if s.status = Status.active \/ s.status = Status.paused then
      (if s.workers.contains i then
         ({ s with workers := s.workers.filter (fun x => x != i), ledger := s.ledger ++ [i] },
          [Effect.completed i])
       else (s, [Effect.unknown i]))
    else (s, [Effect.badStatus])
  | .pause =>
    if s.status = Status.active then
      ({ s with status := Status.paused, held := s.queue, queue := [] }, [Effect.halted])
    else (s, [Effect.badStatus])
  | .resume =>
    if s.status = Status.paused then
      ({ s with status := Status.active, queue := s.held, held := [] }, [Effect.resumed])
    else (s, [Effect.badStatus])
  | .finish =>
    if s.status = Status.active then
      (if s.queue = [] /\ s.workers = [] then ({ s with status := Status.done }, [Effect.closed])
       else (s, [Effect.notDrained]))
    else (s, [Effect.badStatus])
  | .cancel => doCancel s
  | .standingOrder _ => (s, [Effect.notAnOrder])

def step (s : State) (a : Action) : Prod State (List Effect) :=
  if isTerminal s.status = true then (s, [Effect.badStatus])
  else match resolve a with
    | none => (s, [Effect.notAnOrder])
    | some b => run s b

structure Vector where
  id : String
  initial : State
  action : Action
  state : State
  effects : List Effect

def checkVector (v : Vector) : Bool :=
  decide (step v.initial v.action = (v.state, v.effects))

def vectors : List Vector := [
  { id := "InitiativeLifecycle-001", initial := { status := .draft, rev := 0, note := 0, drafts := [], queue := [], held := [], workers := [], ledger := [] },
    action := (.addDraft 1),
    state := { status := .draft, rev := 1, note := 0, drafts := [{ id := 1, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.draftAdded 1] },
  { id := "InitiativeLifecycle-002", initial := { status := .draft, rev := 1, note := 0, drafts := [{ id := 1, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.addDraft 2),
    state := { status := .draft, rev := 2, note := 0, drafts := [{ id := 1, approved := false }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.draftAdded 2] },
  { id := "InitiativeLifecycle-003", initial := { status := .draft, rev := 2, note := 0, drafts := [{ id := 1, approved := false }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.addDraft 1),
    state := { status := .draft, rev := 2, note := 0, drafts := [{ id := 1, approved := false }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.duplicate 1] },
  { id := "InitiativeLifecycle-004", initial := { status := .ready, rev := 2, note := 0, drafts := [{ id := 1, approved := true }], queue := [], held := [], workers := [], ledger := [] },
    action := (.addDraft 3),
    state := { status := .ready, rev := 2, note := 0, drafts := [{ id := 1, approved := true }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.badStatus] },
  { id := "InitiativeLifecycle-005", initial := { status := .draft, rev := 2, note := 0, drafts := [{ id := 1, approved := false }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.approveDraft 2),
    state := { status := .draft, rev := 3, note := 0, drafts := [{ id := 1, approved := false }, { id := 2, approved := true }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.draftApproved 2] },
  { id := "InitiativeLifecycle-006", initial := { status := .draft, rev := 1, note := 0, drafts := [{ id := 1, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.approveDraft 9),
    state := { status := .draft, rev := 1, note := 0, drafts := [{ id := 1, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.unknown 9] },
  { id := "InitiativeLifecycle-007", initial := { status := .draft, rev := 2, note := 1, drafts := [{ id := 1, approved := false }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.edit 2 7),
    state := { status := .draft, rev := 3, note := 7, drafts := [{ id := 1, approved := false }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.edited 3] },
  { id := "InitiativeLifecycle-008", initial := { status := .draft, rev := 3, note := 7, drafts := [{ id := 1, approved := false }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.edit 2 9),
    state := { status := .draft, rev := 3, note := 7, drafts := [{ id := 1, approved := false }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.conflict 3] },
  { id := "InitiativeLifecycle-009", initial := { status := .draft, rev := 3, note := 7, drafts := [{ id := 1, approved := false }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.edit 5 9),
    state := { status := .draft, rev := 3, note := 7, drafts := [{ id := 1, approved := false }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.conflict 3] },
  { id := "InitiativeLifecycle-010", initial := { status := .draft, rev := 1, note := 0, drafts := [{ id := 1, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.startDiscovery),
    state := { status := .discovery, rev := 1, note := 0, drafts := [{ id := 1, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.discoveryStarted] },
  { id := "InitiativeLifecycle-011", initial := { status := .ready, rev := 1, note := 0, drafts := [{ id := 1, approved := true }], queue := [], held := [], workers := [], ledger := [] },
    action := (.startDiscovery),
    state := { status := .ready, rev := 1, note := 0, drafts := [{ id := 1, approved := true }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.badStatus] },
  { id := "InitiativeLifecycle-012", initial := { status := .discovery, rev := 1, note := 0, drafts := [{ id := 1, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.finishDiscovery),
    state := { status := .draft, rev := 1, note := 0, drafts := [{ id := 1, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.discoveryFinished] },
  { id := "InitiativeLifecycle-013", initial := { status := .discovery, rev := 1, note := 0, drafts := [{ id := 1, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.addDraft 2),
    state := { status := .discovery, rev := 1, note := 0, drafts := [{ id := 1, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.readOnly] },
  { id := "InitiativeLifecycle-014", initial := { status := .discovery, rev := 1, note := 0, drafts := [{ id := 1, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.approveDraft 1),
    state := { status := .discovery, rev := 1, note := 0, drafts := [{ id := 1, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.readOnly] },
  { id := "InitiativeLifecycle-015", initial := { status := .discovery, rev := 1, note := 0, drafts := [{ id := 1, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.edit 1 4),
    state := { status := .discovery, rev := 1, note := 0, drafts := [{ id := 1, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.readOnly] },
  { id := "InitiativeLifecycle-016", initial := { status := .discovery, rev := 2, note := 0, drafts := [{ id := 1, approved := true }], queue := [], held := [], workers := [], ledger := [] },
    action := (.enqueue 1),
    state := { status := .discovery, rev := 2, note := 0, drafts := [{ id := 1, approved := true }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.readOnly] },
  { id := "InitiativeLifecycle-017", initial := { status := .discovery, rev := 2, note := 0, drafts := [{ id := 1, approved := true }], queue := [], held := [], workers := [], ledger := [] },
    action := (.standingOrder "pause"),
    state := { status := .discovery, rev := 2, note := 0, drafts := [{ id := 1, approved := true }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.badStatus] },
  { id := "InitiativeLifecycle-018", initial := { status := .draft, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.markReady),
    state := { status := .ready, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.readied] },
  { id := "InitiativeLifecycle-019", initial := { status := .draft, rev := 1, note := 0, drafts := [{ id := 1, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.markReady),
    state := { status := .draft, rev := 1, note := 0, drafts := [{ id := 1, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.notApproved] },
  { id := "InitiativeLifecycle-020", initial := { status := .ready, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.activate),
    state := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.activated] },
  { id := "InitiativeLifecycle-021", initial := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.enqueue 1),
    state := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := false }], queue := [1], held := [], workers := [], ledger := [] },
    effects := [.queued 1] },
  { id := "InitiativeLifecycle-022", initial := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := false }], queue := [1], held := [], workers := [], ledger := [] },
    action := (.enqueue 2),
    state := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := false }], queue := [1], held := [], workers := [], ledger := [] },
    effects := [.unapproved 2] },
  { id := "InitiativeLifecycle-023", initial := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.enqueue 9),
    state := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.unapproved 9] },
  { id := "InitiativeLifecycle-024", initial := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := false }], queue := [1], held := [], workers := [], ledger := [] },
    action := (.enqueue 1),
    state := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := false }], queue := [1], held := [], workers := [], ledger := [] },
    effects := [.duplicate 1] },
  { id := "InitiativeLifecycle-025", initial := { status := .paused, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [1], workers := [], ledger := [] },
    action := (.enqueue 2),
    state := { status := .paused, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [1], workers := [], ledger := [] },
    effects := [.badStatus] },
  { id := "InitiativeLifecycle-026", initial := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [1, 2], held := [], workers := [], ledger := [] },
    action := (.dispatchNext),
    state := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [2], held := [], workers := [1], ledger := [] },
    effects := [.dispatched 1] },
  { id := "InitiativeLifecycle-027", initial := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [], workers := [], ledger := [] },
    action := (.dispatchNext),
    state := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.emptyQueue] },
  { id := "InitiativeLifecycle-028", initial := { status := .paused, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [1, 2], workers := [], ledger := [] },
    action := (.dispatchNext),
    state := { status := .paused, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [1, 2], workers := [], ledger := [] },
    effects := [.badStatus] },
  { id := "InitiativeLifecycle-029", initial := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [2], held := [], workers := [1], ledger := [] },
    action := (.complete 1),
    state := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [2], held := [], workers := [], ledger := [1] },
    effects := [.completed 1] },
  { id := "InitiativeLifecycle-030", initial := { status := .paused, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [2], workers := [1], ledger := [] },
    action := (.complete 1),
    state := { status := .paused, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [2], workers := [], ledger := [1] },
    effects := [.completed 1] },
  { id := "InitiativeLifecycle-031", initial := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [], workers := [1], ledger := [] },
    action := (.complete 2),
    state := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [], workers := [1], ledger := [] },
    effects := [.unknown 2] },
  { id := "InitiativeLifecycle-032", initial := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }, { id := 3, approved := true }], queue := [2, 3], held := [], workers := [1], ledger := [] },
    action := (.pause),
    state := { status := .paused, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }, { id := 3, approved := true }], queue := [], held := [2, 3], workers := [1], ledger := [] },
    effects := [.halted] },
  { id := "InitiativeLifecycle-033", initial := { status := .paused, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }, { id := 3, approved := true }], queue := [], held := [2, 3], workers := [1], ledger := [] },
    action := (.resume),
    state := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }, { id := 3, approved := true }], queue := [2, 3], held := [], workers := [1], ledger := [] },
    effects := [.resumed] },
  { id := "InitiativeLifecycle-034", initial := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }], queue := [], held := [], workers := [], ledger := [1] },
    action := (.finish),
    state := { status := .done, rev := 3, note := 0, drafts := [{ id := 1, approved := true }], queue := [], held := [], workers := [], ledger := [1] },
    effects := [.closed] },
  { id := "InitiativeLifecycle-035", initial := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [2], held := [], workers := [], ledger := [1] },
    action := (.finish),
    state := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [2], held := [], workers := [], ledger := [1] },
    effects := [.notDrained] },
  { id := "InitiativeLifecycle-036", initial := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }, { id := 3, approved := true }], queue := [3], held := [], workers := [1, 2], ledger := [4, 5] },
    action := (.cancel),
    state := { status := .cancelled, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }, { id := 3, approved := true }], queue := [], held := [], workers := [], ledger := [4, 5] },
    effects := [.stopped, .drained 1, .drained 2] },
  { id := "InitiativeLifecycle-037", initial := { status := .paused, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [2], workers := [1], ledger := [4] },
    action := (.cancel),
    state := { status := .cancelled, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [], workers := [], ledger := [4] },
    effects := [.stopped, .drained 1] },
  { id := "InitiativeLifecycle-038", initial := { status := .cancelled, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [], workers := [], ledger := [4] },
    action := (.addDraft 7),
    state := { status := .cancelled, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [], workers := [], ledger := [4] },
    effects := [.badStatus] },
  { id := "InitiativeLifecycle-039", initial := { status := .done, rev := 3, note := 0, drafts := [{ id := 1, approved := true }], queue := [], held := [], workers := [], ledger := [1] },
    action := (.activate),
    state := { status := .done, rev := 3, note := 0, drafts := [{ id := 1, approved := true }], queue := [], held := [], workers := [], ledger := [1] },
    effects := [.badStatus] },
  { id := "InitiativeLifecycle-040", initial := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [2], held := [], workers := [1], ledger := [] },
    action := (.standingOrder "pause"),
    state := { status := .paused, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [2], workers := [1], ledger := [] },
    effects := [.halted] },
  { id := "InitiativeLifecycle-041", initial := { status := .paused, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [2], workers := [1], ledger := [] },
    action := (.standingOrder "resume"),
    state := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [2], held := [], workers := [1], ledger := [] },
    effects := [.resumed] },
  { id := "InitiativeLifecycle-042", initial := { status := .paused, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [2], workers := [1], ledger := [] },
    action := (.standingOrder "cancel"),
    state := { status := .cancelled, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.stopped, .drained 1] },
  { id := "InitiativeLifecycle-043", initial := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [2], held := [], workers := [], ledger := [] },
    action := (.standingOrder "Pause"),
    state := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [2], held := [], workers := [], ledger := [] },
    effects := [.notAnOrder] },
  { id := "InitiativeLifecycle-044", initial := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [2], held := [], workers := [], ledger := [] },
    action := (.standingOrder "pause now"),
    state := { status := .active, rev := 3, note := 0, drafts := [{ id := 1, approved := true }, { id := 2, approved := true }], queue := [2], held := [], workers := [], ledger := [] },
    effects := [.notAnOrder] },
  { id := "InitiativeLifecycle-045", initial := { status := .ready, rev := 3, note := 2, drafts := [{ id := 1, approved := true }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    action := (.edit 3 8),
    state := { status := .ready, rev := 4, note := 8, drafts := [{ id := 1, approved := true }, { id := 2, approved := false }], queue := [], held := [], workers := [], ledger := [] },
    effects := [.edited 4] }
]

theorem vectors_count : vectors.length = 45 := by decide

set_option maxRecDepth 100000 in
theorem vectors_hold : vectors.all checkVector = true := by decide

/-- A terminal status refuses every action and keeps the state. -/
theorem terminal_refuses (s : State) (h : isTerminal s.status = true) (a : Action) :
    step s a = (s, [Effect.badStatus]) := by
  simp [step, h]

/-- In Discovery no action changes the drafts, the ETag, the note or the ledger. -/
theorem discovery_is_read_only (s : State) (h : s.status = Status.discovery) (a : Action) :
    (step s a).1.drafts = s.drafts /\ (step s a).1.rev = s.rev /\ (step s a).1.note = s.note /\
      (step s a).1.ledger = s.ledger := by
  cases hr : resolve a with
  | none => simp [step, isTerminal, h, hr]
  | some b => cases b <;> simp [step, run, mutates, doCancel, isTerminal, h, hr]

/-- While paused, dispatchNext and enqueue change nothing: no new dispatch starts. -/
theorem pause_stops_new_dispatches (s : State) (h : s.status = Status.paused) (i : Nat) :
    (step s Action.dispatchNext).1 = s /\ (step s (Action.enqueue i)).1 = s := by
  constructor
  . simp [step, resolve, run, mutates, isTerminal, h]
  . simp [step, resolve, run, mutates, isTerminal, h]
    all_goals (try split)
    all_goals simp

/-- Pause then resume on an Active initiative gives back the same queue, workers and ledger. -/
theorem resume_restores_exact_queue (s : State) (h : s.status = Status.active) :
    (step (step s Action.pause).1 Action.resume).1.queue = s.queue /\
      (step (step s Action.pause).1 Action.resume).1.workers = s.workers /\
      (step (step s Action.pause).1 Action.resume).1.ledger = s.ledger := by
  simp [step, resolve, run, mutates, isTerminal, h]

/-- Cancelling a live initiative: Cancelled, no workers, no queue, nothing held, one `drained`
per worker, and every later action is refused. -/
theorem cancel_is_terminal_and_drains_workers (s : State) (h : isTerminal s.status = false) :
    (step s Action.cancel).1.status = Status.cancelled /\ (step s Action.cancel).1.workers = [] /\
      (step s Action.cancel).1.queue = [] /\ (step s Action.cancel).1.held = [] /\
      (step s Action.cancel).2 = Effect.stopped :: s.workers.map Effect.drained /\
      forall a, step (step s Action.cancel).1 a = ((step s Action.cancel).1, [Effect.badStatus]) := by
  have hc : (step s Action.cancel).1.status = Status.cancelled := by
    simp [step, resolve, run, mutates, doCancel, h]
  refine And.intro hc (And.intro ?_ (And.intro ?_ (And.intro ?_ (And.intro ?_ ?_))))
  . simp [step, resolve, run, mutates, doCancel, h]
  . simp [step, resolve, run, mutates, doCancel, h]
  . simp [step, resolve, run, mutates, doCancel, h]
  . simp [step, resolve, run, mutates, doCancel, h]
  . intro a
    exact terminal_refuses _ (by simp [isTerminal, hc]) a

/-- Cancel never changes the completed ledger (nor the drafts). -/
theorem cancel_preserves_completed_ledger (s : State) :
    (step s Action.cancel).1.ledger = s.ledger /\ (step s Action.cancel).1.drafts = s.drafts := by
  cases ht : isTerminal s.status <;> simp [step, resolve, run, mutates, doCancel, ht]

/-- Enqueue of a draft that is not approved leaves the queue and the workers as they were. -/
theorem unapproved_draft_never_dispatches (s : State) (i : Nat) (h : approved s.drafts i = false) :
    (step s (Action.enqueue i)).1.queue = s.queue /\ (step s (Action.enqueue i)).1.workers = s.workers := by
  cases ht : isTerminal s.status <;> simp [step, resolve, run, mutates, ht, h]
  all_goals (try split)
  all_goals simp

/-- An edit with an etag other than the current one changes nothing. -/
theorem optimistic_etag_prevents_clobber (s : State) (e n : Nat) (h : Not (e = s.rev)) :
    (step s (Action.edit e n)).1 = s := by
  cases ht : isTerminal s.status <;> simp [step, resolve, run, mutates, ht, h]
  all_goals (try split)
  all_goals simp

/-- Only the exact words pause, resume and cancel are orders; any other word is no action. -/
theorem standing_order_exact_words :
    orderOf "pause" = some Action.pause /\ orderOf "resume" = some Action.resume /\
      orderOf "cancel" = some Action.cancel /\
      forall w, Not (w = "pause") -> Not (w = "resume") -> Not (w = "cancel") -> orderOf w = none := by
  refine And.intro ?_ (And.intro ?_ (And.intro ?_ ?_))
  . first | decide | rfl | simp [orderOf]
  . first | decide | rfl | simp [orderOf]
  . first | decide | rfl | simp [orderOf]
  intro w h1 h2 h3
  simp [orderOf, h1, h2, h3]

end FleetCommandFsm.InitiativeLifecycle
