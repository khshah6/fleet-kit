"""Read-only diagnosis of one agent: liveness, scratch files, report and log tails, the last audit line about it.

Nothing here writes, sends, acks, wakes or kills. Every section degrades to `unavailable: <reason>`. The caller (the
`diag` verb in bin/fleet-switchboard) passes in the two shared helpers, `age_text` (bin/dead_hint.py) and `redact`
(the switchboard's `redact_command_text`), so this module holds no copy of either.
"""
import json
import os
import re
from datetime import datetime, timezone

HEADERS = {"liveness": "LIVENESS", "scratch": "SCRATCH", "report_tail": "REPORT TAIL", "log_tail": "LOG TAIL", "last_audit": "LAST AUDIT"}
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
AUDIT_READ_BYTES = 4 << 20


def valid_name(name):
    return isinstance(name, str) and _NAME.fullmatch(name) is not None


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def liveness(name, job_lookup):
    """{"state": alive|dead|finished|unknown, ...} from the job record the switchboard already keeps.
    `job_lookup(name)` is the switchboard's own `job_read` + `job_state` (one definition of "alive"): it returns (state, pid) or None."""
    try:
        found = job_lookup(name)
    except Exception as err:   # never crash the report
        return {"state": "unknown", "reason": "job record not readable: %s" % type(err).__name__}
    if found is None:
        return {"state": "unknown", "reason": "no job record"}
    state, pid = found
    return {"state": state} if pid is None else {"state": state, "pid": pid}


def scratch_listing(path, now, age_text, limit=40):
    if not os.path.isdir(path):
        return {"files": [], "note": "none"}
    try:
        names = sorted(os.listdir(path))
    except OSError:
        return {"unavailable": "not readable"}
    rows = []
    for entry in names[:limit]:
        try:
            st = os.lstat(os.path.join(path, entry))
        except OSError:
            continue
        rows.append({"name": entry, "size": st.st_size, "mtime": _iso(st.st_mtime), "age": age_text(max(0, int(now - st.st_mtime))) + " ago"})
    return {"files": rows, "more": max(0, len(names) - limit)}


def tail_text(path, redact, lines=20, max_bytes=8192):
    """The last `lines` lines (within the last `max_bytes` bytes) of a file, undecodable bytes replaced, redacted."""
    try:
        with open(path, "rb") as handle:
            size = os.fstat(handle.fileno()).st_size
            handle.seek(max(0, size - max_bytes))
            data = handle.read(max_bytes)
    except FileNotFoundError:
        return {"note": "none"}
    except OSError:
        return {"unavailable": "not readable"}
    rows = data.decode("utf-8", "replace").splitlines()
    if size > max_bytes:
        rows = rows[1:]   # the first line of the window is cut mid-line: never shown, so a cut secret is never half redacted
    return {"text": "\n".join(redact("\n".join(rows)).splitlines()[-max(1, lines):])}


def last_audit_status(name, audit_path, now, age_text):
    """The newest audit line whose subject or actor is `name`: event, delivered/acked state from the event name, age. `none` when absent."""
    try:
        with open(audit_path, "rb") as handle:
            size = os.fstat(handle.fileno()).st_size
            handle.seek(max(0, size - AUDIT_READ_BYTES))
            data = handle.read(AUDIT_READ_BYTES)
    except FileNotFoundError:
        return {"found": False, "note": "none"}
    except OSError:
        return {"unavailable": "not readable"}
    rows = data.decode("utf-8", "replace").splitlines()
    for offset in range(len(rows) - 1, -1, -1):
        try:
            entry = json.loads(rows[offset])
        except ValueError:
            continue
        if not isinstance(entry, dict) or name not in (entry.get("subject"), entry.get("actor")):
            continue
        event = str(entry.get("event"))
        age = None
        try:
            age = age_text(max(0, int(now - datetime.strptime(str(entry["ts"])[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()))) + " ago"
        except (KeyError, ValueError):
            pass
        return {"found": True, "event": event, "ts": entry.get("ts"), "age": age,
                "delivered": any(seg in ("delivered", "deliver") for seg in event.split(".")), "acked": "ack" in event.split(".")}
    return {"found": False, "note": "none"}


def build_report(name, state_dir, now, age_text, redact, job_lookup, lines=20):
    scratch = os.path.join(state_dir, "scratch", name)
    report = {"name": name, "liveness": liveness(name, job_lookup),
              "scratch": scratch_listing(scratch, now, age_text),
              "report_tail": tail_text(os.path.join(scratch, "report.md"), redact, lines)}
    logs = {}
    if os.path.isdir(scratch):
        try:
            for entry in sorted(os.listdir(scratch)):
                if entry.endswith(".log"):
                    logs[entry] = tail_text(os.path.join(scratch, entry), redact, lines)
        except OSError:
            logs = {}
    report["log_tail"] = logs if logs else {"note": "none"}
    report["last_audit"] = last_audit_status(name, os.path.join(state_dir, "audit.jsonl"), now, age_text)
    return report


def _tail_lines(tail):
    if "note" in tail:
        return [tail["note"]]
    if "unavailable" in tail:
        return ["unavailable: %s" % tail["unavailable"]]
    return (tail["text"].splitlines() or ["(empty)"])


def render(report):
    out = ["diag %s" % report["name"]]
    live = report["liveness"]
    out += [HEADERS["liveness"], "  " + ("liveness: %s%s" % (live["state"], "" if "pid" not in live else " (pid %s)" % live["pid"])
                              + (" (%s)" % live["reason"] if "reason" in live else ""))]
    out.append(HEADERS["scratch"])
    scratch = report["scratch"]
    if "unavailable" in scratch:
        out.append("  unavailable: %s" % scratch["unavailable"])
    elif not scratch["files"]:
        out.append("  scratch: none")
    else:
        out += ["  %s  %d bytes  %s  %s" % (f["name"], f["size"], f["mtime"], f["age"]) for f in scratch["files"]]
        if scratch.get("more"):
            out.append("  ... %d more" % scratch["more"])
    out.append(HEADERS["report_tail"])
    out += ["  " + line for line in _tail_lines(report["report_tail"])]
    out.append(HEADERS["log_tail"])
    logs = report["log_tail"]
    if "note" in logs:
        out.append("  none")
    for log, tail in sorted(logs.items()) if "note" not in logs else ():
        if "unavailable" in tail:
            out.append("  %s: unavailable: %s" % (log, tail["unavailable"]))
        else:
            out.append("  %s:" % log)
            out += ["    " + line for line in _tail_lines(tail)]
    out.append(HEADERS["last_audit"])
    audit = report["last_audit"]
    if "unavailable" in audit:
        out.append("  unavailable: %s" % audit["unavailable"])
    elif not audit["found"]:
        out.append("  none")
    else:
        out.append("  %s at %s (%s): delivered=%s acked=%s" % (audit["event"], audit["ts"], audit["age"] or "age unknown",
                                                              "yes" if audit["delivered"] else "no", "yes" if audit["acked"] else "no"))
    return "\n".join(out)


def render_json(report):
    return json.dumps(report, indent=2, sort_keys=True)
