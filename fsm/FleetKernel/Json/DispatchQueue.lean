import Lean.Data.Json
import FleetCommandFsm.DispatchQueue
import FleetKernel.Machine

/-! Reference adapter for DispatchQueue. Shapes follow fsm/FleetCommandFsm/vectors/DispatchQueue.json:
state {queue:[{cid,prio,target}],seen:[cid]}, action {kind,cid,prio,target}, effect {kind,cid}.
Unknown tags and unknown fields are decode errors. Not compiled in this sandbox. -/

namespace FleetKernel.Json.DispatchQueue

open Lean
open FleetCommandFsm.DispatchQueue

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

def decodeTarget (s : String) : Except String Target :=
  if s == "acme/web-app" then .ok .webApp
  else if s == "acme/api-core" then .ok .apiCore
  else if s == "acme/data-pipe" then .ok .dataPipe
  else .error s!"unknown target {s}"

def encodeTarget : Target → String
  | .webApp => "acme/web-app"
  | .apiCore => "acme/api-core"
  | .dataPipe => "acme/data-pipe"

def decodeItem (j : Json) : Except String Item := do
  onlyKeys j ["cid", "prio", "target"]
  let t ← decodeTarget (← strField j "target")
  return { cid := ← natField j "cid", prio := ← natField j "prio", target := t }

def encodeItem (i : Item) : Json :=
  Json.mkObj [("cid", Json.num i.cid), ("prio", Json.num i.prio),
              ("target", Json.str (encodeTarget i.target))]

def decodeList (j : Json) (f : Json → Except String α) : Except String (List α) :=
  match j with
  | Json.arr xs => xs.toList.mapM f
  | _ => .error "expected an array"

def decodeState (j : Json) : Except String State := do
  onlyKeys j ["queue", "seen"]
  let q ← decodeList (← field j "queue") decodeItem
  let s ← decodeList (← field j "seen") (fun x =>
    match x.getNat? with
    | .ok n => .ok n
    | .error _ => .error "seen entry is not a natural number")
  return { queue := q, seen := s }

def encodeState (s : State) : Json :=
  Json.mkObj [("queue", Json.arr (s.queue.map encodeItem).toArray),
              ("seen", Json.arr (s.seen.map (fun n => Json.num n)).toArray)]

def decodeAction (j : Json) : Except String Action := do
  let kind ← strField j "kind"
  if kind == "dispatch" then
    onlyKeys j ["kind", "cid", "prio", "target"]
    let t ← decodeTarget (← strField j "target")
    return .dispatch (← natField j "cid") (← natField j "prio") t
  else if kind == "setPriority" then
    onlyKeys j ["kind", "cid", "prio"]
    return .setPriority (← natField j "cid") (← natField j "prio")
  else if kind == "cancel" then
    onlyKeys j ["kind", "cid"]
    return .cancel (← natField j "cid")
  else throw s!"unknown action kind {kind}"

def encodeEffect (e : Effect) : Json :=
  let (k, c) := match e with
    | .accepted c => ("accepted", c)
    | .duplicate c => ("duplicate", c)
    | .reprioritized c => ("reprioritized", c)
    | .cancelled c => ("cancelled", c)
    | .notFound c => ("notFound", c)
  Json.mkObj [("kind", Json.str k), ("cid", Json.num c)]

def machine : FleetKernel.Machine where
  name := "DispatchQueue"
  step := fun sj aj => do
    let s ← decodeState sj
    let a ← decodeAction aj
    let (s', es) := FleetCommandFsm.DispatchQueue.step s a
    return (encodeState s', (es.map encodeEffect).toArray)

end FleetKernel.Json.DispatchQueue
