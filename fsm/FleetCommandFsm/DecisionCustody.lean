/-!
DecisionCustody: exception custody and the "Never ask this again" Standing Order codification.
Lean not compiled in this sandbox (no `lake`): the file was written blind; the integration
slice compiles it.

-- DESIGN CHOICE: three tiers (cos, caretaker, worker) each hold at most one open exception (a
-- slot). An exception has a topic, a version (starts at 0, +1 on every commit) and a submitted flag.
-- DESIGN CHOICE: `submit tier ver` is an optimistic commit: it succeeds only on an open exception
-- whose version equals `ver`. The check order is: empty slot (notFound), already submitted
-- (alreadySubmitted, whatever the version), version mismatch (stale), else commit.
-- DESIGN CHOICE: a refusal is a value and leaves the whole state unchanged. Every action answers
-- exactly one effect.
-- DESIGN CHOICE: `preventRepeat tier` ("Never ask this again") applies to a SUBMITTED exception:
-- it records the Standing Order (tier, topic) at the head of `orders`. A later `raise` of the same
-- (tier, topic) is `suppressed` (no exception is created). Orders are tier-qualified.
-- DESIGN CHOICE: `raise` on an occupied slot (open or submitted) is `occupied`: the slot is
-- freed by an owner action outside this module.
-- UNIFY: Tier (the three levels) and topic (a Nat) with the escalation and thread modules.
-- NOTE: this Tier (cos, caretaker, worker: the three custody levels of Fleet Command) is a different
-- concept from FleetKitFsm.Decisions.Tier (cos, human: who decides), so it is not imported from there.

The vectors below and vectors/DecisionCustody.json are the same data; the python test
tests/switchboard/test_fcmd_DecisionCustody.py fails if they differ.

JSON encoding of the golden vectors (vectors/DecisionCustody.json):
* Tier: "cos" | "caretaker" | "worker".
* Exception: null (empty slot) or {"submitted": Bool, "topic": Nat, "ver": Nat}.
* State: {"caretaker": Exc, "cos": Exc, "orders": [{"tier": Tier, "topic": Nat}...], "worker": Exc}
  (orders newest first).
* Action: {"kind": "raise", "tier", "topic"} | {"kind": "submit", "tier", "ver"}
  | {"kind": "preventRepeat", "tier"}.
* Effect: {"kind": "raised" | "suppressed" | "occupied" | "submitted" | "alreadySubmitted" | "stale"
  | "notFound" | "notSubmitted" | "alreadyCodified" | "codified", "tier": Tier}.

Theorems (plain words):
* no_double_submit: after a successful submit, a second submit of that tier, with any version,
  is answered alreadySubmitted and changes nothing.
* stale_version_fences_commit: a submit on an open exception with a version other than the
  current one is answered stale and leaves the whole state unchanged.
* tier_isolation: an action on one tier never changes the slot of another tier.
* prevent_repeat_records_standing_order: preventRepeat on a submitted exception records its
  (tier, topic) order at the head of the orders, and a later raise of that topic is suppressed.
-/

namespace FleetCommandFsm.DecisionCustody

inductive Tier where
  | cos | caretaker | worker
  deriving DecidableEq, Repr

structure Exc where
  topic : Nat
  ver : Nat
  submitted : Bool
  deriving DecidableEq, Repr

structure Order where
  tier : Tier
  topic : Nat
  deriving DecidableEq, Repr

structure State where
  cos : Option Exc
  caretaker : Option Exc
  worker : Option Exc
  orders : List Order
  deriving DecidableEq, Repr

inductive Action where
  | raise (t : Tier) (topic : Nat)
  | submit (t : Tier) (ver : Nat)
  | preventRepeat (t : Tier)
  deriving DecidableEq, Repr

