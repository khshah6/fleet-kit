# First compile output

Captured from the first land of the `lean-kernel` area (probe commit, comment-only change to `fsm/FleetKernelMain.lean`).

## lake build output (gates-v7, 2026-05)

No Lean compiler error was produced. `lake` never reached the compiler: it could not install the pinned toolchain
(the version pinned in `fsm/lean-toolchain`) because the land host had no usable network path to the release
server. `lean --version` was not printed. Output verbatim (nothing truncated, nothing redacted):

```
warning: could not check for elan self-update: failed to fetch https://github.com/leanprover/elan/releases/latest: HTTP status 403
error: failed to parse release data: https://release.lean-lang.org
info: caused by: Unexpected end of JSON
land: check FAILED: lake-build (... cd fsm && lake build fleet-kernel); nothing lands
```

## kernel-vectors output

Every replay failed only because the binary was never built:

```
sh: 1: fsm/.lake/build/bin/fleet-kernel: not found
lean-kernel: replay failed or diverged: fsm/FleetCommandFsm/vectors/CanonicalViewModel.json
(the same two lines repeat for CompletedLedger, DecisionCustody, DispatchQueue, FleetLiveness,
 InitiativeLifecycle, InitiativeProgress, ScopedCosThread under fsm/FleetCommandFsm/vectors/,
 and fsm/FleetKitFsm/vectors/InitiativeFsm.json)
```

## Triage

- `error: failed to parse release data: https://release.lean-lang.org` (HTTP 403 from the elan release fetch):
  the land host cannot download the pinned toolchain. Fix on the host: make the toolchain available (see
  `docs/plans/first-compile-runbook.md`) or allow elan egress. No repository file to change.
- `fleet-kernel: not found` (all nine vector files): knock-on of the failed build, not a vector problem. No change needed.
- No Lean source error is known yet. The first real compile errors (see `docs/plans/lean-4-36-static-review.md`) will only appear
  once the toolchain is installed on the host; re-run the probe then.
