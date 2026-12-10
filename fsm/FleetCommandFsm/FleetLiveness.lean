/-!
FleetLiveness: Ops Center telemetry join and Health Pill worst-severity rollup.
Lean not compiled in this sandbox (no `lake`): the file was written blind; the integration
slice compiles it.

-- DESIGN CHOICE: one telemetry row per worker joins three signals: the heartbeat (`beat`:
-- fresh, stale or gone), the activity (`act`: busy, idle or blocked) and whether the blocked
-- worker carries an owner label (`owner`). Three severities: ok < silent < dead.
-- DESIGN CHOICE: a row is DEAD when it is not busy and its heartbeat is not fresh. Activity is
-- proof of life: a busy worker is never dead, a busy worker whose heartbeat lapsed is only SILENT.
-- DESIGN CHOICE: a row is SILENT when it is busy with a lapsed heartbeat, or blocked without an
-- owner label (nobody knows it waits). A dead row reports only `dead`: the lower alarm is
-- suppressed, so a row has at most one alarm and its verdict is that alarm (ok when none).
-- DESIGN CHOICE: the Health Pill is the worst verdict over all rows (ok for an empty fleet). It
-- is stored in the state and recomputed after every action; `rollup` recomputes it on its own.
-- DESIGN CHOICE: a refusal is a value: `notFound` for an owner label or removal of an unknown
-- worker. `report` of an unknown worker adds it without an owner label; `report` of a known one
-- updates beat and activity and keeps its owner label and its place in the list.
-- UNIFY: the worker id (a Nat) and the severity scale with the other modules.

The vectors below and vectors/FleetLiveness.json are the same data; the python test
tests/switchboard/test_fcmd_FleetLiveness.py fails if they differ.

JSON encoding of the golden vectors (vectors/FleetLiveness.json):
* Row: {"act": "busy" | "idle" | "blocked", "beat": "fresh" | "stale" | "gone", "id": Nat,
  "owner": Bool}.
* State: {"pill": "ok" | "silent" | "dead", "rows": [Row...]}.
* Action: {"kind": "report", "id", "beat", "act"} | {"kind": "setOwner", "id", "owner"}
  | {"kind": "remove", "id"} | {"kind": "rollup"}.
* Effect: {"kind": "verdict", "id", "sev"} | {"kind": "removed", "id"} | {"kind": "notFound", "id"}
  | {"kind": "pill", "sev"}.

Theorems (plain words):
* dead_suppresses_lower_alarms: whenever the dead condition holds, the alarm list is exactly
  [dead], whatever the owner label says: no lower alarm is shown next to a dead one.
* busy_never_misclassified_dead: a busy worker never gets the verdict dead, whatever its beat.
* blocked_without_owner_label_flags_silent: a blocked worker with a fresh beat and no owner label
  is silent, and a blocked worker without an owner label is never ok, whatever its beat.
* health_pill_reflects_worst_severity: for any list of rows, no row is worse than the pill, and
  the pill is either ok or the verdict of some row: the pill is exactly the worst severity.
-/

namespace FleetCommandFsm.FleetLiveness

inductive Beat where
  | fresh | stale | gone
  deriving DecidableEq, Repr

inductive Act where
  | busy | idle | blocked
  deriving DecidableEq, Repr

inductive Sev where
  | ok | silent | dead
  deriving DecidableEq, Repr

structure Row where
  id : Nat
  beat : Beat
  act : Act
  owner : Bool
  deriving DecidableEq, Repr

structure State where
  rows : List Row
  pill : Sev
  deriving DecidableEq, Repr

inductive Action where
  | report (id : Nat) (beat : Beat) (act : Act)
  | setOwner (id : Nat) (owner : Bool)
  | remove (id : Nat)
  | rollup
  deriving DecidableEq, Repr

inductive Effect where
  | verdict (id : Nat) (sev : Sev)
  | removed (id : Nat)
  | notFound (id : Nat)
  | pill (sev : Sev)
  deriving DecidableEq, Repr

/-- Not busy and no fresh heartbeat. -/
def deadCond (b : Beat) (a : Act) : Bool :=
  match a, b with
  | .busy, _ => false
  | _, .fresh => false
  | _, _ => true

/-- Busy with a lapsed heartbeat, or blocked without an owner label. -/
def silentCond (b : Beat) (a : Act) (o : Bool) : Bool :=
  match a, b with
  | .busy, .fresh => false
  | .busy, _ => true
  | .blocked, _ => !o
  | .idle, _ => false

