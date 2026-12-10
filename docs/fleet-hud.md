# Fleet HUD

## Velocity

`tools/fleet_hud_velocity.py` holds the pure functions behind the Velocity panel (`velocity`, `sparkline_text`, `need_you_badge`, `render_ascii`). Its module docstring is the one definition of the row fields, what marks a landing and how the numbers are derived; a number that cannot be known is `None`.

## Idle Caretakers

`python3 tools/switchboard_health.py STATE_DIR --json` reports the Caretakers it names in `idle_caretakers`, for the HUD to ring crimson once its panel reads them (not built yet). The docstring of `tools/switchboard_health.py` owns the rule, the bound, the output shape and the exit code.

## Tiles and keys

`tools/fleet_hud_tiles.py` holds the pure functions behind the Work Tile Grid and the Caretaker strip. The module docstring of `fleetkit/hud/tiles.py` is the one definition of the status mapping (the tool delegates to it); a landing is defined by `tools/fleet_hud_velocity.py`. A caretaker key (`caretaker_key` in `fleetkit/hud/tiles.py`) is a shape, a pulse flag and a colour, with no text.

## Inspector

The Findings tab is live: on selecting a tile or clicking the tab, the mod runs `fleet-switchboard floor findings <tile id>` once per tile (a failed fetch retries on the next click) and shows the redacted text in a scrolling body, clipped at 4000 characters. Failures show one `findings unavailable (...)` line. The Console tab works the same way through `fleet-switchboard floor console <tile id>` (one shared `loadTab` helper; `loading console…` while waiting, `console unavailable (...)` on failure). The Console tab loads when clicked. The Summary exit reason's fallback order lives in `tabBody` in the mod. Type sizes come from the `FS` constants at the top of `main.js`.

`tools/fleet_hud_inspector.py` is the pure data behind the Work Inspector; its module docstring owns the shape, the stage timeline and the clip rule.

## Herdr layout

`herdr/layouts/fleet-hud/` is the herdr layout and mod that draw the HUD (install steps in its README). Data flow: `fleet-switchboard hud --write` writes `state/hud.json` from `tools/fleet_hud_view.py`, and the mod reads that one file every few seconds. A missing file shows an empty HUD; an unreadable one shows an error line. `fleet-switchboard hud [--json] [--write]` (see "View-model CLI" below for its sources) builds the view with `tools/fleet_hud_view.py` (`build_view`), and prints an ASCII preview, the JSON, or (`--write`) writes `state/hud.json` atomically with mode 0600. The layout and mod have not been run under herdr (`herdr-app check` is still to do on the Mac), and the Work Inspector reads per-tile data from `hud.json` only when it carries `inspectors[tile_id]` (a follow-up). The root column holds the HUD band, herdr-app's own `tabs` mod (the tab bar; it ships with herdr-app, not in this repo, so only `herdr-app check` on the Mac can confirm the name) and the terminal, in that order. The layout JSON is the root node itself; the mod is `mods/fleet-hud/mod.json` (`{"place": "none", "size": 216}`, replacing `manifest.json`) plus a single `main.js`.

