"""Ask-level tracing for the daemon (ask #2, Phase 1; Phase 2 adds `snapshot_retire` and the lazy turn and token figures of `run_cli`): turns what each pass has ALREADY read into spans, and serves `fleet-switchboard trace`.

The pure model, store, stitcher and summary are `fleetkit/trace/` (imported once, guarded). This module is the glue and holds the policy:

- `Tracer.tick(discovery, now)` runs at the end of a pass over the observations the pass already holds. It makes NO `gh` call, NO OpenCode call and
  reads no file except, once per ask per daemon start, that ask's own trace file (to close a span a restart left open). Per agent with a repo and an
  issue it keeps an `ask` root span, an `orchestrator` span for the agent it reports to, a `worker` span, and one phase span at a time under the
  worker: `active` (working), `blocked.human` (an open permission or question), `blocked.ended_turn` (blocked with nothing open). A span is
  written when it opens and again when it closes; lines are buffered and appended once per file per pass (mode 0600, no fsync).
- `note_judge(...)` records a `blocked.judge` span AFTER the judge's reply (start = reply time minus the latency the judge measured).
- `wait.ci` and `wait.env` are in the schema and in `note_wait`; no daemon pass names them yet.
- Every entry point is fail-open: an exception is counted and shown once as a short line by the caller, never raised into a pass.
- Text is cleaned with the caller's `scrub` (the entry's `redact` and `redact_command_text`) before it is buffered, and again by the renderer.
- `Tracer.maintain(now, closed_stems)` applies retention at most once an hour: 30 days, 10 MB per ask, gzip when the ask is closed.
Nothing here posts to GitHub.
"""
import os
import sys
import threading

_FLEETKIT_TRACE = []   # [(model, store, stitch, summary, enrich, waterfall)] once resolved


def _fleetkit_trace():
    """fleetkit.trace.*. Resolved once. A missing fleetkit/ directory is an ImportError that says so: never silent."""
    if _FLEETKIT_TRACE:
        return _FLEETKIT_TRACE[0]
    here = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    roots = [d for d in (here, os.path.dirname(here)) if os.path.isdir(os.path.join(d, "fleetkit"))]
    if not roots:
        raise ImportError("fleetkit/ is missing: no fleetkit directory next to bin/ (looked in %s); tracing needs it" % here)
    found = None
    for attempt in (1, 2):
        try:
            found = tuple(__import__("fleetkit.trace." + name, fromlist=["x"]) for name in ("model", "store", "stitch", "summary", "enrich", "waterfall"))
            break
        except ImportError:
            if attempt == 2 or roots[0] in sys.path:
                raise
            sys.path.insert(0, roots[0])
    _FLEETKIT_TRACE.append(found)
    return found


MAINTAIN_SECONDS = 3600
GONE_PASSES = 3          # an agent missing from this many passes in a row has ended (one bad look must not end its spans)
NAME_MAX = 120


def phase_of(status, block_kind):
    """The phase span kind of an observed agent: `active`, `blocked.human`, `blocked.ended_turn`, or None (idle: no phase)."""
    model = _fleetkit_trace()[0]
    if status == "working":
        return model.ACTIVE
    if status == "blocked":
        return model.BLOCKED_ENDED if block_kind == "ended turn" else model.BLOCKED_HUMAN
    return None


