/-!
InitiativeProgress: the truth-backed 4-segment progress bar of an initiative.
Lean not compiled in this sandbox (no `lake`): the file was written blind; the integration
slice compiles it.

-- DESIGN CHOICE: the bar has 4 segments. The state keeps `verified`, the number of facts
-- (0..4) observed with evidence, `filled`, the number of lit segments, and `blocked`.
-- DESIGN CHOICE: a segment is lit only by `advance`, and only when a verified fact stands
-- behind it (`filled < verified`); otherwise the answer is the value `refusedUnverified`.
-- DESIGN CHOICE: `retract` withdraws one fact (a regression) and clamps `filled` down so the
-- bar never shows more than the facts that still hold.
-- DESIGN CHOICE: blocking never changes the segments and is always reported (`blockedShown`),
-- also when the initiative was already blocked; `unblock` of an unblocked bar is a refusal.
-- DESIGN CHOICE: the invariant is `filled <= verified` and `verified <= 4`.
-- UNIFY: the initiative this bar belongs to (an id) is owned by another module.

The vectors below and vectors/InitiativeProgress.json are the same data; the python test
tests/switchboard/test_fcmd_InitiativeProgress.py fails if they differ.

JSON encoding of the golden vectors (vectors/InitiativeProgress.json):
* State: {"blocked": Bool, "filled": Nat, "verified": Nat}.
* Action: {"kind": "verify" | "advance" | "retract" | "block" | "unblock"}.
* Effect: {"kind": "factVerified" | "factCapped" | "advanced" | "refusedUnverified"
  | "retracted" | "refusedNoFact" | "blockedShown" | "unblocked" | "refusedNotBlocked"}.

Theorems (plain words):
* progress_never_exceeds_verified_facts: from a state with filled <= verified, every action
  leads to a state with filled <= verified: the bar never shows more than the verified facts.
* no_silent_block: blocking always ends blocked, always answers `blockedShown` and leaves the
  lit segments as they were: a block is never hidden and never erases progress.
* progress_bounds_exact: from a valid state the bar always has exactly 4 segments, and after
  any action filled <= verified <= 4 still holds, so the lit count stays within 0..4.
-/

namespace FleetCommandFsm.InitiativeProgress

structure State where
  filled : Nat
  verified : Nat
  blocked : Bool
  deriving DecidableEq, Repr

inductive Action where
  | verify | advance | retract | block | unblock
  deriving DecidableEq, Repr

inductive Effect where
  | factVerified | factCapped | advanced | refusedUnverified
  | retracted | refusedNoFact | blockedShown | unblocked | refusedNotBlocked
  deriving DecidableEq, Repr

/-- The four segments of the bar, lit from the left. -/
def bar (s : State) : List Bool := (List.range 4).map (fun i => decide (i < s.filled))

def step (s : State) : Action -> Prod State (List Effect)
  | .verify =>
    if s.verified < 4 then ({ s with verified := s.verified + 1 }, [.factVerified])
    else (s, [.factCapped])
  | .advance =>
    if s.filled < s.verified then ({ s with filled := s.filled + 1 }, [.advanced])
    else (s, [.refusedUnverified])
  | .retract =>
    if 0 < s.verified then
      ({ s with verified := s.verified - 1, filled := min s.filled (s.verified - 1) }, [.retracted])
    else (s, [.refusedNoFact])
  | .block => ({ s with blocked := true }, [.blockedShown])
  | .unblock =>
    if s.blocked then ({ s with blocked := false }, [.unblocked])
    else (s, [.refusedNotBlocked])

structure Vector where
  id : String
  initial : State
  action : Action
  state : State
  effects : List Effect

def checkVector (v : Vector) : Bool :=
  decide (step v.initial v.action = (v.state, v.effects))

