"""Turn and token enrichment of a trace (ask #2, Phase 2). Standard library only; the OpenCode v2 client is handed in, never imported.

A worker span gains two attributes (`usage`, not `tokens`: the redaction replaces any key named like a credential), `turns` (assistant messages) and `usage` (`input`, `output`, `reasoning`, `cache_read`, `cache_write`, `total`),
read from the worker's session. Nothing in the span schema changes: they are keys of the open `attributes` mapping, applied when a trace is read.

When a figure is read (never on the hot path of a daemon pass):

- once when a worker RETIRES (`snapshot_retire`): the counts are written to `state/traces/<repo>_<ask>.enrich.json` (mode 0600). A worker that is
  already in that file is never asked about again, so a retired worker's ask makes no v2 call. When v2 cannot answer, an `unavailable` entry is
  written instead, so the miss is not retried either;
- lazily on the cold path (`cold_entries`, the `trace` command): a worker that is neither cached nor retired is asked once, for that command only
  (nothing is cached for a live worker: its figures still move).

A missing or unreachable client is "no enrichment" with a one-line note, never an error. Every function here is fail-open and never raises.
"""
from __future__ import annotations

import json
import math
import os
import stat
import time

from . import model, store

SUFFIX = ".enrich.json"
PAGE = 200                 # one message page: a worker with more assistant messages than this is `partial`
CACHE_MAX_BYTES = 256 * 1024
KEYS = ("input", "output", "reasoning", "cache_read", "cache_write")


def _num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def summarise_messages(messages, page=PAGE):
    """{"turns", "usage", "partial"} over assistant messages (the shape of a v2 message: `tokens` {input, output, reasoning, cache {read, write}}). Pure."""
    totals, turns = dict.fromkeys(KEYS, 0), 0
    for message in messages if isinstance(messages, list) else ():
        if not isinstance(message, dict) or message.get("type", "assistant") != "assistant":
            continue
        turns += 1
        tokens = message.get("tokens") if isinstance(message.get("tokens"), dict) else {}
        cache = tokens.get("cache") if isinstance(tokens.get("cache"), dict) else {}
        for key, value in (("input", tokens.get("input")), ("output", tokens.get("output")), ("reasoning", tokens.get("reasoning")),
                           ("cache_read", cache.get("read")), ("cache_write", cache.get("write"))):
            if _num(value):
                totals[key] += int(value)
    totals["total"] = sum(totals[k] for k in KEYS)
    return {"turns": turns, "usage": totals, "partial": isinstance(messages, list) and len(messages) >= page}


def query(v2, session):
    """(entry, note): one `message_list` call of the worker's assistant messages. entry is None with a one-line note when there is no client, no session
    or the call fails. Never raises."""
    if v2 is None:
        return None, "no OpenCode v2 client: turn counts and usage are not shown"
    if not isinstance(session, str) or not session:
        return None, "no session is known for the worker: its turn counts and usage are not shown"
    try:
        page = v2.message_list(session, limit=PAGE, type="assistant")
    except Exception as err:
        return None, "OpenCode v2 is not reachable (%s): turn counts and usage are not shown" % type(err).__name__
    if not isinstance(page, list):
        return None, "OpenCode v2 gave no message list: turn counts and usage are not shown"
    return summarise_messages(page), None


# -- the cache of retired workers

def cache_path(state_dir, repo, ask):
    return os.path.join(store.traces_dir(state_dir), store.file_stem(repo, ask) + SUFFIX)


