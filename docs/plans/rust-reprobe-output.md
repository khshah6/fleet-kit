# Rust toolchain re-probe output (2026-12-15)

First lines of the failing `cargo-test` step on the land host:

```
error: rustup could not choose a version of cargo to run, because one wasn't specified explicitly, and no default is configured.
help: run 'rustup default stable' to download the latest stable release of Rust and set it as your default toolchain.
land: check FAILED: cargo-test (undefined: sh -c export PATH="$HOME/.cargo/bin:/root/.cargo/bin:/usr/local/bin:/usr/bin:/bin:$PATH"; command -v cargo >/dev/null 2>&1 || { echo "fleet-command-rust: cargo not found on this host (PATH=$PATH): the crates cannot be verified" >&2; exit 1; }; cargo test --offline -p fleet-command-core -p fleet-command-views -p fleet-command-app); nothing lands
```

- `rustup could not choose a version of cargo`: HOST (toolchain): the rustup shim has no default toolchain configured.
- `check FAILED: cargo-test`: HOST (toolchain): consequence of the error above; no Rust source error was reached.
