/-!
ScopedCosThread: plain CoS draft steering and multi-draft isolation (no chat approval cards).
Namespace FleetCommandFsm.ScopedCosThread. Self-contained. The Lean file is the source.

-- DESIGN CHOICE: a thread is one draft. A draft is bound to one entity (an initiative id) when
-- it is opened; steering ("editDraft") only bumps a revision counter (the text stays outside).
-- DESIGN CHOICE: the only way a draft launches is the owner's `ownerApprove`; there is no
-- approval card in the chat. A launched draft is frozen: edits are refused.
-- DESIGN CHOICE: a refusal is a value: the state is unchanged and one `refused` effect is returned.
-- DESIGN CHOICE: `retarget` (move a thread to another entity) is always refused with threadBound.
-- UNIFY: entity is a Nat standing for the initiative id owned by another module.

JSON encoding (vectors/ScopedCosThread.json):
* state: {"drafts": [{"entity": n, "id": n, "launched": bool, "rev": n}, ...]}
* action: {"kind": "openDraft"|"editDraft"|"ownerApprove"|"retarget", "id": n, "entity": n (open, retarget)}
* effect: {"effect": "opened", "entity": n, "id": n} | {"effect": "edited"|"launched", "id": n}
          | {"effect": "refused", "reason": "duplicateDraft"|"unknownDraft"|"alreadyLaunched"|"threadBound"}

Theorems (only the first is proved; the other two are OPEN, see PENDING PROOF below):
* thread_bound_to_single_entity (PROVED): a retarget never changes any draft, so a thread keeps its one entity
  (DESIGN CHOICE: entity binding is only changed by retarget, and open fixes it once).
* draft_edit_never_launches_without_owner_approve (OPEN): steering a draft never yields a launched effect.
* multiple_drafts_isolated (OPEN): an edit of one draft leaves every other draft unchanged.

-- PENDING PROOF: draft_edit_never_launches_without_owner_approve
-- PENDING PROOF: multiple_drafts_isolated
-/

namespace FleetCommandFsm.ScopedCosThread

structure Draft where
  id : Nat
  entity : Nat
  rev : Nat
  launched : Bool
  deriving DecidableEq, Repr

structure State where
  drafts : List Draft
  deriving DecidableEq, Repr

inductive Refusal where
  | duplicateDraft
  | unknownDraft
  | alreadyLaunched
  | threadBound
  deriving DecidableEq, Repr

inductive Action where
  | openDraft (id entity : Nat)
  | editDraft (id : Nat)
  | ownerApprove (id : Nat)
  | retarget (id entity : Nat)
  deriving DecidableEq, Repr

inductive Effect where
  | opened (id entity : Nat)
  | edited (id : Nat)
  | launched (id : Nat)
  | refused (r : Refusal)
  deriving DecidableEq, Repr

def findDraft (s : State) (i : Nat) : Option Draft :=
  s.drafts.find? (fun d => d.id == i)

def mapDraft (s : State) (i : Nat) (f : Draft -> Draft) : State :=
  State.mk (s.drafts.map (fun d => if d.id == i then f d else d))

def step (s : State) : Action -> Prod State (List Effect)
  | .openDraft i e =>
    match findDraft s i with
    | some _ => (s, [.refused .duplicateDraft])
    | none => (State.mk (s.drafts ++ [Draft.mk i e 0 false]), [.opened i e])
  | .editDraft i =>
    match findDraft s i with
    | none => (s, [.refused .unknownDraft])
    | some d =>
      if d.launched then (s, [.refused .alreadyLaunched])
      else (mapDraft s i (fun d => Draft.mk d.id d.entity (d.rev + 1) d.launched), [.edited i])
  | .ownerApprove i =>
    match findDraft s i with
    | none => (s, [.refused .unknownDraft])
    | some d =>
      if d.launched then (s, [.refused .alreadyLaunched])
      else (mapDraft s i (fun d => Draft.mk d.id d.entity d.rev true), [.launched i])
  | .retarget i _ =>
    match findDraft s i with
    | none => (s, [.refused .unknownDraft])
    | some _ => (s, [.refused .threadBound])

structure Vector where
  id : String
  name : String
  initial : State
  action : Action
  state : State
  effects : List Effect

def checkVector (v : Vector) : Bool :=
  decide (step v.initial v.action = (v.state, v.effects))

