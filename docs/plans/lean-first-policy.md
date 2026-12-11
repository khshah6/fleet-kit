# Lean-first policy

The rule is stated once, in AGENTS.md (section "Lean-first for stateful work"). This file holds the detail.

## What decides, today and after the gate
- Today: `fleetkit/fsm4` and `fleetkit/fsm/tables` (Python) decide; the Lean spec under `fsm/` is a checked mirror.
- After the gate: the Lean machine decides through `fleet-kernel`; the shell only calls it.

## Deletion gate
Nothing is deleted until all three hold: kernel replay passes all vectors; the Rust or Python vector test passes on the
same vectors; the owner approves the deletion.

## Oracle exception
A Python or Rust copy of a Lean machine may stay only as a differential-test oracle; it never decides.

## A reviewer rejects
- a new `match`/`if` ladder implementing a transition table that a Lean machine already defines;
- a Rust or Python re-implementation of a Lean step.

## Not yet true
No kernel binary exists; no CI job builds it; the land gates do not run it (a separate owner-approved change to
`.spire/land.json`).

## PROPOSED for .spire/principles.md: owner to adopt, not in force
**Policy lives in Lean.** Policy, state machines and governance decisions are specified once, in Lean 4, and executed by the
compiled kernel. The shell (Rust, Python) calls it, renders, and does IO; it never re-implements a decision. A second,
hand-written copy of a Lean machine is a defect (P2), kept only as a differential-test oracle that never decides. An
existing implementation is deleted in the change that proves the kernel agrees with it on every vector, and only with the
owner's approval (P7).
