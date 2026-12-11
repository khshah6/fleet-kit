/-!
DispatchQueue: idempotent structured dispatch and set-preserving priority reorder.
Lean not compiled in this sandbox (no `lake`): the file was written blind; the integration
slice compiles it.

-- DESIGN CHOICE: a dispatch is identified by a client id (a Nat). The state keeps the queue
-- (always sorted by priority, highest first, equal priorities in arrival order) and `seen`,
-- every client id ever accepted, so a cancelled id is still a duplicate when sent again.
-- DESIGN CHOICE: a refusal is a value: `duplicate` for a repeated client id, `notFound` for a
-- cancel or priority change of an id that is not queued. Every action has at least one effect.
-- DESIGN CHOICE: the reorder is `setPriority id p`: the item leaves the queue and is inserted
-- again at its priority place (behind items of equal priority); no item is added or lost.
-- DESIGN CHOICE: targets are a closed local set of three fixture repositories.
-- UNIFY: Target (the repository a dispatch aims at) and the client id with other modules.

The vectors below and vectors/DispatchQueue.json are the same data; the python test
tests/switchboard/test_fcmd_DispatchQueue.py fails if they differ.

JSON encoding of the golden vectors (vectors/DispatchQueue.json):
* Item: {"cid": Nat, "prio": Nat, "target": "acme/web-app" | "acme/api-core" | "acme/data-pipe"}
  (Target webApp, apiCore, dataPipe).
* State: {"queue": [Item...], "seen": [Nat...]} (`seen` newest first).
* Action: {"kind": "dispatch", "cid", "prio", "target"} | {"kind": "setPriority", "cid", "prio"}
  | {"kind": "cancel", "cid"}.
* Effect: {"kind": "accepted" | "duplicate" | "reprioritized" | "cancelled" | "notFound", "cid": Nat}.

Theorems (plain words):
* dispatch_idempotent_by_client_id: sending the same dispatch twice leaves the state as after
  the first send (the second one is only reported as a duplicate).
* no_silent_drop: every action answers with at least one effect, so no request vanishes unseen.
* priority_order_total: the queue order (higher or equal priority goes first) is total: for any
  two items one comes before the other (set preservation is checked by the vectors and tests).
-/

namespace FleetCommandFsm.DispatchQueue

inductive Target where
  | webApp | apiCore | dataPipe
  deriving DecidableEq, Repr

structure Item where
  cid : Nat
  prio : Nat
  target : Target
  deriving DecidableEq, Repr

structure State where
  queue : List Item
  seen : List Nat
  deriving DecidableEq, Repr

inductive Action where
  | dispatch (cid : Nat) (prio : Nat) (target : Target)
  | setPriority (cid : Nat) (prio : Nat)
  | cancel (cid : Nat)
  deriving DecidableEq, Repr

inductive Effect where
  | accepted (cid : Nat)
  | duplicate (cid : Nat)
  | reprioritized (cid : Nat)
  | cancelled (cid : Nat)
  | notFound (cid : Nat)
  deriving DecidableEq, Repr

/-- Insert behind every item of priority at least as high. -/
def ins (x : Item) : List Item -> List Item
  | [] => [x]
  | y :: ys => if y.prio < x.prio then x :: y :: ys else y :: ins x ys

/-- `a` comes before `b`: its priority is not lower. -/
def before (a b : Item) : Bool := decide (b.prio <= a.prio)

def step (s : State) : Action -> Prod State (List Effect)
  | .dispatch c p t =>
    if s.seen.contains c then (s, [.duplicate c])
    else ({ queue := ins { cid := c, prio := p, target := t } s.queue, seen := c :: s.seen },
          [.accepted c])
  | .setPriority c p =>
    match s.queue.find? (fun i => i.cid == c) with
    | none => (s, [.notFound c])
    | some old =>
      ({ queue := ins { cid := c, prio := p, target := old.target }
                    (s.queue.filter (fun i => i.cid != c)),
         seen := s.seen }, [.reprioritized c])
  | .cancel c =>
    match s.queue.find? (fun i => i.cid == c) with
    | none => (s, [.notFound c])
    | some _ => ({ queue := s.queue.filter (fun i => i.cid != c), seen := s.seen }, [.cancelled c])

