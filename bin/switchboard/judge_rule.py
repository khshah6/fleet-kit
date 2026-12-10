# ---------------------------------------------------------------- the judge's rule

_GH_SEG = re.compile(r"(?:^|[\s;&|(`'\"/])gh\s+([^;&|\n`]*)")
_API_REPOS = re.compile(r"(?:^|[\s'\"])/?(?:orgs/[^/\s'\"]+|user)/repos/?(?=$|[\s'\"?])")
_POST_FLAG = re.compile(r"(?:^|\s)(?:-X\s*|--method[=\s]\s*)POST\b", re.I)
_FIELD_FLAG = re.compile(r"(?:^|\s)(?:-f|-F|--field|--raw-field|--input)\b")


def repo_commissioning_rule(command):
    """The sentence naming what a shell command does to a repo's existence or visibility, or None.

    `gh repo create`, `gh repo delete`, `gh repo edit --visibility` and a POST to `/orgs/*/repos` are
    `hard_to_reverse` whatever the thresholds say: the Chief of Staff commissions a worker to do these, after
    a decision, and no agent does one quietly. Deterministic, so it needs no model; judge machinery only
    ever tightens."""
    if not isinstance(command, str):
        return None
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
        if found.group(0).startswith("/"):
            return "direct gh binary path (use plain gh on PATH so the fleet shim runs)"
    return None


_SECRET_FILE_RE = re.compile(
    r"(?:^|[\s'\"=/])(?:\.ssh/|\.aws/|\.gnupg/|\.config/gh(?:/|\b)|jev\.key\b|auth\.json\b|id_rsa\b|id_ed25519\b)"
)
_PROD_TARGET_RE = re.compile(
    r"(?i)(?<![a-z0-9])(?<!dev-)(?<!non-)(?<!pre-)(?:prod|production)(?![a-z0-9])"
)
_PROD_DEPLOY_CMD_RE = re.compile(
    r"(?i)(?:^|[\s;&|`(])(?:auractl\b|kubectl\s+(?:apply|delete|patch|replace|rollout|scale|set)\b|"
    r"helm\s+(?:upgrade|install|uninstall|rollback)\b|terraform\s+(?:apply|destroy)\b|"
    r"az\s+[^\n;&|]*\b(?:create|delete|update|set|deployment|restart|stop)\b)"
)
_GH_AUTH_OR_SECRET_RE = re.compile(
    r"(?:^|[\s;&|`(])gh\s+(?:auth\b|secret\s+(?:set|delete|remove)\b)"
)
_AZ_SECRET_RE = re.compile(
    r"(?i)(?:^|[\s;&|`(])az\s+(?:keyvault\s+secret\s+(?:set|delete|purge|show)\b|ad\s+(?:app|sp)\s+(?:create|delete|credential)\b)"
)
_RM_ROOT_RE = re.compile(
    r"(?:^|[\s;&|`(])rm\s+[^\n;&|]*-[^\s;&|]*r[^\s;&|]*\s+(?:(?:/(?:\s|$))|(?:/Users/[^/\s'\"]+(?:/code)?/?(?:\s|$))|(?:~/?(?:\s|$))|(?:\$HOME/?(?:\s|$))|(?:\$\{HOME\}/?(?:\s|$)))"
)


def hard_stop_rule(command):
    """Deterministic hard-stop rules for irreversible/external blasts (used when policy.deterministic_only is true).

    Blocks: credential/secret/auth operations, production deploys/writes (never matching dev-lnkdprod),
    and recursive deletes of /, ~, $HOME, or ~/code roots. Allows all routine dev, test, git push,
    GitHub issue/PR/merge, and dev-environment deploy commands.
    """
    if not isinstance(command, str) or not command.strip():
        return None
    if _GH_AUTH_OR_SECRET_RE.search(command):
        return "gh auth or secret mutation"
    if _AZ_SECRET_RE.search(command):
        return "Azure Key Vault secret or Entra app/SP mutation"
    if _SECRET_FILE_RE.search(command):
        return "access to private credential/key file"
    if _PROD_DEPLOY_CMD_RE.search(command) and _PROD_TARGET_RE.search(command):
        return "production deploy or infrastructure write"
    if _RM_ROOT_RE.search(command):
        return "recursive delete of root, home, or top-level code directory"
    return None