class Tracer:
    """One per daemon. `scrub(value)` cleans a string or a mapping; `kind_of(observation)` is the block kind (the daemon's `hold_kind_code`);
    `repo_of(observation)` is the repository of the agent's ask or None; `boss_of(discovery, observation)` is the agent it reports to (the daemon's `boss_name`: the one reader of a boss)."""

    def __init__(self, state_dir, scrub, kind_of, repo_of, boss_of, enabled=True):
        self.model, self.store, self.stitch, self.summary = _fleetkit_trace()[:4]
        self.state_dir, self.scrub, self.kind_of, self.repo_of, self.boss_of, self.enabled = state_dir, scrub, kind_of, repo_of, boss_of, enabled
        self.buffer = self.store.Buffer(state_dir)
        self.asks = {}            # (repo, issue) -> {"agents": {name: state}, "root": record, "adopted": bool}
        self.root_starts = {}     # (repo, issue) -> the epoch seconds its root span began, kept so a reopened root keeps its start
        self.next_maintain = 0.0
        self.errors = 0
        self.lock = threading.Lock()

    # -- writing

    def _emit(self, ask, record):
        record = dict(record, name=self.scrub(record["name"])[:NAME_MAX], attributes=self.scrub(record.get("attributes") or {}))
        self.buffer.add(ask[0], ask[1], record)

    def _ask_state(self, ask, now):
        state = self.asks.get(ask)
        if state is None:
            trace = self.model.trace_id(*ask)
            state = {"agents": {}, "trace": trace, "adopted": False, "root": None}
            self.asks[ask] = state
            self._adopt(ask, state, now)
        return state

    def _adopt(self, ask, state, now):
        """A daemon restart leaves open spans in the file: close them at the file's last write, marked `interrupted`. One bounded read per ask."""
        state["adopted"] = True
        records, _, found = self.store.read_records(self.state_dir, ask[0], ask[1])
        if not found:
            return
        last = max([r["end_unix_nano"] for r in records if r.get("end_unix_nano")] + [r["start_unix_nano"] for r in records] or [0]) / 1e9
        latest = {}
        for record in records:
            latest[record["span_id"]] = record
        for record in latest.values():
            if record.get("end_unix_nano") is None and record.get("kind") != self.model.ASK:
                fixed = self.model.closed(record, max(last, record["start_unix_nano"] / 1e9), "error")
                fixed["attributes"] = dict(fixed.get("attributes") or {}, interrupted=True)
                self.buffer.add(ask[0], ask[1], fixed)

    def _ensure_root(self, ask, state, now):
        if state["root"] is None:
            state["root"] = self.model.make_span(state["trace"], "ask", self.model.ask_key(*ask), self.model.ASK, self.root_starts.get(ask, now),
                                                 attributes={"repo": ask[0], "ask": ask[1]})
            if len(self.root_starts) > 2000:
                self.root_starts.clear()
            self.root_starts[ask] = state["root"]["start_unix_nano"] / 1e9
            self._emit(ask, state["root"])
        return state["root"]

    def _ensure_orchestrator(self, ask, state, name, now):
        key = "agent:" + name
        known = state["agents"].get(name)
        if known is None or known.get("span") is None:
            root = self._ensure_root(ask, state, now)
            span = self.model.make_span(state["trace"], key, name, self.model.ORCHESTRATOR, now, parent=root["span_id"], attributes={"agent": name, "role": "orchestrator"})
            state["agents"][name] = dict(known or {"missed": 0, "phase": None}, span=span, role="orchestrator", seen=now, observed=bool(known and known.get("observed")))
            self._emit(ask, span)
        return state["agents"][name]["span"]

    def _open_phase(self, ask, state, agent, kind, now, detail=None):
        parent = agent["span"]["span_id"]
        key = "%s:%s:%d" % (agent["span"]["span_id"], kind, self.model.nanos(now))
        attrs = {"agent": agent["span"]["attributes"].get("agent")}
        attrs.update(detail or {})
        span = self.model.make_span(state["trace"], key, kind, kind, now, parent=parent, attributes=attrs)
        agent["phase"] = span
        self._emit(ask, span)

    def _close(self, ask, agent_key, state, now, field="phase", status="ok"):
        agent = state["agents"][agent_key]
        record = agent.get(field)
        if record is not None:
            self._emit(ask, self.model.closed(record, now, status))
            agent[field] = None

    # -- the pass

    def tick(self, discovery, now):
        """Fold one pass's observations in. Returns the number of lines written. Never raises."""
        if not self.enabled:
            return 0
        try:
            with self.lock:
                self._tick(discovery, now)
                return self.buffer.flush()
        except Exception:
            self.errors += 1
            self.buffer.pending.clear()
            return 0

    def _tick(self, discovery, now):
        seen = {}
        for observation in list(getattr(discovery, "agents", {}).values()):
            fleet = getattr(observation, "fleet", None) or {}
            issue = fleet.get("issue")
            repo = self.repo_of(observation)
            if getattr(observation, "problem", None) or isinstance(issue, bool) or not isinstance(issue, int) or not repo or not isinstance(repo, str):
                continue
            seen.setdefault((repo, issue), []).append(observation)
        for ask, observations in seen.items():
            state = self._ask_state(ask, now)
            root = self._ensure_root(ask, state, now)
            for observation in observations:
                self._fold_agent(ask, state, root, observation, now, discovery)
        for ask, state in list(self.asks.items()):
            present = {o.name for o in seen.get(ask, ())}
            for name in list(state["agents"]):
                agent = state["agents"][name]
                if name in present or not agent.get("observed"):
                    continue
                agent["missed"] += 1
                if agent["missed"] >= GONE_PASSES:
                    self._end_agent(ask, state, name, agent["seen"])
            if state["agents"] and not any(a.get("observed") for a in state["agents"].values()):
                for name in list(state["agents"]):   # only spans made on demand are left (an orchestrator named by a worker that is gone)
                    self._end_agent(ask, state, name, now)
        for ask in [a for a, s in self.asks.items() if not s["agents"]]:
            state = self.asks.pop(ask)   # nobody left on this ask: its root ends (a later agent reopens it with the same start)
            if state["root"] is not None:
                self._emit(ask, self.model.closed(state["root"], now))

    def _end_agent(self, ask, state, name, when):
        self._close(ask, name, state, when)
        agent = state["agents"].pop(name)
        if agent.get("span") is not None:
            self._emit(ask, self.model.closed(agent["span"], when))

    def _fold_agent(self, ask, state, root, observation, now, discovery):
        fleet = observation.fleet or {}
        name = str(observation.name)
        role = fleet.get("role") if isinstance(fleet.get("role"), str) else "worker"
        boss = self.boss_of(discovery, observation)
        agent = state["agents"].get(name)
        if agent is None or agent.get("span") is None or not agent.get("observed"):
            parent = root["span_id"]
            if role != self.model.ORCHESTRATOR and isinstance(boss, str) and boss and boss != name:
                parent = self._ensure_orchestrator(ask, state, boss, now)["span_id"]
            kind = self.model.ORCHESTRATOR if role == self.model.ORCHESTRATOR else self.model.WORKER
            if agent is not None and agent.get("span") is not None:   # the orchestrator span made on demand: now observed
                agent["observed"], agent["missed"], agent["seen"] = True, 0, now
            else:
                span = self.model.make_span(state["trace"], "agent:" + name, name, kind, now, parent=parent, attributes={"agent": name, "role": role})
                agent = {"span": span, "phase": None, "role": role, "missed": 0, "seen": now, "observed": True}
                state["agents"][name] = agent
                self._emit(ask, span)
        agent["missed"], agent["seen"] = 0, now
        block = self.kind_of(observation) if getattr(observation, "status", None) == "blocked" else None
        want = phase_of(getattr(observation, "status", None), block)
        have = agent["phase"]["kind"] if agent.get("phase") else None
        if want != have:
            self._close(ask, name, state, now)
            if want is not None:
                self._open_phase(ask, state, agent, want, now, {"block": block} if block else None)

    def ask_of_agent(self, name):
        """(repo, issue) of the ask this tracer last saw `name` work on, or None. Memory only: no read."""
        for ask, state in self.asks.items():
            if name in state["agents"]:
                return ask
        return None

    # -- other writers

    def maintain(self, now, closed_asks=()):
        """Retention, at most once an hour. `closed_asks` is a set of (repo, issue) the daemon already knows closed (no new read). Never raises."""
        if not self.enabled or now < self.next_maintain:
            return []
        self.next_maintain = now + MAINTAIN_SECONDS
        try:
            stems = {self.store.file_stem(repo, issue) for repo, issue in closed_asks}
            live = {self.store.file_stem(*ask) for ask, state in self.asks.items() if state["agents"]}
            return self.store.run_retention(self.state_dir, now, stems - live)
        except Exception:
            self.errors += 1
            return []