Hovering a tile highlights its owning Caretaker in the CARETAKERS card (the Caretaker named in the tile's `owner`, see `ownerOf` in the mod; the fill is `background`, as the theme has no `raised` key) and shows a preview card in the lower half of the WORK card in place of the legend: a title (the session name through `task_name`), a status pill, an `R<n>` round badge, then the Caretaker dot, repo, branch, short SHA or exit reason when present, and `Click to inspect`. The legend returns when the hover ends. The card sits in a reserved, constant-height slot (the legend fills the same box), every row clips instead of widening, and free text (exit reason, subtitle, repo, branch, task name) is cut with `truncate` to one line ending in `…`; the Work Inspector on click still shows the full text.

Clicking a Caretaker row opens the Caretaker Inspector in place of the band: a `[<- Grid]` button, the key, the name and `repo#issue`, with two tabs. `charter` shows the Purpose, up to four Success Criteria (then `+N more`), the open asks count and the state and rounds; the charter issue is read lazily with `gh issue view` (only when a `repo` and an `issue` are known) and parsed by the pure `parseCharter` in the mod (between its `charter:begin`/`charter:end` markers; fixtures in `tests/switchboard/fixtures/charter_cases.json`). `work` lists that Caretaker's work tiles; a click opens the Work Inspector, whose `[<- Grid]` returns to the Caretaker Inspector. A Caretaker with no issue shows `no charter issue linked`; a failed read shows `charter unavailable (<reason>)`.

Hovering a Caretaker row filters the WORK grid to that Caretaker's tiles (`visibleTiles`, the same ownership rule as the Work tab of the Caretaker Inspector) and the header reads `WORK · <name>` on the same truncated line; leaving the row restores all tiles. The row highlight is colour only and the grid keeps its box, so nothing shifts.

The WORK grid shows one tile per logical item (`tiles[]` is already grouped). When a tile has `prior_attempts`, up to three tiny muted pips (`dim`/`muted`, never the status fill) and a `+N` count sit under it; the pip row height is reserved for every tile, so nothing shifts. The hover card adds `attempt <N> · <K> prior failed` (just `attempt <N>` when none failed). The Work Inspector lists the prior attempts as muted clickable rows; clicking one shows that attempt's Findings and Console, with a `prior attempt · back to latest` line to return to the latest.

## View-model CLI

`fleet-switchboard hud [--json|--write]` merges `state/floor-live.json` with `GET /v1/floor/sessions?limit=200` (through `bin/floor_status.py`, 5 s at most, never raising), by session id: a session in both appears once, floor-live rows win for `name`/`agent`, controller rows for `state`, `round_num`, `landed_sha`, `updated_at`. A Caretaker is listed once, joined by session id (or by derived name for a controller-only row) and named as `merge_caretakers` in `tools/fleet_hud_view.py` documents (`ct-widget-api-p3ok` is `widget-api`). Each `caretakers[]` entry has `name`, `repo`, `issue` (the charter issue number, or null), `state`, `rounds`, `key` and `accent`. The data contract is `generated_at`, `caretakers`, `tiles`, `velocity`, `need_you`, `idle_caretakers`, the optional `swarm` (see Swarm panel) and two fields that say how complete the sessions are:

- `sessions_source`: `"floor-controller+floor-live"` when the fetch succeeded, `"floor-live"` when it did not (the view is partial).
- `fetch_error`: `null` on success, else one short line (error type and message, at most 120 characters, no URL, header or response body). The command also prints `hud: floor sessions not fetched (<ErrorType>); showing floor-live only` on stderr.

`tiles` lists one tile per task (retried attempts are grouped, see Grouped attempts); a failed, error or stopped session is the `stuck` status. A tile's border is the accent of the Caretaker whose `repo` equals the session's repo, else the Caretaker named like the branch prefix, else neutral. A Caretaker's key (colour, shape, pulse) is defined only by `caretaker_key` in `fleetkit/hud/tiles.py`; read its docstring.

## Grouped attempts

A retried item is one tile, not two or three. `work_key`, `group_attempts` and `work_tiles` in `fleetkit/hud/tiles.py` (which `tools/fleet_hud_tiles.py` delegates to) are the one definition (read their docstrings): the key, which attempt is newest, and the tile's `attempt` and `prior_attempts` fields. A consumer that does not know those fields ignores them. Grouping is display-only: the velocity numbers are computed from the raw rows.

## Swarm panel

`swarm` is `null` when `state/swarm.json` (written by the `swarm` CLI of the same feature, docs/swarm.md; missing, corrupt or wrong-typed reads as no swarm) is absent, else `{project, fetched_at, age_s, seats: [{id, role, task}], board, counts: {obs, ruled_out, claim, done}, cost}`: `board` holds the 8 newest entries as `{kind, text (clipped to 80), author}`, and `cost` carries `execution_cost`, `coordination_cost`, `coordination_share`, `cached_tokens`, `prompt_tokens`, `cache_hit_ratio` from `build_graph(...)["totals"]` (`bin/swarm_graph.py`) over the description in `state/swarm-description.json` (the same shape `status --swarm FILE` reads), else `null`. `build_view` does no I/O and returns `swarm: null`; `run` reads the files (`load_swarm`, never raising; a corrupt file prints one line on stderr and shows no panel). The mod draws a fixed-width (280) fourth card, `SWARM · <project>`, only when `swarm` is not null; the WORK card absorbs the width. It lists up to 2 seats (the card must fit the 216px band; the view carries all of them) (the block is headed `SEATS`, as the mod never shows an "active" label) (`+N more`), the newest 3 board entries as `[kind] text` in a muted colour per kind (never red), and, when `cost` is not null, `exec <x> · coord <y> (<p>%)` and `cache hit <r>%`.
