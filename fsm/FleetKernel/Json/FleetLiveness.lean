import Lean.Data.Json
import FleetCommandFsm.FleetLiveness
import FleetKernel.Machine

/-! Adapter for FleetLiveness (glue only: decode, call the machine's own `step`, encode).
The JSON shapes, enum spellings and tags are those of fsm/FleetCommandFsm/vectors/FleetLiveness.json
(owner is a JSON boolean). Every member is required; unknown tags and fields are decode errors.
NOT VERIFIED: Lean never run, no compile. Calls least sure of: Json.getObjVal?, Json.getNat?,
Json.getBool?, Json.mkObj, Json.num coercion from Nat, `for (k, _) in fs` in Except,
RBNode.fold on Json.obj, Array.toList / List.mapM. -/

namespace FleetKernel.Json.FleetLiveness

open Lean
open FleetCommandFsm.FleetLiveness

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

def decodeBeat (s : String) : Except String Beat :=
  if s == "fresh" then .ok .fresh
  else if s == "stale" then .ok .stale
  else if s == "gone" then .ok .gone
  else .error s!"unknown beat {s}"

def encodeBeat : Beat → String
  | .fresh => "fresh"
  | .stale => "stale"
  | .gone => "gone"

def decodeAct (s : String) : Except String Act :=
  if s == "busy" then .ok .busy
  else if s == "idle" then .ok .idle
  else if s == "blocked" then .ok .blocked
  else .error s!"unknown act {s}"

def encodeAct : Act → String
  | .busy => "busy"
  | .idle => "idle"
  | .blocked => "blocked"

def decodeSev (s : String) : Except String Sev :=
  if s == "ok" then .ok .ok
  else if s == "silent" then .ok .silent
  else if s == "dead" then .ok .dead
  else .error s!"unknown severity {s}"

def encodeSev : Sev → String
  | .ok => "ok"
  | .silent => "silent"
  | .dead => "dead"

def decodeRow (j : Json) : Except String Row := do
  onlyKeys j ["id", "beat", "act", "owner"]
  let b ← decodeBeat (← strField j "beat")
  let a ← decodeAct (← strField j "act")
  return { id := ← natField j "id", beat := b, act := a, owner := ← boolField j "owner" }

def encodeRow (r : Row) : Json :=
  Json.mkObj [("id", Json.num r.id), ("beat", Json.str (encodeBeat r.beat)),
              ("act", Json.str (encodeAct r.act)), ("owner", Json.bool r.owner)]

def decodeList {α : Type} (j : Json) (f : Json → Except String α) : Except String (List α) :=
  match j with
  | Json.arr xs => xs.toList.mapM f
  | _ => .error "expected an array"

def decodeState (j : Json) : Except String State := do
  onlyKeys j ["rows", "pill"]
  let rs ← decodeList (← field j "rows") decodeRow
  let p ← decodeSev (← strField j "pill")
  return { rows := rs, pill := p }

def encodeState (s : State) : Json :=
  Json.mkObj [("rows", Json.arr (s.rows.map encodeRow).toArray),
              ("pill", Json.str (encodeSev s.pill))]

def decodeAction (j : Json) : Except String Action := do
  let kind ← strField j "kind"
  if kind == "report" then
    onlyKeys j ["kind", "id", "beat", "act"]
    let b ← decodeBeat (← strField j "beat")
    let a ← decodeAct (← strField j "act")
    return .report (← natField j "id") b a
  else if kind == "setOwner" then
    onlyKeys j ["kind", "id", "owner"]
    return .setOwner (← natField j "id") (← boolField j "owner")
  else if kind == "remove" then
    onlyKeys j ["kind", "id"]
    return .remove (← natField j "id")
  else if kind == "rollup" then
    onlyKeys j ["kind"]
    return .rollup
  else throw s!"unknown action kind {kind}"

def encodeEffect (e : Effect) : Json :=
  match e with
  | .verdict i s => Json.mkObj [("kind", Json.str "verdict"), ("id", Json.num i), ("sev", Json.str (encodeSev s))]
  | .removed i => Json.mkObj [("kind", Json.str "removed"), ("id", Json.num i)]
  | .notFound i => Json.mkObj [("kind", Json.str "notFound"), ("id", Json.num i)]
  | .pill s => Json.mkObj [("kind", Json.str "pill"), ("sev", Json.str (encodeSev s))]

def machine : FleetKernel.Machine where
  name := "FleetLiveness"
  step := fun sj aj => do
    let s ← decodeState sj
    let a ← decodeAction aj
    let (s', es) := FleetCommandFsm.FleetLiveness.step s a
    return (encodeState s', (es.map encodeEffect).toArray)

end FleetKernel.Json.FleetLiveness
