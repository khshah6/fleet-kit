/-!
InitiativeFsm: Lean model of the per-initiative zero-LLM wake decision (hybrid model: roles repo and lane).
Transcribed from fleetkit/fsm4/initiative.py, which is only the executable oracle for the differential gate against
the compiled fleet-kernel. Lean has never been run on this file (no toolchain in the authoring sandbox); the proofs
are NOT checked. See docs/plans/initiative-fsm-interpretation.md for every ASSUMED meaning.
-/
namespace FleetKitFsm.InitiativeFsm

inductive Role | repo | lane deriving DecidableEq, Repr
inductive KrStatus | open | done | blockedHuman deriving DecidableEq, Repr
inductive Phase | Active | Waiting | Escalated | Sleeping | Retired deriving DecidableEq, Repr
inductive Channel | Targeted | SelfScheduled | Progress deriving DecidableEq, Repr
/-- `Sleep` is serialised {"kind":"sleep","until":null,"timer_seconds":0}. -/
inductive Effect
  | Wake (c : Channel) | ScheduleSelfWake | Escalate | Retire | Sleep | NoOp
  deriving DecidableEq, Repr
inductive Event
  | KrDone (k : Nat) | KrReopened (k : Nat) | KrBlocked (k : Nat) | KrUnblocked (k : Nat) | KrAdded (k : Nat)
  | DepAdded (d : Nat) | DepResolved (d : Nat)
  | SelfWakeFired | ProgressObserved (madeProgress : Bool) | WindowRolled | PersonReplied
  deriving DecidableEq, Repr

structure Params where
  selfWakeBudget : Nat
  strikeLimit : Nat
  deriving Repr

def defaultParams : Params := { selfWakeBudget := 3, strikeLimit := 2 }

structure State where
  role : Role
  krs : List (Nat × KrStatus)
  deps : List Nat
  phase : Phase
  strikes : Nat
  budgetUsed : Nat
  pending : Bool
  deriving Repr

def hasKr (s : State) (k : Nat) : Bool := s.krs.any (fun p => p.1 == k)
def statusOf (s : State) (k : Nat) : Option KrStatus := (s.krs.find? (fun p => p.1 == k)).map (fun p => p.2)
def hasOpen (s : State) : Bool := s.krs.any (fun p => p.2 == KrStatus.open)
def allDone (s : State) : Bool := !s.krs.isEmpty && s.krs.all (fun p => p.2 == KrStatus.done)
/-- At least one KR and none open: every KR is done or blocked on a human. -/
def noOpen (s : State) : Bool := !s.krs.isEmpty && !hasOpen s

def setKr (krs : List (Nat × KrStatus)) (k : Nat) (v : KrStatus) : List (Nat × KrStatus) :=
  krs.map (fun p => if p.1 == k then (k, v) else p)

/-- Sorted insert, as the oracle keeps `deps` sorted. -/
def insertSorted (d : Nat) : List Nat → List Nat
  | [] => [d]
  | x :: xs => if d ≤ x then d :: x :: xs else x :: insertSorted d xs

def afterWait (s : State) : Phase := if s.deps.isEmpty then Phase.Active else Phase.Waiting

def krEvent (s : State) : Event → State
  | Event.KrDone k => if hasKr s k then { s with krs := setKr s.krs k KrStatus.done }
                      else { s with krs := s.krs ++ [(k, KrStatus.done)] }
  | Event.KrReopened k => { s with krs := setKr s.krs k KrStatus.open }
  | Event.KrBlocked k => if statusOf s k = some KrStatus.open then { s with krs := setKr s.krs k KrStatus.blockedHuman } else s
  | Event.KrUnblocked k => if statusOf s k = some KrStatus.blockedHuman then { s with krs := setKr s.krs k KrStatus.open } else s
  | Event.KrAdded k => if hasKr s k then s else { s with krs := s.krs ++ [(k, KrStatus.open)] }
  | _ => s

def isKrEvent : Event → Bool
  | Event.KrDone _ => true | Event.KrReopened _ => true | Event.KrBlocked _ => true
  | Event.KrUnblocked _ => true | Event.KrAdded _ => true | _ => false

/-- Result of `core`: state, effects, `skip` (a dependency or person wake out of Sleeping never re-sleeps in the
    same step), `inert` (Sleeping stays asleep, effect NoOp, no re-emitted Sleep). -/
structure CoreR where
  s : State
  fx : List Effect
  skip : Bool
  inert : Bool

