import Lean.Data.Json
import FleetKernel.Machine
import FleetKernel.Registry
import FleetKernel.Services

/-! JSON-RPC 2.0 envelope and dispatch for kernel.hello, kernel.step, kernel.replay,
kernel.shutdown. Error codes: -32700 parse, -32600 invalid request, -32601 unknown method,
-32602 invalid params. Not compiled in this sandbox. -/

namespace FleetKernel

open Lean

def version : String := "0.1.0"

/-- Sort object keys recursively so equality is structural. -/
def canon : Json → Json
  | Json.arr xs => Json.arr (xs.map canon)
  | Json.obj kvs =>
    let l := kvs.fold (fun acc k v => acc ++ [(k, canon v)]) ([] : List (String × Json))
    let s := l.toArray.qsort (fun a b => a.1 < b.1)
    Json.mkObj s.toList
  | j => j

def jsonEq (a b : Json) : Bool := (canon a).compress == (canon b).compress

def hello : Json :=
  Json.mkObj [("kernel", "fleet-kernel"), ("version", version), ("lean", Lean.versionString),
              ("machines", Json.arr (machines.map (fun m => Json.str m.name)).toArray)]

def stepResult (m : Machine) (st ac : Json) : Except String Json := do
  let (s, es) ← m.step st ac
  return Json.mkObj [("state", s), ("effects", Json.arr es)]

/-- Replay vectors; the result is the kernel.replay result. -/
def replay (m : Machine) (vs : Array Json) : Json := Id.run do
  let mut passed := 0
  let mut fails : Array Json := #[]
  for v in vs do
    let id := (v.getObjVal? "id").toOption.getD Json.null
    let exp := (v.getObjVal? "expected").toOption.getD Json.null
    let got : Json :=
      match (v.getObjVal? "initial"), (v.getObjVal? "action") with
      | .ok i, .ok a =>
        match stepResult m i a with
        | .ok r => r
        | .error e => Json.mkObj [("error", Json.str e)]
      | _, _ => Json.mkObj [("error", Json.str "vector lacks initial or action")]
    if jsonEq got exp then passed := passed + 1
    else fails := fails.push (Json.mkObj [("id", id), ("got", got)])
  return Json.mkObj [("total", Json.num vs.size), ("passed", Json.num passed),
                     ("failures", Json.arr fails)]

def okResp (id : Json) (r : Json) : Json :=
  Json.mkObj [("jsonrpc", "2.0"), ("id", id), ("result", r)]

def errResp (id : Json) (code : Int) (msg : String) (data : Option String := none) : Json :=
  let base : List (String × Json) := [("code", Json.num code), ("message", Json.str msg)]
  let e := match data with
    | some d => Json.mkObj (base ++ [("data", Json.str d)])
    | none => Json.mkObj base
  Json.mkObj [("jsonrpc", "2.0"), ("id", id), ("error", e)]

def machineFor (p : Json) : Except String Machine :=
  match (p.getObjVal? "machine").toOption.bind (fun j => j.getStr?.toOption) with
  | none => .error "missing machine"
  | some n =>
    match findMachine n with
    | some m => .ok m
    | none => .error s!"unknown machine {n}"

/-- Answer for a Services method: result, or -32602 with the decode reason in `data`. -/
def serviceResp (id : Json) (r : Except String Json) : Json × Bool :=
  match r with
  | .ok j => (okResp id j, false)
  | .error e => (errResp id (-32602) "Invalid params" (some e), false)

/-- Handle one request line: the response (if any) and whether to shut down. -/
def handleLine (line : String) : Json × Bool :=
  match Json.parse line with
  | .error _ => (errResp Json.null (-32700) "Parse error", false)
  | .ok req =>
    let id := (req.getObjVal? "id").toOption.getD Json.null
    let ver := (req.getObjVal? "jsonrpc").toOption.bind (fun j => j.getStr?.toOption)
    let meth := (req.getObjVal? "method").toOption.bind (fun j => j.getStr?.toOption)
    match ver, meth with
    | some "2.0", some method =>
      let params := (req.getObjVal? "params").toOption.getD (Json.mkObj [])
      if method == "kernel.hello" then (okResp id hello, false)
      else if method == "kernel.shutdown" then (okResp id Json.null, true)
      else if method == "kernel.step" then
        match machineFor params with
        | .error e => (errResp id (-32602) "Invalid params" (some e), false)
        | .ok m =>
          match (params.getObjVal? "state"), (params.getObjVal? "action") with
          | .ok s, .ok a =>
            match stepResult m s a with
            | .ok r => (okResp id r, false)
            | .error e => (errResp id (-32602) "Invalid params" (some e), false)
          | _, _ => (errResp id (-32602) "Invalid params" (some "missing state or action"), false)
      else if method == "kernel.replay" then
        match machineFor params with
        | .error e => (errResp id (-32602) "Invalid params" (some e), false)
        | .ok m =>
          match (params.getObjVal? "vectors").toOption with
          | some (Json.arr vs) => (okResp id (replay m vs), false)
          | _ => (errResp id (-32602) "Invalid params" (some "vectors must be an array"), false)
      else if method == "check_disjointness" then serviceResp id (Services.checkDisjointness params)
      else if method == "plan_wave" then serviceResp id (Services.planWave params)
      else if method == "schedule_next" then serviceResp id (Services.scheduleNext params)
      else if method == "wake_decision" then serviceResp id (Services.wakeDecision params)
      else (errResp id (-32601) "Method not found" (some method), false)
    | _, _ => (errResp id (-32600) "Invalid Request", false)

end FleetKernel
