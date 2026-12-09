"""The trace files: a buffered private append, a bounded read and the retention rules. Standard library only; no network, no subprocess.

Files are state/traces/<repo>_<ask>.jsonl (mode 0600; the directory 0700), or `.jsonl.gz` once the ask is closed. Writers append whole lines with
one `write` per flush and never fsync: a trace is a diagnostic, and a line lost to a crash is acceptable. Every function here is fail-open:
a problem comes back as a False, None or a short reason, never as an exception into the caller.
"""
from __future__ import annotations

import gzip
import io
import os
import re
import stat

from . import model

DIRNAME = "traces"
RETENTION_DAYS = 30
ASK_CAP_BYTES = 10 * 1024 * 1024   # per ask, plain or compressed
READ_CAP_BYTES = 4 * ASK_CAP_BYTES   # a read of a compressed file stops after this many decompressed bytes
CLOSE_IDLE_SECONDS = 24 * 3600     # an ask nobody wrote to for this long counts as closed
_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def traces_dir(state_dir):
    return os.path.join(str(state_dir), DIRNAME)


def file_stem(repo, ask):
    """`acme-org_widget-service_42`: the repo with a path-safe spelling, then the ask number. Never contains a path separator."""
    return "%s_%d" % (_NAME_RE.sub("_", str(repo)).strip("._") or "repo", int(ask))


def trace_path(state_dir, repo, ask):
    return os.path.join(traces_dir(state_dir), file_stem(repo, ask) + ".jsonl")


def _ensure_dir(path):
    os.makedirs(path, mode=0o700, exist_ok=True)


def append_lines(path, lines, cap=ASK_CAP_BYTES):
    """Append `lines` (strings, no newline) to `path`: one write, mode 0600, no fsync, no symlink followed. Returns (written, reason): written is
    False when nothing was written (a reason says why: a full file, an unwritable one). Never raises."""
    if not lines:
        return True, None
    try:
        data = ("\n".join(lines) + "\n").encode("utf-8")
        _ensure_dir(os.path.dirname(path))
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0), 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                return False, "not a regular file"
            if stat.S_IMODE(info.st_mode) != 0o600:
                os.fchmod(fd, 0o600)
            if info.st_size + len(data) > cap:
                return False, "file at its cap"
            os.write(fd, data)
        finally:
            os.close(fd)
        return True, None
    except Exception as err:   # fail open
        return False, "%s: %s" % (type(err).__name__, str(err)[:120])


class Buffer:
    """Lines collected during one daemon pass, written in one append per file by `flush`. Holds no handle between passes."""

    def __init__(self, state_dir, cap=ASK_CAP_BYTES):
        self.state_dir, self.cap, self.pending, self.last_error = state_dir, cap, {}, None

    def add(self, repo, ask, record):
        self.pending.setdefault((repo, int(ask)), []).append(model.encode(record))

    def flush(self):
        """Write what is pending; returns the number of lines written. A failure is kept in `last_error` and the lines are dropped (never retried
        forever, never raised)."""
        written, pending, self.pending = 0, self.pending, {}
        for (repo, ask), lines in pending.items():
            ok, reason = append_lines(trace_path(self.state_dir, repo, ask), lines, self.cap)
            if ok:
                written += len(lines)
            else:
                self.last_error = reason
        return written


def _read_bytes(path, limit):
    """The bytes of a regular file (opened without blocking, no link followed), at most `limit`; a `.gz` is decompressed up to READ_CAP_BYTES. None
    when it cannot be read."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            return None
        with os.fdopen(fd, "rb", closefd=False) as handle:
            if path.endswith(".gz"):
                with gzip.GzipFile(fileobj=io.BufferedReader(handle), mode="rb") as unzipped:
                    return unzipped.read(READ_CAP_BYTES)
            return handle.read(limit)
    except (OSError, EOFError, ValueError):
        return None   # an unreadable or truncated archive: no trace, said by the caller
    finally:
        os.close(fd)


def parse_records(raw):
    """(records, skipped) of the bytes of a trace file: corrupt and truncated lines are counted and skipped."""
    records, skipped = [], 0
    for line in raw.decode("utf-8", "replace").splitlines():
        if not line.strip():
            continue
        record = model.decode(line)
        if record is None:
            skipped += 1
        else:
            records.append(record)
    return records, skipped


def read_path_records(path):
    """(records, skipped) of one trace file by path (plain or `.gz`), or None when it cannot be read (missing, a link, not a regular file, a bad archive)."""
    raw = _read_bytes(path, ASK_CAP_BYTES + 1)
    return None if raw is None else parse_records(raw)


def read_records(state_dir, repo, ask):
    """(records, skipped, found): every well-formed span line of the ask's file (plain, else compressed), the count of lines skipped as corrupt, and
    whether any file was found. A truncated last line is skipped, not an error. Never raises."""
    base = trace_path(state_dir, repo, ask)
    records, skipped, found = [], 0, False
    for path in (base + ".gz", base):   # the archive of an earlier stretch first, then the file still being written
        got = read_path_records(path)
        if got is not None:
            found = True
            records += got[0]
            skipped += got[1]
    return records, skipped, found


def _trim_to_cap(path, cap):
    """Keep the newest whole lines of an oversized file so that it is at most `cap` bytes."""
    raw = _read_bytes(path, os.stat(path).st_size + 1)
    if raw is None:
        return False
    tail = raw[-cap:]
    cut = tail.find(b"\n")
    tail = tail[cut + 1:] if cut >= 0 and len(raw) > cap else tail
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        os.write(fd, tail)
    finally:
        os.close(fd)
    os.replace(tmp, path)
    return True


def _gzip_file(path):
    raw = _read_bytes(path, ASK_CAP_BYTES * 2)
    if raw is None:
        return False
    if os.path.exists(path + ".gz"):   # an ask that resumed after its first archive: the older lines stay in front
        older = _read_bytes(path + ".gz", 0)
        if older is None:
            return False
        raw = older + raw
    tmp = path + ".gz.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        with os.fdopen(fd, "wb", closefd=False) as handle, gzip.GzipFile(fileobj=handle, mode="wb") as zipped:
            zipped.write(raw)
    finally:
        os.close(fd)
    os.replace(tmp, path + ".gz")
    os.unlink(path)
    return True


def run_retention(state_dir, now, closed_stems=(), days=RETENTION_DAYS, cap=ASK_CAP_BYTES, idle=CLOSE_IDLE_SECONDS):
    """Apply the three rules to state/traces: a file not written for `days` days is removed; a plain file over `cap` bytes is cut to its newest
    whole lines; a plain file of a closed ask (its stem in `closed_stems`, or not written for `idle` seconds) is gzipped, and the plain file removed.
    Returns the list of (action, file name) it did. Never raises; one file's failure leaves the others."""
    done, base = [], traces_dir(state_dir)
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return done
    closed_stems = set(closed_stems)
    for name in names:
        if not (name.endswith(".jsonl") or name.endswith(".jsonl.gz")):
            continue
        path = os.path.join(base, name)
        try:
            info = os.lstat(path)
            if not stat.S_ISREG(info.st_mode):
                continue
            age = now - info.st_mtime
            if age > days * 86400:
                os.unlink(path)
                done.append(("expired", name))
                continue
            if name.endswith(".jsonl.gz"):
                continue
            if info.st_size > cap and _trim_to_cap(path, cap):
                done.append(("capped", name))
            if name[:-len(".jsonl")] in closed_stems or age > idle:
                if _gzip_file(path):
                    done.append(("gzipped", name))
        except Exception:   # fail open: this file is left as it is
            continue
    return done
