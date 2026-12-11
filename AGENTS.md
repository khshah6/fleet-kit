# AGENTS.md: working in this repository

fleet-kit is a **public, reusable project**: other people install it and run it for their own fleets. Everything in the
repository, and everything written about it on GitHub (issues, comments, pull requests, reviews), must make sense to a
stranger and hold nothing private.

## Keep it public-safe

- No private product names, repositories, organisations, internal URLs, people, real session ids or private data. Not in
  code, tests, fixtures, scenarios, docs, skills, agent definitions, commit messages or PR text.
- Examples use neutral names: `acme-org/widget-service`, `widget-api`, `acme/api#2`, `ses_example...`, `/home/user`.
- Skills, agents and docs never name the owner. Say "the owner", "the principal" or "the person". A personal name can only
  appear where something functionally needs it (the `LICENSE` copyright line, the repository's own URL), and a name that
  a feature must look for (for example the sweep's `person_names`) is configuration, with a neutral default.
- A fixture is synthetic. When a real case taught something, rewrite it with neutral names and the same shape (the same
  lengths, if a test depends on them).

## Check before you push

`bin/check-public-names` fails when a private name is in a tracked file. The names are NOT in the repo: keep your own list
in `~/.config/fleet-switchboard/private-names.txt` (or point `FLEET_PRIVATE_NAMES_FILE` at one), one entry per line:
a regular expression (case-insensitive), `case:<regex>` (case-sensitive), `ignore:<glob>` (skip a path). A hit prints
`path:line: term #N` and never the term. With no list it says it was skipped. CI runs it when the repository secret
`PRIVATE_NAMES` is set (it is not available to pull requests from forks).

## Tests

Run the suites before you open a PR: `bin/test-switchboard`, `bin/test-fleet-doctor`, `bin/test-fleet-doctor-config`,
`bin/test-fleet-doctor-heartbeat`, `bin/test-heartbeat`, `bin/test-health-records`, `bin/test-gh-hold`, `bin/test-workflow-split` (each prints `RESULT: PASS`), `node --test plugins/fleet-hooks/index.test.mjs` and `node --test plugins/fleet-decisions-tui/health.test.mjs`.

A test never pins an exact set or size (an argument list, environment names, settings, flags, file sizes, line or word counts, or any set a normal change grows): it checks behaviour and real safety properties (no secret in an output, no untrusted interpolation, a required item present). A reviewer flags such a test and never asks for one.

## Lean-first for stateful work

**The rule.** Policy, state machines and governance decisions are specified in Lean 4 and executed by the compiled native
`fleet-kernel` (newline-delimited JSON-RPC over stdin/stdout). Rust and Python are a THIN UI/IO SHELL: they call the kernel,
render, and read and write files and networks; they do NOT re-implement policy or a state fold. A hand-written port of a Lean
machine is not allowed (a Python or Rust copy may exist ONLY as a differential-test oracle, never as the thing that decides).
Transition: today the Python modules under `fleetkit/fsm4` and `fleetkit/fsm/tables` decide, and the Rust ports under
`crates/fleet-command-core` exist. The kernel is being built (detail: docs/plans/lean-first-policy.md), nothing is compiled yet,
and an existing hand-written implementation is removed only after its machine passes the 0-diff gate against the kernel AND
the owner approves the deletion. The Lean 4 toolchain is the one pinned in `fsm/lean-toolchain`.

Stateful work (a lifecycle, protocol, custody of a resource, or UI state with transitions) is Lean-first by default: its
plan carries a `## Lean FSM` section or one `Lean exemption:` line with the reason (pure wiring, infrastructure
configuration, one-line fixes and stateless UI, docs or refactors are exempt by default; any honest exemption is accepted).
The Phase 0 exit gate is a Lean model with zero `sorry`, zero `admit`, zero custom `axiom` and zero warnings, plus exported,
checked-in golden vectors; Phase 1 and later must pass a vector-parity test. Limit: Lean compiles today only in the
repository CI job `fsm-proofs`; Floor workers cannot compile Lean. The full rule is in
[docs/plan-template.md](docs/plan-template.md#lean-first-for-stateful-work-default).