/-- The alarms shown for a row: a dead row shows only `dead`. -/
def alarms (b : Beat) (a : Act) (o : Bool) : List Sev :=
  if deadCond b a then [Sev.dead]
  else if silentCond b a o then [Sev.silent]
  else []

/-- The verdict of a row is its alarm, ok when it has none. -/
def verdict (b : Beat) (a : Act) (o : Bool) : Sev :=
  match alarms b a o with
  | [] => Sev.ok
  | x :: _ => x

def rank : Sev -> Nat
  | .ok => 0
  | .silent => 1
  | .dead => 2

def sevMax (a b : Sev) : Sev := if rank a <= rank b then b else a

def verdictOf (r : Row) : Sev := verdict r.beat r.act r.owner

/-- The Health Pill: the worst verdict over the rows. -/
def pillOf : List Row -> Sev
  | [] => Sev.ok
  | r :: rs => sevMax (verdictOf r) (pillOf rs)

def mkState (rows : List Row) : State := { rows := rows, pill := pillOf rows }

def step (s : State) : Action -> Prod State (List Effect)
  | .report i b a =>
    let known := s.rows.find? (fun r => r.id == i)
    let o := match known with
      | some r => r.owner
      | none => false
    let rows := match known with
      | some _ => s.rows.map (fun r => if r.id == i then { r with beat := b, act := a } else r)
      | none => s.rows ++ [{ id := i, beat := b, act := a, owner := false }]
    (mkState rows, [.verdict i (verdict b a o), .pill (pillOf rows)])
  | .setOwner i o =>
    match s.rows.find? (fun r => r.id == i) with
    | none => (s, [.notFound i])
    | some r =>
      let rows := s.rows.map (fun x => if x.id == i then { x with owner := o } else x)
      (mkState rows, [.verdict i (verdict r.beat r.act o), .pill (pillOf rows)])
  | .remove i =>
    match s.rows.find? (fun r => r.id == i) with
    | none => (s, [.notFound i])
    | some _ =>
      let rows := s.rows.filter (fun r => r.id != i)
      (mkState rows, [.removed i, .pill (pillOf rows)])
  | .rollup => (mkState s.rows, [.pill (pillOf s.rows)])

structure Vector where
  id : String
  initial : State
  action : Action
  state : State
  effects : List Effect

def checkVector (v : Vector) : Bool :=
  decide (step v.initial v.action = (v.state, v.effects))