def _write_one(state_dir, scrub, repo, ask_number, agent_name, kind, started, ended, attrs):
    """One finished span of `kind` under the agent's worker span (or the ask root when no agent), by deterministic ids only: it never re-writes the root or the
    worker span, so a writer that is not the daemon's pass cannot move their start. Returns True when a line was written. Never raises."""
    try:
        model, store = _fleetkit_trace()[:2]
        ask = (repo, int(ask_number))
        trace = model.trace_id(*ask)
        parent = model.span_id(trace, "agent:" + str(agent_name)) if agent_name else model.span_id(trace, "ask")
        key = "%s:%s:%d" % (parent, kind, model.nanos(started))
        span = model.make_span(trace, key, kind, kind, started, parent=parent, end=ended, attributes=dict(attrs, agent=str(agent_name or "")))
        span = dict(span, attributes=scrub(span["attributes"]))
        buffer = store.Buffer(state_dir)
        buffer.add(ask[0], ask[1], span)
        return buffer.flush() > 0
    except Exception:
        return False


def note_judge(state_dir, scrub, repo, ask_number, agent_name, started, ended, outcome=None):
    """A `blocked.judge` span for one judged tool call: written AFTER the judge's reply, so it holds the reply's outcome. Fail-open."""
    return _write_one(state_dir, scrub, repo, ask_number, agent_name, "blocked.judge", started, ended, {"outcome": str(outcome)} if outcome else {})


