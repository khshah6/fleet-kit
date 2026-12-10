# Fleet Command phase 1 status (Rust)

The `fleet-command-core` crate declares all eleven modules; `src/registry.rs` is the one table of the eight machines and `tests/all_machines.rs` is written to replay every vector through it; that replay has not been executed yet (see below).

| module | Rust lines | vectors | landed commit |
|---|---|---|---|
| CanonicalViewModel | 535 | 35 | c6317ed8 |
| CompletedLedger | 434 | 30 | b1def861 |
| DecisionCustody | 504 | 35 | 1c5873ad |
| DispatchQueue | 439 | 30 | f8bc3329 |
| FleetLiveness | 531 | 35 | 30d8d213 |
| InitiativeLifecycle | 714 | 45 | 8f35fa8c |
| InitiativeProgress | 320 | 35 | 3b7dc259 |
| ScopedCosThread | 339 | 30 | 0e79ca31 |

## What is NOT verified

- NOTHING in the crate has ever been compiled: the Floor sandboxes have no cargo and every toolchain host answers 403.
- The ports are written blind from the Lean modules.
- The python reference checks each port's author wrote replay the vectors against a python re-reading of the Lean step (no disagreements were reported in the landed commit bodies), but nothing checks the Rust against the vectors until `cargo test` runs in a real runner.

## Next steps

1. A CI job (owner) or toolchains in the worker image (owner).
2. The adapters (GitHub charter parser/writer, Floor/Switchboard client, SQLite or file store) as parallel slices.
3. The view-model layer and the GPUI shell.
