# fleet-kernel (slice 1: the Lean side)

Lean exemption: the slice is pure wiring (JSON glue around machines whose policy and proofs live in their own modules).

The Lean models are compiled into one native binary, `fleet-kernel`, that FleetKit and Fleet Command call. Going forward every
Lean FSM is served by this binary and Rust thins out to a UI/IO shell (the sibling kernel pattern). No policy code in the kernel.

## Contract
- Newline-delimited JSON-RPC 2.0 on stdin/stdout: one request object per line, exactly one response per line, stderr for logs,
  the process stays alive across calls.
- `kernel.hello` {} -> {"kernel":"fleet-kernel","version":"0.1.0","lean":"<version>","machines":["<Name>",...]}
- `kernel.step` {"machine","state","action"} -> {"state","effects":[...]} in EXACTLY the golden-vector JSON shape
  (`initial` is `state`, `expected` is the result).
- `kernel.replay` {"machine","vectors":[...]} -> {"total","passed","failures":[{"id","got"}]} (structural comparison).
- `kernel.shutdown` -> null, then exit 0.
- Errors are JSON-RPC error objects, never a crash: -32700 parse (id null), -32600 invalid request, -32601 unknown method,
  -32602 invalid params (unknown machine, undecodable state/action; `data` is a short reason).
- CLI: `fleet-kernel` (serve), `fleet-kernel --version`, `fleet-kernel --replay <vectors.json>` (exit 1 on any failure).
- Machine names are the Lean module names: ScopedCosThread, CompletedLedger, DispatchQueue, InitiativeProgress,
  CanonicalViewModel, InitiativeLifecycle, DecisionCustody, FleetLiveness; later InitiativeFsm, Decisions, LaunchQueue, HeartbeatTick.

## DEL-GATE POLICY
A Rust module is deleted only after (a) `fleet-kernel --replay` passes all its vectors AND (b) its cargo vector test passes on
the same vectors AND (c) the owner approves the deletion slice. Never before.

## Adapter recipe (the other seven machines)
One new file `fsm/FleetKernel/Json/<Name>.lean` with hand-written `decodeState/decodeAction/encodeState/encodeEffect` for the
machine's types (exact vector key names; unknown tags and fields are `Except` errors, no panics) and `def machine : Machine`;
add one import and ONE entry to `machines` in `Registry.lean`. `Json/DispatchQueue.lean` is the reference.

## Build
`cd fsm && lake build fleet-kernel`; binary at `fsm/.lake/build/bin/fleet-kernel`. The toolchain pin lives in `fsm/lean-toolchain` (policy: fleet-kernel-toolchain.md);
the owner ordered Lean 4.36 and the library pins together (see fleet-kernel-toolchain.md).

## NOT verified
This slice has no behavioural proof: the python test is static. `FleetKernel` is not in `defaultTargets` until a real
`lake build fleet-kernel` and `fleet-kernel --replay` over the DispatchQueue vectors pass (a later slice adds that CI step).
Lean was never run and nothing was compiled: the files are checked only by python static tests. Every Lean library call is from
memory of an older Lean. Least sure: `Json.obj` fold over the `RBNode` (`kvs.fold`), `Json.getObjVal?`/`getNat?`/`getStr?` result
types, `Json.num` from `Nat`/`Int` (coercion to `JsonNumber`), string-to-Json coercion in `Json.mkObj` lists, `Lean.versionString`,
`Array.qsort` argument order, `for (k, _) in fs` pattern in `Except`, `IO.FS.Stream.getLine/putStrLn/flush`, and `deriving` use
in `partial def serve`.
