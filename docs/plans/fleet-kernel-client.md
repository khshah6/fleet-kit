# fleet-kernel python client (slice 2 of 3)

Lean exemption: IO wiring of a client; the policy stays in the Lean models and the native `fleet-kernel`.

`fleetkit/core/kernel_client.py` (stdlib only) calls the `fleet-kernel` binary over newline-delimited JSON-RPC 2.0
(`kernel.hello`, `kernel.step`, `kernel.replay`, `kernel.shutdown`). It is an IO helper, so it lives in `fleetkit/core`
and the pure `fsm`/`fsm4` layers never import it. The pattern follows the sibling kernel pattern of one long-lived process.

## Usage

    from fleetkit.core.kernel_client import KernelClient
    if KernelClient.available():
        with KernelClient() as k:
            state, effects = k.step("Decisions", state, action)

The binary comes from the argument, then `FLEET_KERNEL_BIN`, then `fsm/.lake/build/bin/fleet-kernel`.
Errors are `KernelError` (with `code` and `data`); nothing falls back silently.

## The `step_checked` seam

`step_checked(client, machine, state, action, reference)` runs the kernel and the python `reference(state, action)`
(an existing python FSM) and returns the kernel result, or raises `KernelDivergence` (both results attached) when they
differ structurally. This is the 0-diff gate: a python or Rust copy of a machine may be removed only after it passes.

## Restart and timeout

The process starts lazily and is reused (ids are a counter; a wrong response id is an error). Every call has the
timeout; a hung kernel is killed and `KernelError` is raised. If the process died, the call restarts it once; a second
failure raises. A non-JSON stdout line raises. `close()` sends `kernel.shutdown`, waits, kills on timeout, and is idempotent.

## Bench

`python3 tools/kernel_bench.py --binary B [--machine M] [--n 2000]` times N `kernel.step` calls on one process and
prints one JSON line (`n`, `p50_ms`, `p95_ms`, `max_ms`). It asserts no threshold. With a real kernel and `--machine`
it uses the first golden vector of that machine; otherwise `Counter`, which only a toy kernel serves.

## NOT verified

No real kernel has been built or run against this client (no Lean toolchain in the sandbox); only
`tests/fixtures/fake_fleet_kernel.py` was used. The Lean pin in `fsm/lean-toolchain` is unchanged.
