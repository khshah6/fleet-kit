# Fleet Command snapshot JSON format

The text app (`fleet-command --snapshot <path>`) reads one JSON object. `fleet-command --dump-demo` prints an example.

## Shape

An object with the eight keys listed in `snapshot_json::KEYS` (src/snapshot_json.rs, `board` first), the one
owner of the names. `board` is optional on read (a deliberate compatibility choice: a missing key is the empty board, a misspelt key is rejected as unknown); the others are required. Each value is that module's `state_to_json`; `snapshot_to_json` writes the keys sorted by name.
Extra and duplicate keys are rejected.

`scopedcosthread` has no free `state_from_json`/`state_to_json`; it uses the methods `State::from_json` and
`State::to_json`, and the reader calls those.

A missing key, a wrong type or a state error gives `Err("<key>: <reason>")`; the app prints it and exits 2.
Unreadable file: `cannot read <path>: <err>`, exit 2.

## Producer

Which producer feeds the file is the owner's decision. Candidates: the Floor status JSON, the GitHub charter. This
slice only defines the file format; no live-data adapter exists yet.

## NOT verified

This code was never compiled: the sandbox that wrote it had no Rust toolchain. Run `cargo test --offline -p fleet-command-app`.
