"""floor_status: read-only views of the Floor author sessions, behind `fleet-switchboard floor status|findings`.

Client side only: the switchboard serves GET /v1/floor/sessions GET /v1/floor/sessions/<id>/findings and GET /v1/floor/sessions/<id>/console.
A transport is a callable `get(path) -> dict` that raises an error with a `status` attribute (HTTP status or None) when the call fails."""
import sys


class FloorStatusError(Exception):
    """A one-line message for the person; `main` prints it and exits 1."""


def _text(value, limit=200):
    return " ".join(str(value if value is not None else "-").split())[:limit] or "-"


FETCH_LIMIT = 200  # the in-cluster proxy's maximum for `limit`
TRUNCATED_NOTE = "the controller answered its maximum (%d sessions): older sessions may not be listed" % FETCH_LIMIT


def sessions_path(limit=FETCH_LIMIT):
    """`/v1/floor/sessions?limit=<n>`, n clamped to 1..FETCH_LIMIT."""
    return "/v1/floor/sessions?limit=%d" % max(1, min(FETCH_LIMIT, limit if isinstance(limit, int) else FETCH_LIMIT))


def fetch_session_rows(get, repo=None, limit=None):
    """GET sessions_path(limit) (FETCH_LIMIT when None) through `get` and return the session dicts; raises FloorStatusError (404 included)."""
    return session_rows(_fetch(get, sessions_path(FETCH_LIMIT if limit is None else limit)), repo)


def live_sessions(get, err_out=None):
    """The sessions of `get` keyed by session id, in the shape the Floor watch reads (state, worker, title, repo, issue, branch, busy, agent, mode, rounds, started_at).
    A failed read (404 included) warns once on `err_out` (default stderr) and gives {}."""
    try:
        rows = fetch_session_rows(get)
    except FloorStatusError as err:
        print("floor_watch_sync: the Floor session list was not read (%s)" % _text(err, 160), file=err_out or sys.stderr)
        return {}
    if len(rows) >= FETCH_LIMIT:
        print("floor_watch_sync: " + TRUNCATED_NOTE, file=err_out or sys.stderr)
    out = {}
    for row in rows:
        f = _fields(row)
        key = f["id"]
        if isinstance(key, str) and key:
            name = row.get("name") or row.get("title") or key
            out[key] = {"state": f["state"], "worker": name, "title": row.get("title") or name, "repo": f["repo"],
                        "issue": row.get("issue"), "branch": f["ref"], "busy": row.get("busy", f["state"] not in _FINISHED),
                        "agent": row.get("agent"), "mode": row.get("mode"), "rounds": f["round"],
                        "started_at": row.get("started_at") or row.get("updated_at"),
                        "landed_sha": row.get("landed_sha"), "error": row.get("reason") if f["state"] == "failed" else None, "session": key}
    return out


_FINISHED = ("landed", "completed", "merged", "done", "failed", "retired", "cancelled", "canceled", "closed", "abandoned")


def _fields(row):
    """One reading of a session row, the controller's shape or the older one: id, repo, ref, state, round, sha."""
    rounds = row.get("rounds") if isinstance(row.get("rounds"), int) else row.get("round_num", row.get("round"))
    return {"id": row.get("session_id") or row.get("work_id") or row.get("session") or row.get("id") or row.get("name"), "repo": row.get("repo"),
            "ref": row.get("ref") or row.get("branch"), "state": row.get("state"), "round": rounds, "sha": row.get("landed_sha") or row.get("candidate_sha")}


_FLEETKIT_FLOOR_STATUS = []   # [module] once resolved (docs/fleetkit-cutover.md, Phase 3: no legacy bodies); tests reset it by slice assignment


def _fleetkit_floor_status():
    """fleetkit.floor.status. Resolved once; an import failure is loud and names its real cause (ImportError)."""
    if _FLEETKIT_FLOOR_STATUS:
        return _FLEETKIT_FLOOR_STATUS[0]
    import os.path as _p
    found = None
    try:
        for attempt in (1, 2):
            try:
                found = __import__("fleetkit.floor.status", fromlist=["session_rows"])
                break
            except ImportError:
                root = _p.dirname(_p.dirname(_p.realpath(__file__)))
                if attempt == 2 or root in sys.path:
                    raise
                sys.path.insert(0, root)
    except Exception as err:
        if isinstance(err, ModuleNotFoundError) and getattr(err, "name", None) == "fleetkit":
            raise ImportError("fleetkit.floor.status cannot be imported (%s: %s): the fleetkit/ directory is missing; it must sit next to bin/ (reinstall the kit with fleetkit/ beside bin/)" % (type(err).__name__, err)) from err
        raise ImportError("fleetkit.floor.status cannot be imported (%s: %s)" % (type(err).__name__, err)) from err
    _FLEETKIT_FLOOR_STATUS.append(found)
    return found


