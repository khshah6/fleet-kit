"""status_render: the concise default output of `fleet-switchboard status`: four column-aligned sections from data the status command already gathered.

Pure functions (no network, no clock, no file reads) except `collect_files`, which reads two small state files. `fleet-switchboard status --verbose`
prints the long legacy report instead."""
import importlib.util
import os

RECENT_CAP = 5
SYNC_MAX = 200
ACTIVE_STATES = ("running", "queued", "pending", "starting")
DONE_STATES = ("completed", "failed", "done", "error")


def _health():
    spec = importlib.util.spec_from_file_location("switchboard_health", os.path.join(os.path.dirname(os.path.realpath(__file__)), "switchboard_health.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _cell(value, limit=60):
    text = " ".join(str(value if value is not None else "").split())
    return text[:limit]


def table(rows, indent="  "):
    """Left-aligned columns, each as wide as its longest cell; the last column is not padded."""
    rows = [[_cell(c) or "-" for c in row] for row in rows]
    if not rows:
        return []
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    return [(indent + "  ".join(c.ljust(widths[i]) for i, c in enumerate(r))).rstrip() for r in rows]


def _section(title, lines):
    return [title] + lines


def is_caretaker(row):
    """True for a floor-live row that is a cloud Caretaker (an orchestrator), not an author or swarm worker. The one definition for floor rows; agent observations use fleet.role."""
    if not isinstance(row, dict):
        return False
    return row.get("mode") == "orchestrator" or row.get("agent") in ("caretaker", "orchestrator") or str(row.get("session") or row.get("name") or "").startswith("ct-")


def caretakers_section(agents, floor_rows=()):
    """`agents`: observation dicts ({"name", "status", "fleet": {...}}) whose role is caretaker; `floor_rows`: floor-live rows where is_caretaker holds."""
    rows = []
    named = {str(a.get("name")) for a in agents if isinstance(a, dict) and (a.get("fleet") or {}).get("role") == "caretaker"}
    for r in sorted((r for r in floor_rows if is_caretaker(r) and str(r.get("session") or r.get("name")) not in named), key=lambda r: str(r.get("session") or r.get("name"))):
        rows.append([r.get("session") or r.get("name"), r.get("repo"), _state(r) or r.get("status"), r.get("rounds", r.get("round"))])
    for seen in sorted((a for a in agents if isinstance(a, dict) and (a.get("fleet") or {}).get("role") == "caretaker"), key=lambda a: str(a.get("name"))):
        fleet = seen.get("fleet") or {}
        rows.append([seen.get("name"), fleet.get("repo"), seen.get("status"), fleet.get("rounds", fleet.get("round"))])
    if not rows:
        return _section("Caretakers", ["  none"])
    return _section("Caretakers", table([["NAME", "REPO", "STATE", "ROUNDS"]] + rows))


def _state(row):
    return str(row.get("state") or ("running" if row.get("busy") else "")).lower()


def _order(row):
    t = row.get("finished_at") or row.get("ended_at") or row.get("started_at")
    return t if isinstance(t, (int, float)) and not isinstance(t, bool) else 0


def workers_section(rows, cap=RECENT_CAP):
    """`rows`: the floor-live.json session rows. Running/queued first, then the last `cap` completed or failed ones."""
    total = len(rows)
    rows = [r for r in rows if isinstance(r, dict) and not is_caretaker(r)]
    active = [r for r in rows if _state(r) in ACTIVE_STATES]
    done = sorted((r for r in rows if _state(r) in DONE_STATES), key=_order)[-cap:] if cap else []
    if not active and not done:
        return _section("Active Cloud Workers", ["  none"])
    body = [[r.get("name"), r.get("repo"), _state(r), r.get("rounds", r.get("round")), "", ""] for r in active]
    body += [[r.get("name"), r.get("repo"), _state(r), r.get("rounds", r.get("round")), "rc=" + _cell(r.get("rc"), 10), "sha=" + _cell(r.get("landed_sha"), 12)]
             for r in done]
    running = sum(1 for r in active if _state(r) == "running")
    queued = sum(1 for r in active if _state(r) == "queued")
    other = len(active) - running - queued
    title = "Active Cloud Workers (%d running, %d queued%s)" % (running, queued, ", %d starting" % other if other else "")
    lines = _section(title, table([["NAME", "REPO", "STATE", "ROUNDS", "RC", "LANDED"]] + body))
    if total >= SYNC_MAX:
        lines.insert(1, "  (the Floor sync holds its maximum of %d sessions: older ones may be missing)" % SYNC_MAX)
    return lines


def _age(seconds):
    seconds = int(seconds)
    return "%ds" % seconds if seconds < 120 else "%dm" % (seconds // 60) if seconds < 7200 else "%dh" % (seconds // 3600)


def health_section(now, mtimes, local_operators=0, relay=None):
    """`relay`: {"ok", "source", "age_s"} probed by the caller, or None to judge by the relay mtime alone. One line for the cluster relay, one for floor-live (both through switchboard_health.check_freshness), and a local-operators line when there are any."""
    bad = dict(_health().check_freshness(now, mtimes))
    lines = []
    for label, key in (("cluster relay", "relay"), ("floor-live", "floor-live")):
        if key == "relay" and relay is not None:
            age = relay.get("age_s")
            if not relay.get("ok"):
                state = "missing"
            elif age is not None and age > _health().STALL_BOUND_S:
                state = "stale: %s old (via %s)" % (_age(age), relay.get("source"))
            else:
                state = "ok via %s%s" % (relay.get("source"), " (%s old)" % _age(age) if age is not None else "")
        elif key in bad:
            state = bad[key]
        else:
            state = "fresh (%s old)" % _age(now - mtimes[key])
        lines.append(label + "  " + state)
    width = max(len(x.split("  ")[0]) for x in lines + (["local operators"] if local_operators else []))
    out = ["  " + x.split("  ", 1)[0].ljust(width) + "  " + x.split("  ", 1)[1] for x in lines]
    if local_operators:
        out.append("  " + "local operators".ljust(width) + "  %d" % local_operators)
    return _section("Relay & Local Health", out)


def decisions_section(decisions):
    """One compact count line; zero counts and empty parts are left out."""
    d = decisions or {}
    if d.get("stale"):
        return _section("Decisions / Waiting", ["  " + _cell(d.get("message") or "decisions file is stale", 120)])
    tiers = d.get("by_tier") or {}
    parts = [("%d waiting on you" % (tiers.get("human", 0) if tiers else d.get("count", 0)), tiers.get("human", 0) if tiers else d.get("count", 0))]
    parts.append(("%d with the Chief of Staff" % tiers.get("cos", 0), tiers.get("cos", 0)))
    parts += [("%d with an orchestrator" % n, n) for t, n in sorted(tiers.items()) if t not in ("human", "cos")]
    parts.append(("%d unreadable source(s)" % d.get("errors", 0), d.get("errors", 0)))
    shown = [text for text, n in parts if n]
    return _section("Decisions / Waiting", ["  " + (", ".join(shown) if shown else "nothing waiting")])


def render_status(data):
    """`data`: {"agents": [observation dicts], "floor_rows": [...], "now": epoch, "mtimes": {"relay", "floor-live"}, "local_operators": int, "decisions": {...}}."""
    blocks = [caretakers_section(data.get("agents") or [], data.get("floor_rows") or []),
              workers_section(data.get("floor_rows") or []),
              health_section(data.get("now") or 0, data.get("mtimes") or {}, data.get("local_operators") or 0, data.get("relay")),
              decisions_section(data.get("decisions"))]
    return "\n\n".join("\n".join(b) for b in blocks)


def collect_files(state_dir):
    """(floor rows, mtimes) from the state directory: floor-live.json and the mtimes of relay and floor-live. Local reads only."""
    health = _health()
    rows, _problems = health._sessions(str(state_dir))
    mtimes = {}
    for name in health.NAMES:
        try:
            m = health._mtime(str(state_dir), name)
        except OSError:
            m = None
        if m is not None:
            mtimes[name] = m
    return rows, mtimes
