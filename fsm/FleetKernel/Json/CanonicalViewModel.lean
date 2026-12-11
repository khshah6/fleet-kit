import Lean.Data.Json
import FleetCommandFsm.CanonicalViewModel
import FleetKernel.Machine

/-! Adapter for CanonicalViewModel. The JSON shapes are those of fsm/FleetCommandFsm/vectors/CanonicalViewModel.json
(the single owner of the shape). GLUE only: policy stays in `step` of the machine.
Not compiled in this sandbox (no Lean toolchain). Calls I am least sure of: Json.getObjVal?,
Json.getNat?, kvs.fold (RBNode), Array.toList, List.mapM in Except, `for` in Except, Json.null match. -/

namespace FleetKernel.Json.CanonicalViewModel

open Lean
open FleetCommandFsm.CanonicalViewModel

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

def decodeList (j : Json) (f : Json → Except String α) : Except String (List α) :=
  match j with
  | Json.arr xs => xs.toList.mapM f
  | _ => .error "expected an array"

-- Repo is the exact string of the vectors.
def decodeRepo (s : String) : Except String Repo :=
  if s == "acme/web-app" then .ok .webApp
  else if s == "acme/api-core" then .ok .apiCore
  else if s == "acme/data-pipe" then .ok .dataPipe
  else .error s!"unknown repo {s}"

def encodeRepo : Repo → String
  | .webApp => "acme/web-app"
  | .apiCore => "acme/api-core"
  | .dataPipe => "acme/data-pipe"

def decodeStage (s : String) : Except String Stage :=
  if s == "queued" then .ok .queued
  else if s == "running" then .ok .running
  else if s == "blocked" then .ok .blocked
  else if s == "done" then .ok .done
  else .error s!"unknown stage {s}"

def encodeStage : Stage → String
  | .queued => "queued"
  | .running => "running"
  | .blocked => "blocked"
  | .done => "done"

def decodeView (s : String) : Except String View :=
  if s == "home" then .ok .home
  else if s == "graph" then .ok .graph
  else .error s!"unknown view {s}"

def encodeView : View → String
  | .home => "home"
  | .graph => "graph"

def encodeAttention : Attention → String
  | .calm => "calm"
  | .needsYou => "needsYou"

def decodeWorker (j : Json) : Except String Worker := do
  onlyKeys j ["repo", "stage", "wid"]
  let r ← decodeRepo (← strField j "repo")
  let st ← decodeStage (← strField j "stage")
  return { wid := ← natField j "wid", stage := st, repo := r }

def encodeWorker (w : Worker) : Json :=
  Json.mkObj [("repo", Json.str (encodeRepo w.repo)), ("stage", Json.str (encodeStage w.stage)),
              ("wid", Json.num w.wid)]

def decodeInitiative (j : Json) : Except String Initiative := do
  onlyKeys j ["cid", "iid", "workers"]
  let ws ← decodeList (← field j "workers") decodeWorker
  return { iid := ← natField j "iid", cid := ← natField j "cid", workers := ws }

def encodeInitiative (x : Initiative) : Json :=
  Json.mkObj [("cid", Json.num x.cid), ("iid", Json.num x.iid),
              ("workers", Json.arr (x.workers.map encodeWorker).toArray)]

def decodeModel (j : Json) : Except String Model := do
  onlyKeys j ["initiatives"]
  return { initiatives := ← decodeList (← field j "initiatives") decodeInitiative }

def encodeModel (m : Model) : Json :=
  Json.mkObj [("initiatives", Json.arr (m.initiatives.map encodeInitiative).toArray)]

-- focus: JSON null is `none`, a natural number is `some`; a missing member is an error.
def decodeFocus (j : Json) : Except String (Option Nat) :=
  match j with
  | Json.null => .ok none
  | _ =>
    match j.getNat? with
    | .ok n => .ok (some n)
    | .error _ => .error "field focus is neither null nor a natural number"

def encodeFocus : Option Nat → Json
  | none => Json.null
  | some n => Json.num n

def decodeUi (j : Json) : Except String Ui := do
  onlyKeys j ["focus", "view"]
  let v ← decodeView (← strField j "view")
  let f ← decodeFocus (← field j "focus")
  return { view := v, focus := f }

def encodeUi (u : Ui) : Json :=
  Json.mkObj [("focus", encodeFocus u.focus), ("view", Json.str (encodeView u.view))]

def decodeState (j : Json) : Except String State := do
  onlyKeys j ["model", "ui"]
  let m ← decodeModel (← field j "model")
  let u ← decodeUi (← field j "ui")
  return { model := m, ui := u }

def encodeState (s : State) : Json :=
  Json.mkObj [("model", encodeModel s.model), ("ui", encodeUi s.ui)]

def decodeAction (j : Json) : Except String Action := do
  let kind ← strField j "kind"
  if kind == "showHome" then
    onlyKeys j ["kind"]
    return .showHome
  else if kind == "showGraph" then
    onlyKeys j ["kind", "iid"]
    return .showGraph (← natField j "iid")
  else if kind == "load" then
    onlyKeys j ["kind", "model"]
    return .load (← decodeModel (← field j "model"))
  else
    throw s!"unknown action kind {kind}"

def encodeCard (c : Card) : Json :=
  Json.mkObj [("attention", Json.str (encodeAttention c.attention)), ("blocked", Json.num c.blocked),
              ("done", Json.num c.done), ("iid", Json.num c.iid), ("workers", Json.num c.workers)]

def encodeEdge : Edge → Json
  | .initCaretaker iid cid =>
    Json.mkObj [("kind", Json.str "initCaretaker"), ("iid", Json.num iid), ("cid", Json.num cid)]
  | .caretakerWorker cid wid stage =>
    Json.mkObj [("kind", Json.str "caretakerWorker"), ("cid", Json.num cid), ("wid", Json.num wid),
                ("stage", Json.str (encodeStage stage))]
  | .workerRepo wid repo =>
    Json.mkObj [("kind", Json.str "workerRepo"), ("wid", Json.num wid),
                ("repo", Json.str (encodeRepo repo))]

def encodeEffect : Effect → Json
  | .homeView cards =>
    Json.mkObj [("kind", Json.str "homeView"), ("cards", Json.arr (cards.map encodeCard).toArray)]
  | .graphView edges =>
    Json.mkObj [("kind", Json.str "graphView"), ("edges", Json.arr (edges.map encodeEdge).toArray)]
  | .notFound iid =>
    Json.mkObj [("kind", Json.str "notFound"), ("iid", Json.num iid)]

def machine : FleetKernel.Machine where
  name := "CanonicalViewModel"
  step := fun sj aj => do
    let s ← decodeState sj
    let a ← decodeAction aj
    let (s', es) := FleetCommandFsm.CanonicalViewModel.step s a
    return (encodeState s', (es.map encodeEffect).toArray)

end FleetKernel.Json.CanonicalViewModel
