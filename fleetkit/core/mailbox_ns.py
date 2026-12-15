"""Per-user mailbox namespaces: pure helpers (no caller yet).

A scoped mailbox name is `<ns>:<name>`, for example `alice:cos`. Only `current` reads
os.environ and getpass, and only when asked.
Consumers: see docs/architecture.md, "Who consumes each core module".
"""
from __future__ import annotations

import getpass
import os
import re

_NS_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,31}$")
ENV_VAR = "CW_USER_NAMESPACE"


class NamespaceError(ValueError):
    """A namespace or mailbox name breaks the rules."""


def normalize(ns: str) -> str:
    """Strip and lowercase; must match ^[a-z0-9][a-z0-9_.-]{0,31}$ (so no ':')."""
    if not isinstance(ns, str):
        raise NamespaceError("namespace must be a string")
    n = ns.strip().lower()
    if not _NS_RE.match(n):
        raise NamespaceError("namespace must match ^[a-z0-9][a-z0-9_.-]{0,31}$ and contain no ':'")
    return n


def current(environ=None, whoami=None) -> str:
    """CW_USER_NAMESPACE if non-empty after strip, else the OS user. Invalid raises, never falls back."""
    env = os.environ if environ is None else environ
    raw = env.get(ENV_VAR)
    if raw is None or not str(raw).strip():
        raw = (whoami or getpass.getuser)()
    return normalize(raw)


def scope(name: str, ns: str) -> str:
    """`<ns>:<name>`; a name that already has ':' keeps its namespace, with the prefix normalised."""
    if not isinstance(name, str) or not name.strip():
        raise NamespaceError("mailbox name must not be empty")
    if ":" in name:
        prefix, _, rest = name.partition(":")
        if not rest.strip():
            raise NamespaceError("mailbox name must not be empty")
        return normalize(prefix) + ":" + rest.strip()
    return normalize(ns) + ":" + name.strip()


def split(scoped: str) -> tuple[str | None, str]:
    """(namespace, name); namespace is None for a legacy unscoped name."""
    if ":" not in scoped:
        return None, scoped
    prefix, _, rest = scoped.partition(":")
    return normalize(prefix), rest


def belongs(scoped: str, ns: str) -> bool:
    """True iff the name's namespace equals normalize(ns).

    A LEGACY unscoped name belongs to NO namespace here: the caller decides the legacy rule.
    """
    want = normalize(ns)
    have, _ = split(scoped)
    return have is not None and have == want


def same_namespace(a: str, b: str) -> bool:
    """True iff both are scoped and share one namespace."""
    na, nb = split(a)[0], split(b)[0]
    return na is not None and na == nb
