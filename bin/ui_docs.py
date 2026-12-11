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
import urllib.parse

MAX_BYTES = 2 * 1024 * 1024
TYPES = {".html": "text/html; charset=utf-8", ".md": "text/plain; charset=utf-8", ".png": "image/png", ".css": "text/css; charset=utf-8",
         ".svg": "image/svg+xml"}
CSP = "default-src 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; sandbox; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
PATH_MAX = 512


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