def coreSleeping (s : State) (e : Event) : CoreR :=
  if isKrEvent e then ⟨krEvent s e, [Effect.Wake Channel.Targeted], false, false⟩
  else match e with
  | Event.DepAdded d =>
    if s.deps.contains d then ⟨s, [Effect.NoOp], false, true⟩
    else ⟨{ s with deps := insertSorted d s.deps, phase := Phase.Waiting }, [Effect.Wake Channel.Targeted], true, false⟩
  | Event.DepResolved d =>
    if s.deps.contains d then
      let s1 := { s with deps := s.deps.filter (fun x => x != d) }
      ⟨{ s1 with phase := afterWait s1 }, [Effect.Wake Channel.Targeted], true, false⟩
    else ⟨s, [Effect.NoOp], false, true⟩
  | Event.PersonReplied => ⟨{ s with strikes := 0, phase := afterWait s }, [Effect.Wake Channel.Targeted], true, false⟩
  | Event.WindowRolled => ⟨{ s with budgetUsed := 0 }, [Effect.NoOp], false, true⟩
  | _ => ⟨s, [Effect.NoOp], false, true⟩

def coreAwake (p : Params) (s : State) (e : Event) : List Effect × State :=
  match e with
  | Event.DepAdded d =>
    let deps := if s.deps.contains d then s.deps else insertSorted d s.deps
    ([Effect.NoOp], { s with deps := deps, phase := if s.phase = Phase.Active then Phase.Waiting else s.phase })
  | Event.DepResolved d =>
    if s.deps.contains d then
      let deps := s.deps.filter (fun x => x != d)
      match s.phase with
      | Phase.Escalated =>
        ([Effect.Wake Channel.Targeted],
          { s with deps := deps, strikes := 0, phase := if deps.isEmpty then Phase.Active else Phase.Waiting })
      | _ => ([Effect.Wake Channel.Targeted], { s with deps := deps })
    else ([Effect.NoOp], s)
  | Event.SelfWakeFired =>
    if s.phase = Phase.Active then
      if s.budgetUsed < p.selfWakeBudget then
        ([Effect.Wake Channel.SelfScheduled, Effect.ScheduleSelfWake],
          { s with budgetUsed := s.budgetUsed + 1, pending := true })
      else ([Effect.Wake Channel.Progress], { s with pending := true })
    else ([Effect.NoOp], s)
  | Event.ProgressObserved prog =>
    if s.phase = Phase.Active then
      if prog then ([Effect.ScheduleSelfWake], { s with strikes := 0, pending := true })
      else if s.strikes + 1 ≥ p.strikeLimit then
        ([Effect.Escalate], { s with strikes := s.strikes + 1, phase := Phase.Escalated, pending := false })
      else ([Effect.Wake Channel.Progress], { s with strikes := s.strikes + 1, pending := true })
    else ([Effect.NoOp], s)
  | Event.WindowRolled => ([Effect.NoOp], { s with budgetUsed := 0 })
  | Event.PersonReplied =>
    if s.phase = Phase.Escalated then
      ([Effect.Wake Channel.Targeted], { s with strikes := 0, phase := afterWait s })
    else ([Effect.NoOp], s)
  | _ => ([Effect.Wake Channel.Targeted], krEvent s e)

/-- Event body before the retire / sleep / liveness post-processing. -/
def core (p : Params) (s : State) (e : Event) : CoreR :=
  if s.phase = Phase.Sleeping then
    let r := coreSleeping s e
    if r.inert then r
    else if r.s.phase = Phase.Sleeping then { r with s := { r.s with phase := afterWait r.s } }
    else r
  else
    let r := coreAwake p s e
    ⟨r.2, r.1, false, false⟩

def settle (s : State) : State :=
  match s.phase with
  | Phase.Active => { s with phase := afterWait s }
  | Phase.Waiting => { s with phase := afterWait s }
  | _ => s

def hasFuture (fx : List Effect) : Bool :=
  fx.any (fun e => match e with
    | Effect.Wake _ => true | Effect.ScheduleSelfWake => true | Effect.Escalate => true | _ => false)

def step (p : Params) (s : State) (e : Event) : State × List Effect :=
  if s.phase = Phase.Retired then (s, [Effect.NoOp])
  else
    let r := core p s e
    if r.inert then (r.s, r.fx)
    else
      let s1 := if r.skip then r.s else settle r.s
      if s1.role = Role.lane && allDone s1 then ({ s1 with phase := Phase.Retired, pending := false }, [Effect.Retire])
      else if noOpen s1 && !r.skip then ({ s1 with phase := Phase.Sleeping, pending := false, strikes := 0 }, [Effect.Sleep])
      else if s1.phase = Phase.Active && !s1.pending && !hasFuture r.fx then
        ({ s1 with pending := true }, r.fx ++ [Effect.ScheduleSelfWake])
      else if s1.phase = Phase.Waiting || s1.phase = Phase.Escalated then ({ s1 with pending := false }, r.fx)
      else (s1, r.fx)

-- Theorem statements.

/-- (1) Active, some KR open, no open dependency: the step leaves a future wake.
    Sleeping is EXCLUDED on purpose: it is the deliberate quiet state the owner asked for (no KR is open there),
    so a Sleeping state has no pending wake by design (see sleeping_has_no_scheduled_wake). -/
