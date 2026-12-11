import Lean.Data.Json
import FleetKitFsm.InitiativeFsm
import FleetKernel.Machine

/-! Adapter for InitiativeFsm (the FleetKit machine). Shapes follow fsm/FleetKitFsm/vectors/InitiativeFsm.json:
state {role,krs:{name:status},deps:[name],phase,strikes,budget_used,pending} (all members required),
action {kind} | {kind,k} | {kind,d} | {kind,progress}, effect {kind} | {kind,channel} | {kind,reason} | sleep.
Names: the machine keys KRs and dependencies by Nat, the wire uses strings "k<n>" / "d<n>"; the adapter strips the
one-letter prefix and parses the number, and encodes back with the same prefix. The object `krs` is rebuilt from the
list (JSON object keys are sorted by the encoder).
Params: the kernel call carries no params, so the adapter uses the Lean default constant `defaultParams`;
the vectors have no `params` member, so none is decoded.
Unknown tags and unknown fields are decode errors. GLUE only: policy stays in `step` of the machine.
Not compiled in this sandbox (no Lean toolchain); verified only by python static tests. Calls I am least sure of:
Json.getObjVal?, Json.getNat?, Json.getBool?, kvs.fold (RBNode), String.toNat?, String.drop, Array.toList,
List.mapM in Except, `for` in Except, Json.mkObj with a computed list. -/

namespace FleetKernel.Json.InitiativeFsm

open Lean
open FleetKitFsm.InitiativeFsm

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

-- A name is one prefix letter ("k" or "d") followed by a decimal number.
def decodeName (pre : String) (s : String) : Except String Nat :=
  if s.startsWith pre then
    match (s.drop pre.length).toNat? with
    | some n => .ok n
    | none => .error s!"bad name {s}"
  else .error s!"bad name {s}"

def encodeName (pre : String) (n : Nat) : String := pre ++ toString n

def nameField (j : Json) (key : String) (pre : String) : Except String Nat := do
  decodeName pre (← strField j key)

def decodeRole (s : String) : Except String Role :=
  if s == "repo" then .ok .repo
  else if s == "lane" then .ok .lane
  else .error s!"unknown role {s}"

def encodeRole : Role → String
  | .repo => "repo"
  | .lane => "lane"

def decodeKrStatus (s : String) : Except String KrStatus :=
  if s == "open" then .ok .open
  else if s == "done" then .ok .done
  else if s == "blocked_human" then .ok .blockedHuman
  else .error s!"unknown kr status {s}"

def encodeKrStatus : KrStatus → String
  | .open => "open"
  | .done => "done"
  | .blockedHuman => "blocked_human"

def decodePhase (s : String) : Except String Phase :=
  if s == "Active" then .ok .Active
  else if s == "Waiting" then .ok .Waiting
  else if s == "Escalated" then .ok .Escalated
  else if s == "Sleeping" then .ok .Sleeping
  else if s == "Retired" then .ok .Retired
  else .error s!"unknown phase {s}"

def encodePhase : Phase → String
  | .Active => "Active"
  | .Waiting => "Waiting"
  | .Escalated => "Escalated"
  | .Sleeping => "Sleeping"
  | .Retired => "Retired"

def encodeChannel : Channel → String
  | .Targeted => "Targeted"
  | .SelfScheduled => "SelfScheduled"
  | .Progress => "Progress"

def decodeKr (kv : String × Json) : Except String (Nat × KrStatus) := do
  let n ← decodeName "k" kv.1
  match kv.2.getStr? with
  | .ok s => return (n, ← decodeKrStatus s)
  | .error _ => throw s!"kr {kv.1} status is not a string"

def decodeDep (x : Json) : Except String Nat :=
  match x.getStr? with
  | .ok s => decodeName "d" s
  | .error _ => .error "dependency is not a string"

def decodeState (j : Json) : Except String State := do
  onlyKeys j ["role", "krs", "deps", "phase", "strikes", "budget_used", "pending"]
  let role ← decodeRole (← strField j "role")
  let phase ← decodePhase (← strField j "phase")
  let krs ← (← objFields (← field j "krs")).mapM decodeKr
  let deps ← decodeList (← field j "deps") decodeDep
  return { role := role, krs := krs, deps := deps, phase := phase,
           strikes := ← natField j "strikes", budgetUsed := ← natField j "budget_used",
           pending := ← boolField j "pending" }

def encodeState (s : State) : Json :=
  Json.mkObj [("role", Json.str (encodeRole s.role)),
              ("krs", Json.mkObj (s.krs.map (fun p => (encodeName "k" p.1, Json.str (encodeKrStatus p.2))))),
              ("deps", Json.arr (s.deps.map (fun d => Json.str (encodeName "d" d))).toArray),
              ("phase", Json.str (encodePhase s.phase)), ("strikes", Json.num s.strikes),
              ("budget_used", Json.num s.budgetUsed), ("pending", Json.bool s.pending)]

def decodeAction (j : Json) : Except String Event := do
  let kind ← strField j "kind"
  if kind == "KrDone" then
    onlyKeys j ["kind", "k"]
    return .KrDone (← nameField j "k" "k")
  else if kind == "KrReopened" then
    onlyKeys j ["kind", "k"]
    return .KrReopened (← nameField j "k" "k")
  else if kind == "KrBlocked" then
    onlyKeys j ["kind", "k"]
    return .KrBlocked (← nameField j "k" "k")
  else if kind == "KrUnblocked" then
    onlyKeys j ["kind", "k"]
    return .KrUnblocked (← nameField j "k" "k")
  else if kind == "KrAdded" then
    onlyKeys j ["kind", "k"]
    return .KrAdded (← nameField j "k" "k")
  else if kind == "DepAdded" then
    onlyKeys j ["kind", "d"]
    return .DepAdded (← nameField j "d" "d")
  else if kind == "DepResolved" then
    onlyKeys j ["kind", "d"]
    return .DepResolved (← nameField j "d" "d")
  else if kind == "ProgressObserved" then
    onlyKeys j ["kind", "progress"]
    return .ProgressObserved (← boolField j "progress")
  else
    onlyKeys j ["kind"]
    if kind == "SelfWakeFired" then return .SelfWakeFired
    else if kind == "WindowRolled" then return .WindowRolled
    else if kind == "PersonReplied" then return .PersonReplied
    else throw s!"unknown action kind {kind}"

def bare (k : String) : Json :=
  Json.mkObj [("kind", Json.str k)]

def encodeEffect : Effect → Json
  | .Wake c => Json.mkObj [("kind", Json.str "wake"), ("channel", Json.str (encodeChannel c))]
  | .ScheduleSelfWake => bare "schedule_self_wake"
  | .Escalate => Json.mkObj [("kind", Json.str "escalate"), ("reason", Json.str "stalled")]
  | .Retire => bare "retire"
  | .Sleep => Json.mkObj [("kind", Json.str "sleep"), ("until", Json.null), ("timer_seconds", Json.num 0)]
  | .NoOp => bare "noop"

def machine : FleetKernel.Machine where
  name := "InitiativeFsm"
  step := fun sj aj => do
    let s ← decodeState sj
    let a ← decodeAction aj
    let (s', es) := FleetKitFsm.InitiativeFsm.step defaultParams s a
    return (encodeState s', (es.map encodeEffect).toArray)

end FleetKernel.Json.InitiativeFsm