def vectors : List Vector := [
  { id := "FleetLiveness-001", initial := { rows := [], pill := .ok },
    action := (.report 1 .fresh .busy),
    state := { rows := [{ id := 1, beat := .fresh, act := .busy, owner := false }], pill := .ok },
    effects := [.verdict 1 .ok, .pill .ok] },
  { id := "FleetLiveness-002", initial := { rows := [], pill := .ok },
    action := (.report 1 .stale .busy),
    state := { rows := [{ id := 1, beat := .stale, act := .busy, owner := false }], pill := .silent },
    effects := [.verdict 1 .silent, .pill .silent] },
  { id := "FleetLiveness-003", initial := { rows := [], pill := .ok },
    action := (.report 1 .gone .busy),
    state := { rows := [{ id := 1, beat := .gone, act := .busy, owner := false }], pill := .silent },
    effects := [.verdict 1 .silent, .pill .silent] },
  { id := "FleetLiveness-004", initial := { rows := [], pill := .ok },
    action := (.report 1 .fresh .idle),
    state := { rows := [{ id := 1, beat := .fresh, act := .idle, owner := false }], pill := .ok },
    effects := [.verdict 1 .ok, .pill .ok] },
  { id := "FleetLiveness-005", initial := { rows := [], pill := .ok },
    action := (.report 1 .stale .idle),
    state := { rows := [{ id := 1, beat := .stale, act := .idle, owner := false }], pill := .dead },
    effects := [.verdict 1 .dead, .pill .dead] },
  { id := "FleetLiveness-006", initial := { rows := [], pill := .ok },
    action := (.report 1 .gone .idle),
    state := { rows := [{ id := 1, beat := .gone, act := .idle, owner := false }], pill := .dead },
    effects := [.verdict 1 .dead, .pill .dead] },
  { id := "FleetLiveness-007", initial := { rows := [], pill := .ok },
    action := (.report 1 .fresh .blocked),
    state := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := false }], pill := .silent },
    effects := [.verdict 1 .silent, .pill .silent] },
  { id := "FleetLiveness-008", initial := { rows := [], pill := .ok },
    action := (.report 1 .stale .blocked),
    state := { rows := [{ id := 1, beat := .stale, act := .blocked, owner := false }], pill := .dead },
    effects := [.verdict 1 .dead, .pill .dead] },
  { id := "FleetLiveness-009", initial := { rows := [], pill := .ok },
    action := (.report 1 .gone .blocked),
    state := { rows := [{ id := 1, beat := .gone, act := .blocked, owner := false }], pill := .dead },
    effects := [.verdict 1 .dead, .pill .dead] },
  { id := "FleetLiveness-010", initial := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := true }, { id := 2, beat := .fresh, act := .idle, owner := false }], pill := .ok },
    action := (.report 1 .fresh .blocked),
    state := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := true }, { id := 2, beat := .fresh, act := .idle, owner := false }], pill := .ok },
    effects := [.verdict 1 .ok, .pill .ok] },
  { id := "FleetLiveness-011", initial := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := true }, { id := 2, beat := .fresh, act := .idle, owner := false }], pill := .ok },
    action := (.report 1 .fresh .idle),
    state := { rows := [{ id := 1, beat := .fresh, act := .idle, owner := true }, { id := 2, beat := .fresh, act := .idle, owner := false }], pill := .ok },
    effects := [.verdict 1 .ok, .pill .ok] },
  { id := "FleetLiveness-012", initial := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := false }], pill := .silent },
    action := (.report 1 .stale .blocked),
    state := { rows := [{ id := 1, beat := .stale, act := .blocked, owner := false }], pill := .dead },
    effects := [.verdict 1 .dead, .pill .dead] },
  { id := "FleetLiveness-013", initial := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := false }], pill := .silent },
    action := (.report 2 .fresh .idle),
    state := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := false }, { id := 2, beat := .fresh, act := .idle, owner := false }], pill := .silent },
    effects := [.verdict 2 .ok, .pill .silent] },
  { id := "FleetLiveness-014", initial := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := false }], pill := .silent },
    action := (.setOwner 1 true),
    state := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := true }], pill := .ok },
    effects := [.verdict 1 .ok, .pill .ok] },
  { id := "FleetLiveness-015", initial := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := true }], pill := .ok },
    action := (.setOwner 1 false),
    state := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := false }], pill := .silent },
    effects := [.verdict 1 .silent, .pill .silent] },
  { id := "FleetLiveness-016", initial := { rows := [{ id := 1, beat := .gone, act := .blocked, owner := false }], pill := .dead },
    action := (.setOwner 1 true),
    state := { rows := [{ id := 1, beat := .gone, act := .blocked, owner := true }], pill := .dead },
    effects := [.verdict 1 .dead, .pill .dead] },
  { id := "FleetLiveness-017", initial := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := false }], pill := .silent },
    action := (.setOwner 9 true),
    state := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := false }], pill := .silent },
    effects := [.notFound 9] },
  { id := "FleetLiveness-018", initial := { rows := [{ id := 1, beat := .fresh, act := .busy, owner := false }, { id := 2, beat := .stale, act := .idle, owner := false }, { id := 3, beat := .fresh, act := .blocked, owner := false }], pill := .dead },
    action := (.rollup),
    state := { rows := [{ id := 1, beat := .fresh, act := .busy, owner := false }, { id := 2, beat := .stale, act := .idle, owner := false }, { id := 3, beat := .fresh, act := .blocked, owner := false }], pill := .dead },
    effects := [.pill .dead] },
  { id := "FleetLiveness-019", initial := { rows := [{ id := 1, beat := .fresh, act := .busy, owner := false }, { id := 2, beat := .stale, act := .idle, owner := false }, { id := 3, beat := .fresh, act := .blocked, owner := false }], pill := .dead },
    action := (.remove 2),
    state := { rows := [{ id := 1, beat := .fresh, act := .busy, owner := false }, { id := 3, beat := .fresh, act := .blocked, owner := false }], pill := .silent },
    effects := [.removed 2, .pill .silent] },
  { id := "FleetLiveness-020", initial := { rows := [{ id := 1, beat := .fresh, act := .busy, owner := false }, { id := 2, beat := .stale, act := .idle, owner := false }, { id := 3, beat := .fresh, act := .blocked, owner := false }], pill := .dead },
    action := (.remove 3),
    state := { rows := [{ id := 1, beat := .fresh, act := .busy, owner := false }, { id := 2, beat := .stale, act := .idle, owner := false }], pill := .dead },
    effects := [.removed 3, .pill .dead] },
  { id := "FleetLiveness-021", initial := { rows := [{ id := 1, beat := .fresh, act := .idle, owner := false }], pill := .ok },
    action := (.remove 1),
    state := { rows := [], pill := .ok },
    effects := [.removed 1, .pill .ok] },
  { id := "FleetLiveness-022", initial := { rows := [{ id := 1, beat := .fresh, act := .busy, owner := false }, { id := 2, beat := .stale, act := .idle, owner := false }, { id := 3, beat := .fresh, act := .blocked, owner := false }], pill := .dead },
    action := (.remove 7),
    state := { rows := [{ id := 1, beat := .fresh, act := .busy, owner := false }, { id := 2, beat := .stale, act := .idle, owner := false }, { id := 3, beat := .fresh, act := .blocked, owner := false }], pill := .dead },
    effects := [.notFound 7] },
  { id := "FleetLiveness-023", initial := { rows := [], pill := .ok },
    action := (.rollup),
    state := { rows := [], pill := .ok },
    effects := [.pill .ok] },
  { id := "FleetLiveness-024", initial := { rows := [{ id := 1, beat := .fresh, act := .busy, owner := false }, { id := 2, beat := .fresh, act := .idle, owner := false }], pill := .ok },
    action := (.rollup),
    state := { rows := [{ id := 1, beat := .fresh, act := .busy, owner := false }, { id := 2, beat := .fresh, act := .idle, owner := false }], pill := .ok },
    effects := [.pill .ok] },
  { id := "FleetLiveness-025", initial := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := false }], pill := .silent },
    action := (.rollup),
    state := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := false }], pill := .silent },
    effects := [.pill .silent] },
  { id := "FleetLiveness-026", initial := { rows := [{ id := 1, beat := .fresh, act := .idle, owner := false }], pill := .ok },
    action := (.report 2 .gone .busy),
    state := { rows := [{ id := 1, beat := .fresh, act := .idle, owner := false }, { id := 2, beat := .gone, act := .busy, owner := false }], pill := .silent },
    effects := [.verdict 2 .silent, .pill .silent] },
  { id := "FleetLiveness-027", initial := { rows := [{ id := 1, beat := .stale, act := .idle, owner := false }], pill := .dead },
    action := (.report 1 .stale .busy),
    state := { rows := [{ id := 1, beat := .stale, act := .busy, owner := false }], pill := .silent },
    effects := [.verdict 1 .silent, .pill .silent] },
  { id := "FleetLiveness-028", initial := { rows := [{ id := 1, beat := .gone, act := .idle, owner := false }], pill := .dead },
    action := (.report 1 .fresh .idle),
    state := { rows := [{ id := 1, beat := .fresh, act := .idle, owner := false }], pill := .ok },
    effects := [.verdict 1 .ok, .pill .ok] },
  { id := "FleetLiveness-029", initial := { rows := [{ id := 1, beat := .fresh, act := .idle, owner := false }, { id := 2, beat := .fresh, act := .busy, owner := false }], pill := .ok },
    action := (.report 2 .gone .idle),
    state := { rows := [{ id := 1, beat := .fresh, act := .idle, owner := false }, { id := 2, beat := .gone, act := .idle, owner := false }], pill := .dead },
    effects := [.verdict 2 .dead, .pill .dead] },
  { id := "FleetLiveness-030", initial := { rows := [{ id := 1, beat := .fresh, act := .busy, owner := false }], pill := .ok },
    action := (.report 2 .fresh .blocked),
    state := { rows := [{ id := 1, beat := .fresh, act := .busy, owner := false }, { id := 2, beat := .fresh, act := .blocked, owner := false }], pill := .silent },
    effects := [.verdict 2 .silent, .pill .silent] },
  { id := "FleetLiveness-031", initial := { rows := [{ id := 1, beat := .fresh, act := .idle, owner := false }], pill := .ok },
    action := (.setOwner 1 true),
    state := { rows := [{ id := 1, beat := .fresh, act := .idle, owner := true }], pill := .ok },
    effects := [.verdict 1 .ok, .pill .ok] },
  { id := "FleetLiveness-032", initial := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := true }], pill := .ok },
    action := (.setOwner 1 true),
    state := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := true }], pill := .ok },
    effects := [.verdict 1 .ok, .pill .ok] },
  { id := "FleetLiveness-033", initial := { rows := [{ id := 1, beat := .fresh, act := .blocked, owner := true }], pill := .ok },
    action := (.report 1 .gone .blocked),
    state := { rows := [{ id := 1, beat := .gone, act := .blocked, owner := true }], pill := .dead },
    effects := [.verdict 1 .dead, .pill .dead] },
  { id := "FleetLiveness-034", initial := { rows := [{ id := 1, beat := .stale, act := .idle, owner := false }], pill := .dead },
    action := (.report 1 .fresh .busy),
    state := { rows := [{ id := 1, beat := .fresh, act := .busy, owner := false }], pill := .ok },
    effects := [.verdict 1 .ok, .pill .ok] },
  { id := "FleetLiveness-035", initial := { rows := [{ id := 1, beat := .fresh, act := .idle, owner := false }, { id := 2, beat := .fresh, act := .blocked, owner := false }, { id := 3, beat := .fresh, act := .busy, owner := false }], pill := .silent },
    action := (.remove 2),
    state := { rows := [{ id := 1, beat := .fresh, act := .idle, owner := false }, { id := 3, beat := .fresh, act := .busy, owner := false }], pill := .ok },
    effects := [.removed 2, .pill .ok] }
]