theorem no_silent_idle_when_unblocked (p : Params) (s : State) (e : Event)
    (hA : s.phase = Phase.Active) (hD : s.deps = []) :
    let r := step p s e
    r.1.phase = Phase.Active → hasOpen r.1 = true → (r.1.pending = true ∨ hasFuture r.2 = true) := by
  -- PENDING PROOF: no_silent_idle_when_unblocked -- unfold step; the liveness branch adds ScheduleSelfWake whenever Active, not pending, no future effect
  sorry -- PENDING PROOF

/-- (2) Role lane: every KR done (at least one): retire. (A Retired input already is Retired.) -/
theorem auto_retire_when_all_krs_done (p : Params) (s : State) (e : Event)
    (hL : s.role = Role.lane) (hr : s.phase ≠ Phase.Retired) (hi : s.phase ≠ Phase.Sleeping)
    (h : allDone (core p s e).s = true) :
    (step p s e).1.phase = Phase.Retired ∧ (step p s e).2 = [Effect.Retire] := by
  -- PENDING PROOF: auto_retire_when_all_krs_done -- settle keeps krs, so allDone holds and step takes the retire branch
  sorry -- PENDING PROOF

def selfWakes (fx : List Effect) : Nat := (fx.filter (fun e => e = Effect.Wake Channel.SelfScheduled)).length

/-- (3) A step emits a SelfScheduled wake only if budgetUsed < budget, and then budgetUsed grows by one;
    only WindowRolled lowers it. -/
theorem bounded_self_wake_budget (p : Params) (s : State) (e : Event)
    (h : s.budgetUsed ≤ p.selfWakeBudget) :
    (step p s e).1.budgetUsed ≤ p.selfWakeBudget ∧
    (selfWakes (step p s e).2 = 1 → s.budgetUsed < p.selfWakeBudget) := by
  -- PENDING PROOF: bounded_self_wake_budget -- case on e; only SelfWakeFired increments, guarded by the budget test
  sorry -- PENDING PROOF

/-- (4) The strike that reaches the limit escalates once; an Escalated state emits no self wake
    for SelfWakeFired or ProgressObserved. -/
theorem escalation_terminates_stall_loop (p : Params) (s : State)
    (hA : s.phase = Phase.Active) (hS : s.strikes + 1 ≥ p.strikeLimit) (hK : noOpen s = false) :
    (step p s (Event.ProgressObserved false)).1.phase = Phase.Escalated ∧
    (step p s (Event.ProgressObserved false)).2 = [Effect.Escalate] ∧
    (∀ s', s'.phase = Phase.Escalated → s'.krs = s.krs →
      (step p s' Event.SelfWakeFired).2 = [Effect.NoOp] ∧
      (step p s' (Event.ProgressObserved false)).2 = [Effect.NoOp]) := by
  -- PENDING PROOF: escalation_terminates_stall_loop -- unfold step/coreAwake; the non-Active branch returns NoOp
  sorry -- PENDING PROOF

/-- (5) Resolving the last open dependency of a Waiting initiative activates it with a Targeted wake. -/
theorem dep_event_unblocks_automatically (p : Params) (s : State) (d : Nat)
    (hW : s.phase = Phase.Waiting) (hD : s.deps = [d]) (hK : noOpen s = false) :
    (step p s (Event.DepResolved d)).1.phase = Phase.Active ∧
    Effect.Wake Channel.Targeted ∈ (step p s (Event.DepResolved d)).2 := by
  -- PENDING PROOF: dep_event_unblocks_automatically -- deps becomes [], settle gives Active, effects start with the Targeted wake
  sorry -- PENDING PROOF

/-- (6) Role repo, at least one KR, none open: Sleeping with the Sleep effect, never Retired. -/
theorem repo_sleeps_when_all_done_or_blocked (p : Params) (s : State) (e : Event)
    (hR : s.role = Role.repo) (hr : s.phase ≠ Phase.Retired) (hi : s.phase ≠ Phase.Sleeping)
    (h : noOpen (core p s e).s = true) :
    (step p s e).1.phase = Phase.Sleeping ∧ (step p s e).2 = [Effect.Sleep] ∧
    (step p s e).1.phase ≠ Phase.Retired := by
  -- PENDING PROOF: repo_sleeps_when_all_done_or_blocked -- the lane test fails for repo, so step takes the sleep branch
  sorry -- PENDING PROOF

/-- (7) In Sleeping the state has no pending wake and no step from Sleeping that stays asleep produces a self wake
    (zero timer: no scheduled wake exists while Sleeping). -/
theorem sleeping_has_no_scheduled_wake (p : Params) (s : State) (e : Event)
    (hS : s.phase = Phase.Sleeping) (hP : s.pending = false) :
    ((step p s e).1.phase = Phase.Sleeping →
      (step p s e).1.pending = false ∧ selfWakes (step p s e).2 = 0 ∧
      Effect.ScheduleSelfWake ∉ (step p s e).2) := by
  -- PENDING PROOF: sleeping_has_no_scheduled_wake -- inert events return NoOp, the sleep branch sets pending false
  sorry -- PENDING PROOF

end FleetKitFsm.InitiativeFsm
