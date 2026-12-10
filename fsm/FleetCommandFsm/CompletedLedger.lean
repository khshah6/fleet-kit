/-!
CompletedLedger: a Lean model of the append-only landed ledger of Fleet Command, the Just Landed
strip and the preservation of landed work when workers are cancelled.

Encoding of the golden vectors (fsm/FleetCommandFsm/vectors/CompletedLedger.json):
* state:  {"ledger": [entry...], "live": [worker id...]}; entry: {"at": n, "id": n, "repo": "acme/web-app"
  | "acme/api-core" | "acme/data-pipe"} (Lean `tick` is JSON "at"; the repo strings are `webApp`,
  `apiCore`, `dataPipe`).
* action: {"kind": "land", "id", "repo", "at"}, {"kind": "start", "id"}, {"kind": "cancel", "id"},
  {"kind": "cancelAll"}, {"kind": "strip", "now", "window"}.
* effect: {"kind": "appended" | "duplicate" | "started" | "startRefused" | "cancelled" |
  "cancelRefused", "id": n}, {"kind": "drained", "ids": [n...]}, {"kind": "strip", "ids": [n...]}.

-- DESIGN CHOICE: a landed entry is (worker id, repo, landing tick); the ledger is a list, newest last.
-- DESIGN CHOICE: landing an id that is already in the ledger is refused (effect `duplicate`, state kept),
   so each worker lands at most once.
-- DESIGN CHOICE: a worker may land while not live (for example just after a cancel): it is still recorded.
-- DESIGN CHOICE: the Just Landed strip lists entries with tick <= now <= tick + window (both ends
   inclusive), newest first; a landing in the future of `now` is not listed. `strip` never changes state.
-- DESIGN CHOICE: cancel and cancelAll only drain `live`; no action ever removes a ledger entry.
-- UNIFY: worker id (Nat) and repo (three-value enum) are local stand-ins for the shared types.

Theorems:
* completed_ledger_monotonic: after any action the old ledger is a prefix of the new one (append only).
* just_landed_recency_exact: the recency test is true exactly when
  tick <= now <= tick + window, and the strip is the reversed ledger filtered by that test.
* cancel_never_erases_landed_work: cancel and cancelAll leave the ledger exactly as it was.
Lean not compiled in this sandbox.
-/

namespace FleetCommandFsm
namespace CompletedLedger

inductive Repo where
  | webApp
  | apiCore
  | dataPipe
  deriving DecidableEq, Repr

structure Entry where
  id : Nat
  repo : Repo
  tick : Nat
  deriving DecidableEq, Repr

structure State where
  ledger : List Entry
  live : List Nat
  deriving DecidableEq, Repr

inductive Action where
  | land (id : Nat) (repo : Repo) (tick : Nat)
  | start (id : Nat)
  | cancel (id : Nat)
  | cancelAll
  | strip (now : Nat) (window : Nat)
  deriving DecidableEq, Repr

inductive Effect where
  | appended (id : Nat)
  | duplicate (id : Nat)
  | started (id : Nat)
  | startRefused (id : Nat)
  | cancelled (id : Nat)
  | cancelRefused (id : Nat)
  | drained (ids : List Nat)
  | strip (ids : List Nat)
  deriving DecidableEq, Repr

structure Result where
  state : State
  effects : List Effect
  deriving DecidableEq, Repr

def recent (now window : Nat) (e : Entry) : Bool :=
  decide (e.tick <= now /\ now <= e.tick + window)

def stripOf (now window : Nat) (l : List Entry) : List Entry :=
  l.reverse.filter (recent now window)

def stepLand (s : State) (e : Entry) : Result :=
  if s.ledger.any (fun x => x.id == e.id) then
    Result.mk s [Effect.duplicate e.id]
  else
    Result.mk { ledger := s.ledger ++ [e], live := s.live.filter (fun i => i != e.id) } [Effect.appended e.id]

def stepStart (s : State) (i : Nat) : Result :=
  if s.live.contains i || s.ledger.any (fun x => x.id == i) then
    Result.mk s [Effect.startRefused i]
  else
    Result.mk { ledger := s.ledger, live := s.live ++ [i] } [Effect.started i]

def stepCancel (s : State) (i : Nat) : Result :=
  if s.live.contains i then
    Result.mk { ledger := s.ledger, live := s.live.filter (fun j => j != i) } [Effect.cancelled i]
  else
    Result.mk s [Effect.cancelRefused i]