theorem vectors_count : vectors.length = 35 := by decide

theorem vectors_hold : vectors.all checkVector = true := by decide

/-- A dead row shows exactly the alarm `dead`: the lower alarms are suppressed. -/
theorem dead_suppresses_lower_alarms (b : Beat) (a : Act) (o : Bool) :
    deadCond b a = true -> alarms b a o = [Sev.dead] := by
  cases b <;> cases a <;> cases o <;> decide

/-- A busy worker never gets the verdict dead. -/
theorem busy_never_misclassified_dead (b : Beat) (o : Bool) :
    Not (verdict b Act.busy o = Sev.dead) := by
  cases b <;> cases o <;> decide

/-- A blocked worker with a fresh beat and no owner label is silent; without an owner label
it is never ok. -/
theorem blocked_without_owner_label_flags_silent :
    And (verdict Beat.fresh Act.blocked false = Sev.silent)
        (forall b : Beat, Not (verdict b Act.blocked false = Sev.ok)) := by
  constructor
  . decide
  . intro b
    cases b <;> decide

theorem rank_le_left (a b : Sev) : rank a <= rank (sevMax a b) := by
  cases a <;> cases b <;> decide

theorem rank_le_right (a b : Sev) : rank b <= rank (sevMax a b) := by
  cases a <;> cases b <;> decide