def vectors : List Vector := [
  { id := "InitiativeProgress-001", initial := { filled := 0, verified := 0, blocked := false },
    action := (.verify),
    state := { filled := 0, verified := 1, blocked := false },
    effects := [.factVerified] },
  { id := "InitiativeProgress-002", initial := { filled := 1, verified := 1, blocked := false },
    action := (.verify),
    state := { filled := 1, verified := 2, blocked := false },
    effects := [.factVerified] },
  { id := "InitiativeProgress-003", initial := { filled := 1, verified := 3, blocked := false },
    action := (.verify),
    state := { filled := 1, verified := 4, blocked := false },
    effects := [.factVerified] },
  { id := "InitiativeProgress-004", initial := { filled := 3, verified := 3, blocked := false },
    action := (.verify),
    state := { filled := 3, verified := 4, blocked := false },
    effects := [.factVerified] },
  { id := "InitiativeProgress-005", initial := { filled := 4, verified := 4, blocked := false },
    action := (.verify),
    state := { filled := 4, verified := 4, blocked := false },
    effects := [.factCapped] },
  { id := "InitiativeProgress-006", initial := { filled := 2, verified := 4, blocked := true },
    action := (.verify),
    state := { filled := 2, verified := 4, blocked := true },
    effects := [.factCapped] },
  { id := "InitiativeProgress-007", initial := { filled := 0, verified := 0, blocked := true },
    action := (.verify),
    state := { filled := 0, verified := 1, blocked := true },
    effects := [.factVerified] },
  { id := "InitiativeProgress-008", initial := { filled := 0, verified := 1, blocked := false },
    action := (.advance),
    state := { filled := 1, verified := 1, blocked := false },
    effects := [.advanced] },
  { id := "InitiativeProgress-009", initial := { filled := 3, verified := 4, blocked := false },
    action := (.advance),
    state := { filled := 4, verified := 4, blocked := false },
    effects := [.advanced] },
  { id := "InitiativeProgress-010", initial := { filled := 1, verified := 3, blocked := false },
    action := (.advance),
    state := { filled := 2, verified := 3, blocked := false },
    effects := [.advanced] },
  { id := "InitiativeProgress-011", initial := { filled := 0, verified := 0, blocked := false },
    action := (.advance),
    state := { filled := 0, verified := 0, blocked := false },
    effects := [.refusedUnverified] },
  { id := "InitiativeProgress-012", initial := { filled := 2, verified := 2, blocked := false },
    action := (.advance),
    state := { filled := 2, verified := 2, blocked := false },
    effects := [.refusedUnverified] },
  { id := "InitiativeProgress-013", initial := { filled := 4, verified := 4, blocked := false },
    action := (.advance),
    state := { filled := 4, verified := 4, blocked := false },
    effects := [.refusedUnverified] },
  { id := "InitiativeProgress-014", initial := { filled := 1, verified := 2, blocked := true },
    action := (.advance),
    state := { filled := 2, verified := 2, blocked := true },
    effects := [.advanced] },
  { id := "InitiativeProgress-015", initial := { filled := 1, verified := 3, blocked := false },
    action := (.retract),
    state := { filled := 1, verified := 2, blocked := false },
    effects := [.retracted] },
  { id := "InitiativeProgress-016", initial := { filled := 3, verified := 3, blocked := false },
    action := (.retract),
    state := { filled := 2, verified := 2, blocked := false },
    effects := [.retracted] },
  { id := "InitiativeProgress-017", initial := { filled := 1, verified := 1, blocked := false },
    action := (.retract),
    state := { filled := 0, verified := 0, blocked := false },
    effects := [.retracted] },
  { id := "InitiativeProgress-018", initial := { filled := 4, verified := 4, blocked := false },
    action := (.retract),
    state := { filled := 3, verified := 3, blocked := false },
    effects := [.retracted] },
  { id := "InitiativeProgress-019", initial := { filled := 2, verified := 2, blocked := true },
    action := (.retract),
    state := { filled := 1, verified := 1, blocked := true },
    effects := [.retracted] },
  { id := "InitiativeProgress-020", initial := { filled := 0, verified := 0, blocked := false },
    action := (.retract),
    state := { filled := 0, verified := 0, blocked := false },
    effects := [.refusedNoFact] },
  { id := "InitiativeProgress-021", initial := { filled := 0, verified := 0, blocked := false },
    action := (.block),
    state := { filled := 0, verified := 0, blocked := true },
    effects := [.blockedShown] },
  { id := "InitiativeProgress-022", initial := { filled := 2, verified := 3, blocked := false },
    action := (.block),
    state := { filled := 2, verified := 3, blocked := true },
    effects := [.blockedShown] },
  { id := "InitiativeProgress-023", initial := { filled := 4, verified := 4, blocked := false },
    action := (.block),
    state := { filled := 4, verified := 4, blocked := true },
    effects := [.blockedShown] },
  { id := "InitiativeProgress-024", initial := { filled := 1, verified := 1, blocked := true },
    action := (.block),
    state := { filled := 1, verified := 1, blocked := true },
    effects := [.blockedShown] },
  { id := "InitiativeProgress-025", initial := { filled := 2, verified := 2, blocked := true },
    action := (.unblock),
    state := { filled := 2, verified := 2, blocked := false },
    effects := [.unblocked] },
  { id := "InitiativeProgress-026", initial := { filled := 0, verified := 0, blocked := true },
    action := (.unblock),
    state := { filled := 0, verified := 0, blocked := false },
    effects := [.unblocked] },
  { id := "InitiativeProgress-027", initial := { filled := 2, verified := 2, blocked := false },
    action := (.unblock),
    state := { filled := 2, verified := 2, blocked := false },
    effects := [.refusedNotBlocked] },
  { id := "InitiativeProgress-028", initial := { filled := 0, verified := 0, blocked := false },
    action := (.verify),
    state := { filled := 0, verified := 1, blocked := false },
    effects := [.factVerified] },
  { id := "InitiativeProgress-029", initial := { filled := 4, verified := 4, blocked := false },
    action := (.verify),
    state := { filled := 4, verified := 4, blocked := false },
    effects := [.factCapped] },
  { id := "InitiativeProgress-030", initial := { filled := 3, verified := 4, blocked := true },
    action := (.advance),
    state := { filled := 4, verified := 4, blocked := true },
    effects := [.advanced] },
  { id := "InitiativeProgress-031", initial := { filled := 0, verified := 4, blocked := false },
    action := (.retract),
    state := { filled := 0, verified := 3, blocked := false },
    effects := [.retracted] },
  { id := "InitiativeProgress-032", initial := { filled := 0, verified := 1, blocked := false },
    action := (.retract),
    state := { filled := 0, verified := 0, blocked := false },
    effects := [.retracted] },
  { id := "InitiativeProgress-033", initial := { filled := 1, verified := 1, blocked := true },
    action := (.advance),
    state := { filled := 1, verified := 1, blocked := true },
    effects := [.refusedUnverified] },
  { id := "InitiativeProgress-034", initial := { filled := 3, verified := 4, blocked := false },
    action := (.advance),
    state := { filled := 4, verified := 4, blocked := false },
    effects := [.advanced] },
  { id := "InitiativeProgress-035", initial := { filled := 2, verified := 4, blocked := false },
    action := (.retract),
    state := { filled := 2, verified := 3, blocked := false },
    effects := [.retracted] }
]

