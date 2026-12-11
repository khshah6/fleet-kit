import Lean.Data.Json
import FleetCommandFsm.CompletedLedger
import FleetKernel.Machine

/-! Adapter for CompletedLedger (glue only; policy stays in FleetCommandFsm.CompletedLedger.step).
Shapes follow fsm/FleetCommandFsm/vectors/CompletedLedger.json:
state {ledger:[{at,id,repo}],live:[id]}; Lean `tick` is JSON "at"; repo is "acme/web-app" | "acme/api-core" | "acme/data-pipe";
action {kind:"land",id,repo,at} | {kind:"start",id} | {kind:"cancel",id} | {kind:"cancelAll"} | {kind:"strip",now,window};
effect {kind: appended|duplicate|started|startRefused|cancelled|cancelRefused, id} | {kind:"drained",ids} | {kind:"strip",ids}.
Every member is required; unknown tags and unknown fields are decode errors. No partial functions are used.
NOT compiled: Lean was never run. Calls least sure of (from memory of the pinned toolchain):
Json.getObjVal?, Json.getNat?, Json.getStr?, Json.mkObj, Json.num coercion from Nat, Array.toList, List.mapM in Except,
RBNode.fold on Json.obj, `for ... in` inside Except. -/

namespace FleetKernel.Json.CompletedLedger

open Lean
open FleetCommandFsm.CompletedLedger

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

def decodeRepo (s : String) : Except String Repo :=
  if s == "acme/web-app" then .ok .webApp
  else if s == "acme/api-core" then .ok .apiCore
  else if s == "acme/data-pipe" then .ok .dataPipe
  else .error s!"unknown repo {s}"

def encodeRepo : Repo → String
  | .webApp => "acme/web-app"
  | .apiCore => "acme/api-core"
  | .dataPipe => "acme/data-pipe"

def decodeList (j : Json) (f : Json → Except String α) : Except String (List α) :=
  match j with
  | Json.arr xs => xs.toList.mapM f
  | _ => .error "expected an array"

def decodeNat (x : Json) : Except String Nat :=
  match x.getNat? with
  | .ok n => .ok n
  | .error _ => .error "entry is not a natural number"

def decodeEntry (j : Json) : Except String Entry := do
  onlyKeys j ["at", "id", "repo"]
  let r ← decodeRepo (← strField j "repo")
  return { id := ← natField j "id", repo := r, tick := ← natField j "at" }

def encodeEntry (e : Entry) : Json :=
  Json.mkObj [("at", Json.num e.tick), ("id", Json.num e.id), ("repo", Json.str (encodeRepo e.repo))]

def decodeState (j : Json) : Except String State := do
  onlyKeys j ["ledger", "live"]
  let l ← decodeList (← field j "ledger") decodeEntry
  let v ← decodeList (← field j "live") decodeNat
  return { ledger := l, live := v }

def encodeState (s : State) : Json :=
  Json.mkObj [("ledger", Json.arr (s.ledger.map encodeEntry).toArray),
              ("live", Json.arr (s.live.map (fun n => Json.num n)).toArray)]

def decodeAction (j : Json) : Except String Action := do
  let kind ← strField j "kind"
  if kind == "land" then
    onlyKeys j ["kind", "id", "repo", "at"]
    let r ← decodeRepo (← strField j "repo")
    return .land (← natField j "id") r (← natField j "at")
  else if kind == "start" then
    onlyKeys j ["kind", "id"]
    return .start (← natField j "id")
  else if kind == "cancel" then
    onlyKeys j ["kind", "id"]
    return .cancel (← natField j "id")
  else if kind == "cancelAll" then
    onlyKeys j ["kind"]
    return .cancelAll
  else if kind == "strip" then
    onlyKeys j ["kind", "now", "window"]
    return .strip (← natField j "now") (← natField j "window")
  else throw s!"unknown action kind {kind}"

def idEffect (k : String) (i : Nat) : Json :=
  Json.mkObj [("id", Json.num i), ("kind", Json.str k)]

def idsEffect (k : String) (ids : List Nat) : Json :=
  Json.mkObj [("ids", Json.arr (ids.map (fun n => Json.num n)).toArray), ("kind", Json.str k)]

def encodeEffect : Effect → Json
  | .appended i => idEffect "appended" i
  | .duplicate i => idEffect "duplicate" i
  | .started i => idEffect "started" i
  | .startRefused i => idEffect "startRefused" i
  | .cancelled i => idEffect "cancelled" i
  | .cancelRefused i => idEffect "cancelRefused" i
  | .drained ids => idsEffect "drained" ids
  | .strip ids => idsEffect "strip" ids

def machine : FleetKernel.Machine where
  name := "CompletedLedger"
  step := fun sj aj => do
    let s ← decodeState sj
    let a ← decodeAction aj
    let r := FleetCommandFsm.CompletedLedger.step s a
    return (encodeState r.state, (r.effects.map encodeEffect).toArray)

end FleetKernel.Json.CompletedLedger
