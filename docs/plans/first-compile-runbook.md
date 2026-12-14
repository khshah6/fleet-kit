# First compile runbook (owner's first build)

Lean exemption: documentation only, no policy or state machine.
Nothing in this repository has ever been compiled: no Lean, no Rust, no cargo, lake or elan on any Floor host. Every
statement below is read from the repository; anything not read from it is marked NOT VERIFIED.

## 1. Preconditions

- elan, then the toolchain pinned in `fsm/lean-toolchain`: `leanprover/lean4:v4.36.0` (elan installs it on first `lake` call).
- Network to github.com: `fsm/lakefile.toml` requires `vbm-jsonrpc` and `vbm-dispatcher` from one git repository, both at
  commit `cb48de4475445ad1e37b4fcc19839614cb9ba78f` (`docs/plans/fleet-kernel-toolchain.md`). No `lake-manifest.json` is committed.
- Rust: `unpinned` (no `rust-toolchain` file; `mise.toml` only says "a recent stable release", not enforced). Python 3 for the gate.

## 2. Commands, in order

1. `cd fsm && lake update`. Success: the two requires are cloned, `lake-manifest.json` is written, no error.
2. `lake build FleetKitFsm FleetCommandFsm`. Success: exit 0; warnings are expected (section 3).
3. `lake build fleet-kernel`. Success: exit 0 and a `fleet-kernel` binary under `fsm/.lake/build/bin/`.
   `fsm/FleetKernel/Registry.lean` imports and lists nine `Json/` adapters (CanonicalViewModel, CompletedLedger, DecisionCustody,
   DispatchQueue, FleetLiveness, InitiativeFsm, InitiativeLifecycle, InitiativeProgress, ScopedCosThread); `Rpc.lean` dispatches
   `wake_decision`, `plan_wave`, `schedule_next`, `check_disjointness` to `Services.lean`. Whether it compiles is NOT VERIFIED.
4. Replay: `python3 tools/kernel_gate.py check --kernel fsm/.lake/build/bin/fleet-kernel --machine DecisionCustody`
   (flags as defined: `check` takes `--kernel`, repeatable `--machine`, `--cargo-results`, `--record`, `--self-check`;
   `delete-plan --record DIR` is the other subcommand). Vectors: `fsm/FleetCommandFsm/vectors/<Machine>.json`.
   Success: every vector of the machine agrees. Without `--machine` the tool replays every `*.json` in `fsm/FleetCommandFsm/vectors` (eight machines); `InitiativeFsm`
   (`fsm/FleetKitFsm/vectors`) is NOT covered, and `--machine InitiativeFsm` looks only in the first directory.
   The binary also has `--version` and `--replay <file>` (`fsm/FleetKernelMain.lean`).
5. Rust, from the repository root (workspace: core, views, app):
   - `cargo build` then `cargo test -p fleet-command-core` (`tests/all_machines.rs` replays every vector; never executed yet).
   - `cargo test -p fleet-command-views`.
   - `cargo run -p fleet-command-app -- --list` and `-- --text` (as the CI workflow draft does).
   - GUI crate has its own `[workspace]` and a guessed `gpui = "0.2"`: `cargo check --manifest-path crates/fleet-command-gui/Cargo.toml`. UNVERIFIED-GPUI: expect failures.
   - To feed the gate: `cargo test --workspace` results go to `--cargo-results` (format: read `tools/kernel_gate.py`).

## 3. Failures to expect

| Class | Where (from the repo) | Expect |
|---|---|---|
| Header says `Not compiled` / `NOT compiled` (`grep -rln -i 'not compiled' fsm`) | 17 Lean files: `fsm/FleetKernel/{Machine,Rpc}.lean`, `fsm/FleetKernelMain.lean`, `fsm/FleetKernel/Json/` (CanonicalViewModel, CompletedLedger, DispatchQueue, InitiativeFsm, InitiativeLifecycle, InitiativeProgress, ScopedCosThread), `fsm/FleetCommandFsm/` (CanonicalViewModel, CompletedLedger, DecisionCustody, DispatchQueue, FleetLiveness, InitiativeLifecycle, InitiativeProgress) | Name and type errors. Each header lists its least sure calls (`Json.getObjVal?`, `getArr?`, `RBNode.fold`): start there |
| `UNVERIFIED` | `fsm/lakefile.toml` (Lake resolution), `crates/fleet-command-gui/src/main.rs` (UNVERIFIED-GPUI blocks: imports, Render impl, start-up), `docs/plans/fleet-command-gui.md`, `cloud/README.md` | Lake resolution errors; gpui API mismatches |
| Written for an older toolchain | Pre-bump files; `fleet-kernel-vendoring.md` still says v4.12.0; bump commit `9dad9c94c0` moved to v4.36.0 | Lean core renames between releases (NOT VERIFIED which) |
| Vendored `fsm/FleetKernel/Plan/{FeatureDagPlan,WaveProgressGate,ScheduleScore}.lean` | `module` + `@[expose] public section`, namespaces `LungSpec.*` | Must compile on v4.36.0 as vendored. If not, the vendor pin is wrong: do not edit them |
| `sorry -- PENDING PROOF` | `fsm/FleetKitFsm/InitiativeFsm.lean` | Warnings (`declaration uses 'sorry'`), not errors |
| Plan imports | `Services.lean` imports the three Plan modules and already has `open LungSpec.FeatureDagPlan`, `WaveProgressGate`, `ScheduleScore` | Ambiguous-name or unknown-identifier errors if a namespace differs. NOT VERIFIED |
| `fsm/lakefile.toml` requires `vbm-jsonrpc` and `vbm-dispatcher` but no Lean file imports a vbm library (`docs/plans/lean-4-36-static-review.md` item 14) | The first `lake update` can fail on dependencies nothing uses. Owner decision: prune or keep |
| Rust never compiled | `crates/fleet-command-{core,views,app,gui}` (see `fleet-command-phase1-status.md`) | Borrow, type and unused warnings |

## 4. Who fixes what

Every fix is a follow-up slice, never an edit of the vendored files. Owner differs only here:

| Failure | Owner |
|---|---|
| Vendored LungSpec failures | fix the pin |
| `sorry` warnings | proofs |
| Lake or lakefile errors | the owner decides first (section 3) |

## 5. After a green build

1. Replay every machine: `python3 tools/kernel_gate.py check --kernel <bin> --record <dir>` (writes `*.gate.json` with the vector sha256).
2. Run the Rust vector test and the python vector test; keep the `cargo test` results for `--cargo-results`.
3. `python3 tools/kernel_gate.py delete-plan --record <dir>`: prints what would become deletable; it never deletes.
4. Deletion gate: Rust ports and python oracles are removed ONLY after kernel replay passes all vectors AND the Rust/python
   vector test passes AND the owner approves (`docs/plans/fleet-kernel-gate.md`). The deletion is its own slice.

## OPEN OWNER DECISIONS

Copied from `docs/plans/lean-first-policy.md`, `lean-fsm-adoption.md`, `fleet-kernel-gate.md`:
- Adopt the "Policy lives in Lean" principle (PROPOSED for `.spire/principles.md`, not in force).
- A separate owner-approved change to `.spire/land.json` so a land gate builds and runs the kernel (not yet true).
- Approve the deletion slice per machine, after a gate record exists.
- Whether to bake Lean into the worker image (not required by the plan).