theorem vectors_count : vectors.length = 35 := by decide

theorem vectors_hold : vectors.all checkVector = true := by decide

/-- From filled <= verified, every action keeps filled <= verified. -/
theorem progress_never_exceeds_verified_facts (s : State) (a : Action)
    (h : s.filled <= s.verified) : (step s a).1.filled <= (step s a).1.verified := by
  cases a with
  | verify => simp only [step]; split <;> simp <;> omega
  | advance => simp only [step]; split <;> simp <;> omega
  | retract => simp only [step]; split <;> simp <;> omega
  | block => exact h
  | unblock => simp only [step]; split <;> simp <;> omega

/-- Blocking always ends blocked, is always reported and keeps the lit segments. -/
theorem no_silent_block (s : State) :
    And ((step s .block).1.blocked = true)
      (And ((step s .block).2 = [.blockedShown]) ((step s .block).1.filled = s.filled)) :=
  And.intro rfl (And.intro rfl rfl)

/-- The bar has exactly 4 segments and the bounds survive every action. -/
theorem progress_bounds_exact (s : State) (a : Action)
    (h : And (s.filled <= s.verified) (s.verified <= 4)) :
    And ((bar s).length = 4)
      (And ((step s a).1.filled <= (step s a).1.verified) ((step s a).1.verified <= 4)) := by
  have h1 := h.1
  have h2 := h.2
  refine And.intro (by simp [bar]) ?_
  cases a with
  | verify => simp only [step]; split <;> simp <;> omega
  | advance => simp only [step]; split <;> simp <;> omega
  | retract => simp only [step]; split <;> simp <;> omega
  | block => exact And.intro h1 h2
  | unblock => simp only [step]; split <;> simp <;> omega

end FleetCommandFsm.InitiativeProgress
