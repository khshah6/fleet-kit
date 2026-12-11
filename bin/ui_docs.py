"""The read-only docs viewer of the local web app: `GET /docs/<path>` serves one local file, or says 403 or 404 and sends no byte of it.

* ROOTS are fixed by the caller (the durable docs directory under the state directory, then the repository's `docs/`): a name is looked up in the first root
  and, only when that root does not have it, in the next. A refusal in a root (a link, a wrong kind of file) ends the lookup: it never falls through to another root.
* The path is decoded ONCE. An empty segment, `.`, `..`, a backslash, a NUL or other control character, or an absolute path is 403.
* Every part of the path under the root must be a real directory or file (no link anywhere on it), the last one a regular file; the file is opened
  with O_NOFOLLOW and O_NONBLOCK and checked again on the open handle. At most `MAX_BYTES` are read; a larger file is 403.
* Only `.html .md .png .css .svg` are served. A document is served as it is under `nosniff` and a Content-Security-Policy with `sandbox` and
  `default-src 'none'`, so a page of it cannot run a script, post a form or load an outside address.

Python 3.9 standard library only.
"""
import os
import stat
import time
import urllib.parse

MAX_BYTES = 2 * 1024 * 1024
TYPES = {".html": "text/html; charset=utf-8", ".md": "text/plain; charset=utf-8", ".png": "image/png", ".css": "text/css; charset=utf-8",
         ".svg": "image/svg+xml"}
CSP = "default-src 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; sandbox; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
PATH_MAX = 512
LIST_FILES_MAX = 200      # `list_docs`: at most this many entries in the answer
LIST_DEPTH_MAX = 4        # directories below a root that the listing enters
LIST_ENTRIES_SEEN_MAX = 2000   # directory entries looked at in all (a flat huge directory cannot stall the answer)
LIST_SECONDS_MAX = 1.0


class NotServed(Exception):
    """`status` is 403 (refused) or 404 (not there); `reason` is one line and holds nothing of the file."""

    def __init__(self, status, reason):
        super().__init__(reason)
        self.status, self.reason = status, reason


def clean_parts(raw):
    """The segments of the request's path after `/docs/`, decoded once, or NotServed(403)."""
    if not isinstance(raw, str) or not raw or len(raw) > PATH_MAX:
        raise NotServed(403, "not a docs path")
    text = urllib.parse.unquote(raw, errors="strict") if _decodable(raw) else None
    if text is None:
        raise NotServed(403, "not a docs path")
    if "\\" in text or any(ord(c) < 32 or ord(c) == 127 for c in text) or text.startswith("/"):
        raise NotServed(403, "not a docs path")
    parts = text.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise NotServed(403, "not a docs path")
    if os.path.splitext(parts[-1])[1].lower() not in TYPES:
        raise NotServed(404, "not found")
    return parts


def _decodable(raw):
    try:
        urllib.parse.unquote(raw, errors="strict")
        return True
    except UnicodeDecodeError:
        return False


def _under(root, parts):
    """The path of `parts` under `root` after proving no part of it is a link, or None when a part is missing. NotServed(403) for a link or wrong kind."""
    path = root
    for i, part in enumerate(parts):
        path = os.path.join(path, part)
        try:
            info = os.lstat(path)
        except OSError:
            return None
        if stat.S_ISLNK(info.st_mode):
            raise NotServed(403, "not served")
        last = i == len(parts) - 1
        if (last and not stat.S_ISREG(info.st_mode)) or (not last and not stat.S_ISDIR(info.st_mode)):
            raise NotServed(403, "not served")
    return path


