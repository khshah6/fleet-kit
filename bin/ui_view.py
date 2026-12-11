"""The pure rules of the local web app (`fleet-switchboard ui`): what a request may be, and how the state files are shaped for the page.

Nothing here reads a file, opens a socket or runs a program: the server (`ui_server.py`) hands in what it read and what it received, and this module says
yes or no. Three families:

* the REQUEST checks: the Host header (DNS rebinding), the Origin header and the per-process token (a cross-site write), the body of the one write
  route (`parse_answer`: a JSON object with exactly `id` and `value`, `allow` or `deny`, at most `BODY_MAX` bytes, content type JSON);
* the SCOPE check, which the page only mirrors: `answerable` accepts a decision that is an open permission request of the owner's own (human) tier;
* the VIEW: `shape_snapshot` turns decisions.json and cockpit.json (each read, or None, with a status) into the one JSON document the page draws.
  Every string passes the `scrub` function the caller gives (the Cockpit feed's own scrub), and is cut to a length.

Python 3.9 standard library only.
"""
import hmac
import json
import re

BODY_MAX = 4096                  # bytes of a write request body
ANSWER_VALUES = ("allow", "deny")   # the only two values of the write route: exact equality
ANSWER_KEYS = ("id", "value")
ID_MAX = 128
TEXT_MAX = 200
COMMAND_MAX = 2000               # characters of a prompt's command the page shows; a longer one is cut and flagged `truncated`, never silently
COMMAND_LINES_MAX = 200
ITEMS_MAX = 50
ASK_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._-]{0,99}/[A-Za-z0-9_-][A-Za-z0-9._-]{0,99}#[0-9]{1,9}$")   # `owner/repo#N`: the only spelling a trace route takes
SPANS_MAX = 1000
TRACES_MAX = 200
SPAN_KEYS = ("span_id", "parent_span_id", "kind", "status")
HOSTS = ("127.0.0.1", "localhost")   # the names a request may use for this server, with its port


class Refusal(Exception):
    """A request the server refuses: `status` (400 to 403, 409) and one line `reason`."""

    def __init__(self, status, reason):
        super().__init__(reason)
        self.status, self.reason = status, reason


def host_ok(host, port):
    """True only for `127.0.0.1:<port>` or `localhost:<port>` exactly (a rebound name is refused)."""
    return isinstance(host, str) and host in ["%s:%d" % (name, port) for name in HOSTS]


def origin_ok(origin, port):
    """True only when Origin is this server's own origin. A missing Origin is refused (the write route takes no request without one)."""
    return isinstance(origin, str) and origin in ["http://%s:%d" % (name, port) for name in HOSTS]


def token_ok(expected, given):
    """Constant-time equality of the per-process token with the one the request sent. Empty or missing never matches."""
    if not isinstance(expected, str) or not isinstance(given, str) or not expected or not given:
        return False
    return hmac.compare_digest(expected.encode("utf-8"), given.encode("utf-8"))


