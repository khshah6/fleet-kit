# ---- ask tracing (ask #2): the pass hook, the cleaning of trace text and the `trace` command; the work is bin/trace_hook.py and fleetkit/trace/


@functools.lru_cache(maxsize=4096)
def _trace_scrub_text(value):
    text = redact_command_text(value)
    return "[redacted]" if redact_command_text(text) != text else text   # a secret only the second pass sees (the finder's `rules-in-sequence`) drops the whole text


def trace_scrub(value):
    """Ask tracing's one cleaning of a string or a mapping: credential-named keys and credential-shaped text are replaced (`redact`, `redact_command_text`)."""
    if isinstance(value, str):
        return _trace_scrub_text(value)
    if isinstance(value, dict):
        return {str(k): trace_scrub(v) for k, v in redact(value).items()}
    if isinstance(value, (list, tuple)):
        return [trace_scrub(v) for v in value]
    return value


def _trace_repo_of(engine):
    default = engine.config.get("intent_repo")
    return lambda o: (o.fleet or {}).get("repo") or (default if (o.fleet or {}).get("charter") else None)


def trace_retire_snapshot(engine, name, session, observation=None):
    """A worker retires (ask #2, Phase 2): cache its turn and token counts once, from OpenCode v2 (bin/trace_hook.py `snapshot_retire`). The ask is read from the
    agent's fleet record, else from what the daemon's tracer last saw. Off with FLEET_TRACE=off. Never raises; returns a one-line note or None."""
    try:
        if engine.state_dir is None or os.environ.get("FLEET_TRACE", "").lower() in ("off", "0", "false"):
            return None
        hook = load_module("trace_hook")
        ask = None
        if observation is not None:
            issue, repo = (observation.fleet or {}).get("issue"), _trace_repo_of(engine)(observation)
            if isinstance(issue, int) and not isinstance(issue, bool) and isinstance(repo, str) and repo:
                ask = (repo, issue)
        tracer = getattr(engine, "_tracer", None)
        if ask is None and tracer is not None:
            ask = tracer.ask_of_agent(name)
        if ask is None:
            return None
        note = hook.snapshot_retire(engine.state_dir, engine.v2, ask[0], ask[1], name, session, engine.now())
        if note:
            sys.stderr.write("%s: trace: %s\n" % (PROG, note))
        return note
    except Exception:
        return None


def trace_tick(engine, discovery):
    """The end of a pass: ask spans (bin/trace_hook.py). Off with FLEET_TRACE=off. Never raises; a failure is noted once per distinct line."""
    if discovery is None or engine.state_dir is None or os.environ.get("FLEET_TRACE", "").lower() in ("off", "0", "false"):
        return
    try:
        tracer = getattr(engine, "_tracer", None)
        if tracer is None:
            tracer = engine._tracer = load_module("trace_hook").Tracer(engine.state_dir, trace_scrub, lambda o: hold_kind_code(engine, o), _trace_repo_of(engine), boss_name)
        now = engine.now()
        tracer.tick(discovery, now)
        closed = [load_module("trace_hook").parse_ask(k) for k in list(getattr(engine, "closed_issues", {}) or {})]
        tracer.maintain(now, {c for c in closed if c})
    except Exception as err:
        line = _one_line("%s: %s" % (type(err).__name__, err), 200)
        if line != getattr(engine, "_trace_error", None):
            engine._trace_error = line
            engine._note("trace.error", None, {"reason": line})


def cmd_trace(args, runner, now):
    """`trace <owner/repo#ask> [--fast] [--json]`: one ask's causal timeline, phase durations and stalls, read from the local state/traces file. No network."""
    state = state_dir_path()
    wants_html = getattr(args, "html", None) is not None

    def v2_factory():   # called only when a live worker's figures are needed: a trace of retired workers makes no v2 call
        return build_engine(runner, now, "cli", writable=False)[0].v2

    def session_of(name):
        return known_agent(state, name).get("session")

    try:
        retired = set(load_module("registry").read(state)["retired"])   # the registry's own reader (not a view of the old file)
    except Exception:
        retired = set()
    now_ts = float(now()) if callable(now) else float(now)   # run_cli stitches against a timestamp; build_engine above takes the clock itself
    code, text = load_module("trace_hook").run_cli(state, args.ask, now_ts, trace_scrub, fast=args.fast, as_json=args.json, html=wants_html,
                                                   v2_factory=v2_factory, session_of=session_of, retired=retired)
    if code != 0 or not wants_html:
        print(text, file=sys.stdout if code == 0 else sys.stderr)
        return code
    parsed = load_module("trace_hook").parse_ask(args.ask)
    path = args.html or "trace-%s-%d.html" % (re.sub(r"[^A-Za-z0-9._-]+", "_", parsed[0]), parsed[1])
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
    except OSError as err:
        print("trace: cannot write %s: %s" % (path, err.strerror or type(err).__name__), file=sys.stderr)
        return 1
    print("wrote %s" % path)
    return 0


cmd_trace.direct = True   # a local read: no daemon start


def add_trace_parsers(sub):
    """`trace <owner/repo#ask>`: summary and stall breakdown of one ask's local trace."""
    trace = sub.add_parser("trace", allow_abbrev=False, help="One ask's causal timeline, phase durations and stalls, from the local trace file (no network)")
    trace.add_argument("ask", help="The ask, as owner/repo#N")
    trace.add_argument("--fast", action="store_true", help="Phase durations and the stall breakdown only, no timeline")
    trace.add_argument("--json", action="store_true", help="Print the summary as JSON")
    trace.add_argument("--html", nargs="?", const="", default=None, metavar="PATH",
                       help="Write one standalone HTML waterfall (no outside address) to PATH, or trace-<repo>-<n>.html here, instead of printing")
