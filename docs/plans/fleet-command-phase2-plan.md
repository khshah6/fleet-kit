# Fleet Command phase 2 plan: view-models and a thin shell

Phase 0 (Lean) and Phase 1 (Rust core, eight ports, integration) are on main. Phase 2 builds pure,
std-only view-models in `crates/fleet-command-views`, then a thin shell on top.

## Slice map

- **S0 skeleton (this slice):** the crate, the shared types (`Tone`, `Line`, `Panel`, `PANEL_IDS`) and six stub files, `board` included (wired in as the first panel).
- **Five parallel view slices.** Each replaces exactly one `src/<name>.rs` and adds `tests/<name>_panel.rs` and its own python static test:
  - overview: InitiativeLifecycle + InitiativeProgress states: initiatives with phase and progress.
  - dispatch: DispatchQueue: queue, running, blocked.
  - decisions: DecisionCustody: who holds which decision, what waits on the owner.
  - health: FleetLiveness: worker liveness, stale, dead.
  - thread: ScopedCosThread + CompletedLedger: the scoped thread and the done ledger.
- **APP slice:** `crates/fleet-command-app`, a std-only text app `fleet-command --text` that prints all six
  panels from a demo snapshot, plus a `gui` cargo feature adding the thin GPUI window. The feature is off by
  default so the default build needs no network.
- **SNAPSHOT slice:** producing the snapshot the app renders.

## Contract per view

Every view exposes `pub fn panel(<state refs>) -> crate::Panel`. Time, if needed, is an extra argument.

| view | signature |
| --- | --- |
| overview | `panel(life: &fleet_command_core::initiativelifecycle::State, progress: &fleet_command_core::initiativeprogress::State)` |
| dispatch | `panel(q: &fleet_command_core::dispatchqueue::State)` |
| decisions | `panel(d: &fleet_command_core::decisioncustody::State)` |
| health | `panel(l: &fleet_command_core::fleetliveness::State)` |
| thread | `panel(t: &fleet_command_core::scopedcosthread::State, ledger: &fleet_command_core::completedledger::State)` |

## Rules

- A view function is pure: no clock, no IO, no randomness. It is deterministic and never panics on any state
  its port can produce.
- Each view has at least 6 tests, including an empty state and an exact `render_text` golden string.
- `render_text` format: first line `== <title> ==`, then one line per `Line` prefixed by its tone marker
  (Calm three spaces, Info `i  `, Warn `!  `, Alert `!! `, Done `ok `); an empty panel prints `(nothing to show)`.

## Calm design rule

One Tone per line. Alert only for what needs a human now. At most 12 lines per panel; when cut, a final
`+N more` Info line.

## Not verified

- Nothing is compiled: the sandbox has no Rust toolchain.
- The GPUI feature is written blind against a crate version nobody could fetch.
- The V2 design plan was not available to the slices, so the panels follow the module semantics, not the
  visual design. The owner reviews the panel wording.
