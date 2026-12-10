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

BODY_MAX = 4096                  # bytes of a write request body
ANSWER_VALUES = ("allow", "deny")   # the only two values of the write route: exact equality
ANSWER_KEYS = ("id", "value")
ID_MAX = 128
TEXT_MAX = 200
ITEMS_MAX = 50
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
            prompts.append({"id": d["id"], "title": _text(d.get("title") or d.get("headline"), scrub), "agent": _text(d.get("agent"), scrub, 80),
                            "since": _text(d.get("since"), scrub, 40)})
    cards = (cockpit_doc or {}).get("cards") if isinstance(cockpit_doc, dict) else None
    cards = cards if isinstance(cards, dict) else {}
    return {"now": now, "sources": {"decisions": decisions_status, "cockpit": cockpit_status},
            "produced_at": _text((cockpit_doc or {}).get("produced_at") if isinstance(cockpit_doc, dict) else "", scrub, 40),
            "prompts": prompts[:ITEMS_MAX], "cards": {str(name)[:40]: _items(card, scrub) for name, card in list(cards.items())[:10]}}
