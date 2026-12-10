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


def trace_tick(engine, discovery):
    """The end of a pass: ask spans (bin/trace_hook.py). Off with FLEET_TRACE=off. Never raises; a failure is noted once per distinct line."""
    if discovery is None or engine.state_dir is None or os.environ.get("FLEET_TRACE", "").lower() in ("off", "0", "false"):
        return
    try:
        tracer = getattr(engine, "_tracer", None)
        if tracer is None:
            default = engine.config.get("intent_repo")
            tracer = engine._tracer = load_module("trace_hook").Tracer(
                engine.state_dir, trace_scrub, lambda o: hold_kind_code(engine, o),
                lambda o: (o.fleet or {}).get("repo") or (default if (o.fleet or {}).get("charter") else None), boss_name)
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
    code, text = load_module("trace_hook").run_cli(state_dir_path(), args.ask, now, trace_scrub, fast=args.fast, as_json=args.json)
    print(text, file=sys.stdout if code == 0 else sys.stderr)
    return code


cmd_trace.direct = True   # a local read: no daemon start


def add_trace_parsers(sub):
    """`trace <owner/repo#ask>`: summary and stall breakdown of one ask's local trace."""
    trace = sub.add_parser("trace", allow_abbrev=False, help="One ask's causal timeline, phase durations and stalls, from the local trace file (no network)")
    trace.add_argument("ask", help="The ask, as owner/repo#N")
    trace.add_argument("--fast", action="store_true", help="Phase durations and the stall breakdown only, no timeline")
    trace.add_argument("--json", action="store_true", help="Print the summary as JSON")
