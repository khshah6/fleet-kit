# fsm: Lean 4 definitions for fleet state machines

This directory holds the Lean 4 side of the fleet's finite-state-machine work.
It is a small scaffold: definitions only, no proofs yet.

Standing rule: Lean covers stateful lifecycles/contracts/invariants, not
stateless UI/docs/refactors.

## Layout

- `lean-toolchain`: the pinned Lean version.
- `lakefile.toml`: package `fleetkit-fsm`, library `FleetKitFsm`, executable
  `fsm-export`. No external packages.
- `FleetKitFsm/Core.lean`: `Machine`, `Terminal`, `Reachable`, `Invariant`,
  `DeadlockFree`.
- `Main.lean`: the `fsm-export` entry point (a stub that prints usage, exits 1).

## Build

    cd fsm && lake build

Tables are exported with `lake exe fsm-export` (not implemented yet). The
Python engine in `fleetkit/fsm/` reads tables from `fleetkit/fsm/tables/`.

## Table names (the contract for the Lean exporter)

`tools/fsm_table_decisions.py --write` generates `fleetkit/fsm/tables/decisions.py` (`--check` fails on drift): one row
`(state, event, next_state, output)` per input of the python machine, sorted, with `SPEC_SHA256` the sha256 of the
text of the row lines. Each name is the lowerCamelCase values of the fields joined with `.` in declared order, equal
to the Lean constructor name. `--assemble` (rows on stdin, canonical module on stdout) is the path the Lean exporter will use:
it only frames and hashes rows that match the four-field ASCII shape and never compares them with the python machine;
`--check`, run afterwards, is what compares the committed file with the machine.

- event: the command, then its argument if it takes one (`dispatch`, `grantGo.cos`, `supersede.noGo`).
- state: `closed.go.budgetLeft.ledger`, each flag `false` or `true`; the ledger is `empty` or its decisions
  (`kind.owner.status`) joined with `+` (`false.true.false.noGo.human.pending`).
- output: `<code>` or `<code>.<kind>` (`accepted`, `refused.closedAsk`).

Lean runs at build/CI time only. Nothing at runtime needs it.

The Fleet Command skeleton is in `fsm/FleetCommandFsm/`; the fast checks are in `tier1.sh` at the repository root.
