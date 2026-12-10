# ---------------------------------------------------------------- worktree lifecycle (#321 slices S2, S3, S10)
#
# `launch` records a linked worktree it is pointed at ONLY when no other agent holds it (it does not run `git worktree add`, so it cannot prove it
# created it: the owner is inferred, which the docs say; an existing owner is never overwritten). `retire`, an automatic retire and
# `disk reclaim-worktrees --apply` remove a REGISTERED worktree only when `git status` is clean AND its HEAD is on a remote branch (pushed or
# merged); otherwise they keep it and say why in one line. A `done` report only says a worktree is reclaimable. Never an unregistered worktree,
# never a main checkout, never `--force`, never a branch. The kill switch is `worktree_reclaim.enabled: false` (and `on_done: false` for the done note).

import hashlib
import shutil
import stat
import sys
from contextlib import contextmanager
from pathlib import Path

WORKTREES_FILE = "worktrees.json"
WORKTREE_GIT_SECONDS = 20
WORKTREE_LOOK_MAX = 400       # candidates judged per run (the cap above counts removals only)
WORKTREE_RECLAIM_MAX = 20     # worktrees looked at per call: a pass or a command never does unbounded git work
# Ignored files that are regenerable build output: deleting them with the worktree loses nothing. ANY OTHER ignored file (.env, local config, data)
# is unrecoverable local state, so its worktree is kept.
IGNORED_SAFE = ("node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build", ".venv", "venv", ".DS_Store", ".tox", "target")
# Bazel output (#5): these names are regenerable wherever they sit; a top-level `bazel-*` entry is the convenience symlink Bazel makes and counts only
# while it IS a symlink (a real file called bazel-notes is the person's). Recognising a name never follows it: nothing here reads through a link.
BAZEL_OUTPUT_NAMES = (".bazel", "bazel-bin", "bazel-out", "bazel-testlogs")
BAZEL_MARKERS = ("WORKSPACE", "WORKSPACE.bazel", "MODULE.bazel")
BAZEL_SECONDS = 120           # the bound on one `bazel clean --expunge`
AGENT_NAME_PATTERN = r"[a-z][a-z0-9_-]{0,31}"   # the agent-name rule (NAME_RE of the entry), kept here so the part reads no more of the entry
CACHE_ENV = "FLEET_AGENT_CACHE"   # the pane wrapper turns it into XDG_CACHE_HOME


def is_build_output(path, entry):
    """True when the porcelain path `entry` (relative to worktree `path`) is regenerable build output: a known safe part, a .pyc, or Bazel output."""
    parts = entry.strip("/").split("/")
    if any(part in IGNORED_SAFE or part in BAZEL_OUTPUT_NAMES or part.endswith(".pyc") for part in parts):
        return True
    return parts[0].startswith("bazel-") and os.path.islink(os.path.join(path, parts[0]))


def worktree_config(config):
    section = (config or {}).get("worktree_reclaim") or {}
    return {"enabled": section.get("enabled", True) is not False, "on_done": section.get("on_done", True) is not False}


def validate_worktree_config(config, source):
    raw = config.get("worktree_reclaim")
    if raw is None:
        return
    if not isinstance(raw, dict) or set(raw) - {"enabled", "on_done"} or any(not isinstance(v, bool) for v in raw.values()):
        raise ConfigError("%s: 'worktree_reclaim' must be {\"enabled\": true|false, \"on_done\": true|false}, got %r" % (source, raw))