inductive Effect where
  | raised (t : Tier)
  | suppressed (t : Tier)
  | occupied (t : Tier)
  | submitted (t : Tier)
  | alreadySubmitted (t : Tier)
  | stale (t : Tier)
  | notFound (t : Tier)
  | notSubmitted (t : Tier)
  | alreadyCodified (t : Tier)
  | codified (t : Tier)
  deriving DecidableEq, Repr

def Action.tier : Action -> Tier
  | .raise t _ => t
  | .submit t _ => t
  | .preventRepeat t => t

def getSlot (s : State) : Tier -> Option Exc
  | .cos => s.cos
  | .caretaker => s.caretaker
  | .worker => s.worker

def setSlot (s : State) : Tier -> Option Exc -> State
  | .cos, e => { s with cos := e }
  | .caretaker, e => { s with caretaker := e }
  | .worker, e => { s with worker := e }

def has (os : List Order) (o : Order) : Bool := os.any (fun x => decide (x = o))

/-- The new slot, the new orders and the effect of an action. -/
def react (s : State) : Action -> Prod (Option Exc) (Prod (List Order) Effect)
  | .raise t topic =>
    if has s.orders { tier := t, topic := topic } = true then (getSlot s t, s.orders, .suppressed t)
    else match getSlot s t with
      | none => (some { topic := topic, ver := 0, submitted := false }, s.orders, .raised t)
      | some _ => (getSlot s t, s.orders, .occupied t)
  | .submit t v =>
    match getSlot s t with
    | none => (getSlot s t, s.orders, .notFound t)
    | some x =>
      if x.submitted = true then (getSlot s t, s.orders, .alreadySubmitted t)
      else if x.ver = v then
        (some { x with ver := x.ver + 1, submitted := true }, s.orders, .submitted t)
      else (getSlot s t, s.orders, .stale t)
  | .preventRepeat t =>
    match getSlot s t with
    | none => (getSlot s t, s.orders, .notFound t)
    | some x =>
      if x.submitted = true then
        (if has s.orders { tier := t, topic := x.topic } = true
          then (getSlot s t, s.orders, .alreadyCodified t)
          else (getSlot s t, { tier := t, topic := x.topic } :: s.orders, .codified t))
      else (getSlot s t, s.orders, .notSubmitted t)

def step (s : State) (a : Action) : Prod State (List Effect) :=
  ({ setSlot s a.tier (react s a).1 with orders := (react s a).2.1 }, [(react s a).2.2])

structure Vector where
  id : String
  initial : State
  action : Action
  state : State
  effects : List Effect

def checkVector (v : Vector) : Bool :=
  decide (step v.initial v.action = (v.state, v.effects))

