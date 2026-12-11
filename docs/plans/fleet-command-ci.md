# Fleet Command CI workflow

The workflow text is `docs/plans/fleet-command-ci.workflow.yml.txt`. It is a `.txt` because the Floor app token cannot
push `.github/workflows`.

## What each job proves

- `rust-workspace`: the workspace (core, views, text app) compiles and its tests pass (`cargo test --workspace`), and the
  text app starts with `--list` and `--text`. `cargo fmt --check` is not included: the code was never formatted by a tool.
- `lean-fsm`: `lake build` in `fsm/` accepts the models, `tier1.sh --only forbidden-tokens` finds no `sorry`, `admit`,
  `native_decide` or `axiom`. There is no vector drift check yet: `tier1.sh` has no export step, and a diff without a
  regeneration step cannot fail. Add both together once an exporter exists.
- `gui-check`: `workflow_dispatch` only. `cargo check` of the GUI crate. The crate was written blind, so expect to
  iterate on this job and on its system library list.

## Install

The owner runs:

    cp docs/plans/fleet-command-ci.workflow.yml.txt .github/workflows/fleet-command-ci.yml

and commits it with a token that has the workflow scope.

## The first red run

Expect failures in this order:

1. Rust compile errors in the 8 ports written blind (`rust-workspace`).
2. The vector tests.
3. Lean proofs, where `PENDING PROOF` lines mark proofs not yet done.

Fix the first red job's first error, push, and repeat.

## Not covered

This file alone does not meet the Phase 0 exit criteria: a green `lake build`, an empty vector regeneration diff, an
empty PENDING list, and the exporter `lean-t06b`.
