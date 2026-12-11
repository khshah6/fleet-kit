import FleetKernel

/-! fleet-kernel: serve loop, --version, --replay <file>. Not compiled in this sandbox. -/

open Lean

def replayFile (path : String) : IO UInt32 := do
  let text ← IO.FS.readFile path
  match Json.parse text with
  | .error e => IO.eprintln s!"parse error: {e}"; return 2
  | .ok j =>
    let name := ((j.getObjVal? "module").toOption.bind (fun x => x.getStr?.toOption)).getD ""
    match FleetKernel.findMachine name with
    | none => IO.eprintln s!"unknown machine {name}"; return 2
    | some m =>
      match (j.getObjVal? "vectors").toOption with
      | some (Json.arr vs) =>
        let r := FleetKernel.replay m vs
        IO.println r.compress
        let failed := match (r.getObjVal? "failures").toOption with
          | some (Json.arr fs) => fs.size > 0
          | _ => true
        return (if failed then 1 else 0)
      | _ => IO.eprintln "vectors must be an array"; return 2

/-- Reads lines until EOF, one response per line. -/
-- partial: the loop ends on EOF or shutdown, which the type checker cannot see.
partial def serve (stdin : IO.FS.Stream) (stdout : IO.FS.Stream) : IO Unit := do
  let line ← stdin.getLine
  if line.isEmpty then return
  let t := line.trim
  if t.isEmpty then serve stdin stdout
  else
    let (resp, stop) := FleetKernel.handleLine t
    stdout.putStrLn resp.compress
    stdout.flush
    if stop then return
    serve stdin stdout

def main (args : List String) : IO UInt32 := do
  match args with
  | ["--version"] => IO.println FleetKernel.hello.compress; return 0
  | ["--replay", path] => replayFile path
  | [] =>
    serve (← IO.getStdin) (← IO.getStdout)
    return 0
  | _ => IO.eprintln "usage: fleet-kernel [--version | --replay <vectors.json>]"; return 2