def vectors : List Vector := [
  { id := "DecisionCustody-001", initial := { cos := none, caretaker := none, worker := none, orders := [] },
    action := (.raise .cos 1),
    state := { cos := (some { topic := 1, ver := 0, submitted := false }), caretaker := none, worker := none, orders := [] },
    effects := [.raised .cos] },
  { id := "DecisionCustody-002", initial := { cos := none, caretaker := none, worker := none, orders := [] },
    action := (.raise .caretaker 2),
    state := { cos := none, caretaker := (some { topic := 2, ver := 0, submitted := false }), worker := none, orders := [] },
    effects := [.raised .caretaker] },
  { id := "DecisionCustody-003", initial := { cos := none, caretaker := none, worker := none, orders := [] },
    action := (.raise .worker 3),
    state := { cos := none, caretaker := none, worker := (some { topic := 3, ver := 0, submitted := false }), orders := [] },
    effects := [.raised .worker] },
  { id := "DecisionCustody-004", initial := { cos := (some { topic := 1, ver := 0, submitted := false }), caretaker := none, worker := none, orders := [] },
    action := (.raise .cos 4),
    state := { cos := (some { topic := 1, ver := 0, submitted := false }), caretaker := none, worker := none, orders := [] },
    effects := [.occupied .cos] },
  { id := "DecisionCustody-005", initial := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [] },
    action := (.raise .cos 4),
    state := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [] },
    effects := [.occupied .cos] },
  { id := "DecisionCustody-006", initial := { cos := none, caretaker := none, worker := none, orders := [{ tier := .cos, topic := 1 }] },
    action := (.raise .cos 1),
    state := { cos := none, caretaker := none, worker := none, orders := [{ tier := .cos, topic := 1 }] },
    effects := [.suppressed .cos] },
  { id := "DecisionCustody-007", initial := { cos := none, caretaker := none, worker := none, orders := [{ tier := .cos, topic := 1 }] },
    action := (.raise .worker 1),
    state := { cos := none, caretaker := none, worker := (some { topic := 1, ver := 0, submitted := false }), orders := [{ tier := .cos, topic := 1 }] },
    effects := [.raised .worker] },
  { id := "DecisionCustody-008", initial := { cos := (some { topic := 1, ver := 0, submitted := false }), caretaker := none, worker := none, orders := [] },
    action := (.submit .cos 0),
    state := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [] },
    effects := [.submitted .cos] },
  { id := "DecisionCustody-009", initial := { cos := none, caretaker := none, worker := (some { topic := 3, ver := 0, submitted := false }), orders := [] },
    action := (.submit .worker 0),
    state := { cos := none, caretaker := none, worker := (some { topic := 3, ver := 1, submitted := true }), orders := [] },
    effects := [.submitted .worker] },
  { id := "DecisionCustody-010", initial := { cos := none, caretaker := (some { topic := 2, ver := 2, submitted := false }), worker := none, orders := [] },
    action := (.submit .caretaker 2),
    state := { cos := none, caretaker := (some { topic := 2, ver := 3, submitted := true }), worker := none, orders := [] },
    effects := [.submitted .caretaker] },
  { id := "DecisionCustody-011", initial := { cos := none, caretaker := none, worker := none, orders := [] },
    action := (.submit .cos 0),
    state := { cos := none, caretaker := none, worker := none, orders := [] },
    effects := [.notFound .cos] },
  { id := "DecisionCustody-012", initial := { cos := (some { topic := 1, ver := 1, submitted := false }), caretaker := none, worker := none, orders := [] },
    action := (.submit .cos 0),
    state := { cos := (some { topic := 1, ver := 1, submitted := false }), caretaker := none, worker := none, orders := [] },
    effects := [.stale .cos] },
  { id := "DecisionCustody-013", initial := { cos := (some { topic := 1, ver := 1, submitted := false }), caretaker := none, worker := none, orders := [] },
    action := (.submit .cos 5),
    state := { cos := (some { topic := 1, ver := 1, submitted := false }), caretaker := none, worker := none, orders := [] },
    effects := [.stale .cos] },
  { id := "DecisionCustody-014", initial := { cos := (some { topic := 1, ver := 1, submitted := false }), caretaker := (some { topic := 2, ver := 0, submitted := false }), worker := (some { topic := 3, ver := 4, submitted := true }), orders := [] },
    action := (.submit .cos 0),
    state := { cos := (some { topic := 1, ver := 1, submitted := false }), caretaker := (some { topic := 2, ver := 0, submitted := false }), worker := (some { topic := 3, ver := 4, submitted := true }), orders := [] },
    effects := [.stale .cos] },
  { id := "DecisionCustody-015", initial := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [] },
    action := (.submit .cos 1),
    state := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [] },
    effects := [.alreadySubmitted .cos] },
  { id := "DecisionCustody-016", initial := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [] },
    action := (.submit .cos 0),
    state := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [] },
    effects := [.alreadySubmitted .cos] },
  { id := "DecisionCustody-017", initial := { cos := (some { topic := 1, ver := 0, submitted := false }), caretaker := (some { topic := 2, ver := 0, submitted := false }), worker := (some { topic := 3, ver := 0, submitted := false }), orders := [] },
    action := (.submit .caretaker 0),
    state := { cos := (some { topic := 1, ver := 0, submitted := false }), caretaker := (some { topic := 2, ver := 1, submitted := true }), worker := (some { topic := 3, ver := 0, submitted := false }), orders := [] },
    effects := [.submitted .caretaker] },
  { id := "DecisionCustody-018", initial := { cos := (some { topic := 1, ver := 0, submitted := false }), caretaker := (some { topic := 2, ver := 0, submitted := false }), worker := none, orders := [] },
    action := (.submit .worker 0),
    state := { cos := (some { topic := 1, ver := 0, submitted := false }), caretaker := (some { topic := 2, ver := 0, submitted := false }), worker := none, orders := [] },
    effects := [.notFound .worker] },
  { id := "DecisionCustody-019", initial := { cos := none, caretaker := none, worker := (some { topic := 3, ver := 1, submitted := true }), orders := [] },
    action := (.submit .worker 1),
    state := { cos := none, caretaker := none, worker := (some { topic := 3, ver := 1, submitted := true }), orders := [] },
    effects := [.alreadySubmitted .worker] },
  { id := "DecisionCustody-020", initial := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [] },
    action := (.preventRepeat .cos),
    state := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [{ tier := .cos, topic := 1 }] },
    effects := [.codified .cos] },
  { id := "DecisionCustody-021", initial := { cos := none, caretaker := none, worker := (some { topic := 3, ver := 1, submitted := true }), orders := [] },
    action := (.preventRepeat .worker),
    state := { cos := none, caretaker := none, worker := (some { topic := 3, ver := 1, submitted := true }), orders := [{ tier := .worker, topic := 3 }] },
    effects := [.codified .worker] },
  { id := "DecisionCustody-022", initial := { cos := (some { topic := 1, ver := 0, submitted := false }), caretaker := none, worker := none, orders := [] },
    action := (.preventRepeat .cos),
    state := { cos := (some { topic := 1, ver := 0, submitted := false }), caretaker := none, worker := none, orders := [] },
    effects := [.notSubmitted .cos] },
  { id := "DecisionCustody-023", initial := { cos := none, caretaker := none, worker := none, orders := [] },
    action := (.preventRepeat .cos),
    state := { cos := none, caretaker := none, worker := none, orders := [] },
    effects := [.notFound .cos] },
  { id := "DecisionCustody-024", initial := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [{ tier := .cos, topic := 1 }] },
    action := (.preventRepeat .cos),
    state := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [{ tier := .cos, topic := 1 }] },
    effects := [.alreadyCodified .cos] },
  { id := "DecisionCustody-025", initial := { cos := (some { topic := 5, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [{ tier := .worker, topic := 2 }, { tier := .cos, topic := 1 }] },
    action := (.preventRepeat .cos),
    state := { cos := (some { topic := 5, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [{ tier := .cos, topic := 5 }, { tier := .worker, topic := 2 }, { tier := .cos, topic := 1 }] },
    effects := [.codified .cos] },
  { id := "DecisionCustody-026", initial := { cos := (some { topic := 1, ver := 0, submitted := false }), caretaker := (some { topic := 2, ver := 1, submitted := true }), worker := (some { topic := 3, ver := 1, submitted := true }), orders := [] },
    action := (.preventRepeat .caretaker),
    state := { cos := (some { topic := 1, ver := 0, submitted := false }), caretaker := (some { topic := 2, ver := 1, submitted := true }), worker := (some { topic := 3, ver := 1, submitted := true }), orders := [{ tier := .caretaker, topic := 2 }] },
    effects := [.codified .caretaker] },
  { id := "DecisionCustody-027", initial := { cos := none, caretaker := none, worker := (some { topic := 1, ver := 1, submitted := true }), orders := [{ tier := .cos, topic := 1 }] },
    action := (.preventRepeat .worker),
    state := { cos := none, caretaker := none, worker := (some { topic := 1, ver := 1, submitted := true }), orders := [{ tier := .worker, topic := 1 }, { tier := .cos, topic := 1 }] },
    effects := [.codified .worker] },
  { id := "DecisionCustody-028", initial := { cos := none, caretaker := (some { topic := 7, ver := 3, submitted := true }), worker := none, orders := [] },
    action := (.preventRepeat .caretaker),
    state := { cos := none, caretaker := (some { topic := 7, ver := 3, submitted := true }), worker := none, orders := [{ tier := .caretaker, topic := 7 }] },
    effects := [.codified .caretaker] },
  { id := "DecisionCustody-029", initial := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [{ tier := .cos, topic := 1 }] },
    action := (.raise .cos 1),
    state := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [{ tier := .cos, topic := 1 }] },
    effects := [.suppressed .cos] },
  { id := "DecisionCustody-030", initial := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [{ tier := .cos, topic := 1 }] },
    action := (.raise .cos 2),
    state := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [{ tier := .cos, topic := 1 }] },
    effects := [.occupied .cos] },
  { id := "DecisionCustody-031", initial := { cos := none, caretaker := none, worker := none, orders := [{ tier := .cos, topic := 1 }] },
    action := (.raise .cos 2),
    state := { cos := (some { topic := 2, ver := 0, submitted := false }), caretaker := none, worker := none, orders := [{ tier := .cos, topic := 1 }] },
    effects := [.raised .cos] },
  { id := "DecisionCustody-032", initial := { cos := (some { topic := 1, ver := 0, submitted := false }), caretaker := none, worker := none, orders := [{ tier := .worker, topic := 9 }] },
    action := (.submit .cos 0),
    state := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [{ tier := .worker, topic := 9 }] },
    effects := [.submitted .cos] },
  { id := "DecisionCustody-033", initial := { cos := none, caretaker := none, worker := (some { topic := 3, ver := 2, submitted := false }), orders := [{ tier := .cos, topic := 1 }] },
    action := (.submit .worker 1),
    state := { cos := none, caretaker := none, worker := (some { topic := 3, ver := 2, submitted := false }), orders := [{ tier := .cos, topic := 1 }] },
    effects := [.stale .worker] },
  { id := "DecisionCustody-034", initial := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [] },
    action := (.submit .cos 1),
    state := { cos := (some { topic := 1, ver := 1, submitted := true }), caretaker := none, worker := none, orders := [] },
    effects := [.alreadySubmitted .cos] },
  { id := "DecisionCustody-035", initial := { cos := none, caretaker := (some { topic := 2, ver := 3, submitted := true }), worker := none, orders := [] },
    action := (.preventRepeat .caretaker),
    state := { cos := none, caretaker := (some { topic := 2, ver := 3, submitted := true }), worker := none, orders := [{ tier := .caretaker, topic := 2 }] },
    effects := [.codified .caretaker] }
]

