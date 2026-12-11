# Fleet Command GUI window (phase 2, slice A2)

## What it shows
A calm dark window: a tab strip (one tab per panel of `fleet_command_app::panels`, keys 1 to 6) and the
selected panel's lines, each coloured by its tone (calm grey, info blue, warn amber,
alert red, done green). The key bindings are defined by `key_to_command` in `src/model.rs`; the `on_key_down` closure in `View::render` (`src/main.rs`) applies them (unverified GPUI hookup).

## Model/shell split
- `src/model.rs` is pure and std-only (plus the views crate): selection with wrap-around,
  tab labels, tone classes, key mapping. It carries the unit tests.
- `src/main.rs` is the only file that imports `gpui`; it is thin glue around the model.

The crate declares its own empty `[workspace]` and is not a member of the root workspace:
an optional dependency would still be resolved into `Cargo.lock`, which would break every
offline `cargo test` of the workspace.

## Build
`cargo run --manifest-path crates/fleet-command-gui/Cargo.toml` (needs network and a
GPU-capable desktop). It depends on the `fleet-command-app` crate for the demo snapshot.

## Not verified
- Never compiled: no Rust compiler and no network were available when it was written.
- Nobody could fetch GPUI: the version (`0.2`) and every API call are guesses.
- Every `UNVERIFIED-GPUI` marker in `src/main.rs` is the repair list.
- The colours are a first pick, not the V2 design.

## Snapshot
The window opens a real snapshot the way the text app does:
`cargo run --manifest-path crates/fleet-command-gui/Cargo.toml -- --snapshot <path> [--panel <id>]`.
- No `--snapshot`: the demo snapshot is shown.
- `--snapshot <path>`: the file is read in `main.rs`; an unreadable file prints
  `cannot read <path>: <err>` to stderr and exits 2.
- `--panel <id>` picks the start panel; an unknown id is shown as an error in the window.
- A bad snapshot never crashes: the error text is shown in the window body in the Alert colour.
- The pure parts (`parse_args`, `load_panels`) live in `src/model.rs` with unit tests.
- Rust not compiled in this sandbox (no cargo).

## Live refresh and navigation
- `--watch <seconds>` (1..=3600) reloads the snapshot file on that interval; `r` reloads at once.
- Reload goes through `apply_reload`: the selected panel and line cursor are kept when the panel id still exists.
- A failed reload keeps the old panels and shows the error in the Alert colour on a status line.
- The status line shows `refreshed <n>s ago`; the clock (a monotonic counter) is read only in `src/main.rs`.
- Keys: one table in `src/model.rs` drives `key_to_command` and `help_lines`; `?` shows it. A line cursor shows a `>` marker.
- Read-only: no dispatch, decision, retire, network or process call. Mutating actions are out of scope: they are
  authority-path work (which actions, which authority, which confirmation) for a later, explicitly approved slice.
