import Lean.Data.Json
import FleetCommandFsm.InitiativeLifecycle
import FleetKernel.Machine

/-! Adapter for InitiativeLifecycle. Shapes follow fsm/FleetCommandFsm/vectors/InitiativeLifecycle.json:
state {status,rev,note,drafts:[{id,approved}],queue,held,workers,ledger} (all members required),
action {kind,...} (id | etag,note | word), effect {kind} or {kind,n}.
Unknown tags and unknown fields are decode errors. GLUE only: policy stays in `step` of the machine.
Not compiled in this sandbox (no Lean toolchain). Calls I am least sure of: Json.getObjVal?,
Json.getNat?, Json.getBool?, kvs.fold (RBNode), Array.toList, List.mapM in Except, `for` in Except. -/

namespace FleetKernel.Json.InitiativeLifecycle

open Lean
open FleetCommandFsm.InitiativeLifecycle

def objFields (j : Json) : Except String (List (String × Json)) :=
  match j with
  | Json.obj kvs => .ok (kvs.fold (fun acc k v => acc ++ [(k, v)]) [])
  | _ => .error "expected an object"

def onlyKeys (j : Json) (allowed : List String) : Except String Unit := do
  let fs ← objFields j
  for (k, _) in fs do
    if !(allowed.contains k) then throw s!"unknown field {k}"
  return ()

def field (j : Json) (k : String) : Except String Json :=
  match j.getObjVal? k with
  | .ok v => .ok v
  | .error _ => .error s!"missing field {k}"

def natField (j : Json) (k : String) : Except String Nat := do
  match (← field j k).getNat? with
  | .ok n => return n
  | .error _ => throw s!"field {k} is not a natural number"

def strField (j : Json) (k : String) : Except String String := do
  match (← field j k).getStr? with
  | .ok s => return s
  | .error _ => throw s!"field {k} is not a string"

def boolField (j : Json) (k : String) : Except String Bool := do
  match (← field j k).getBool? with
  | .ok b => return b
  | .error _ => throw s!"field {k} is not a boolean"

def decodeList (j : Json) (f : Json → Except String α) : Except String (List α) :=
  match j with
  | Json.arr xs => xs.toList.mapM f
  | _ => .error "expected an array"

def decodeNat (x : Json) : Except String Nat :=
  match x.getNat? with
  | .ok n => .ok n
  | .error _ => .error "entry is not a natural number"

def natListField (j : Json) (k : String) : Except String (List Nat) := do
  decodeList (← field j k) decodeNat

def encodeNats (xs : List Nat) : Json :=
  Json.arr (xs.map (fun n => Json.num n)).toArray

-- Status is the exact lowercase string of the vectors.
def decodeStatus (s : String) : Except String Status :=
  if s == "draft" then .ok .draft
  else if s == "discovery" then .ok .discovery
  else if s == "ready" then .ok .ready
  else if s == "active" then .ok .active
  else if s == "paused" then .ok .paused
  else if s == "done" then .ok .done
  else if s == "cancelled" then .ok .cancelled
  else .error s!"unknown status {s}"

def encodeStatus : Status → String
  | .draft => "draft"
  | .discovery => "discovery"
  | .ready => "ready"
  | .active => "active"
  | .paused => "paused"
  | .done => "done"
  | .cancelled => "cancelled"

def decodeDraft (j : Json) : Except String Draft := do
  onlyKeys j ["id", "approved"]
  return { id := ← natField j "id", approved := ← boolField j "approved" }

def encodeDraft (d : Draft) : Json :=
  Json.mkObj [("approved", Json.bool d.approved), ("id", Json.num d.id)]

def decodeState (j : Json) : Except String State := do
  onlyKeys j ["status", "rev", "note", "drafts", "queue", "held", "workers", "ledger"]
  let st ← decodeStatus (← strField j "status")
  let ds ← decodeList (← field j "drafts") decodeDraft
  return { status := st, rev := ← natField j "rev", note := ← natField j "note", drafts := ds,
           queue := ← natListField j "queue", held := ← natListField j "held",
           workers := ← natListField j "workers", ledger := ← natListField j "ledger" }

def encodeState (s : State) : Json :=
  Json.mkObj [("status", Json.str (encodeStatus s.status)), ("rev", Json.num s.rev),
              ("note", Json.num s.note), ("drafts", Json.arr (s.drafts.map encodeDraft).toArray),
              ("queue", encodeNats s.queue), ("held", encodeNats s.held),
              ("workers", encodeNats s.workers), ("ledger", encodeNats s.ledger)]

def decodeAction (j : Json) : Except String Action := do
  let kind ← strField j "kind"
  if kind == "addDraft" then
    onlyKeys j ["kind", "id"]
    return .addDraft (← natField j "id")
  else if kind == "approveDraft" then
    onlyKeys j ["kind", "id"]
    return .approveDraft (← natField j "id")
  else if kind == "enqueue" then
    onlyKeys j ["kind", "id"]
    return .enqueue (← natField j "id")
  else if kind == "complete" then
    onlyKeys j ["kind", "id"]
    return .complete (← natField j "id")
  else if kind == "edit" then
    onlyKeys j ["kind", "etag", "note"]
    return .edit (← natField j "etag") (← natField j "note")
  else if kind == "standingOrder" then
    onlyKeys j ["kind", "word"]
    return .standingOrder (← strField j "word")
  else
    onlyKeys j ["kind"]
    if kind == "startDiscovery" then return .startDiscovery
    else if kind == "finishDiscovery" then return .finishDiscovery
    else if kind == "markReady" then return .markReady
    else if kind == "activate" then return .activate
    else if kind == "dispatchNext" then return .dispatchNext
    else if kind == "pause" then return .pause
    else if kind == "resume" then return .resume
    else if kind == "finish" then return .finish
    else if kind == "cancel" then return .cancel
    else throw s!"unknown action kind {kind}"

def withN (k : String) (n : Nat) : Json :=
  Json.mkObj [("kind", Json.str k), ("n", Json.num n)]

def bare (k : String) : Json :=
  Json.mkObj [("kind", Json.str k)]

def encodeEffect : Effect → Json
  | .draftAdded n => withN "draftAdded" n
  | .draftApproved n => withN "draftApproved" n
  | .edited n => withN "edited" n
  | .conflict n => withN "conflict" n
  | .queued n => withN "queued" n
  | .dispatched n => withN "dispatched" n
  | .completed n => withN "completed" n
  | .drained n => withN "drained" n
  | .duplicate n => withN "duplicate" n
  | .unknown n => withN "unknown" n
  | .unapproved n => withN "unapproved" n
  | .discoveryStarted => bare "discoveryStarted"
  | .discoveryFinished => bare "discoveryFinished"
  | .readied => bare "readied"
  | .activated => bare "activated"
  | .halted => bare "halted"
  | .resumed => bare "resumed"
  | .closed => bare "closed"
  | .stopped => bare "stopped"
  | .readOnly => bare "readOnly"
  | .badStatus => bare "badStatus"
  | .notApproved => bare "notApproved"
  | .emptyQueue => bare "emptyQueue"
  | .notDrained => bare "notDrained"
  | .notAnOrder => bare "notAnOrder"

def machine : FleetKernel.Machine where
  name := "InitiativeLifecycle"
  step := fun sj aj => do
    let s ← decodeState sj
    let a ← decodeAction aj
    let (s', es) := FleetCommandFsm.InitiativeLifecycle.step s a
    return (encodeState s', (es.map encodeEffect).toArray)

end FleetKernel.Json.InitiativeLifecycle