def read_doc(roots, raw):
    """(content type, bytes) of the document `raw` names, or NotServed."""
    parts = clean_parts(raw)
    for root in roots:
        try:
            real_root = os.path.realpath(root)
            if not os.path.isdir(real_root):
                continue
            path = _under(real_root, parts)
        except (OSError, ValueError):
            continue
        if path is None:
            continue
        if os.path.commonpath([real_root, os.path.realpath(path)]) != real_root:
            raise NotServed(403, "not served")
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            raise NotServed(403, "not served") from None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
                raise NotServed(403, "not served")
            data = b""
            while len(data) <= MAX_BYTES:
                chunk = os.read(fd, 65536)
                if not chunk:
                    break
                data += chunk
        finally:
            os.close(fd)
        if len(data) > MAX_BYTES:
            raise NotServed(403, "not served")
        return TYPES[os.path.splitext(parts[-1])[1].lower()], data
    raise NotServed(404, "not found")


def _listable_name(name):
    return bool(name) and name not in (".", "..") and "\\" not in name and not any(ord(c) < 32 or ord(c) == 127 for c in name) and len(name) <= 200 \
        and os.path.splitext(name)[1].lower() in TYPES


def list_docs(roots, clock=time.monotonic):
    """The listing behind `GET /api/docs`: {"docs": [{"path", "root", "size"}], "truncated": bool, "reason": str}. `roots` is a list of (label, directory), the
    first label winning a repeated path. Reading only: it never opens a file, uses `lstat`-style entries (a link, a pipe, a device or any other non-regular entry
    is skipped and also hides the same name in a later root, as `read_doc` would refuse it), only the allowed extensions, at most LIST_FILES_MAX entries,
    LIST_DEPTH_MAX directory levels, LIST_ENTRIES_SEEN_MAX entries looked at and LIST_SECONDS_MAX seconds. A missing or unreadable root is skipped with a reason; it never raises."""
    deadline = clock() + LIST_SECONDS_MAX
    found, seen, hidden, state = [], set(), set(), {"looked": 0, "truncated": False}
    reasons = []

    def over():
        if len(found) >= LIST_FILES_MAX or state["looked"] >= LIST_ENTRIES_SEEN_MAX or clock() > deadline:
            state["truncated"] = True
            return True
        return False

    def walk(label, top, prefix, depth):
        try:
            with os.scandir(top) as it:
                entries = []
                for entry in it:
                    entries.append(entry)
                    if len(entries) >= LIST_ENTRIES_SEEN_MAX:
                        state["truncated"] = True
                        break
        except OSError:
            return False
        for entry in sorted(entries, key=lambda e: e.name):
            if over():
                return True
            state["looked"] += 1
            name = entry.name
            rel = prefix + [name]
            try:
                if entry.is_symlink():
                    hidden.add("/".join(rel))   # a linked file or directory hides its name: `read_doc` refuses it in every root
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if depth < LIST_DEPTH_MAX and name not in (".", "..") and "\\" not in name and not any(ord(c) < 32 or ord(c) == 127 for c in name):
                        if walk(label, entry.path, rel, depth + 1):
                            return True
                    elif depth >= LIST_DEPTH_MAX:
                        state["truncated"] = True
                    continue
                if not _listable_name(name):
                    continue
                key = "/".join(rel)
                if not entry.is_file(follow_symlinks=False):
                    hidden.add(key)
                    continue
                if key in seen or any("/".join(rel[:i]) in hidden for i in range(1, len(rel) + 1)):
                    continue
                size = entry.stat(follow_symlinks=False).st_size
            except OSError:
                continue
            if size > MAX_BYTES:
                hidden.add(key)
                continue
            seen.add(key)
            found.append({"path": key, "root": label, "size": size})
        return False

    for label, root in roots:
        if not root or not os.path.isdir(root) or os.path.islink(root):
            reasons.append("the %s docs directory is not there" % label)
            continue
        if walk(label, root, [], 0):
            break
    reason = ""
    if not found:
        reason = "; ".join(reasons) or "no .html, .md, .png, .css or .svg document was found"
    elif state["truncated"]:
        reason = "the list is cut at its bound"
    return {"docs": found, "truncated": state["truncated"], "reason": reason}