def _git(runner, path, *args):
    """git always runs for real (the `runner` the CLI passes may be a fleet fake that refuses other binaries): argv list, no shell, a timeout."""
    try:
        return subprocess.run(["git", "-C", str(path)] + list(args), capture_output=True, text=True, timeout=WORKTREE_GIT_SECONDS, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as err:
        return subprocess.CompletedProcess(args, 255, "", str(err))


def worktree_facts(runner, path):
    """{"exists", "linked", "main", "branch", "dirty", "pushed", "why"}: what git says about `path`. `linked` is True only for a LINKED worktree
    (its git dir differs from the common one); a main checkout is never linked. `pushed` is True when HEAD is on some remote branch (pushed or
    merged). Anything git cannot answer leaves `why` set and is treated as not safe to remove."""
    facts = {"exists": os.path.isdir(path), "linked": False, "main": None, "branch": None, "dirty": None, "pushed": None, "why": None}
    if not facts["exists"]:
        return facts
    gd = _git(runner, path, "rev-parse", "--path-format=absolute", "--git-dir")
    cd = _git(runner, path, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if gd.returncode != 0 or cd.returncode != 0:
        facts["why"] = "git cannot read it (%s)" % _one_line(gd.stderr or cd.stderr, 80)
        return facts
    git_dir, common = os.path.realpath(gd.stdout.strip()), os.path.realpath(cd.stdout.strip())
    facts["linked"] = git_dir != common
    facts["main"] = os.path.dirname(common) if os.path.basename(common) == ".git" else common
    head = _git(runner, path, "rev-parse", "--abbrev-ref", "HEAD")
    facts["branch"] = head.stdout.strip() if head.returncode == 0 else None
    status = _git(runner, path, "status", "--porcelain", "--untracked-files=all")
    if status.returncode != 0:
        facts["why"] = "git status failed (%s)" % _one_line(status.stderr, 80)
        return facts
    facts["dirty"] = [l for l in status.stdout.splitlines() if l.strip() and not (l.startswith("?? ") and is_build_output(path, l[3:]))]
    facts["build_output"] = [l[3:] for l in status.stdout.splitlines() if l.startswith("?? ") and not l[3:].startswith('"') and is_build_output(path, l[3:])]
    ignored = _git(runner, path, "status", "--porcelain", "--ignored", "--untracked-files=all")
    if ignored.returncode != 0:
        facts["why"] = "git could not list the ignored files (%s)" % _one_line(ignored.stderr, 80)
        return facts
    facts["ignored"] = [l[3:] for l in ignored.stdout.splitlines() if l.startswith("!! ") and not is_build_output(path, l[3:])]
    contains = _git(runner, path, "branch", "-r", "--contains", "HEAD")
    if contains.returncode != 0:
        facts["why"] = "git could not say whether HEAD is pushed (%s)" % _one_line(contains.stderr, 80)
        return facts
    facts["pushed"] = any(l.strip() and "->" not in l for l in contains.stdout.splitlines())
    return facts


def read_worktrees(state_dir):
    return _read_small(state_dir, WORKTREES_FILE)


def register_worktree(state_dir, path, agent, repo, branch, now):
    """Record one worktree (atomic, 0600, under the state lock). Returns True when written, False when it could not be, and the OWNER's name (a str)
    when another agent already holds it: an existing entry's owner is never overwritten."""
    try:
        with agent_lock(state_dir, "files", seconds=2):
            data = read_worktrees(state_dir)
            held = data.get(str(path))
            if isinstance(held, dict) and held.get("agent") not in (None, agent):
                return held.get("agent")   # a second claim never takes the owner over: the caller says so
            data[str(path)] = {"agent": agent, "repo": repo, "branch": branch, "created": int(now)}
            _write_small(state_dir, WORKTREES_FILE, data)
        return True
    except Exception:
        return False


def _unregister_worktree(state_dir, path):
    """Drop a registry entry. Returns whether it is gone (False: the registry could not be written; the caller says so)."""
    try:
        with agent_lock(state_dir, "files", seconds=2):
            data = read_worktrees(state_dir)
            if data.pop(str(path), None) is not None:
                _write_small(state_dir, WORKTREES_FILE, data)
        return True
    except Exception:
        return False


def worktree_in_use(engine, path):
    """None when no herdr pane (an agent's OR a plain terminal) has its working directory, or its foreground process's, inside `path`; else why it is
    kept. ONE `herdr pane list`, no row cap. Anything herdr cannot say keeps the worktree (no proof, no removal)."""
    herdr = getattr(engine, "herdr", None)
    if herdr is None:
        return None
    try:
        panes = herdr.pane_list()
    except HerdrError as err:
        return "herdr cannot say whether a pane works in it (%s)" % _one_line(str(err), 80)
    root = os.path.realpath(path).rstrip("/") + "/"
    for pane in panes:
        if not isinstance(pane, dict):
            return "herdr listed a pane this cannot read: it cannot say none works in it"
        for key in ("cwd", "foreground_cwd"):
            where = pane.get(key)
            if isinstance(where, str) and where and (os.path.realpath(where) + "/").startswith(root):
                return "herdr pane %s is working in it (%s): close it or leave that directory first" % (pane.get("pane_id"), key)
    return worktree_session_in_use(engine, root)


@contextmanager
def worktree_sweep(engine):
    """One session.list serves every in-use check inside the block; the cache is dropped on the way out, whatever happens."""
    before = (getattr(engine, "_wt_sweep", False), getattr(engine, "_wt_session_index", None))
    engine._wt_sweep, engine._wt_session_index = True, None
    try:
        yield
    finally:
        engine._wt_sweep, engine._wt_session_index = before


WORKTREE_SESSION_PAGES = 20    # pages of session.list read once per sweep; a list longer than this is incomplete


def worktree_session_index(engine):
    """({session id: directory}, complete) from ONE paged `session.list`, cached on the engine for the duration of a sweep (`engine._wt_sweep`);
    a call outside a sweep reads fresh. V2Error propagates (the caller keeps the worktree)."""
    cached = getattr(engine, "_wt_session_index", None)
    if cached is not None and getattr(engine, "_wt_sweep", False):
        return cached
    index, cursor, complete = {}, None, False
    for _ in range(WORKTREE_SESSION_PAGES):
        page, cursor = engine.v2.session_list_page(None, cursor)
        for item in page:
            if isinstance(item, dict) and isinstance(item.get("id"), str):
                index[item["id"]] = (item.get("location") or {}).get("directory") or item.get("directory")
        if cursor is None:
            complete = True
            break
    result = (index, complete)
    if getattr(engine, "_wt_sweep", False):
        engine._wt_session_index = result
    return result


def worktree_session_in_use(engine, root):
    """None when no NON-RETIRED agent's OpenCode session runs with its directory inside `root` (realpath, trailing "/"), else why it is kept. A session
    can run in a worktree while its pane sits elsewhere. The agents are those the switchboard knows (the pane-health registry and the last discovery);
    their sessions are looked up in ONE `session.list` per sweep. A list that cannot be read keeps the worktree, and so does a known session missing
    from an incomplete (too long) list; a session missing from a complete list is gone and is no one's directory."""
    if engine.state_dir is None:
        return None
    seen = registry_read(engine.state_dir)
    if not seen["whole"]:
        return "cannot read the agent registry (%s): cannot say no session runs in it" % _one_line(str(seen["problem"]), 80)
    retired = seen["retired"]
    known = {}
    for name, info in seen["agents"].items():   # the registry's local agents (a cloud worker's session is not in the local service)
        if isinstance(info.get("session"), str) and (info.get("kind") or "local") == "local":
            known[name] = info["session"]
    for name, obs in (getattr(getattr(engine, "discovery", None), "agents", None) or {}).items():
        if getattr(obs, "session_id", None):
            known[name] = obs.session_id
    todo = sorted((name, sid) for name, sid in known.items() if name not in retired)
    if not todo:
        return None
    try:
        index, complete = worktree_session_index(engine)
    except V2Error as err:
        return "cannot read the session list (%s): cannot say no session runs in it" % _one_line(str(err), 80)
    for name, sid in todo:
        if sid not in index:
            if not complete:
                return "the session of %s is not in the first %d pages of the session list: cannot say it does not run in it" % (name, WORKTREE_SESSION_PAGES)
            try:   # a list may hide a session `session.get` can read: ask for the one that is missing before calling it gone
                got = engine.v2.session_get(sid)
            except V2Error as err:
                if err.reason == "http" and err.status == 404:
                    continue
                return "cannot read the session of %s (%s): cannot say it does not run in it" % (name, _one_line(str(err), 80))
            index = dict(index, **{sid: ((got.get("location") or {}).get("directory") or got.get("directory")) if isinstance(got, dict) else None})
        where = index[sid]
        if isinstance(where, str) and where and (os.path.realpath(where) + "/").startswith(root):
            return "the session of %s (%s) runs in it: retire it first" % (name, sid)
    return None


def worktree_cache_root(state_dir, agent, path):
    """The isolated cache root of worktree `path` of `agent`: <state>/scratch/<agent>/cache/<key>, the key a hash of the worktree's real path, so launch and
    reclaim derive the same directory and two worktrees never share one. None for a name or state that cannot make one."""
    if state_dir is None or not isinstance(agent, str) or not re.fullmatch(AGENT_NAME_PATTERN, agent) or not isinstance(path, str) or not path:
        return None
    key = hashlib.sha256(os.path.realpath(path).encode("utf-8", "replace")).hexdigest()[:16]
    return Path(state_dir) / "scratch" / agent / "cache" / key


def _private_dir(path):
    """A real directory of ours (never a link), made 0700 when missing. OSError when it is anything else."""
    try:
        os.mkdir(str(path), 0o700)
    except FileExistsError:
        pass
    info = os.lstat(str(path))
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise OSError("%s is not a directory of ours" % path)


def agent_cache_env(engine, name, directory):
    """{FLEET_AGENT_CACHE, XDG_CACHE_HOME} naming the worktree's own cache root, made now (0700), when `directory` is a linked worktree; else {}. It fails
    OPEN: a root that cannot be made leaves the prior environment, and one line says why (stderr and the audit); the worker is never lost over it."""
    try:
        if engine.state_dir is None or not isinstance(directory, str) or not os.path.isfile(os.path.join(directory, ".git")):
            return {}
        root = worktree_cache_root(engine.state_dir, name, directory)
        if root is None:
            return {}
        base = Path(engine.state_dir) / "scratch" / name
        for made in (base.parent, base, base / "cache", root):
            _private_dir(made)
        return {CACHE_ENV: str(root), "XDG_CACHE_HOME": str(root)}
    except Exception as err:
        reason = "no isolated cache root for %s (%s): it starts with the shared cache" % (name, _one_line(str(err), 100))
        print("fleet-switchboard: %s" % reason, file=sys.stderr)
        if getattr(engine, "audit", None) is not None:
            try:
                engine.audit.append(engine.actor, "launch.cache_isolation_skipped", name, {"directory": str(directory), "reason": reason})
            except Exception:
                pass
        return {}


def _rmtree_writable(root):
    """Remove a tree that may hold read-only files (Bazel's output is read-only). Never follows a link: rmtree unlinks it."""
    def fix(func, target, _info):
        try:
            os.chmod(os.path.dirname(target), 0o700)
            if not os.path.islink(target):
                os.chmod(target, 0o700)
            func(target)
        except OSError:
            pass
    for current, dirs, _files in os.walk(root):   # followlinks is False: a linked directory is not entered
        for d in dirs:
            full = os.path.join(current, d)
            if not os.path.islink(full):
                try:
                    os.chmod(full, 0o700)
                except OSError:
                    pass
    shutil.rmtree(root, onerror=fix)


def teardown_cache_root(root):
    """Remove ONLY `root` (a worktree's own isolated cache root). A missing root is not an error. Returns one phrase for the result line."""
    if root is None:
        return "no isolated cache root"
    if not os.path.lexists(str(root)):
        return "no isolated cache root at %s (nothing to remove)" % root
    if os.path.islink(str(root)) or not os.path.isdir(str(root)):
        return "isolated cache root %s kept (not a plain directory)" % root
    try:
        _rmtree_writable(str(root))
    except OSError as err:
        return "isolated cache root %s could not be removed (%s)" % (root, _one_line(str(err), 80))
    return "isolated cache root %s removed" % root


def bazel_problem(path, root):
    """None when there is nothing to do or `bazel clean --expunge` ran cleanly in worktree `path` (under its isolated cache root `root` when it exists);
    else the one-line reason the worktree is kept. Only with a workspace marker and bazel on the PATH; bounded by BAZEL_SECONDS."""
    if not any(os.path.exists(os.path.join(path, marker)) for marker in BAZEL_MARKERS):
        return None
    binary = shutil.which("bazel")
    if binary is None:
        return None
    env = dict(os.environ)
    if root is not None and os.path.isdir(str(root)):
        env["XDG_CACHE_HOME"] = str(root)
    try:
        done = subprocess.run([binary, "clean", "--expunge"], cwd=path, env=env, capture_output=True, text=True, timeout=BAZEL_SECONDS, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return "bazel clean --expunge did not finish in %d s" % BAZEL_SECONDS
    except (OSError, subprocess.SubprocessError) as err:
        return "bazel clean --expunge could not run (%s)" % _one_line(str(err), 80)
    if done.returncode != 0:
        return "bazel clean --expunge failed (exit %d: %s)" % (done.returncode, _one_line(done.stderr or done.stdout, 80))
    return None


def scratch_worktrees(engine, name):
    """{path: entry} of the linked worktrees directly under <state>/scratch/<name>/ that are not registered: real directories (never a link) holding a `.git` file.
    Bounded by WORKTREE_LOOK_MAX. They are judged by the same rules as a registered worktree."""
    if engine.state_dir is None or not isinstance(name, str) or not re.fullmatch(AGENT_NAME_PATTERN, name):
        return {}
    base = os.path.join(os.path.realpath(str(engine.state_dir)), "scratch", name)
    found = {}
    try:
        children = sorted(os.listdir(base))[:WORKTREE_LOOK_MAX]
    except OSError:
        return {}
    for child in children:
        full = os.path.join(base, child)
        try:
            info = os.lstat(full)
            if not stat.S_ISDIR(info.st_mode) or not stat.S_ISREG(os.lstat(os.path.join(full, ".git")).st_mode):
                continue
        except OSError:
            continue
        found[full] = {"agent": name, "repo": None}
    return found


def reclaim_worktree(engine, runner, path, entry, apply=True):
    """(status, line) for ONE registered worktree: `removed`, `would-remove`, `kept` (with the reason), `gone` (the directory is already gone: the entry is
    dropped) or `refused` (not a linked worktree: never touched). Never forces, never removes a branch."""
    if not isinstance(entry, dict) or not isinstance(path, str) or not os.path.isabs(path) or path.startswith("-"):
        return "refused", "%s: refused: not a usable registry entry" % _one_line(str(path), 60)
    agent = entry.get("agent")
    facts = worktree_facts(runner, path)
    if not facts["exists"]:
        dropped = apply and _unregister_worktree(engine.state_dir, path)
        return "gone", "%s: already gone%s" % (path, "; dropped from the registry" if dropped else ("; the registry entry could not be dropped" if apply else ""))
    if facts["why"]:
        return "kept", "%s: kept: %s" % (path, facts["why"])
    if not facts["linked"]:
        return "refused", "%s: refused: it is a main checkout, never touched" % path
    if facts["dirty"]:
        return "kept", "%s: kept: uncommitted changes (%d file(s), e.g. %s)" % (path, len(facts["dirty"]), _one_line(facts["dirty"][0], 60))
    if facts.get("ignored"):
        return "kept", "%s: kept: ignored local file(s) that are not known build output would be lost (%d, e.g. %s)" % (path, len(facts["ignored"]), _one_line(facts["ignored"][0], 60))
    if not facts["pushed"]:
        return "kept", "%s: kept: unpushed (HEAD %s is on no remote branch)" % (path, facts["branch"] or "detached")
    busy = worktree_in_use(engine, path)
    if busy:
        return "kept", "%s: kept: %s" % (path, busy)
    if not apply:
        return "would-remove", "%s: would remove (clean, pushed; branch %s)" % (path, facts["branch"])
    root = os.path.realpath(path)   # untracked build output (target/ ...) is cleaned first: git refuses to remove a worktree that has untracked files
    output_links = [q for q in facts.get("build_output", []) if "/" not in q.strip("/") and q.startswith("bazel-") and os.path.islink(os.path.join(path, q.strip("/")))]
    output = [q for q in facts.get("build_output", []) if not any(os.path.islink(os.path.join(path, *q.split("/")[:i + 1])) for i in range(len(q.split("/"))))
              and os.path.realpath(os.path.join(path, q)).startswith(root + os.sep)]   # never a symlink, never a path that leaves the worktree
    if output:
        cleaned = _git(runner, path, "clean", "-fdx", "--", *output)   # only those untracked paths: never a tracked file, never another path
        if cleaned.returncode != 0:
            return "kept", "%s: kept: the untracked build output could not be cleaned (%s)" % (path, _one_line(cleaned.stderr, 100))
    cache_root = worktree_cache_root(engine.state_dir, agent, path)
    problem = bazel_problem(path, cache_root)
    if problem:
        return "kept", "%s: kept: %s" % (path, problem)
    for q in output_links:   # an untracked top-level bazel-* symlink: the LINK is unlinked, its target is never touched
        try:
            os.unlink(os.path.join(path, q.strip("/")))
        except OSError:
            pass
    again = _git(runner, path, "status", "--porcelain", "--untracked-files=all")   # the window between the check and the remove is as short as it can be
    if again.returncode != 0 or again.stdout.strip():
        return "kept", "%s: kept: it changed while it was being checked" % path
    done = _git(runner, facts["main"], "worktree", "remove", "--", str(path))
    if done.returncode != 0:
        return "kept", "%s: kept: git refused to remove it (%s)" % (path, _one_line(done.stderr, 100))
    torn = teardown_cache_root(cache_root)
    stale = "" if _unregister_worktree(engine.state_dir, path) else "; the registry entry could not be dropped (it is harmless: the directory is gone)"
    if engine.audit is not None:
        engine.audit.append(engine.actor, "worktree.removed", agent or path, {"path": str(path), "branch": facts["branch"], "repo": entry.get("repo")})
    return "removed", ("%s: removed (clean, pushed; branch %s kept). The session of %s cannot be resumed from that directory: it is gone; "
                       "the way back is a fresh launch under a new name; %s%s") % (path, facts["branch"], _one_line(str(agent or "its worker"), 40), torn, stale)


def reclaim_for_agent(engine, runner, name, apply=True, why="retired"):
    """Reclaim every REGISTERED worktree of agent `name`. Returns the one-line results (empty when it has none). Off with worktree_reclaim.enabled false."""
    if engine.state_dir is None:
        return []
    mine = {p: e for p, e in read_worktrees(engine.state_dir).items() if isinstance(e, dict) and e.get("agent") == name}
    held = {os.path.realpath(p) for p in mine}
    mine.update({p: e for p, e in scratch_worktrees(engine, name).items() if os.path.realpath(p) not in held})   # #5: linked worktrees inside its scratch directory
    if not mine:
        return []
    if not worktree_config(engine.config)["enabled"]:
        return ["worktree reclaim is switched off (worktree_reclaim.enabled is false): %d worktree(s) of %s kept" % (len(mine), name)]
    lines = []
    with worktree_sweep(engine):   # one session.list for the whole sweep
        results = []
        for path, entry in sorted(mine.items()):
            if len(results) >= WORKTREE_LOOK_MAX or sum(r[1] in ("removed", "would-remove") for r in results) >= WORKTREE_RECLAIM_MAX:
                break
            results.append((path,) + reclaim_worktree(engine, runner, path, entry, apply))
    for path, status, line in results:
        lines.append(line)
        if status == "kept" and engine.audit is not None:
            engine.audit.append(engine.actor, "worktree.kept", name, {"path": path, "reason": _one_line(line, 160), "after": why})
    if len(results) < len(mine):
        lines.append("%d of %d worktree(s) handled (cap %d), counting removals; `disk reclaim-worktrees` does the rest" % (len(results), len(mine), WORKTREE_RECLAIM_MAX))
    return lines


def worktree_of_directory(runner, directory):
    """(path, branch) when `directory` is a LINKED worktree root, else None."""
    facts = worktree_facts(runner, directory)
    if not facts["exists"] or not facts["linked"]:
        return None
    top = _git(runner, directory, "rev-parse", "--path-format=absolute", "--show-toplevel")
    path = top.stdout.strip() if top.returncode == 0 else directory
    return path, facts["branch"]


def cmd_disk_reclaim_worktrees(args, runner, now):
    """`disk reclaim-worktrees [--apply]`: the registered worktrees of RETIRED agents. A dry run by default; `--apply` is the operator's or the Chief of
    Staff's. Never an unregistered worktree, never a main checkout."""
    engine, state, config = build_engine(runner, now, "cli", writable=bool(args.apply))
    if args.apply:
        kind = gates_caller_kind(runner, now)
        if not (kind[0] == "person" or (kind[0] == "agent" and len(kind) > 2 and kind[2] == "chief-of-staff")):
            raise LaunchError("refused: only the operator or the Chief of Staff may --apply a worktree reclaim (%s is %s)" % (kind[1], "an agent" if kind[0] == "agent" else "not known"))
        if not worktree_config(config)["enabled"]:
            raise LaunchError("worktree reclaim is switched off (worktree_reclaim.enabled is false)")
    retired = registry_retired(state)
    registry = read_worktrees(state)
    todo = {p: e for p, e in registry.items() if isinstance(e, dict) and e.get("agent") in retired}
    held = {os.path.realpath(p) for p in todo}
    for gone in sorted(retired):   # #5: and the linked worktrees inside a retired agent's scratch directory
        todo.update({p: e for p, e in scratch_worktrees(engine, gone).items() if os.path.realpath(p) not in held})
    removed = kept = 0
    by_reason = {}
    with worktree_sweep(engine):   # one session.list for the whole sweep
        results = []
        for path, entry in sorted(todo.items()):
            if len(results) >= WORKTREE_LOOK_MAX or sum(r[0] in ("removed", "would-remove") for r in results) >= WORKTREE_RECLAIM_MAX:
                break
            results.append(reclaim_worktree(engine, runner, path, entry, bool(args.apply)))
    for status, line in results:
        print(line)
        removed += status in ("removed", "would-remove", "gone")
        kept += status in ("kept", "refused")
        if status == "kept" and ": kept: " in line:
            reason = re.split(r" \(|: |;|,", line.split(": kept: ", 1)[1])[0][:40]
            by_reason[reason] = by_reason.get(reason, 0) + 1
    if len(results) < len(todo):
        print("%s: only %d of %d worktree(s) handled (cap %d), counting removals; %d not reached: run it again for the rest" % (PROG, len(results), len(todo), WORKTREE_RECLAIM_MAX, len(todo) - len(results)))
    print("%s: %d registered worktree(s) of retired agents: %d %s, %d kept%s; %d registered in all, %d of agents not retired are left alone" % (
        PROG, len(todo), removed, "removed" if args.apply else "would be removed", kept, "" if args.apply else " (a dry run: add --apply; %d removable, %d kept%s; %d not reached)" % (removed, kept, "".join(" - %d %s" % (c, r) for r, c in sorted(by_reason.items())), len(todo) - len(results)),
        len(registry), len(registry) - len(todo)))
    return EXIT_OK


def cmd_disk_register_worktree(args, runner, now):
    """`disk register-worktree <path> --agent NAME`: record a worktree launch did not create. Same caller rule as `reattach` (operator, Chief of Staff or the agent's boss)."""
    engine, state, _ = build_engine(runner, now, "cli")
    who = reattach_caller_problem(engine, runner, now, engine.discover(engine.now()), args.agent)
    if who:
        raise LaunchError("refused: %s" % who)
    path = os.path.realpath(args.path)
    found = worktree_of_directory(runner, path)
    if found is None:
        raise LaunchError("%s is not a linked git worktree (a main checkout or a plain directory is never registered)" % path)
    done = register_worktree(state, found[0], args.agent, args.repo, found[1], now())
    if isinstance(done, str):
        raise LaunchError("refused: %s is already registered to %s; a second claim never takes it over" % (found[0], done))
    if done is not True:
        raise LaunchError("the registry could not be written: nothing changed")
    if engine.audit is not None:
        engine.audit.append(engine.actor, "worktree.registered", args.agent, {"path": found[0], "branch": found[1], "by": "register-worktree"})
    print("registered %s (branch %s) for %s" % (found[0], found[1], args.agent))
    return EXIT_OK