theorem vectors_count : vectors.length = 35 := by decide

theorem vectors_hold : vectors.all checkVector = true := by decide

theorem getSlot_setSlot_same (s : State) (t : Tier) (e : Option Exc) :
    getSlot (setSlot s t e) t = e := by
  cases t <;> rfl

theorem getSlot_setSlot_ne (s : State) (t u : Tier) (e : Option Exc) (h : Not (u = t)) :
    getSlot (setSlot s t e) u = getSlot s u := by
  cases t <;> cases u <;> first | exact absurd rfl h | rfl

theorem getSlot_withOrders (s : State) (o : List Order) (t : Tier) :
    getSlot { s with orders := o } t = getSlot s t := by
  cases t <;> rfl

theorem setSlot_getSlot (s : State) (t : Tier) : setSlot s t (getSlot s t) = s := by
  cases s <;> cases t <;> rfl

theorem withOrders_self (s : State) : { s with orders := s.orders } = s := by
  cases s <;> rfl

theorem step_effects (s : State) (a : Action) : (step s a).2 = [(react s a).2.2] := rfl

/-- A refusal (the new slot and orders are the old ones) leaves the whole state unchanged. -/
theorem step_refuse (s : State) (a : Action) (eff : Effect)
    (hr : react s a = (getSlot s a.tier, s.orders, eff)) : step s a = (s, [eff]) := by
  unfold step
  rw [hr]
  simp [setSlot_getSlot, withOrders_self]