def step (s : State) : Action -> Result
  | Action.land i r t => stepLand s { id := i, repo := r, tick := t }
  | Action.start i => stepStart s i
  | Action.cancel i => stepCancel s i
  | Action.cancelAll => Result.mk { ledger := s.ledger, live := [] } [Effect.drained s.live]
  | Action.strip now window =>
      Result.mk s [Effect.strip ((stripOf now window s.ledger).map (fun e => e.id))]

structure GoldenVector where
  id : String
  initial : State
  action : Action
  state : State
  effects : List Effect

def checkVector (v : GoldenVector) : Bool :=
  let r := step v.initial v.action
  decide (r.state = v.state) && decide (r.effects = v.effects)

def vectors : List GoldenVector := [
  { id := "CompletedLedger-001", initial := { ledger := [], live := [] },
    action := .start 1,
    state := { ledger := [], live := [1] },
    effects := [.started 1] },
  { id := "CompletedLedger-002", initial := { ledger := [], live := [1] },
    action := .start 2,
    state := { ledger := [], live := [1, 2] },
    effects := [.started 2] },
  { id := "CompletedLedger-003", initial := { ledger := [], live := [1] },
    action := .start 1,
    state := { ledger := [], live := [1] },
    effects := [.startRefused 1] },
  { id := "CompletedLedger-004", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }], live := [] },
    action := .start 1,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }], live := [] },
    effects := [.startRefused 1] },
  { id := "CompletedLedger-005", initial := { ledger := [], live := [1, 2] },
    action := .land 1 .webApp 10,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }], live := [2] },
    effects := [.appended 1] },
  { id := "CompletedLedger-006", initial := { ledger := [], live := [] },
    action := .land 4 .dataPipe 5,
    state := { ledger := [{ id := 4, repo := .dataPipe, tick := 5 }], live := [] },
    effects := [.appended 4] },
  { id := "CompletedLedger-007", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }], live := [2] },
    action := .land 2 .apiCore 20,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }], live := [] },
    effects := [.appended 2] },
  { id := "CompletedLedger-008", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }], live := [2, 3] },
    action := .land 3 .dataPipe 30,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [2] },
    effects := [.appended 3] },
  { id := "CompletedLedger-009", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }], live := [] },
    action := .land 1 .apiCore 99,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }], live := [] },
    effects := [.duplicate 1] },
  { id := "CompletedLedger-010", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }], live := [2] },
    action := .land 1 .webApp 12,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }], live := [2] },
    effects := [.duplicate 1] },
  { id := "CompletedLedger-011", initial := { ledger := [{ id := 3, repo := .dataPipe, tick := 30 }], live := [1] },
    action := .land 1 .webApp 10,
    state := { ledger := [{ id := 3, repo := .dataPipe, tick := 30 }, { id := 1, repo := .webApp, tick := 10 }], live := [] },
    effects := [.appended 1] },
  { id := "CompletedLedger-012", initial := { ledger := [], live := [1, 2] },
    action := .cancel 1,
    state := { ledger := [], live := [2] },
    effects := [.cancelled 1] },
  { id := "CompletedLedger-013", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }], live := [3] },
    action := .cancel 3,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }], live := [] },
    effects := [.cancelled 3] },
  { id := "CompletedLedger-014", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }], live := [2] },
    action := .cancel 3,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }], live := [2] },
    effects := [.cancelRefused 3] },
  { id := "CompletedLedger-015", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }], live := [] },
    action := .cancel 1,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }], live := [] },
    effects := [.cancelRefused 1] },
  { id := "CompletedLedger-016", initial := { ledger := [], live := [] },
    action := .cancel 7,
    state := { ledger := [], live := [] },
    effects := [.cancelRefused 7] },
  { id := "CompletedLedger-017", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [4, 5] },
    action := .cancelAll,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [] },
    effects := [.drained [4, 5]] },
  { id := "CompletedLedger-018", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }], live := [] },
    action := .cancelAll,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }], live := [] },
    effects := [.drained []] },
  { id := "CompletedLedger-019", initial := { ledger := [], live := [1] },
    action := .cancelAll,
    state := { ledger := [], live := [] },
    effects := [.drained [1]] },
  { id := "CompletedLedger-020", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [6] },
    action := .cancelAll,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [] },
    effects := [.drained [6]] },
  { id := "CompletedLedger-021", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [] },
    action := .strip 30 100,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [] },
    effects := [.strip [3, 2, 1]] },
  { id := "CompletedLedger-022", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [] },
    action := .strip 30 20,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [] },
    effects := [.strip [3, 2, 1]] },
  { id := "CompletedLedger-023", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [] },
    action := .strip 31 20,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [] },
    effects := [.strip [3, 2]] },
  { id := "CompletedLedger-024", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [] },
    action := .strip 15 100,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [] },
    effects := [.strip [1]] },
  { id := "CompletedLedger-025", initial := { ledger := [], live := [1] },
    action := .strip 50 10,
    state := { ledger := [], live := [1] },
    effects := [.strip []] },
  { id := "CompletedLedger-026", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [] },
    action := .strip 20 0,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [] },
    effects := [.strip [2]] },
  { id := "CompletedLedger-027", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [] },
    action := .strip 1000 10,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 3, repo := .dataPipe, tick := 30 }], live := [] },
    effects := [.strip []] },
  { id := "CompletedLedger-028", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }], live := [3] },
    action := .strip 25 10,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }], live := [3] },
    effects := [.strip [2]] },
  { id := "CompletedLedger-029", initial := { ledger := [], live := [] },
    action := .land 9 .webApp 40,
    state := { ledger := [{ id := 9, repo := .webApp, tick := 40 }], live := [] },
    effects := [.appended 9] },
  { id := "CompletedLedger-030", initial := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }], live := [] },
    action := .land 8 .dataPipe 50,
    state := { ledger := [{ id := 1, repo := .webApp, tick := 10 }, { id := 2, repo := .apiCore, tick := 20 }, { id := 8, repo := .dataPipe, tick := 50 }], live := [] },
    effects := [.appended 8] }
]

