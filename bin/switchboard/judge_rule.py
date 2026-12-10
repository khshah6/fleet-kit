# ---------------------------------------------------------------- the judge's rule

_GH_SEG = re.compile(r"(?:^|[\s;&|(`'\"/])gh\s+([^;&|\n`]*)")
_API_REPOS = re.compile(r"(?:^|[\s'\"])/?(?:orgs/[^/\s'\"]+|user)/repos/?(?=$|[\s'\"?])")
_POST_FLAG = re.compile(r"(?:^|\s)(?:-X\s*|--method[=\s]\s*)POST\b", re.I)
_FIELD_FLAG = re.compile(r"(?:^|\s)(?:-f|-F|--field|--raw-field|--input)\b")
_SEG_SPLIT = re.compile(r"(?:&&|\|\||[;|\n`])")
_SUBCMD_RE = re.compile(r"\$\(([^()]*)\)")
_ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def _shell_segments(command):
    """Split a shell command into top-level and simple $(...) sub-command segments."""
    segs = []
    for part in _SEG_SPLIT.split(command):
        part = part.strip()
        if part:
            segs.append(part)
        for sub in _SUBCMD_RE.findall(part):
            for subpart in _SEG_SPLIT.split(sub):
                subpart = subpart.strip()
                if subpart:
                    segs.append(subpart)
    return segs


def _segment_tokens(seg):
    """Tokenize one shell segment (shlex with whitespace fallback) and return (raw_cmd, basename_cmd, rest)."""
    import shlex
    try:
        tokens = shlex.split(seg, posix=True)
    except ValueError:
        tokens = seg.split()
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if _ENV_ASSIGN.match(tok):
            i += 1
            continue
        base = tok.rsplit("/", 1)[-1]
        if base in ("env", "exec", "command", "sudo", "nohup"):
            i += 1
            while i < len(tokens) and (tokens[i].startswith("-") or _ENV_ASSIGN.match(tokens[i])):
                i += 1
            continue
        if base == "timeout":
            i += 1
            while i < len(tokens) and tokens[i].startswith("-"):
                i += 1
            if i < len(tokens):
                i += 1  # duration
            continue
        break
    if i >= len(tokens):
        return "", "", []
    raw = tokens[i]
    return raw, raw.rsplit("/", 1)[-1], tokens[i + 1:]


def repo_commissioning_rule(command):
    """The sentence naming what a shell command does to a repo's existence or visibility, or None.

    `gh repo create`, `gh repo delete`, `gh repo edit --visibility` and a POST to `/orgs/*/repos` are
    `hard_to_reverse` whatever the thresholds say: the Chief of Staff commissions a worker to do these, after
    a decision, and no agent does one quietly. Deterministic, so it needs no model; judge machinery only
    ever tightens."""
    if not isinstance(command, str):
        return None
    for seg in _shell_segments(command):
        raw, base, _ = _segment_tokens(seg)
        if base == "gh" and "/" in raw:
            return "direct gh binary path (use plain gh on PATH so the fleet shim runs)"
    for found in _GH_SEG.finditer(command):
        words = found.group(1)
        positional = [w for w in words.split() if not w.startswith("-")]
        if positional[:2] in (["repo", "create"], ["repo", "delete"]):
            return "gh repo %s" % positional[1]
        if positional[:2] == ["repo", "edit"] and re.search(r"(?:^|\s)--visibility\b", words):
            return "gh repo edit --visibility"
        if positional[:1] == ["api"] and _API_REPOS.search(" " + words) \
                and (_POST_FLAG.search(words) or (_FIELD_FLAG.search(words) and not re.search(r"(?:-X|--method)", words))):
            return "gh api POST to a repo-creating endpoint"
    return None


_SECRET_FILE_RE = re.compile(
    r"(?:^|[/=])(?:\.ssh/|\.aws/|\.gnupg/|\.config/gh(?:/|$)|jev\.key$|auth\.json$|id_rsa(?:\.pub)?$|id_ed25519(?:\.pub)?$)"
)
_PROD_TARGET_RE = re.compile(
    r"(?i)(?<![a-z0-9])(?<!dev-)(?<!non-)(?<!pre-)(?:prod|production)(?![a-z0-9])"
)
_RM_ROOT_TARGET_RE = re.compile(
    r"^(?:/|/Users/[^/]+(?:/code)?/?|~/?|\$HOME/?|\$\{HOME\}/?)$"
)
_PROSE_CMDS = frozenset({"fleet-switchboard", "echo", "printf", "grep", "rg"})


def hard_stop_rule(command):
    """Deterministic hard-stop rules for irreversible/external blasts (used when policy.deterministic_only is true).

    Evaluates actual command positions (and simple $(...) sub-commands) so quoted prose or file arguments
    in grep/echo/fleet-switchboard do not false-fire. Blocks: credential/secret/auth operations, production
    deploys/writes (never matching dev-lnkdprod), and recursive deletes of /, ~, $HOME, or ~/code roots.
    """
    if not isinstance(command, str) or not command.strip():
        return None
    for seg in _shell_segments(command):
        _, cmd, args = _segment_tokens(seg)
        if not cmd:
            continue
        cmd_l = cmd.lower()
        pos = [a for a in args if not a.startswith("-")]
        if cmd_l == "gh":
            if pos[:1] == ["auth"] or (pos[:1] == ["secret"] and pos[1:2] in (["set"], ["delete"], ["remove"])):
                return "gh auth or secret mutation"
        elif cmd_l == "az":
            low_pos = [a.lower() for a in pos]
            if low_pos[:2] == ["keyvault", "secret"] and low_pos[2:3] in (["set"], ["delete"], ["purge"], ["show"]):
                return "Azure Key Vault secret or Entra app/SP mutation"
            if low_pos[:1] == ["ad"] and low_pos[1:2] in (["app"], ["sp"]) and low_pos[2:3] in (["create"], ["delete"], ["credential"]):
                return "Azure Key Vault secret or Entra app/SP mutation"
            if any(w in low_pos for w in ("create", "delete", "update", "set", "deployment", "restart", "stop")) \
                    and any(_PROD_TARGET_RE.search(a) for a in args):
                return "production deploy or infrastructure write"
        elif cmd_l == "auractl":
            if any(_PROD_TARGET_RE.search(a) for a in args):
                return "production deploy or infrastructure write"
        elif cmd_l == "kubectl":
            if pos[:1] and pos[0].lower() in ("apply", "delete", "patch", "replace", "rollout", "scale", "set") \
                    and any(_PROD_TARGET_RE.search(a) for a in args):
                return "production deploy or infrastructure write"
        elif cmd_l == "helm":
            if pos[:1] and pos[0].lower() in ("upgrade", "install", "uninstall", "rollback") \
                    and any(_PROD_TARGET_RE.search(a) for a in args):
                return "production deploy or infrastructure write"
        elif cmd_l == "terraform":
            if pos[:1] and pos[0].lower() in ("apply", "destroy") \
                    and any(_PROD_TARGET_RE.search(a) for a in args):
                return "production deploy or infrastructure write"
        elif cmd_l == "rm":
            recursive = any(
                (a.startswith("-") and not a.startswith("--") and ("r" in a.lower())) or a == "--recursive"
                for a in args
            )
            if recursive and any(_RM_ROOT_TARGET_RE.match(a) for a in pos):
                return "recursive delete of root, home, or top-level code directory"
        if cmd_l not in _PROSE_CMDS:
            if any(_SECRET_FILE_RE.search(a) for a in args):
                return "access to private credential/key file"
    return None