def vectors : List Vector := [
  { id := "ScopedCosThread-001", name := "open first draft", initial := State.mk [],
    action := .openDraft 1 10,
    state := State.mk [Draft.mk 1 10 0 false],
    effects := [.opened 1 10] },
  { id := "ScopedCosThread-002", name := "open second draft on other entity multiple_drafts_isolated", initial := State.mk [Draft.mk 1 10 0 false],
    action := .openDraft 2 20,
    state := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false],
    effects := [.opened 2 20] },
  { id := "ScopedCosThread-003", name := "open third draft multiple_drafts_isolated", initial := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false],
    action := .openDraft 3 30,
    state := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false, Draft.mk 3 30 0 false],
    effects := [.opened 3 30] },
  { id := "ScopedCosThread-004", name := "open duplicate id refused", initial := State.mk [Draft.mk 1 10 0 false],
    action := .openDraft 1 11,
    state := State.mk [Draft.mk 1 10 0 false],
    effects := [.refused .duplicateDraft] },
  { id := "ScopedCosThread-005", name := "open duplicate id among many refused", initial := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false],
    action := .openDraft 2 20,
    state := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false],
    effects := [.refused .duplicateDraft] },
  { id := "ScopedCosThread-006", name := "open second draft same entity", initial := State.mk [Draft.mk 1 10 0 false],
    action := .openDraft 2 10,
    state := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 10 0 false],
    effects := [.opened 2 10] },
  { id := "ScopedCosThread-007", name := "edit draft steers text", initial := State.mk [Draft.mk 1 10 0 false],
    action := .editDraft 1,
    state := State.mk [Draft.mk 1 10 1 false],
    effects := [.edited 1] },
  { id := "ScopedCosThread-008", name := "edit draft_edit_never_launches_without_owner_approve", initial := State.mk [Draft.mk 1 10 0 false],
    action := .editDraft 1,
    state := State.mk [Draft.mk 1 10 1 false],
    effects := [.edited 1] },
  { id := "ScopedCosThread-009", name := "edit second draft leaves first untouched multiple_drafts_isolated", initial := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false],
    action := .editDraft 2,
    state := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 1 false],
    effects := [.edited 2] },
  { id := "ScopedCosThread-010", name := "edit first draft leaves second untouched multiple_drafts_isolated", initial := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false],
    action := .editDraft 1,
    state := State.mk [Draft.mk 1 10 1 false, Draft.mk 2 20 0 false],
    effects := [.edited 1] },
  { id := "ScopedCosThread-011", name := "edit middle draft of three multiple_drafts_isolated", initial := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false, Draft.mk 3 30 0 false],
    action := .editDraft 2,
    state := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 1 false, Draft.mk 3 30 0 false],
    effects := [.edited 2] },
  { id := "ScopedCosThread-012", name := "edit repeated draft_edit_never_launches_without_owner_approve", initial := State.mk [Draft.mk 1 10 2 false, Draft.mk 2 20 1 false],
    action := .editDraft 1,
    state := State.mk [Draft.mk 1 10 3 false, Draft.mk 2 20 1 false],
    effects := [.edited 1] },
  { id := "ScopedCosThread-013", name := "edit unknown draft refused", initial := State.mk [],
    action := .editDraft 9,
    state := State.mk [],
    effects := [.refused .unknownDraft] },
  { id := "ScopedCosThread-014", name := "edit unknown draft among many refused", initial := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false],
    action := .editDraft 9,
    state := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false],
    effects := [.refused .unknownDraft] },
  { id := "ScopedCosThread-015", name := "edit launched draft refused", initial := State.mk [Draft.mk 1 10 1 true, Draft.mk 2 20 1 false],
    action := .editDraft 1,
    state := State.mk [Draft.mk 1 10 1 true, Draft.mk 2 20 1 false],
    effects := [.refused .alreadyLaunched] },
  { id := "ScopedCosThread-016", name := "approve draft launches", initial := State.mk [Draft.mk 1 10 0 false],
    action := .ownerApprove 1,
    state := State.mk [Draft.mk 1 10 0 true],
    effects := [.launched 1] },
  { id := "ScopedCosThread-017", name := "approve one draft launches only it multiple_drafts_isolated", initial := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false],
    action := .ownerApprove 1,
    state := State.mk [Draft.mk 1 10 0 true, Draft.mk 2 20 0 false],
    effects := [.launched 1] },
  { id := "ScopedCosThread-018", name := "approve second draft only", initial := State.mk [Draft.mk 1 10 2 false, Draft.mk 2 20 1 false],
    action := .ownerApprove 2,
    state := State.mk [Draft.mk 1 10 2 false, Draft.mk 2 20 1 true],
    effects := [.launched 2] },
  { id := "ScopedCosThread-019", name := "approve edited draft", initial := State.mk [Draft.mk 1 10 2 false, Draft.mk 2 20 1 false],
    action := .ownerApprove 1,
    state := State.mk [Draft.mk 1 10 2 true, Draft.mk 2 20 1 false],
    effects := [.launched 1] },
  { id := "ScopedCosThread-020", name := "approve unknown draft refused", initial := State.mk [],
    action := .ownerApprove 5,
    state := State.mk [],
    effects := [.refused .unknownDraft] },
  { id := "ScopedCosThread-021", name := "approve unknown among many refused", initial := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false],
    action := .ownerApprove 7,
    state := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false],
    effects := [.refused .unknownDraft] },
  { id := "ScopedCosThread-022", name := "approve already launched refused", initial := State.mk [Draft.mk 1 10 1 true, Draft.mk 2 20 1 false],
    action := .ownerApprove 1,
    state := State.mk [Draft.mk 1 10 1 true, Draft.mk 2 20 1 false],
    effects := [.refused .alreadyLaunched] },
  { id := "ScopedCosThread-023", name := "approve other draft after launch", initial := State.mk [Draft.mk 1 10 1 true, Draft.mk 2 20 1 false],
    action := .ownerApprove 2,
    state := State.mk [Draft.mk 1 10 1 true, Draft.mk 2 20 1 true],
    effects := [.launched 2] },
  { id := "ScopedCosThread-024", name := "retarget refused thread_bound_to_single_entity", initial := State.mk [Draft.mk 1 10 0 false],
    action := .retarget 1 20,
    state := State.mk [Draft.mk 1 10 0 false],
    effects := [.refused .threadBound] },
  { id := "ScopedCosThread-025", name := "retarget same entity still refused thread_bound_to_single_entity", initial := State.mk [Draft.mk 1 10 0 false],
    action := .retarget 1 10,
    state := State.mk [Draft.mk 1 10 0 false],
    effects := [.refused .threadBound] },
  { id := "ScopedCosThread-026", name := "retarget among many keeps entity thread_bound_to_single_entity", initial := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false],
    action := .retarget 2 10,
    state := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false],
    effects := [.refused .threadBound] },
  { id := "ScopedCosThread-027", name := "retarget launched draft refused thread_bound_to_single_entity", initial := State.mk [Draft.mk 1 10 1 true, Draft.mk 2 20 1 false],
    action := .retarget 1 20,
    state := State.mk [Draft.mk 1 10 1 true, Draft.mk 2 20 1 false],
    effects := [.refused .threadBound] },
  { id := "ScopedCosThread-028", name := "retarget unknown draft refused", initial := State.mk [],
    action := .retarget 4 10,
    state := State.mk [],
    effects := [.refused .unknownDraft] },
  { id := "ScopedCosThread-029", name := "retarget unknown among many refused", initial := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false],
    action := .retarget 8 10,
    state := State.mk [Draft.mk 1 10 0 false, Draft.mk 2 20 0 false],
    effects := [.refused .unknownDraft] },
  { id := "ScopedCosThread-030", name := "retarget edited draft keeps entity thread_bound_to_single_entity", initial := State.mk [Draft.mk 1 10 2 false, Draft.mk 2 20 1 false],
    action := .retarget 1 20,
    state := State.mk [Draft.mk 1 10 2 false, Draft.mk 2 20 1 false],
    effects := [.refused .threadBound] }
]

theorem vectors_hold : vectors.all checkVector = true := by decide

theorem vectors_count : vectors.length = 30 := by decide

/-- A retarget never changes the state, so every thread keeps its single entity. -/
theorem thread_bound_to_single_entity (s : State) (i e : Nat) :
    (step s (.retarget i e)).1 = s := by
  unfold step
  cases findDraft s i <;> rfl

end FleetCommandFsm.ScopedCosThread
