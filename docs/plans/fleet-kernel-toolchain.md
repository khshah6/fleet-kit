# fleet-kernel toolchain and library pins

Lean exemption: infrastructure configuration (toolchain and dependency pins), no policy or state machine.
Owner order: pin the four libraries and move to Lean 4.36 in one change; the libraries declare that toolchain.

Toolchain pin: `leanprover/lean4:v4.36.0` (file `fsm/lean-toolchain`).

## Pinned libraries (Apache-2.0)

Four Apache-2.0 libraries from https://github.com/witt3rd/vbm, all at commit
`cb48de4475445ad1e37b4fcc19839614cb9ba78f`, each declaring `leanprover/lean4:v4.36.0`:

- `vbm-json` 0.2.4 (`lib/vbm-json`)
- `vbm-jsonrpc` 0.1.0 (`lib/vbm-jsonrpc`)
- `vbm-work` 0.3.0 (`lib/vbm-work`)
- `vbm-dispatcher` 0.3.0 (`lib/vbm-dispatcher`)

`fsm/lakefile.toml` requires only the two top libraries, `vbm-jsonrpc` (brings vbm-json and vbm-simd) and
`vbm-dispatcher` (brings vbm-work). Requiring a lower one directly would give Lake one package from two sources.
The single revision therefore pins all four. No `lake-manifest.json` is committed; `lake update` generates it.

## Moving the pin

1. Choose one revision; check the `lean-toolchain` of all four libraries agree.
2. Update the sha in `fsm/lakefile.toml` (both requires), the test and this doc together.
3. Update `fsm/lean-toolchain` if the libraries moved.

## License duty

The libraries are fetched at build time, not copied, so a notice naming them is enough: "Third party: vbm-json,
vbm-jsonrpc, vbm-work, vbm-dispatcher (Apache-2.0), https://github.com/witt3rd/vbm". It belongs in
`third_party/vbm-lung/NOTICE`, owned by a sibling slice (the file does not exist here yet).

## Risks

- Every Lean file here (`fsm/FleetKitFsm`, `fsm/FleetCommandFsm`, `fsm/FleetKernel`) was written blind for an older Lean
  and never compiled; the pinned toolchain may need fixes at the first real build.
- The vendored LungSpec files use the `module` system and need at least this toolchain.
- Lake needs network on the build host.
- elan/CI installs the toolchain from `fsm/lean-toolchain` (`docs/plans/fleet-command-ci.workflow.yml.txt`).
- Nothing here was verified with Lake: only static python tests ran.
- A ranked static review of the sources against this toolchain (no compiler, all hypotheses): `docs/plans/lean-4-36-static-review.md`.

First build checklist: `docs/plans/first-compile-runbook.md`.
