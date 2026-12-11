# Caretaker laws as pure validators (hybrid model revision)

Lean exemption: pure stateless validators, not wired into any launch path.

Module: `fleetkit/swarm/caretaker_laws.py` (layer `swarm`, stdlib only). Tests: `tests/switchboard/test_fleetkit_caretaker_laws.py`.

Owner's order (verbatim): "Hybrid model locked in: default 1 Caretaker per repo driven by ephemeral per-epic OKRs (lane-split only when
concurrent P0 epics touch disjoint areas; dedicated lanes auto-retire when done; repo Caretakers enter Sleep(None) with timer_seconds=0
when all KRs are done/blocked_human)." The spec file was unavailable; everything beyond that sentence is ASSUMED below.

## Laws (each returns `[{law, reason}]`, empty = ok; none raises, does IO or reads a clock)
- `law_one_repo_caretaker(request, registry)`: role `repo` is the default and valid; a second live repo Caretaker for the same repo is a
  violation; a repo-role request keyed by an epic id (key not `owner/name`, or not the repo) is a violation.
- `law_lane_only_for_disjoint_p0(request, registry)`: role `lane` needs >= 2 concurrent P0 epics of the repo with pairwise disjoint
  areas, the lane's `epic_id` among them, and no other live lane on it; the reason names the failed condition.
- `law_no_unchartered_caretaker(request)`: the charter must parse with `parse_okr_block`.
- `law_lane_auto_retires(caretaker, epic)` and `should_retire_lane(okr)`: a live lane whose KRs are all done (>= 1) must be retired.
- `decide_repo_sleep(okr_state)`: >= 1 KR and none open gives `{"kind": "Sleep", "until": None, "timer_seconds": 0}`, else None.
  A repo Caretaker is NOT retired: it sleeps and wakes when an event or a new epic arrives.
- `check_all(request, registry, okr_state)`: one-repo, lane, chartered, lane auto-retire, in that order.

Shapes (the single definition; the module docstring points here): request `{role, key, repo, epic_id, charter}`; registry `{caretakers: [{role, repo, epic_id, status}], epics: [{id, repo, priority, areas}]}`;
okr `{objective, krs: [{id, text, done, status}]}`. There is no per-epic Caretaker: an epic is an OKR block attached to a Caretaker.

## REMOVED
`law_caretaker_is_per_epic` (and its tests) is removed, with no alias: the owner reversed it; the default is one Caretaker per repo.

## ASSUMED
- ASSUMED: blocked_human is the marker `[!]` (reason: next to `[ ]` and `[x]`, visually a flag).
- ASSUMED: open is `[ ]` or no marker; done is `[x]`/`[X]` (reason: conservative, never sleeps or retires early).
- ASSUMED: an area is a path-area name as in `.spire/land.json` `areas[].paths`, carried in the epic's own `areas` list (reason: existing notion of area).
- ASSUMED: an epic with no areas is not disjoint from anything (reason: unknown scope fails toward no lane).
- ASSUMED: P0 means the epic's `priority` equals `P0` (reason: the order names P0 only).
- ASSUMED: "concurrent" means all P0 epics listed in the registry for that repo (reason: registry lists open epics).
- ASSUMED: a repo Caretaker key is `owner/name`; a lane key is repo plus lane id, `owner/name#<epic id>` (reason: order says keyed by repo).
- ASSUMED: a missing, null or non-`retired` status is live; a missing role is neither repo nor lane (reason: fail toward enforcing).
- ASSUMED: a malformed request is the single violation `malformed request` (reason: never raise).
- ASSUMED: laws only report; nothing sleeps or retires yet (reason: not wired).

## Where the wiring would go (not touched; needs the owner's explicit go on those sites)
`bin/switchboard/caretaker.py`, `bin/caretaker_config.py`, `bin/cloud_floor.py` (`AGENT_MODES`, role `caretaker`, the launch path),
`bin/switchboard/pins.py`, `bin/switchboard/checkpoint_reminders.py`, `fleetkit/fsm4/model.py`, `fleetkit/decisions/model.py`.
Likely sites: role selection in `bin/cloud_floor.py` (laws 1 and 2 before launch) and the epic-state refresh (retire, sleep).

## NOT verified
Against the real spec (unavailable); no Rust or Lean here. Guard classes were not run in the sandbox.
