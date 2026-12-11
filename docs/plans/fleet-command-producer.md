# Fleet Command producer (Floor sessions to snapshot)

`tools/fleetcmd_snapshot.py` reads what the Floor already reports (the sessions map `bin/cloud_floor.py` consumes:
work id to `{state, busy, repo, started_at, last_output_at, landed_sha, ...}`) and prints one snapshot JSON for
`fleet-command --snapshot` (format: `fleet-command-snapshot-format.md`). `build_snapshot(payload, now)` is pure; time
is the `--now` argument.

## Mapping

| Snapshot key | Source |
|---|---|
| `liveness` | one row per session in state `running` or `idle`: `id` = rank of the work id (sorted), `act` = `busy` if running and `busy` is true, else `idle`; `beat` from the age of `last_output_at` (else `started_at`); `owner` false; `pill` = worst verdict (Lean `deadCond`/`silentCond`) |
| `queue` | sessions in state `queued` whose `repo` is a known target: `{cid, prio (order), target}`; `seen` = their cids |
| `ledger` | sessions in state `done` with a known `repo`: `{id, repo, at}`; `live` = ids of the liveness rows; `at` = the row's last timestamp, or `--now` when it has none |
| `life`, `progress`, `decisions`, `thread` | empty initial state of the machine (the Lean vectors' initial state) |

Beat: the Lean model takes the beat as an input and has no threshold. The producer's own constants (`FRESH_SECONDS`, `GONE_SECONDS` in the tool): age up to the first is fresh, up to the second stale, older (or no timestamp) gone. A present but unreadable timestamp skips the row (counted). A running row with no `busy` field counts as idle. A not-busy row that is not fresh is dead; a busy one is silent.

Skipped, counted as `skipped: N` on stderr: a row that is not an object, an unknown state, a queued or done row
whose repo is not one of the three targets the Rust readers accept. `failed` and `retired` rows are ignored without
counting. A payload that is not JSON, or not a sessions map or list, exits 2.

## Not covered

`life`, `progress`, `decisions` and `thread` need other sources (the GitHub charter, owner decisions, the COS
thread) that are NOT read yet.

## Use

`python3 tools/fleetcmd_snapshot.py --floor-json sessions.json --now $(date +%s) > snap.json && fleet-command --snapshot snap.json --text`

## Not verified

Fixtures only (`tests/fixtures/fleetcmd/`); nothing was run against the live Floor, and the Rust reader was never compiled.

The producer writes no `board` key; the reader's optional rule is in the snapshot format doc.
