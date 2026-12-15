# Lean toolchain re-probe output (2026-12-15)

## lake-build

```
warning: could not check for elan self-update: failed to fetch https://github.com/leanprover/elan/releases/latest: HTTP status 403
error: failed to parse release data: https://release.lean-lang.org
info: caused by: Unexpected end of JSON
land: check FAILED: lake-build (undefined: sh -c export PATH="$HOME/.elan/bin:/root/.elan/bin:/usr/local/bin:/usr/bin:/bin:$PATH"; command -v lake >/dev/null 2>&1 || { echo "lean-kernel: lake not found on this host (PATH=$PATH): the kernel cannot be verified" >&2; exit 1; }; cd fsm && lake build fleet-kernel); nothing lands```

## kernel-vectors

```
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
land: check FAILED: kernel-vectors (undefined: sh -c export PATH="$HOME/.elan/bin:/root/.elan/bin:/usr/local/bin:/usr/bin:/bin:$PATH"; command -v lake >/dev/null 2>&1 || { echo "lean-kernel: lake not found on this host (PATH=$PATH): the kernel cannot be verified" >&2; exit 1; }; bad=0; n=0; for f in fsm/FleetCommandFsm/vectors/*.json fsm/FleetKitFsm/vectors/*.json; do if [ ! -f "$f" ]; then echo "lean-kernel: no golden vector file matches $f" >&2; bad=1; continue; fi; n=$((n+1)); fsm/.lake/build/bin/fleet-kernel --replay "$f" || { echo "lean-kernel: replay failed or diverged: $f" >&2; bad=1; }; done; [ "$n" -gt 0 ] || { echo "lean-kernel: no golden vector files found" >&2; exit 1; }; exit $bad); nothing lands```

Classification: HOST (toolchain/egress: elan gets HTTP 403, no Lean toolchain installed; not a Lean source error).