theorem sevMax_choice (a b : Sev) : Or (sevMax a b = a) (sevMax a b = b) := by
  cases a <;> cases b <;> decide

/-- Membership of a row in a list of rows. -/
inductive Has : List Row -> Row -> Prop where
  | here {x : Row} {xs : List Row} : Has (x :: xs) x
  | there {x : Row} {xs : List Row} {r : Row} : Has xs r -> Has (x :: xs) r

theorem has_cons {x : Row} {xs : List Row} {r : Row} (h : Has (x :: xs) r) :
    Or (r = x) (Has xs r) := by
  cases h with
  | here => exact Or.inl rfl
  | there h' => exact Or.inr h'

/-- No row is worse than the pill, and the pill is ok or the verdict of some row. -/
theorem health_pill_reflects_worst_severity (rows : List Row) :
    And (forall r : Row, Has rows r -> rank (verdictOf r) <= rank (pillOf rows))
        (Or (pillOf rows = Sev.ok) (Exists (fun r : Row => And (Has rows r) (verdictOf r = pillOf rows)))) := by
  induction rows with
  | nil =>
    constructor
    . intro r h
      cases h
    . exact Or.inl rfl
  | cons x xs ih =>
    cases ih with
    | intro ih1 ih2 =>
      constructor
      . intro r hr
        cases has_cons hr with
        | inl h =>
          rw [h]
          exact rank_le_left (verdictOf x) (pillOf xs)
        | inr h =>
          exact Nat.le_trans (ih1 r h) (rank_le_right (verdictOf x) (pillOf xs))
      . cases sevMax_choice (verdictOf x) (pillOf xs) with
        | inl h =>
          exact Or.inr (Exists.intro x (And.intro Has.here h.symm))
        | inr h =>
          cases ih2 with
          | inl h2 =>
            apply Or.inl
            show sevMax (verdictOf x) (pillOf xs) = Sev.ok
            rw [h, h2]
          | inr h2 =>
            cases h2 with
            | intro r hr =>
              cases hr with
              | intro hm hv =>
                apply Or.inr
                refine Exists.intro r (And.intro (Has.there hm) ?_)
                show verdictOf r = sevMax (verdictOf x) (pillOf xs)
                rw [h]
                exact hv

end FleetCommandFsm.FleetLiveness