def note_wait(state_dir, scrub, repo, ask_number, agent_name, kind, started, ended, detail=None):
    """A `wait.ci` or `wait.env` span (the schema holds them; no daemon pass names such a wait yet). Fail-open."""
    return kind in ("wait.ci", "wait.env") and _write_one(state_dir, scrub, repo, ask_number, agent_name, kind, started, ended, dict(detail or {}))


def parse_ask(text):
    """(repo, number) of `owner/repo#N`, or None."""
    repo, sep, number = str(text).rpartition("#")
    if not sep or "/" not in repo or not number.isdigit() or repo.startswith("/") or repo.endswith("/") or ".." in repo or int(number) < 1:
        return None
    return repo, int(number)


def snapshot_retire(state_dir, v2, repo, ask_number, agent_name, session, now):
    """A worker has retired: cache its turn and token counts once (fleetkit/trace/enrich.py). This is the ONE place that asks v2 for a retired worker, and a
    worker already cached is not asked again. Returns a one-line note when there is no enrichment, else None. Fail-open."""
    try:
        return _fleetkit_trace()[4].snapshot_retire(state_dir, v2, repo, int(ask_number), agent_name, session, now)
    except Exception:
        return None


def run_cli(state_dir, ask_text, now, scrub, fast=False, as_json=False, html=False, v2_factory=None, session_of=None, retired=()):
    """`trace <repo#ask> [--fast] [--json] [--html]`: (exit status, text); with `html` the text is the whole standalone document. 1 with a "no trace" line when
    the ask has no readable trace. Turn and token figures are read lazily here (not with `fast`): from the cache of retired workers, else one v2 call per live
    worker through `v2_factory()` and `session_of(agent)`; with no client the output says so in one line. Never raises."""
    import json
    model, store, stitch, summary, enrich, waterfall = _fleetkit_trace()
    parsed = parse_ask(ask_text)
    if parsed is None:
        return 2, "trace: not an ask: %s (use owner/repo#N)" % scrub(str(ask_text))[:80]
    try:
        records, skipped, found = store.read_records(state_dir, parsed[0], parsed[1])
    except Exception:
        records, skipped, found = [], 0, False
    if not found or not records:
        return 1, "no trace for %s%s" % (scrub(model.ask_key(*parsed)), " (the file holds no readable span)" if found else "")
    trace = stitch.stitch(records, now)
    entries, notes = ({}, []) if fast else enrich.cold_entries(trace, state_dir, parsed[0], parsed[1], v2_factory, session_of, retired)
    enrich.apply(trace, entries)
    if html:
        return 0, waterfall.render_html(trace, model.ask_key(*parsed), scrub)
    result = summary.summarise(trace, scrub, model.ask_key(*parsed), skipped)
    if fast or as_json:
        result = dict(result, timeline=[]) if fast else result
    if as_json:
        shown = {a: e for a, e in entries.items() if isinstance(e, dict) and "turns" in e}
        return 0, json.dumps(dict(result, enrichment={scrub(a): e for a, e in shown.items()}, enrichment_note=scrub(notes[0]) if notes else None), sort_keys=True, indent=2)
    text = summary.render_text(result, fast=fast)
    extra = enrich.render_lines(entries, scrub) + ([scrub(notes[0])] if notes else [])
    return 0, text + ("\n" + "\n".join(extra) if extra else "")
