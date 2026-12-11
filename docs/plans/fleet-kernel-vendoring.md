# Vendored lung-spec Lean files

## Why verbatim
Three pure Lean 4 files from the lung project are Apache-2.0 material. They are kept byte for byte so the
proofs stay the upstream proofs; a later slice writes JSON adapters around them and wires them into the kernel.
Each file carries a 4-line provenance header, then the original bytes after `-- END THIRD-PARTY NOTICE`.

## Pinned commit
The upstream commit is `fkv_COMMIT` in `tests/switchboard/test_fleet_kernel_vendored.py` (source: https://github.com/witt3rd/lung,
`spec/LungSpec/<Name>.lean`). The headers and NOTICE repeat it because the Apache-2.0 notice duty requires it; the test
checks they agree.

## Hashes
The test tables `fkv_SHAS` and `fkv_LICENSE_SHA` in `tests/switchboard/test_fleet_kernel_vendored.py` are the
checked record of the sha256 values. Each file header deliberately repeats its own value, and the test fails
if a header and the table disagree. NOTICE lists every vendored file (ScheduleScore, WaveProgressGate and FeatureDagPlan);
the test fails if any of them is missing or unlisted.

## Updating a vendored file
Take the new upstream commit, compute the new sha256, then change the header, the NOTICE commit and the test
table together in one commit. If the bytes are ever edited, the header must say so (Apache-2.0 section 4b).

## Apache-2.0 notice duty
Keep `third_party/vbm-lung/LICENSE` and `NOTICE`, keep the headers, and state changes (here: none).

## Toolchain
The files start with `module` and `@[expose] public section`, which need a newer Lean than the v4.12.0 pinned in
`fsm/lean-toolchain`. They are not in any lakefile or root import until a later slice bumps the toolchain.

NOT verified: no Lean ever compiled these files here.
