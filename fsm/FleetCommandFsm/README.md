# FleetCommandFsm

The Lean 4 library for the Fleet Command state machines. This is the skeleton;
the build status is stated in `../FleetCommandFsm.lean`.

Lean covers stateful lifecycles, contracts and invariants.

## Phase 0 exit gate

The gate is defined in `docs/plans/lean-fsm-adoption.md`; `tier1.sh` checks the token part of it.

Lean runs at build/CI time only; nothing at runtime needs it. The fast checks
are in `tier1.sh` at the repository root.

Phase 0 status of the eight modules: `docs/plans/fleet-command-phase0-status.md`.

Rust port status: see [docs/plans/fleet-command-phase1-status.md](../../docs/plans/fleet-command-phase1-status.md).

Phase 2 plan (view-models): see [docs/plans/fleet-command-phase2-plan.md](../../docs/plans/fleet-command-phase2-plan.md).
