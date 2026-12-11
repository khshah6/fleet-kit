# Fleet Command text app

The text app makes Fleet Command runnable with a plain `cargo run` and no network. It renders the six view-models
(overview, dispatch, decisions, health, thread) from a built-in demo snapshot.

## Run it

- `cargo run -p fleet-command-app -- --text` prints all six panels (the board first) (the default with no arguments).
- `cargo run -p fleet-command-app -- --list` prints the panel ids, one per line.
- `cargo run -p fleet-command-app -- --panel health` prints one panel.
- `--help` prints usage; an unknown panel or option exits with code 2.

`fleet_command_app::run(&args)` is the whole CLI as a pure function returning `(exit code, stdout)`.

## What the demo shows

A calm, generic fleet; the data is the literal in `demo_snapshot()` in `crates/fleet-command-app/src/lib.rs`.

## Shared contract

`Snapshot` (one state per machine), `demo_snapshot()`, `panels(&Snapshot)` in `PANEL_IDS` order and
`render_all(&Snapshot)` (the six texts joined by one blank line). A separate GUI crate builds on the same names.

## NOT verified

- Never compiled: the authoring sandbox has no Rust toolchain; `cargo test -p fleet-command-app` has not been run.
- The demo data is invented and generic.
- The real data source adapter, which reads the live fleet into a `Snapshot`, is the next slice.