def check_write_headers(headers, port, token):
    """Raises Refusal unless Host, Origin, Content-Type and the token header of a write request are right. `headers` has `.get(name)`."""
    if not host_ok(headers.get("Host"), port):
        raise Refusal(403, "wrong Host")
    if not origin_ok(headers.get("Origin"), port):
        raise Refusal(403, "wrong or missing Origin")
    content_type = (headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if content_type != "application/json":
        raise Refusal(400, "Content-Type must be application/json")
    if not token_ok(token, headers.get("X-Fleet-Token")):
        raise Refusal(403, "missing or wrong token")


def parse_answer(raw):
    """(id, value) from the request body bytes, or Refusal(400): a JSON object with exactly the keys id and value, both strings, value `allow` or `deny`."""
    if not isinstance(raw, (bytes, bytearray)) or len(raw) > BODY_MAX:
        raise Refusal(400, "the body is too large or not bytes")
    try:
        body = json.loads(bytes(raw).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise Refusal(400, "the body is not JSON") from None
    if not isinstance(body, dict) or set(body) != set(ANSWER_KEYS):
        raise Refusal(400, "the body is an object with the keys id and value and nothing else")
    ident, value = body["id"], body["value"]
    if not isinstance(ident, str) or not ident or len(ident) > ID_MAX or any(ord(c) < 32 or ord(c) == 127 for c in ident):
        raise Refusal(400, "id is a short plain string")
    if not isinstance(value, str) or value not in ANSWER_VALUES:
        raise Refusal(400, "value is allow or deny")
    return ident, value


def answerable(decisions, ident, settled=()):
    """The decision `ident` names when it is an open permission request of the owner's tier, else Refusal.
    Not listed (or settled a moment ago by this server): 409 already settled. Another kind or tier: 403."""
    found = next((d for d in decisions or [] if isinstance(d, dict) and d.get("id") == ident), None)
    if found is None or ident in settled:
        raise Refusal(409, "already settled or not open")
    if found.get("kind") != "permission" or found.get("tier", "human") != "human":
        raise Refusal(403, "only an open permission request of your own tier can be answered here")
    return found


def _text(value, scrub, limit=TEXT_MAX):
    return scrub(value, limit) if isinstance(value, str) else ""


def shape_command(value, scrub):
    """(text, truncated) of a prompt's command: scrubbed line by line (so the newlines stay), at most COMMAND_MAX characters. `truncated` is True when
    anything was cut, because of the bound, the line count or a line the scrub itself cut."""
    if not isinstance(value, str):
        return "", False
    lines, used, truncated = [], 0, False
    raw_lines = value.split("\n")
    for number, line in enumerate(raw_lines):
        if number >= COMMAND_LINES_MAX:
            truncated = True
            break
        room = COMMAND_MAX - used - (1 if lines else 0)
        if room <= 0 and (line or number < len(raw_lines) - 1):
            truncated = True
            break
        text = scrub(line.rstrip("\r"), COMMAND_MAX) if line.strip() else ""
        truncated = truncated or len(line) > COMMAND_MAX
        if len(text) > room:
            text, truncated = text[:max(room, 0)], True
        lines.append(text)
        used += len(text) + (1 if len(lines) > 1 else 0)
        if truncated:
            break
    return "\n".join(lines), truncated


def _items(card, scrub):
    out = []
    for item in (card if isinstance(card, list) else [])[:ITEMS_MAX]:
        if isinstance(item, dict):
            out.append({str(k)[:40]: (_text(v, scrub) if isinstance(v, str) else v if isinstance(v, (int, float, bool)) else "")
                        for k, v in list(item.items())[:20] if k != "etag"})
    return out


def shape_snapshot(decisions_doc, decisions_status, cockpit_doc, cockpit_status, scrub, settled=(), now=0):
    """The one document the page draws. `*_doc` is the last good document (None if there never was one), `*_status` is "ok" or "unreadable": an
    unreadable source keeps its last good content and says so. `prompts` are the open permission requests of the owner's tier, the only rows with buttons."""
    decisions = (decisions_doc or {}).get("decisions") if isinstance(decisions_doc, dict) else None
    prompts = []
    for d in decisions if isinstance(decisions, list) else []:
        if isinstance(d, dict) and d.get("kind") == "permission" and d.get("tier", "human") == "human" and d.get("id") not in settled \
                and isinstance(d.get("id"), str) and len(d["id"]) <= ID_MAX:
            command, truncated = shape_command(next((v for v in (d.get("command"), d.get("detail"), d.get("title"), d.get("headline")) if isinstance(v, str) and v), ""), scrub)
            prompts.append({"id": d["id"], "title": _text(d.get("title") or d.get("headline"), scrub), "agent": _text(d.get("agent"), scrub, 80),
                            "since": _text(d.get("since"), scrub, 40), "command": command, "truncated": truncated})
    cards = (cockpit_doc or {}).get("cards") if isinstance(cockpit_doc, dict) else None
    cards = cards if isinstance(cards, dict) else {}
    return {"now": now, "sources": {"decisions": decisions_status, "cockpit": cockpit_status},
            "produced_at": _text((cockpit_doc or {}).get("produced_at") if isinstance(cockpit_doc, dict) else "", scrub, 40),
            "prompts": prompts[:ITEMS_MAX], "cards": {str(name)[:40]: _items(card, scrub) for name, card in list(cards.items())[:10]}}


def parse_ask(query):
    """The ask (`owner/repo#N`) of a trace request's parsed query (a dict of lists), or Refusal(400): exactly one `ask`, in the one spelling."""
    values = query.get("ask") if isinstance(query, dict) and set(query) == {"ask"} else None
    if not isinstance(values, list) or len(values) != 1 or not isinstance(values[0], str) or not ASK_RE.match(values[0]):
        raise Refusal(400, "ask is one owner/repo#N")
    return values[0]


def _num(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


def _plain(value, scrub, depth=0):
    """A scrubbed, bounded copy of an attribute value: strings, numbers, booleans, and short lists or mappings of those."""
    if isinstance(value, str):
        return _text(value, scrub)
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    if depth < 2 and isinstance(value, dict):
        return {str(k)[:40]: _plain(v, scrub, depth + 1) for k, v in list(value.items())[:20]}
    if depth < 2 and isinstance(value, list):
        return [_plain(v, scrub, depth + 1) for v in value[:20]]
    return ""


def shape_traces(rows, scrub):
    """The Traces list from `list_traces` rows: a bounded list of {ask, start, duration, stalls}."""
    out = []
    for row in (rows if isinstance(rows, list) else [])[:TRACES_MAX]:
        if isinstance(row, dict) and isinstance(row.get("ask"), str):
            stalls = row.get("stalls") if isinstance(row.get("stalls"), dict) else {}
            out.append({"ask": _text(row["ask"], scrub, 120), "start": _num(row.get("start")), "duration": _num(row.get("duration")),
                        "stalls": {"count": _num(stalls.get("count")), "seconds": _num(stalls.get("seconds"))}})
    return out


def shape_spans(spans, scrub):
    """The waterfall data of one ask from `load_trace` spans: a bounded list of the keys the page draws, every string scrubbed again."""
    out = []
    for span in (spans if isinstance(spans, list) else [])[:SPANS_MAX]:
        if isinstance(span, dict):
            item = {k: _text(span.get(k), scrub, 80) for k in SPAN_KEYS}
            item.update(name=_text(span.get("name"), scrub, 120), start=_num(span.get("start")), end=_num(span.get("end")),
                        seconds=_num(span.get("seconds")), open=span.get("open") is True,
                        attributes=_plain(span.get("attributes"), scrub) if isinstance(span.get("attributes"), dict) else {})
            out.append(item)
    return out
