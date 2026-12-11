# Fleet kernel 0-diff gate

`tools/kernel_gate.py` decides when a duplicated Rust machine module may be deleted. It deletes nothing.
Order: Lean models are compiled into one native `fleet-kernel`; Rust thins out to a UI/IO shell (the sibling kernel
pattern). A Rust policy/state-fold module may go only AFTER its machine passes a 0-diff gate against the kernel.

## The gate

A machine passes only when ALL hold: `kernel_ok` (kernel `kernel.replay` over the whole vector file: 0 failures and
total equals the vector count), `rust_ok` (the CI cargo result says true), both counts equal the vector count, and the
vector file sha256 equals the sha in the cargo result. A missing file or machine means `rust_ok` unknown: not passed.

    python3 tools/kernel_gate.py check --kernel <binary> [--machine M ...] [--cargo-results F] [--record DIR]
    python3 tools/kernel_gate.py check --self-check

Prints one JSON report (`kernel`, `machines`, `passed_machines`). Exit 0 if every requested machine passed, 1 if not,
2 on a usage or kernel start error. `--self-check` runs the toy fake kernel in `tests/fixtures/kernel_gate/`.

## Evidence file

`--record DIR` writes `DIR/<Machine>.gate.json` only for passed machines: kernel version, vector sha256, counts.

## Delete plan

`python3 tools/kernel_gate.py delete-plan --record DIR` lists, per recorded machine, the Rust files that WOULD become
deletable (the table is `plan_for` in the tool) and never modifies a file; it always ends by stating that nothing is
deleted without the owner's approval.

## What CI must produce

A small CI step (the workflow text file is not edited here) runs the per-machine vector tests, maps each test name
`<module>_vectors` to its machine, and writes JSON:

    {"<Machine>": {"ok": true, "vectors": 30, "sha256": "<sha256 of the vector file>"}}

## Policy

Nothing is deleted until a gate record exists AND the owner approves.

## NOT verified

No real kernel and no cargo or Lean exist in the sandbox. Everything here is checked only by python static tests and a
toy fake kernel. The gate has never run against a real `fleet-kernel` or real cargo results.