theorem vectors_count : vectors.length = 30 := by decide

theorem vectors_hold : vectors.all checkVector = true := by decide

theorem stepLand_ledger (s : State) (e : Entry) :
    Exists (fun t => (stepLand s e).state.ledger = s.ledger ++ t) := by
  by_cases h : s.ledger.any (fun x => x.id == e.id) = true
  . exact Exists.intro [] (by unfold stepLand; rw [if_pos h]; try simp)
  . exact Exists.intro [e] (by unfold stepLand; rw [if_neg h]; try rfl)

theorem stepStart_ledger (s : State) (i : Nat) :
    (stepStart s i).state.ledger = s.ledger := by
  by_cases h : (s.live.contains i || s.ledger.any (fun x => x.id == i)) = true
  . unfold stepStart; rw [if_pos h]; try rfl
  . unfold stepStart; rw [if_neg h]; try rfl

theorem stepCancel_ledger (s : State) (i : Nat) :
    (stepCancel s i).state.ledger = s.ledger := by
  by_cases h : s.live.contains i = true
  . unfold stepCancel; rw [if_pos h]; try rfl
  . unfold stepCancel; rw [if_neg h]; try rfl

/-- Append only: after any action the old ledger is a prefix of the new ledger. -/
theorem completed_ledger_monotonic (s : State) (a : Action) :
    Exists (fun t => (step s a).state.ledger = s.ledger ++ t) := by
  cases a with
  | land i r t => exact stepLand_ledger s { id := i, repo := r, tick := t }
  | start i => exact Exists.intro [] (by rw [List.append_nil]; exact stepStart_ledger s i)
  | cancel i => exact Exists.intro [] (by rw [List.append_nil]; exact stepCancel_ledger s i)
  | cancelAll => exact Exists.intro [] (by simp [step])
  | strip now window => exact Exists.intro [] (by simp [step])

/-- The strip keeps exactly the entries with tick <= now <= tick + window (both ends inclusive),
newest first: the recency test is an iff and the strip is the filtered reversed ledger. -/
theorem just_landed_recency_exact (now window : Nat) (l : List Entry) :
    (forall e : Entry, recent now window e = true <-> (e.tick <= now /\ now <= e.tick + window)) /\
    stripOf now window l = l.reverse.filter (recent now window) := by
  refine And.intro ?_ rfl
  intro e
  simp [recent]

/-- Cancel of one worker and cancel of all workers never remove or change a ledger entry. -/
theorem cancel_never_erases_landed_work (s : State) (i : Nat) :
    (step s (Action.cancel i)).state.ledger = s.ledger /\
    (step s Action.cancelAll).state.ledger = s.ledger := by
  exact And.intro (stepCancel_ledger s i) rfl

end CompletedLedger
end FleetCommandFsm
