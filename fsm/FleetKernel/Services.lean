import Lean.Data.Json
import FleetKernel.Machine
import FleetKernel.Json.InitiativeFsm
import FleetKernel.Plan.FeatureDagPlan
import FleetKernel.Plan.WaveProgressGate
import FleetKernel.Plan.ScheduleScore

/-! The four owner-named RPC services: check_disjointness, plan_wave, schedule_next, wake_decision.
GLUE ONLY: each section decodes JSON, calls the named spec function, encodes the answer. No policy here.
Calls: check_disjointness -> FeatureDagPlan.findOverlappingParallel / checkParallelDisjoint;
plan_wave -> validateFeatureDagPlan, checkAcyclic, waveReady, decideNextWaveProgress;
schedule_next -> ScheduleScore.effectivePriority and itemLt; wake_decision -> InitiativeFsm.machine.step.
The JSON shapes are the author's choice (docs/plans/fleet-kernel-methods.md). NOT verified: Lean was never run
here (no toolchain). Calls I am least sure of: `Json.getObjVal?`/`getArr?` result types, `RBNode.fold` over
`Json.obj`, `Json.num` from Nat, and the `Except` do-notation with `for` in `decodeStrList`. -/

namespace FleetKernel.Services

open Lean
open LungSpec.FeatureDagPlan
open LungSpec.WaveProgressGate
open LungSpec.ScheduleScore

/-! ## Decoding helpers -/

def field (j : Json) (k : String) : Except String Json :=
  match j.getObjVal? k with
  | .ok v => .ok v
  | .error _ => .error s!"missing field {k}"

def optField (j : Json) (k : String) : Option Json :=
  match j.getObjVal? k with
  | .ok Json.null => none
  | .ok v => some v
  | .error _ => none

def strField (j : Json) (k : String) : Except String String := do
  match (← field j k).getStr? with
  | .ok s => return s
  | .error _ => throw s!"field {k} is not a string"

def natField (j : Json) (k : String) : Except String Nat := do
  match (← field j k).getNat? with
  | .ok n => return n
  | .error _ => throw s!"field {k} is not a natural number"

def boolField (j : Json) (k : String) : Except String Bool := do
  match (← field j k).getBool? with
  | .ok b => return b
  | .error _ => throw s!"field {k} is not a boolean"

def arrField (j : Json) (k : String) : Except String (List Json) := do
  match (← field j k).getArr? with
  | .ok a => return a.toList
  | .error _ => throw s!"field {k} is not an array"

def decodeStrList (xs : List Json) (what : String) : Except String (List String) :=
  xs.mapM fun x =>
    match x.getStr? with
    | .ok s => .ok s
    | .error _ => .error s!"{what} must hold strings"

/-- Optional typed fields: absent or null is `none`; a present value of the wrong type is a decode error. -/
def optStrField (j : Json) (k : String) : Except String (Option String) :=
  match optField j k with
  | none => .ok none
  | some v => match v.getStr? with
    | .ok s => .ok (some s)
    | .error _ => .error s!"field {k} is not a string"

def optNatField (j : Json) (k : String) : Except String (Option Nat) :=
  match optField j k with
  | none => .ok none
  | some v => match v.getNat? with
    | .ok n => .ok (some n)
    | .error _ => .error s!"field {k} is not a natural number"

def optBoolField (j : Json) (k : String) : Except String (Option Bool) :=
  match optField j k with
  | none => .ok none
  | some v => match v.getBool? with
    | .ok b => .ok (some b)
    | .error _ => .error s!"field {k} is not a boolean"

def strListField (j : Json) (k : String) : Except String (List String) := do
  decodeStrList (← arrField j k) k

/-! ## check_disjointness -/

def decodeRole (s : String) : Except String SliceRole :=
  match s with
  | "contract" => .ok .contract
  | "core" => .ok .core
  | "surface" => .ok .surface
  | "wiring" => .ok .wiring
  | _ => .error s!"unknown role {s}"

def decodePlanItem (j : Json) : Except String PlanItem := do
  return { slug := ← strField j "slug", deliverableId := ← strField j "deliverableId",
           role := ← decodeRole (← strField j "role"), files := ← strListField j "files",
           deps := ← strListField j "deps", priority := ← natField j "priority" }

def decodePlanItems (j : Json) : Except String (List PlanItem) := do
  (← arrField j "items").mapM decodePlanItem

def checkDisjointness (params : Json) : Except String Json := do
  let items ← decodePlanItems params
  let overlap : Json :=
    match findOverlappingParallel items with
    | some (a, b) => Json.mkObj [("a", Json.str a), ("b", Json.str b)]
    | none => Json.null
  return Json.mkObj [("disjoint", Json.bool (checkParallelDisjoint items)), ("overlap", overlap)]

/-! ## plan_wave -/

def decodeStatus (s : String) : Except String DeliverableStatus :=
  match s with
  | "open" => .ok .open
  | "inProgress" => .ok .inProgress
  | "landed" => .ok .landed
  | "waived" => .ok .waived
  | _ => .error s!"unknown status {s}"

def decodeDeliverable (j : Json) : Except String Deliverable := do
  let blocked := (← optBoolField j "externallyBlocked").getD false
  return { id := ← strField j "id", title := ← strField j "title",
           status := ← decodeStatus (← strField j "status"), impact := ← natField j "impact",
           externallyBlocked := blocked }

def decodeProgress (j : Json) : Except String WaveProgress := do
  return { krMoved := ← boolField j "krMoved", routeApiTouch := ← boolField j "routeApiTouch",
           plumbingOrDocsOnly := ← boolField j "plumbingOrDocsOnly" }