def read_cache(state_dir, repo, ask):
    """{agent: entry} from the ask's cache file; {} when it is missing, a link, not a regular file, too large or corrupt."""
    try:
        fd = os.open(cache_path(state_dir, repo, ask), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        return {}
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return {}
        raw = os.read(fd, CACHE_MAX_BYTES + 1)
    except OSError:
        return {}
    finally:
        os.close(fd)
    try:
        data = json.loads(raw[:CACHE_MAX_BYTES].decode("utf-8")) if len(raw) <= CACHE_MAX_BYTES else None
    except (ValueError, UnicodeDecodeError):
        return {}
    agents = data.get("agents") if isinstance(data, dict) else None
    return {k: v for k, v in agents.items() if isinstance(k, str) and isinstance(v, dict)} if isinstance(agents, dict) else {}


def _prune(directory, now, days=store.RETENTION_DAYS):
    try:
        for name in os.listdir(directory):
            if name.endswith(SUFFIX):
                path = os.path.join(directory, name)
                info = os.lstat(path)
                if stat.S_ISREG(info.st_mode) and now - info.st_mtime > days * 86400:
                    os.unlink(path)
    except OSError:
        pass


def write_entry(state_dir, repo, ask, agent, entry, now):
    """Add one agent's entry to the ask's cache file (read, change, replace; mode 0600). True when written. Never raises."""
    try:
        path = cache_path(state_dir, repo, ask)
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        agents = read_cache(state_dir, repo, ask)
        agents[str(agent)] = dict(entry, at=int(now))
        tmp = path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            os.write(fd, json.dumps({"v": 1, "agents": agents}, sort_keys=True).encode("utf-8"))
        finally:
            os.close(fd)
        os.replace(tmp, path)
        _prune(os.path.dirname(path), now)
        return True
    except Exception:
        return False


def snapshot_retire(state_dir, v2, repo, ask, agent, session, now):
    """At a worker's retirement: ask v2 once and cache the counts (or an `unavailable` entry, so a retired worker is never asked about again).
    A worker already cached is left alone. Returns the line to say, or None. Never raises."""
    try:
        if str(agent) in read_cache(state_dir, repo, ask):
            return None
        entry, note = query(v2, session)
        write_entry(state_dir, repo, ask, agent, entry if entry is not None else {"unavailable": note}, now)
        return note
    except Exception:
        return None


# -- reading

def worker_agents(trace):
    """The agent names of a stitched trace's worker spans."""
    return sorted({(s.get("attributes") or {}).get("agent") for s in trace.get("spans", ()) if s.get("kind") == model.WORKER
                   and isinstance((s.get("attributes") or {}).get("agent"), str)})


def cold_entries(trace, state_dir, repo, ask, v2_factory=None, session_of=None, retired=()):
    """({agent: entry}, [notes]) for the workers of `trace`. A cached worker is read from the file; a worker in `retired` and not cached is not asked
    (no entry); any other worker is asked once through `v2_factory()` (called at most once, and only when someone needs it). Never raises."""
    entries, notes = {}, []
    try:
        cached = read_cache(state_dir, repo, ask)
        client, made = None, False
        for agent in worker_agents(trace):
            if agent in cached:
                entries[agent] = cached[agent]
                continue
            if agent in retired:
                continue
            if not made:
                made = True
                try:
                    client = v2_factory() if v2_factory is not None else None
                except Exception as err:
                    notes.append("OpenCode v2 is not reachable (%s): turn counts and usage are not shown" % type(err).__name__)
                    break
            session = session_of(agent) if session_of is not None else None
            entry, note = query(client, session)
            if entry is not None:
                entries[agent] = dict(entry, live=True)
            elif note and note not in notes:
                notes.append(note)
    except Exception:
        pass
    return entries, notes[:1]


def apply(trace, entries):
    """Put `turns` and `usage` on the worker spans of `trace` (in place; an `unavailable` entry adds nothing)."""
    for span in trace.get("spans", ()):
        entry = entries.get((span.get("attributes") or {}).get("agent")) if span.get("kind") == model.WORKER else None
        if entry and "turns" in entry and isinstance(entry.get("usage"), dict):
            span["attributes"] = dict(span.get("attributes") or {}, turns=entry["turns"], usage=entry["usage"])
    return trace


def render_lines(entries, scrub=str):
    """Text lines for the summary: one per worker with figures. [] when there are none."""
    rows = [(a, e) for a, e in sorted(entries.items()) if isinstance(e, dict) and "turns" in e and isinstance(e.get("usage"), dict)]
    if not rows:
        return []
    out = ["", "turns and tokens (read from OpenCode v2)"]
    for agent, entry in rows:
        tokens = entry["usage"]
        out.append("  %-24s %5d turns  %10d tokens (in %d, out %d, reasoning %d, cache %d)%s%s" % (
            scrub(agent)[:24], entry["turns"], tokens.get("total", 0), tokens.get("input", 0), tokens.get("output", 0), tokens.get("reasoning", 0),
            tokens.get("cache_read", 0) + tokens.get("cache_write", 0), "  (first page only)" if entry.get("partial") else "", "  (live)" if entry.get("live") else ""))
    return out
