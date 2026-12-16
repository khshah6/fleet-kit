"""`fleet-switchboard emit <event> [--wake NAME ...] [--data TEXT]`: record a named event and wake the named recipients.

The module decides nothing about delivery: it validates the event name, builds the audit record, splits the recipients by the per-user
namespace rule and drives the callables it is handed (the audit append and the entry's own `send` delivery). Running it twice records two
event lines and wakes twice: nothing de-duplicates."""
import re

from fleetkit.core import mailbox_ns

EXIT_OK, EXIT_USAGE, EXIT_REFUSED = 0, 2, 3
DATA_MAX = 2000
EVENT_RE = re.compile(r"^[a-z0-9._-]{1,64}$")


class EmitError(ValueError):
    """A bad event name or usage."""


class CrossNamespaceRefused(ValueError):
    """A `--wake` name scoped to another user's namespace: never woken, never rerouted."""


def normalize_event(name):
    if not isinstance(name, str):
        raise EmitError("event name must be a string")
    name = name.strip().lower()
    if not EVENT_RE.match(name):
        raise EmitError("event name must be 1 to 64 characters of a-z 0-9 . _ -")
    return name


def build_record(event, data, sender, wake, now, redact):
    text = redact(str(data or "")[:DATA_MAX])[:DATA_MAX]
    return {"event": event, "data": text, "from": sender, "wake": list(wake), "at": int(now)}


def plan(wake_names, caller_ns):
    """(allowed bare names in order, refused [(name, CrossNamespaceRefused)]): a name of another namespace is refused, never rerouted."""
    allowed, refused = [], []
    for name in wake_names or ():
        if not isinstance(name, str) or not name:
            refused.append((name, EmitError("empty recipient name")))
        elif ":" not in name:
            allowed.append(name)
        elif mailbox_ns.belongs(name, caller_ns):
            allowed.append(mailbox_ns.split(name)[1])
        else:
            refused.append((name, CrossNamespaceRefused("cross-namespace recipient refused: %s is not in namespace %s" % (name, caller_ns))))
    seen = set()
    return [n for n in allowed if not (n in seen or seen.add(n))], refused


def execute(event, data, sender, wake_names, caller_ns, now, audit, wake, redact, err):
    """Exit code. `audit(event, subject, detail)` appends one line; `wake(recipient, text)` is the entry's send path; `err(line)` writes."""
    try:
        event = normalize_event(event)
    except EmitError as exc:
        err("emit: EmitError: %s" % exc)
        return EXIT_USAGE
    allowed, refused = plan(wake_names, caller_ns)
    audit("event.emit", event, build_record(event, data, sender, allowed, now, redact))
    code = EXIT_OK
    for name, exc in refused:
        err("emit: %s: %s" % (type(exc).__name__, exc))
        audit("event.emit.refused", event, {"recipient": str(name)[:80], "reason": type(exc).__name__})
        code = EXIT_REFUSED
    text = "event %s" % event + (": %s" % redact(str(data)[:DATA_MAX]) if data else "")
    for name in allowed:
        try:
            wake(name, text)
        except Exception as exc:   # one failed wake never stops the others
            err("emit: wake of %s failed: %s: %s" % (name, type(exc).__name__, str(exc)[:200]))
            code = EXIT_REFUSED
    return code