def _via_fleetkit_fks(name, *args):
    """Call the fleetkit function of that name. A fleetkit FloorStatusError becomes the daemon's with the same message; any other failure propagates as raised."""
    try:
        return getattr(_fleetkit_floor_status(), name)(*args)
    except Exception as err:
        if type(err).__name__ == "FloorStatusError":
            raise FloorStatusError(str(err)) from None
        raise


def session_rows(answer, repo=None):
    return _via_fleetkit_fks("session_rows", answer, repo)


def format_status_rows(answer, repo=None):
    return _via_fleetkit_fks("format_status_rows", answer, repo)


def format_findings(answer):
    return _via_fleetkit_fks("format_findings", answer)


def format_console(answer):
    return _via_fleetkit_fks("format_console", answer)


def session_path(session_id, suffix=""):
    return _via_fleetkit_fks("session_path", session_id, suffix)


def _fetch(get, path):
    try:
        return get(path)
    except FloorStatusError:
        raise
    except Exception as err:
        if getattr(err, "status", None) == 404:
            raise FloorStatusError("floor: not available on this switchboard") from None
        raise FloorStatusError("floor: " + _text(err)) from None


def _run(out, action):
    try:
        action()
    except FloorStatusError as err:
        out(str(err), True)
        return 1
    return 0


def _repo_key(value):
    """A repository name for comparing: owner/repo, lower case, from a bare name or a URL form (scheme, host, `.git`, trailing slash dropped)."""
    text = str(value or "").strip().lower()
    for prefix in ("https://", "http://", "ssh://", "git@"):
        if text.startswith(prefix):
            text = text[len(prefix):]
    text = text.rstrip("/")
    if text.endswith(".git"):
        text = text[:-4]
    if "/" in text and (text.split("/", 1)[0] == "github.com" or "." in text.split("/", 1)[0] or ":" in text.split("/", 1)[0]):
        text = text.split("/", 1)[1]
    return text.replace(":", "/", 1) if text.count("/") == 0 and ":" in text else text


def status(get, repo, out, limit=10, active_only=False, as_json=False):
    """`floor status [--repo R]`: lines go to `out`. The repo filter (case-insensitive; owner/repo or a URL) and `active_only` apply before `limit` (None = all). Returns the exit code."""
    def action():
        rows = fetch_session_rows(get)
        fetched = len(rows)
        maybe_truncated = fetched >= FETCH_LIMIT
        if repo:
            rows = [r for r in rows if _repo_key(r.get("repo")) == _repo_key(repo)]
        if active_only:
            rows = [r for r in rows if _fields(r)["state"] not in _FINISHED]
        total = len(rows)
        shown = rows if limit is None else rows[:max(0, limit)]
        if as_json:
            import json
            out(json.dumps({"sessions": shown, "total": total, "shown": len(shown),
                                  "fetched": fetched, "maybe_truncated": maybe_truncated}))
            return
        if not shown:
            out("no floor sessions for %s" % _text(repo) if repo else "no floor sessions")
            return
        key = _repo_key(repo)
        for line in format_status_rows({"sessions": [dict(r, repo=key) for r in shown] if repo else shown}, key if repo else None):
            out(line)
        if len(shown) < total:
            out("showing %d of %d sessions (use --all)" % (len(shown), total))
        if maybe_truncated:
            out(TRUNCATED_NOTE)
    return _run(out, action)


def findings(get, session_id, out):
    """`floor findings ID`: the id is checked before any call. Returns the exit code."""
    return _run(out, lambda: out(format_findings(_fetch(get, session_path(session_id, "/findings")))))


def console(get, session_id, out):
    """`floor console ID`: the same id check and client as findings. Returns the exit code."""
    return _run(out, lambda: out(format_console(_fetch(get, session_path(session_id, "/console")))))
