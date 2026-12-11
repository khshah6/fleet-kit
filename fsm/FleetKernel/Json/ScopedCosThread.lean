import Lean.Data.Json
import FleetCommandFsm.ScopedCosThread
import FleetKernel.Machine

/-! Adapter for ScopedCosThread. Shapes follow fsm/FleetCommandFsm/vectors/ScopedCosThread.json:
state {drafts:[{entity,id,launched,rev}]}, action {kind,id,entity?}, effect {effect,id?,entity?,reason?}.
Choices: the effect tag member is named "effect" (as in the vectors), not "kind"; refusal reasons are the
exact enum strings. Every member is required (a missing member is a decode error); unknown tags and
unknown fields are decode errors. Not compiled in this sandbox (no Lean toolchain).
Calls least sure of: Json.getBool?, Json.mkObj, Json.bool, List.mapM, Json.getNat?. -/

namespace FleetKernel.Json.ScopedCosThread

open Lean
open FleetCommandFsm.ScopedCosThread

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

def encodeRefusal : Refusal → String
  | .duplicateDraft => "duplicateDraft"
  | .unknownDraft => "unknownDraft"
  | .alreadyLaunched => "alreadyLaunched"
  | .threadBound => "threadBound"

def decodeDraft (j : Json) : Except String Draft := do
  onlyKeys j ["entity", "id", "launched", "rev"]
  return { id := ← natField j "id", entity := ← natField j "entity",
           rev := ← natField j "rev", launched := ← boolField j "launched" }

def encodeDraft (d : Draft) : Json :=
  Json.mkObj [("entity", Json.num d.entity), ("id", Json.num d.id),
              ("launched", Json.bool d.launched), ("rev", Json.num d.rev)]

def decodeState (j : Json) : Except String State := do
  onlyKeys j ["drafts"]
  let ds ← decodeList (← field j "drafts") decodeDraft
  return { drafts := ds }

def encodeState (s : State) : Json :=
  Json.mkObj [("drafts", Json.arr (s.drafts.map encodeDraft).toArray)]

def decodeAction (j : Json) : Except String Action := do
  let kind ← strField j "kind"
  if kind == "openDraft" then
    onlyKeys j ["kind", "id", "entity"]
    return .openDraft (← natField j "id") (← natField j "entity")
  else if kind == "editDraft" then
    onlyKeys j ["kind", "id"]
    return .editDraft (← natField j "id")
  else if kind == "ownerApprove" then
    onlyKeys j ["kind", "id"]
    return .ownerApprove (← natField j "id")
  else if kind == "retarget" then
    onlyKeys j ["kind", "id", "entity"]
    return .retarget (← natField j "id") (← natField j "entity")
  else throw s!"unknown action kind {kind}"

def encodeEffect (e : Effect) : Json :=
  match e with
  | .opened i n => Json.mkObj [("effect", Json.str "opened"), ("entity", Json.num n), ("id", Json.num i)]
  | .edited i => Json.mkObj [("effect", Json.str "edited"), ("id", Json.num i)]
  | .launched i => Json.mkObj [("effect", Json.str "launched"), ("id", Json.num i)]
  | .refused r => Json.mkObj [("effect", Json.str "refused"), ("reason", Json.str (encodeRefusal r))]

def machine : FleetKernel.Machine where
  name := "ScopedCosThread"
  step := fun sj aj => do
    let s ← decodeState sj
    let a ← decodeAction aj
    let (s', es) := FleetCommandFsm.ScopedCosThread.step s a
    return (encodeState s', (es.map encodeEffect).toArray)

end FleetKernel.Json.ScopedCosThread
