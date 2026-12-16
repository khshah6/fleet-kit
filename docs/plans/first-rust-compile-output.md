# First Rust compile output

The first land with the `fleet-command-rust` gate failed before any crate was compiled. No `error[E....]` text, no
`cargo --version` and no `rustc --version` was printed. No private names were seen; nothing needed `<redacted>`.

## cargo test output (gates-v7, 2026-12-14)

```
error: rustup could not choose a version of cargo to run, because one wasn't specified explicitly, and no default is configured.
help: run 'rustup default stable' to download the latest stable release of Rust and set it as your default toolchain.
land: check FAILED: cargo-test (step command: see the fleet-command-rust area definition); nothing lands
```

Exit code 13, duration 0 s. The other land steps passed.

## Triage

- HOST: the `cargo` found on PATH is a rustup shim with no default toolchain, so no compiler ran. Cause guess: the
  land host has rustup but no `rustup default stable`. Change: the host setup (for example `rustup default stable`, or
  pin a toolchain with a `rust-toolchain.toml`), not the crate sources.
- Not yet known: whether `--offline` will find the vendored dependencies, and any SOURCE errors. These stay hidden
  until the host has a toolchain.

## Result on the new gate image (2026-12-15)

- The probe commit c22d806005 landed.
- The land step `cargo-test` (command: see the `fleet-command-rust` area definition) passed in 4 s on the land host.
- Land-Checks reported `tests=209`.
- The GUI crate `crates/fleet-command-gui` is not part of that command and has NOT been compiled.
- The earlier `rustup could not choose a version of cargo` host failure is resolved.
