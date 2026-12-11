import Lean.Data.Json
import FleetCommandFsm.InitiativeProgress
import FleetKernel.Machine

/-! Adapter for InitiativeProgress. Shapes follow fsm/FleetCommandFsm/vectors/InitiativeProgress.json:
state {blocked,filled,verified} (all members required), action {kind} (bare tag), effect {kind}.
Unknown tags and unknown fields are decode errors. GLUE only: policy stays in `step` of the machine.
Not compiled in this sandbox (no Lean toolchain). Calls I am least sure of: Json.getObjVal?,
Json.getNat?, Json.getBool?, kvs.fold (RBNode), `for` in Except. -/

namespace FleetKernel.Json.InitiativeProgress

open Lean
open FleetCommandFsm.InitiativeProgress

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

def decodeState (j : Json) : Except String State := do
  onlyKeys j ["blocked", "filled", "verified"]
  return { filled := ← natField j "filled", verified := ← natField j "verified",
           blocked := ← boolField j "blocked" }

def encodeState (s : State) : Json :=
  Json.mkObj [("blocked", Json.bool s.blocked), ("filled", Json.num s.filled),
              ("verified", Json.num s.verified)]

def decodeAction (j : Json) : Except String Action := do
  let kind ← strField j "kind"
  onlyKeys j ["kind"]
  if kind == "verify" then return .verify
  else if kind == "advance" then return .advance
  else if kind == "retract" then return .retract
  else if kind == "block" then return .block
  else if kind == "unblock" then return .unblock
  else throw s!"unknown action kind {kind}"

def bare (k : String) : Json :=
  Json.mkObj [("kind", Json.str k)]

def encodeEffect : Effect → Json
  | .factVerified => bare "factVerified"
  | .factCapped => bare "factCapped"
  | .advanced => bare "advanced"
  | .refusedUnverified => bare "refusedUnverified"
  | .retracted => bare "retracted"
  | .refusedNoFact => bare "refusedNoFact"
  | .blockedShown => bare "blockedShown"
  | .unblocked => bare "unblocked"
  | .refusedNotBlocked => bare "refusedNotBlocked"

def machine : FleetKernel.Machine where
  name := "InitiativeProgress"
  step := fun sj aj => do
    let s ← decodeState sj
    let a ← decodeAction aj
    let (s', es) := FleetCommandFsm.InitiativeProgress.step s a
    return (encodeState s', (es.map encodeEffect).toArray)

end FleetKernel.Json.InitiativeProgress