structure Vector where
  id : String
  initial : State
  action : Action
  state : State
  effects : List Effect

def checkVector (v : Vector) : Bool :=
  decide (step v.initial v.action = (v.state, v.effects))

def vectors : List Vector := [
  { id := "DispatchQueue-001", initial := { queue := [], seen := [] },
    action := (.dispatch 1 5 .webApp),
    state := { queue := [{ cid := 1, prio := 5, target := .webApp }], seen := [1] },
    effects := [.accepted 1] },
  { id := "DispatchQueue-002", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }], seen := [1] },
    action := (.dispatch 2 9 .apiCore),
    state := { queue := [{ cid := 2, prio := 9, target := .apiCore }, { cid := 1, prio := 5, target := .webApp }], seen := [2, 1] },
    effects := [.accepted 2] },
  { id := "DispatchQueue-003", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }], seen := [1] },
    action := (.dispatch 2 1 .dataPipe),
    state := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 1, target := .dataPipe }], seen := [2, 1] },
    effects := [.accepted 2] },
  { id := "DispatchQueue-004", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }], seen := [1] },
    action := (.dispatch 2 5 .apiCore),
    state := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 5, target := .apiCore }], seen := [2, 1] },
    effects := [.accepted 2] },
  { id := "DispatchQueue-005", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    action := (.dispatch 4 2 .webApp),
    state := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 4, prio := 2, target := .webApp }, { cid := 3, prio := 1, target := .dataPipe }], seen := [4, 3, 2, 1] },
    effects := [.accepted 4] },
  { id := "DispatchQueue-006", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }], seen := [1] },
    action := (.dispatch 1 5 .webApp),
    state := { queue := [{ cid := 1, prio := 5, target := .webApp }], seen := [1] },
    effects := [.duplicate 1] },
  { id := "DispatchQueue-007", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }], seen := [1] },
    action := (.dispatch 1 9 .dataPipe),
    state := { queue := [{ cid := 1, prio := 5, target := .webApp }], seen := [1] },
    effects := [.duplicate 1] },
  { id := "DispatchQueue-008", initial := { queue := [], seen := [1] },
    action := (.dispatch 1 5 .webApp),
    state := { queue := [], seen := [1] },
    effects := [.duplicate 1] },
  { id := "DispatchQueue-009", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    action := (.dispatch 2 3 .apiCore),
    state := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    effects := [.duplicate 2] },
  { id := "DispatchQueue-010", initial := { queue := [], seen := [] },
    action := (.dispatch 7 0 .dataPipe),
    state := { queue := [{ cid := 7, prio := 0, target := .dataPipe }], seen := [7] },
    effects := [.accepted 7] },
  { id := "DispatchQueue-011", initial := { queue := [{ cid := 7, prio := 0, target := .dataPipe }], seen := [7] },
    action := (.dispatch 7 0 .dataPipe),
    state := { queue := [{ cid := 7, prio := 0, target := .dataPipe }], seen := [7] },
    effects := [.duplicate 7] },
  { id := "DispatchQueue-012", initial := { queue := [], seen := [] },
    action := (.cancel 1),
    state := { queue := [], seen := [] },
    effects := [.notFound 1] },
  { id := "DispatchQueue-013", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }], seen := [1] },
    action := (.setPriority 9 1),
    state := { queue := [{ cid := 1, prio := 5, target := .webApp }], seen := [1] },
    effects := [.notFound 9] },
  { id := "DispatchQueue-014", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    action := (.setPriority 3 9),
    state := { queue := [{ cid := 3, prio := 9, target := .dataPipe }, { cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }], seen := [3, 2, 1] },
    effects := [.reprioritized 3] },
  { id := "DispatchQueue-015", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    action := (.setPriority 1 0),
    state := { queue := [{ cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }, { cid := 1, prio := 0, target := .webApp }], seen := [3, 2, 1] },
    effects := [.reprioritized 1] },
  { id := "DispatchQueue-016", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    action := (.setPriority 2 3),
    state := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    effects := [.reprioritized 2] },
  { id := "DispatchQueue-017", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    action := (.setPriority 3 3),
    state := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 3, target := .dataPipe }], seen := [3, 2, 1] },
    effects := [.reprioritized 3] },
  { id := "DispatchQueue-018", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    action := (.setPriority 2 5),
    state := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 5, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    effects := [.reprioritized 2] },
  { id := "DispatchQueue-019", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }], seen := [1] },
    action := (.setPriority 1 8),
    state := { queue := [{ cid := 1, prio := 8, target := .webApp }], seen := [1] },
    effects := [.reprioritized 1] },
  { id := "DispatchQueue-020", initial := { queue := [], seen := [] },
    action := (.setPriority 1 1),
    state := { queue := [], seen := [] },
    effects := [.notFound 1] },
  { id := "DispatchQueue-021", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    action := (.cancel 1),
    state := { queue := [{ cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    effects := [.cancelled 1] },
  { id := "DispatchQueue-022", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    action := (.cancel 2),
    state := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    effects := [.cancelled 2] },
  { id := "DispatchQueue-023", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    action := (.cancel 3),
    state := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }], seen := [3, 2, 1] },
    effects := [.cancelled 3] },
  { id := "DispatchQueue-024", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }], seen := [1] },
    action := (.cancel 1),
    state := { queue := [], seen := [1] },
    effects := [.cancelled 1] },
  { id := "DispatchQueue-025", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    action := (.cancel 8),
    state := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    effects := [.notFound 8] },
  { id := "DispatchQueue-026", initial := { queue := [{ cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    action := (.cancel 1),
    state := { queue := [{ cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    effects := [.notFound 1] },
  { id := "DispatchQueue-027", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 5, target := .apiCore }], seen := [2, 1] },
    action := (.setPriority 1 5),
    state := { queue := [{ cid := 2, prio := 5, target := .apiCore }, { cid := 1, prio := 5, target := .webApp }], seen := [2, 1] },
    effects := [.reprioritized 1] },
  { id := "DispatchQueue-028", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 5, target := .apiCore }], seen := [2, 1] },
    action := (.setPriority 2 5),
    state := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 5, target := .apiCore }], seen := [2, 1] },
    effects := [.reprioritized 2] },
  { id := "DispatchQueue-029", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    action := (.setPriority 2 7),
    state := { queue := [{ cid := 2, prio := 7, target := .apiCore }, { cid := 1, prio := 5, target := .webApp }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    effects := [.reprioritized 2] },
  { id := "DispatchQueue-030", initial := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [3, 2, 1] },
    action := (.dispatch 5 4 .dataPipe),
    state := { queue := [{ cid := 1, prio := 5, target := .webApp }, { cid := 5, prio := 4, target := .dataPipe }, { cid := 2, prio := 3, target := .apiCore }, { cid := 3, prio := 1, target := .dataPipe }], seen := [5, 3, 2, 1] },
    effects := [.accepted 5] }
]

theorem vectors_count : vectors.length = 30 := by decide

theorem vectors_hold : vectors.all checkVector = true := by decide

/-- Sending the same dispatch twice leaves the state as after the first send. -/
theorem dispatch_idempotent_by_client_id (s : State) (c p : Nat) (t : Target) :
    (step (step s (.dispatch c p t)).1 (.dispatch c p t)).1 = (step s (.dispatch c p t)).1 := by
  by_cases h : s.seen.contains c = true <;> simp [step, h]

/-- Every action answers with at least one effect: nothing is dropped silently. -/
theorem no_silent_drop (s : State) (a : Action) : Not ((step s a).2 = []) := by
  cases a <;> simp [step] <;> split <;> simp

/-- The queue order is total: of two items, one comes before the other. -/
theorem priority_order_total (a b : Item) : Or (before a b = true) (before b a = true) := by
  simp [before]
  omega

end FleetCommandFsm.DispatchQueue