def decodeJudge (s : String) : Except String (Option WaveJudgeVerdict) :=
  match s with
  | "advancingKr" => .ok (some .advancingKr)
  | "wiringNeeded" => .ok (some .wiringNeeded)
  | "speculativeSpin" => .ok (some .speculativeSpin)
  | "missingExternalInput" => .ok (some .missingExternalInput)
  | _ => .error s!"unknown judge verdict {s}"

def encodeDecision : WaveDecision → String
  | .planNormal => "planNormal"
  | .planWiringOnly => "planWiringOnly"
  | .pauseAndAsk .speculativeSpin => "pauseAndAsk:speculativeSpin"
  | .pauseAndAsk .missingExternalInput => "pauseAndAsk:missingExternalInput"
  | .pauseAndAsk .judgeUnavailable => "pauseAndAsk:judgeUnavailable"

def encodeRefusal : PlanRefusal → String
  | .emptyInitiativeId => "emptyInitiativeId"
  | .selectableDeliverableIgnored => "selectableDeliverableIgnored"
  | .unknownDeliverable d => s!"unknownDeliverable {d}"
  | .nonOptimalDeliverable c b => s!"nonOptimalDeliverable {c} {b}"
  | .unexpectedItemsWhenIdle => "unexpectedItemsWhenIdle"
  | .emptyItemsForDeliverable d => s!"emptyItemsForDeliverable {d}"
  | .offTargetDeliverable s e a => s!"offTargetDeliverable {s} {e} {a}"
  | .duplicateSlug s => s!"duplicateSlug {s}"
  | .unknownDep s d => s!"unknownDep {s} {d}"
  | .selfDep s => s!"selfDep {s}"
  | .cyclicDag => "cyclicDag"
  | .overlappingParallelFiles a b => s!"overlappingParallelFiles {a} {b}"
  | .unclosedSurface s => s!"unclosedSurface {s}"

def planWave (params : Json) : Except String Json := do
  let items ← decodePlanItems params
  let landed ← strListField params "landed"
  let delivs ← match optField params "deliverables" with
    | some (Json.arr a) => a.toList.mapM decodeDeliverable
    | some _ => throw "deliverables must be an array"
    | none => pure []
  let iniId := (← optStrField params "initiativeId").getD "initiative"
  let target ← optStrField params "targetDeliverable"
  let plan : FeatureDagPlan := { initiativeId := iniId, targetDeliverable := target, items := items }
  let errors : List String :=
    match validateFeatureDagPlan delivs plan with
    | .ok _ => []
    | .error r => [encodeRefusal r]
  let ready : List String :=
    if checkAcyclic items then (waveReady items landed).map (·.slug) else []
  let decision : Json ← match optField params "history" with
    | none => pure Json.null
    | some (Json.arr h) => do
      let hist ← h.toList.mapM decodeProgress
      let after := (← optNatField params "review_after").getD 2
      let judge ← match ← optStrField params "judge" with
        | some s => decodeJudge s
        | none => pure none
      pure (Json.str (encodeDecision (decideNextWaveProgress after hist judge)))
    | some _ => throw "history must be an array"
  return Json.mkObj [("valid", Json.bool errors.isEmpty),
    ("errors", Json.arr (errors.map Json.str).toArray),
    ("ready", Json.arr (ready.map Json.str).toArray), ("decision", decision)]

/-! ## schedule_next -/

def decodeSchedItem (j : Json) : Except String SchedItem := do
  return { id := ← strField j "id", initiativeId := ← strField j "initiativeId",
           goalPriority := ← natField j "goalPriority",
           initiativePriority := ← natField j "initiativePriority",
           itemPriority := ← natField j "itemPriority" }

def decodeOpenCounts (j : Json) : Except String (List (String × Nat)) :=
  match optField j "open_in_initiative" with
  | none => .ok []
  | some (Json.obj kvs) =>
    kvs.fold (fun acc k v => do
      let l ← acc
      match v.getNat? with
      | .ok n => return l ++ [(k, n)]
      | .error _ => throw s!"open_in_initiative {k} is not a natural number") (.ok [])
  | some _ => .error "open_in_initiative must be an object"

def scheduleNext (params : Json) : Except String Json := do
  let items ← (← arrField params "items").mapM decodeSchedItem
  let opens ← decodeOpenCounts params
  -- decode check only: `order` is built by position, so a repeated id would be dropped
  if (items.map (·.id)).eraseDups.length != items.length then throw "duplicate item id"
  let openOf (it : SchedItem) : Nat := (opens.lookup it.initiativeId).getD 0
  let prio (it : SchedItem) : Nat := effectivePriority (openOf it) items it
  -- position of an item = number of items ahead of it by (priority, then the module's itemLt)
  let pos (it : SchedItem) : Nat :=
    (items.filter fun o => prio o < prio it || (prio o == prio it && itemLt o it)).length
  let order := (List.range items.length).filterMap fun r => (items.find? fun it => pos it == r).map (·.id)
  let prios := items.map fun it => Json.mkObj [("id", Json.str it.id), ("priority", Json.num (prio it))]
  return Json.mkObj [("order", Json.arr (order.map Json.str).toArray), ("priorities", Json.arr prios.toArray)]

/-! ## wake_decision -/

def wakeDecision (params : Json) : Except String Json := do
  let st ← field params "state"
  let ev ← field params "event"
  let (s, es) ← FleetKernel.Json.InitiativeFsm.machine.step st ev
  return Json.mkObj [("state", s), ("effects", Json.arr es)]

end FleetKernel.Services
