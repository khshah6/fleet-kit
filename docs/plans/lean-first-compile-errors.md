# Lean kernel compile errors (captured from the land host)

Date: 2026-12-15

lake ran; the build failed on real Lean errors

```
[cut: output limited to what the land step showed the author; the long LEAN_PATH trace value is elided]
kvs
of type
  Std.TreeMap.Raw String Json compare
✔ [36/83] Built FleetKernel.Machine:c.o (492ms)
✔ [42/83] Built FleetKernel.Plan.WaveProgressGate (950ms)
✔ [43/83] Built FleetCommandFsm.CompletedLedger:c.o (1.4s)
✔ [45/83] Built FleetCommandFsm.FleetLiveness:c.o (1.2s)
✔ [48/83] Built FleetCommandFsm.InitiativeProgress:c.o (343ms)
✔ [49/83] Built FleetKernel.Plan.FeatureDagPlan (2.9s)
✔ [54/83] Built FleetKitFsm.InitiativeFsm:c.o (1.6s)
✖ [57/83] Building FleetKernel.Json.InitiativeLifecycle (670ms)
trace: .> LEAN_PATH=[long path list elided] /opt/elan/toolchains/leanprover--lean4---v4.36.0/bin/lean fsm/FleetKernel/Json/InitiativeLifecycle.lean ... --json
error: FleetKernel/Json/InitiativeLifecycle.lean:19:29: Invalid field `fold`: The environment does not contain `Std.TreeMap.Raw.fold`, so it is not possible to project the field `fold` from an expression
  kvs
of type
  Std.TreeMap.Raw String Json compare
error: FleetKernel/Json/InitiativeLifecycle.lean:62:12: Application type mismatch: The argument
  xs
has type
  List Nat
but is expected to have type
  List JsonNumber
in the application
  List.map (fun n => Json.num n) xs
✔ [65/83] Built FleetKernel.Plan.WaveProgressGate:c.o (698ms)
✔ [66/83] Built FleetCommandFsm.InitiativeLifecycle:c.o (1.8s)
✔ [67/83] Built FleetKernel.Plan.FeatureDagPlan:c.o (1.6s)
✔ [68/83] Built FleetKernel.Plan.ScheduleScore (3.2s)
✔ [82/83] Built FleetKernel.Plan.ScheduleScore:c.o (192ms)
Some required targets logged failures:
- FleetCommandFsm.DecisionCustody
- FleetCommandFsm.DispatchQueue
- FleetCommandFsm.CanonicalViewModel
- FleetKernel.Json.CompletedLedger
- FleetKernel.Json.InitiativeFsm
- FleetKernel.Json.FleetLiveness
- FleetCommandFsm.ScopedCosThread
- FleetKernel.Json.InitiativeProgress
- FleetKernel.Json.InitiativeLifecycle
error: build failed
--- kernel-vectors ---
sh: 1: fsm/.lake/build/bin/fleet-kernel: not found
lean-kernel: replay failed or diverged: fsm/FleetCommandFsm/vectors/CanonicalViewModel.json
sh: 1: fsm/.lake/build/bin/fleet-kernel: not found
lean-kernel: replay failed or diverged: fsm/FleetCommandFsm/vectors/CompletedLedger.json
sh: 1: fsm/.lake/build/bin/fleet-kernel: not found
lean-kernel: replay failed or diverged: fsm/FleetCommandFsm/vectors/DecisionCustody.json
sh: 1: fsm/.lake/build/bin/fleet-kernel: not found
lean-kernel: replay failed or diverged: fsm/FleetCommandFsm/vectors/DispatchQueue.json
sh: 1: fsm/.lake/build/bin/fleet-kernel: not found
lean-kernel: replay failed or diverged: fsm/FleetCommandFsm/vectors/FleetLiveness.json
sh: 1: fsm/.lake/build/bin/fleet-kernel: not found
lean-kernel: replay failed or diverged: fsm/FleetCommandFsm/vectors/InitiativeLifecycle.json
sh: 1: fsm/.lake/build/bin/fleet-kernel: not found
lean-kernel: replay failed or diverged: fsm/FleetCommandFsm/vectors/InitiativeProgress.json
sh: 1: fsm/.lake/build/bin/fleet-kernel: not found
lean-kernel: replay failed or diverged: fsm/FleetCommandFsm/vectors/ScopedCosThread.json
sh: 1: fsm/.lake/build/bin/fleet-kernel: not found
lean-kernel: replay failed or diverged: fsm/FleetKitFsm/vectors/InitiativeFsm.json
```

| file | first error line | likely cause |
| --- | --- | --- |
| fsm/FleetKernel/Json/InitiativeLifecycle.lean | 19:29 | `Std.TreeMap.Raw.fold` does not exist in the pinned toolchain (v4.36.0) |
| fsm/FleetKernel/Json/InitiativeLifecycle.lean | 62:12 | `List Nat` passed where `List JsonNumber` is expected |
| other targets listed as failed (DecisionCustody, DispatchQueue, CanonicalViewModel, CompletedLedger, InitiativeFsm, FleetLiveness, ScopedCosThread, InitiativeProgress) | not shown | unknown |
