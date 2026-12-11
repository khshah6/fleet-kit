"""fleet_hud_view: the Fleet HUD view-model, composed from the landed HUD modules (no new rules here).

`build_view(rows, caretakers, now, health=None, budget=None)` is pure (no I/O, an unknown field is None; unreadable rows give an empty view). `rows` are Floor
controller rows or floor-live rows; the Caretaker rows (status_render.is_caretaker) become `caretakers`, the rest are the work tiles and the
velocity. `caretakers` optionally maps a repo to its owning Caretaker name (a Caretaker row of the same repo is the default owner).
`health` is an optional list of (name, reason) pairs from switchboard_health; without it the idle Caretakers are computed here.
`collect` is the I/O half: floor-live.json plus GET /v1/floor/sessions?limit=200 (bin/floor_status.py), merged by session id; a failed fetch
never raises and is named in the view (`sessions_source`, `fetch_error`). `run` is the CLI half: it prints or writes the view; a fault in it is raised, not hidden.
The model (merge, view, swarm panel) lives in `fleetkit/hud/view.py` and the public names delegate to it directly. The legacy bodies were deleted
(Phase 3, docs/fleetkit-cutover.md): an import failure of fleetkit raises ImportError, and a fleetkit failure at call time is raised as RuntimeError
with the type name and the text. Border of a tile: the Caretaker whose repo equals the session's repo, else the one named like the branch prefix, else neutral."""
import importlib.util
import json
import os
import sys
import threading