theorem submit_open (s : State) (t : Tier) (x : Exc) (v : Nat) (h : getSlot s t = some x)
    (hs : x.submitted = false) (hv : x.ver = v) :
    step s (.submit t v) =
      ({ setSlot s t (some { x with ver := x.ver + 1, submitted := true }) with orders := s.orders },
       [.submitted t]) := by
  subst hv
  simp [step, react, h, hs, Action.tier]

/-- A second submit after a successful one, with any version, is alreadySubmitted and changes nothing. -/
theorem no_double_submit (s : State) (t : Tier) (x : Exc) (v v' : Nat) (h : getSlot s t = some x)
    (hs : x.submitted = false) (hv : x.ver = v) :
    (step s (.submit t v)).2 = [.submitted t] /\
    (step (step s (.submit t v)).1 (.submit t v')).2 = [.alreadySubmitted t] /\
    (step (step s (.submit t v)).1 (.submit t v')).1 = (step s (.submit t v)).1 := by
  have h1 := submit_open s t x v h hs hv
  have h2 : getSlot (step s (.submit t v)).1 t = some { x with ver := x.ver + 1, submitted := true } := by
    rw [h1]
    simp [getSlot_withOrders, getSlot_setSlot_same]
  have h3 : step (step s (.submit t v)).1 (.submit t v') =
      ((step s (.submit t v)).1, [.alreadySubmitted t]) := by
    apply step_refuse
    simp [react, h2, Action.tier]
  refine And.intro ?_ (And.intro ?_ ?_)
  . simp [h1]
  . simp [h3]
  . simp [h3]

/-- A submit on an open exception with a version other than the current one is stale and changes nothing. -/
theorem stale_version_fences_commit (s : State) (t : Tier) (x : Exc) (v : Nat)
    (h : getSlot s t = some x) (hs : x.submitted = false) (hv : Not (x.ver = v)) :
    step s (.submit t v) = (s, [.stale t]) := by
  apply step_refuse
  simp [react, h, hs, hv, Action.tier]

/-- An action on one tier never changes the slot of another tier. -/
theorem tier_isolation (s : State) (a : Action) (u : Tier) (h : Not (u = a.tier)) :
    getSlot (step s a).1 u = getSlot s u := by
  show getSlot { setSlot s a.tier (react s a).1 with orders := (react s a).2.1 } u = getSlot s u
  rw [getSlot_withOrders]
  exact getSlot_setSlot_ne s a.tier u _ h

/-- Never ask this again: the order of a submitted exception is recorded and a later raise is suppressed. -/
theorem prevent_repeat_records_standing_order (s : State) (t : Tier) (x : Exc)
    (h : getSlot s t = some x) (hs : x.submitted = true)
    (hn : has s.orders { tier := t, topic := x.topic } = false) :
    (step s (.preventRepeat t)).1.orders = { tier := t, topic := x.topic } :: s.orders /\
    (step s (.preventRepeat t)).2 = [.codified t] /\
    (step (step s (.preventRepeat t)).1 (.raise t x.topic)).2 = [.suppressed t] := by
  have hr : react s (.preventRepeat t) =
      (getSlot s t, { tier := t, topic := x.topic } :: s.orders, .codified t) := by
    simp [react, h, hs, hn]
  have ho : (step s (.preventRepeat t)).1.orders = { tier := t, topic := x.topic } :: s.orders := by
    simp [step, hr]
  refine And.intro ho (And.intro ?_ ?_)
  . simp [step_effects, hr]
  . rw [step_effects]
    simp [react, ho, has]

end FleetCommandFsm.DecisionCustody
