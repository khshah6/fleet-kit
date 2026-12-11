"""Bearer-token authentication for the cloud switchboard: a table of name -> sha256 digest, checked in constant time.

Reused: nothing importable (the hub's digest check lives in bin/, which the layer rule keeps out of fleetkit/).
New: hash_token, TokenStore (from_env, authenticate). Tokens are never logged, never in an error text, never in a repr.
"""
import hashlib
import hmac
import re

ENV_NAME = "FLEET_SWITCHBOARD_TOKENS"
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_NAME = re.compile(r"^[A-Za-z0-9._-]+$")


def hash_token(token):
    """The sha256 hex digest of the token."""
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


def _parse_pair(pair, position):
    name, sep, digest = pair.partition(":")
    name, digest = name.strip(), digest.strip().lower()
    if not sep or not _NAME.match(name) or not _DIGEST.match(digest):
        raise ValueError("malformed %s entry %d: expected name:sha256hex" % (ENV_NAME, position))
    return name, digest


def _bearer(headers):
    """The token of an `Authorization: Bearer <token>` header (header name case-insensitive), else None."""
    for key, value in dict(headers or {}).items():
        if str(key).lower() == "authorization" and isinstance(value, str):
            scheme, _, token = value.strip().partition(" ")
            token = token.strip()
            return token if scheme.lower() == "bearer" and token else None
    return None


def _no_repeat(kind, keys, names):
    dup = sorted(set(names[i] for i, k in enumerate(keys) if keys.count(k) > 1))
    if dup:
        raise ValueError("duplicate %s %s: %s" % (ENV_NAME, kind, ", ".join(dup)))


def _check_entries(pairs):
    """Validate (name, digest) pairs in one place: format, no repeated name, no repeated digest. Texts carry names only."""
    names, digests = [], []
    for position, (name, digest) in enumerate(pairs, 1):
        name, digest = str(name).strip(), str(digest).strip().lower()
        if not _NAME.match(name) or not _DIGEST.match(digest):
            raise ValueError("malformed %s entry %d: expected name:sha256hex" % (ENV_NAME, position))
        names.append(name)
        digests.append(digest)
    _no_repeat("principal", names, names)
    _no_repeat("digest shared by", digests, names)
    return list(zip(names, digests))


class TokenStore:
    def __init__(self, entries):
        items = entries.items() if hasattr(entries, "items") else entries
        self._entries = _check_entries(list(items))

    @classmethod
    def from_env(cls, env):
        raw = (env or {}).get(ENV_NAME, "")
        return cls([_parse_pair(p.strip(), i + 1) for i, p in enumerate(q for q in raw.split(",") if q.strip())])

    def authenticate(self, headers):
        """The principal name for the request's bearer token, or None. Compares against every entry (no early exit)."""
        token = _bearer(headers)
        if token is None:
            return None
        digest = hash_token(token).encode("ascii")
        found = None
        for name, wanted in self._entries:
            if hmac.compare_digest(digest, wanted.encode("utf-8", "replace")):
                found = name
        return found

    def __repr__(self):
        return "TokenStore(%d entries)" % len(self._entries)

    __str__ = __repr__
