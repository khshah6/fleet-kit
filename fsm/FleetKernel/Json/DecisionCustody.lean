import Lean.Data.Json
import FleetCommandFsm.DecisionCustody
import FleetKernel.Machine

/-! Adapter for DecisionCustody. The JSON shapes are those of
fsm/FleetCommandFsm/vectors/DecisionCustody.json.
Choices: an empty slot is JSON null; a MISSING member is a decode error (never defaulted);
unknown tags and unknown fields are decode errors. Glue only: policy stays in the machine's `step`.
NOT VERIFIED: Lean never run here, no compile. Calls least sure of: Json.getObjVal?, Json.getNat?,
Json.getBool?, Json.mkObj, Json.num from a Nat, `for ... in` inside Except, Array.toList on mapM.
-/

namespace FleetKernel.Json.DecisionCustody

open Lean
open FleetCommandFsm.DecisionCustody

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

def decodeTier (s : String) : Except String Tier :=
  if s == "cos" then .ok .cos
  else if s == "caretaker" then .ok .caretaker
  else if s == "worker" then .ok .worker
  else .error s!"unknown tier {s}"

def encodeTier : Tier → String
  | .cos => "cos"
  | .caretaker => "caretaker"
  | .worker => "worker"

def decodeExc (j : Json) : Except String Exc := do
  onlyKeys j ["submitted", "topic", "ver"]
  return { topic := ← natField j "topic", ver := ← natField j "ver",
           submitted := ← boolField j "submitted" }

def encodeExc (e : Exc) : Json :=
  Json.mkObj [("submitted", Json.bool e.submitted), ("topic", Json.num e.topic),
              ("ver", Json.num e.ver)]

def decodeSlot (j : Json) : Except String (Option Exc) :=
  match j with
  | Json.null => .ok none
  | _ => do return some (← decodeExc j)

def encodeSlot : Option Exc → Json
  | none => Json.null
  | some e => encodeExc e

def decodeOrder (j : Json) : Except String Order := do
  onlyKeys j ["tier", "topic"]
  let t ← decodeTier (← strField j "tier")
  return { tier := t, topic := ← natField j "topic" }

def encodeOrder (o : Order) : Json :=
  Json.mkObj [("tier", Json.str (encodeTier o.tier)), ("topic", Json.num o.topic)]

def decodeList {α : Type} (j : Json) (f : Json → Except String α) : Except String (List α) :=
  match j with
  | Json.arr xs => xs.toList.mapM f
  | _ => .error "expected an array"

def decodeState (j : Json) : Except String State := do
  onlyKeys j ["caretaker", "cos", "orders", "worker"]
  let c ← decodeSlot (← field j "cos")
  let k ← decodeSlot (← field j "caretaker")
  let w ← decodeSlot (← field j "worker")
  let os ← decodeList (← field j "orders") decodeOrder
  return { cos := c, caretaker := k, worker := w, orders := os }

def encodeState (s : State) : Json :=
  Json.mkObj [("caretaker", encodeSlot s.caretaker), ("cos", encodeSlot s.cos),
              ("orders", Json.arr (s.orders.map encodeOrder).toArray),
              ("worker", encodeSlot s.worker)]

def decodeAction (j : Json) : Except String Action := do
  let kind ← strField j "kind"
  if kind == "raise" then
    onlyKeys j ["kind", "tier", "topic"]
    let t ← decodeTier (← strField j "tier")
    return .raise t (← natField j "topic")
  else if kind == "submit" then
    onlyKeys j ["kind", "tier", "ver"]
    let t ← decodeTier (← strField j "tier")
    return .submit t (← natField j "ver")
  else if kind == "preventRepeat" then
    onlyKeys j ["kind", "tier"]
    return .preventRepeat (← decodeTier (← strField j "tier"))
  else throw s!"unknown action kind {kind}"

def encodeEffect (e : Effect) : Json :=
  let (k, t) := match e with
    | .raised t => ("raised", t)
    | .suppressed t => ("suppressed", t)
    | .occupied t => ("occupied", t)
    | .submitted t => ("submitted", t)
    | .alreadySubmitted t => ("alreadySubmitted", t)
    | .stale t => ("stale", t)
    | .notFound t => ("notFound", t)
    | .notSubmitted t => ("notSubmitted", t)
    | .alreadyCodified t => ("alreadyCodified", t)
    | .codified t => ("codified", t)
  Json.mkObj [("kind", Json.str k), ("tier", Json.str (encodeTier t))]

def machine : FleetKernel.Machine where
  name := "DecisionCustody"
  step := fun sj aj => do
    let s ← decodeState sj
    let a ← decodeAction aj
    let (s', es) := FleetCommandFsm.DecisionCustody.step s a
    return (encodeState s', (es.map encodeEffect).toArray)

end FleetKernel.Json.DecisionCustody