def _sibling(name, folder="."):
    spec = importlib.util.spec_from_file_location(name, os.path.join(os.path.dirname(os.path.realpath(__file__)), folder, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_tiles, _velocity, _render, _health = (_sibling(n) for n in ("fleet_hud_tiles", "fleet_hud_velocity", "status_render", "switchboard_health"))
LIMIT, TIMEOUT_S = _sibling("floor_status", "../bin").FETCH_LIMIT, 5
SWARM_FILE, SWARM_DESC_FILE = "swarm.json", "swarm-description.json"   # both in the state dir; the first is written by the `swarm` CLI
COST_KEYS = ("execution_cost", "coordination_cost", "coordination_share", "cached_tokens", "prompt_tokens", "cache_hit_ratio")


def _read_json(path):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError, RecursionError):
        return None


def load_swarm(state_dir):
    """The parsed state/swarm.json, or None when it is missing, corrupt or not the expected shape. Never raises."""
    try:
        data = _read_json(os.path.join(str(state_dir), SWARM_FILE))
        ok = (isinstance(data, dict) and isinstance(data.get("project"), str) and isinstance(data.get("seats"), list)
              and isinstance(data.get("board"), list) and isinstance(data.get("counts"), dict))
        if not ok and os.path.exists(os.path.join(str(state_dir), SWARM_FILE)):
            print("hud: %s is not a swarm file; showing no swarm panel" % SWARM_FILE, file=sys.stderr)
        return data if ok else None
    except Exception as err:
        print("hud: swarm file unreadable (%s); showing no swarm panel" % type(err).__name__, file=sys.stderr)
        return None


def _cost(state_dir):
    """The six cost totals of the swarm description in state/swarm-description.json (the same shape `status --swarm FILE` reads), or None."""
    try:
        desc = _read_json(os.path.join(str(state_dir), SWARM_DESC_FILE))
        if not isinstance(desc, dict):
            return None
        totals = _sibling("swarm_graph", "../bin").build_graph(desc)["totals"]
        return {k: totals.get(k) for k in COST_KEYS}
    except Exception as err:
        print("hud: swarm cost unavailable (%s); omitting the cost lines" % type(err).__name__, file=sys.stderr)
        return None


def _scrub(err):
    """One short line of an error message (fleetkit.hud.view._scrub)."""
    return _call("_scrub", err)


def _fetch(get):
    """Controller rows through floor_status.fetch_session_rows; never raises, gives up after TIMEOUT_S. Returns (rows, error text or None)."""
    box = {}

    def work():
        try:
            box["rows"] = _sibling("floor_status", "../bin").fetch_session_rows(get, limit=LIMIT)
        except BaseException as err:   # noqa: BLE001 - any failure is a named partial view
            box["error"] = "%s: %s" % (type(err).__name__, _scrub(err))
    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(TIMEOUT_S)
    if "rows" in box:
        return box["rows"], None
    return [], box.get("error") or "TimeoutError: no answer in %ds" % TIMEOUT_S


_FLEETKIT_HUD_VIEW = []   # [module] once resolved (docs/fleetkit-cutover.md); tests reset it by slice assignment


def _fleetkit_hud_view():
    """fleetkit.hud.view; ImportError with the real cause when it does not import. Resolved once."""
    if _FLEETKIT_HUD_VIEW:
        return _FLEETKIT_HUD_VIEW[0]
    root = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    for attempt in (1, 2):
        try:
            found = __import__("fleetkit.hud.view", fromlist=["merge"])
            break
        except ImportError as err:
            if attempt == 2 or root in sys.path:
                raise _import_error(err, root) from err
            sys.path.insert(0, root)
        except Exception as err:   # a SyntaxError or a fault inside a fleetkit module: said as it is, not as a missing directory
            raise _import_error(err, root) from err
    _FLEETKIT_HUD_VIEW.append(found)
    return found


def _import_error(err, root):
    missing = isinstance(err, ModuleNotFoundError) and str(getattr(err, "name", "")).startswith("fleetkit")
    return ImportError("fleetkit.hud.view is required and did not import (%s: %s)%s"
                       % (type(err).__name__, err, "; fleetkit/ directory missing next to tools/ (%s/fleetkit)" % root if missing else ""))


def _stderr_line(text):
    print(text, file=sys.stderr)


def _call(name, *args, **kwargs):
    """The fleetkit.hud.view function `name`; a failure of it is raised as RuntimeError('<type>: <text>') from the original."""
    mod = _fleetkit_hud_view()
    try:
        return getattr(mod, name)(*args, **kwargs)
    except Exception as err:
        raise RuntimeError("fleetkit.hud.view.%s failed: %s: %s" % (name, type(err).__name__, err)) from err


LIVE_ONLY, BOTH = _fleetkit_hud_view().LIVE_ONLY, _fleetkit_hud_view().BOTH


def merge_caretakers(rows):
    """One row per Caretaker, by session id (fleetkit.hud.view.merge_caretakers)."""
    return _call("merge_caretakers", rows)


def swarm_view(swarm, now, cost=None):
    """The `swarm` key of the view (fleetkit.hud.view.swarm_view; its fault note goes to stderr)."""
    return _call("swarm_view", swarm, now, cost, note=_stderr_line)


def merge(live, controller):
    """Worker sessions by id, once each (fleetkit.hud.view.merge)."""
    return _call("merge", live, controller)


def build_view(rows, caretakers, now, health=None, budget=None, source=LIVE_ONLY, error=None):
    """The view-model (fleetkit.hud.view.build_view, given the sibling `velocity` and `check_idle_caretakers`; its fault note goes to stderr)."""
    return _call("build_view", rows, caretakers, now, health, budget, source, error,
                 velocity=_velocity.velocity, idle=_health.check_idle_caretakers, note=_stderr_line)


def _build(rows, caretakers, now, health, budget, source=LIVE_ONLY, error=None):
    """The unguarded builder: a fault is raised (fleetkit.hud.view._build)."""
    return _call("_build", rows, caretakers, now, health, budget, source, error, _velocity.velocity, _health.check_idle_caretakers)


def collect(state_dir, get):
    """(rows, source, error): floor-live.json merged with the controller's sessions; without `get` or on a failed fetch, floor-live only."""
    live = _render.collect_files(state_dir)[0]
    if get is None:
        return live, LIVE_ONLY, None
    fetched, error = _fetch(get)
    if error:
        print("hud: floor sessions not fetched (%s); showing floor-live only" % error.split(":")[0], file=sys.stderr)
        return live, LIVE_ONLY, error
    return merge(live, fetched), BOTH, None


def run(state_dir, now, as_json, write, write_private, get=None):
    """Collect, build and print or write the view ('' after --write, which writes hud.json through `write_private`)."""
    rows, source, error = collect(state_dir, get)
    view = _build(rows, {}, now, None, None, source, error)   # not build_view: a fault here is raised to the command, never published as an empty HUD
    swarm = load_swarm(state_dir)
    view["swarm"] = swarm_view(swarm, now, _cost(state_dir) if swarm else None)
    text = json.dumps(view, indent=2, sort_keys=True)
    if write:
        write_private(os.path.join(str(state_dir), "hud.json"), text + "\n")
        return ""
    if as_json:
        return text
    return "%s\ntiles: %d  caretakers: %d" % (_velocity.render_ascii(view["velocity"]), len(view["tiles"]), len(view["caretakers"]))
