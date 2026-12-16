# cloud-worker (slice B)

Launcher, reaper, end hook and token mint for cloud workers, built to `docs/cloud-worker-interface.md`.

The token service answers `GET /healthz` with HTTP 200 `{"ok": true}` as its unauthenticated liveness endpoint (no mint, no log line); every other GET is refused with 405.

- `cloud-worker create|stop|extend|delete|status|snapshot|reap` (`cloud_worker.py`): reaches the cloud only through `kubectl`
  (`CW_KUBECTL`, `CW_CLOUD_NAMESPACE`); writes one audit line per action to `CW_CLOUD_AUDIT`
  (default `~/.local/state/cw-cloud/audit.jsonl`, mode 0600). `reap` is one pass (or `--loop SECONDS`, never slower
  than 60); run it from a cron-like scheduler. It stops a pod past its hard deadline, or idle (not busy, last
  activity older than the idle time, read by `kubectl exec <pod> -- cw-worker-activity`; an unreadable answer is not a reason to stop).
  **Managed reaper (opt-in).** The installer's `--with-cloud-reaper` option writes and loads a service from the two
  reaper templates under `templates/` (a macOS LaunchAgent or a systemd user unit; the steps are in
  `docs/cloud-operator-quickstart.md`): it runs `cloud-worker reap --loop 60` at login, restarts after any exit (30 s apart, so a
  crash loop cannot spin) and logs under the switchboard state directory (`cloud-reaper-stderr.log`). It is opt-in, like the
  heartbeat's service, because it needs a cluster login this machine may not have; the default install does not touch it, and the
  installer's uninstall removes it. The template holds no secret: the installer copies only the non-secret `CW_*` settings it finds
  in its own environment (names and file paths, never a token; a password in a URL is refused) and the reaper reads the operator's
  token FILE by path. After the private settings file lands, the reaper reads it as the launcher does. Every ending writes one line
  `<UTC time> reaper exiting: WHY`: end of its pass, stopped by a signal, stopped by an interrupt, an error (a crash in a pass), or
  `cluster login failed: ...` (a login failure exits non-zero). A restarted reaper stops by name and finds no pod for one the last
  pass already stopped, so nothing is stopped twice. Only one reaper runs at a time: it takes an exclusive lock (a 0600 file named for the user's namespace in `~/.local/state/cw-cloud/locks`, found through the password database, so a different audit file, state directory or login (a token file, a kube context, a kubeconfig) is still a rival; one user runs one reaper per namespace. The lock directory itself is checked for owner and mode, its parents are not walked, which is adequate for a lock) before its first pass and a second one exits at once with `not started: another reaper holds the lock` (the kernel drops the lock when a holder dies, however it dies). A stop uses the pod's own run id where the pod carries one. The installer writes the service file only when the target is a plain file of the user's own (never through a symlink), by temp file and rename, and its uninstall removes only a file the template makes (a regular file of the user's own with other content is overwritten by install, by rename, as the installer's own path; a symlink, a non-regular file, a foreign or group-writable file is refused). Path settings must be absolute paths of plain characters. A `path_walk` earlier on `sys.path` (the launcher directory or `PYTHONPATH`) would win over the kit's: that is the same user's own environment, not a boundary. While the Mac sleeps the reaper pauses. The installer's `--cloud-reaper-only` option installs and loads that service and nothing else: it writes the reaper's service file (mode 0600) and the state directory, and leaves the config, the profile pieces, the command link, the plugin link, the switchboard's own service and the daemon alone. It first checks the settings file (`cloud.env`: a regular file of the user's own, mode 0600, with the cluster login names `CW_CLOUD_SERVER`, `CW_CLOUD_NAMESPACE` and `CW_CLOUD_TOKEN_FILE` (the last from the install's environment) and the vault names `CW_VAULT_NAME`, `CW_VAULT_SUBSCRIPTION`) and refuses with one named line, writing nothing; the full `--with-cloud-reaper` install does not check. The way back is `install --uninstall --cloud-reaper-only`, which removes only the reaper's service file; plain `--uninstall` (and `--uninstall --no-service`) removes more than the reaper: the herdr plugin link (unless `--no-herdr-link`), the plugin, agent and skill pieces, the wrapper and the command link. Prerequisites: the Mac must be awake (the reaper pauses when it sleeps) and the vault must be reachable from this machine (a source-address allowlist: from another network the refresh is refused and the reaper keeps its old token until it ends).

  **Renewal cadence, slow passes and the end hook's nothing-to-push rule.** The reaper renews each git token that is 30 minutes old as the first step of every pass and, on a thread of its own, refreshes its own cluster login and renews the due tokens at least every 10 minutes (`RENEW_CADENCE_SECONDS`) whatever a pass is doing, and a renewal answered Unauthorized refreshes the login and is retried once in the same pass. A pass that takes longer than `SLOW_PASS_SECONDS` (600 seconds) writes one line on the reaper's own log and one audit line (action `slow-reap-pass`) with its seconds, and a short pass writes none. The reaper runs today on the operator's Mac as a launchd job, so a stalled reaper is seen within one pass by that line and not an hour later, and a pass that is slow because the Mac swaps or sleeps shows it in the seconds. The reaper restarts itself when the installed code changes: it compares a digest of its own code on disk (`cloud_worker.py` and the kit modules it imports) between two passes, never inside a stop, writes one audit line (action `reaper-restart`), exits with status 0 and the service manager starts it again. A change of its service file (its environment or arguments) still needs the install command. A HUNG cluster call holds the reaper's renewal lock for as long as the call's own timeout (120 seconds): no regression. The end hook decides whether there is nothing to push after a bounded fetch with prune (20 seconds at most, no retry): it fetches first and falls back to the local references only when the fetch fails (then one line says the answer is from local references): a clean tree with no commit beyond its remote-tracking refs skips the push, prints one line `cw-prestop: nothing to push` and ends ok, while one unpushed commit is pushed as before and its failure is reported. The stops of one pass run four at a time (`REAP_PARALLEL`), each on its own copy of the launcher's per-stop state, and the list a pass returns keeps the order of the pods; one stop has its own limit (`REAP_STOP_SECONDS`, 420 seconds): when it is hit the wait is abandoned for that pass (the launcher cannot reach its kubectl client, so the thread is left to end by itself and every call it makes after that is dropped), the pod is left whole and un-annotated, one audit line (action `stop`, ok false) says `stop hit its limit: N seconds (limit M)` with the worker, and the stop is tried again at the next pass.
  **A call answered Unauthorized.** When a cluster call of the reaper (a renewal, a stop's pod read, an activity read, the pod list) is answered Unauthorized, the reaper makes a refresh at once of its own login and retries that call once (never the end hook's exec, never a create). The refresh goes through the refresher's own retry gap, so the vault is read at most every five minutes however many answers arrive, and its audit line (action `refresh-cluster-token`) holds the fixed reason `refreshed on unauthorized` and no cluster text. The margin stays 20 minutes (a refresh at 40 minutes of the 60), pinned by a test.
  **The reaper's own cluster login and the minter.** The reaper keeps its own login fresh (the token file, renewed when under 20 minutes
  are left). The UNATTENDED reaper pins its mint command (`strict`, below); the interactive launch path keeps its previous behaviour, since it
  runs in the person's own shell, which can read the vault with the person's own login anyway. The launch path keeps its previous behaviour: `CW_KUBECTL`, `CW_CLUSTER_ADMIN_CMD` and `CW_CLOUD_NAMESPACE` can still be set by whoever controls the launcher's environment (an interactive shell with the person's own login): unchanged. The new guards protect the UNATTENDED reaper service. With the minter credential (a ServiceAccount that can only create tokens for `cw-operator`) the administrator credential no longer travels this route: the residual risk is the minter's token for `cw-operator` only. This is a stated limit, not a fix. The unattended reaper uses a fixed route: it ignores `CW_KUBECTL`, `CW_CLUSTER_ADMIN_CMD` and `CW_CLUSTER_TOKEN_CMD` (neither
  the environment nor `cloud.env` is read for them). It reads the vault through `az`, and runs `kubectl`, each resolved to an absolute path
  from a FIXED list (`/opt/homebrew/bin/az`, `/usr/local/bin/az`, `/usr/bin/az`; `/opt/homebrew/bin/kubectl`, `/usr/local/bin/kubectl`,
  `/usr/bin/kubectl`), never from `PATH`, and only an existing regular executable file that is not group- or world-writable and is owned by
  root or the running user. The command is `create token cw-operator --duration=Nm` with `-n` the namespace (`CW_CLOUD_NAMESPACE`, a DNS-1123
  label); the account, the subcommand and the duration are fixed in code. The vault names (`CW_VAULT_SUBSCRIPTION`, `CW_VAULT_NAME`,
  `CW_CLUSTER_ADMIN_SECRET`) stay settings. A person who needs a custom command uses the launch path. The children run with a minimal
  environment (a fixed `PATH`, `HOME`, `LANG`, `AZURE_CONFIG_DIR` only when you set it, `KUBECONFIG=/dev/null`) and nothing else.
  If one of those three names is set (in the process environment or in `cloud.env`), the refresh still uses the fixed route and the reaper
  names the setting, never its value: on the first pass and then at most once an hour it prints `cluster login: CW_KUBECTL is ignored in the
  unattended refresh (the reaper uses a fixed kubectl path); use the launch path for a custom command` on stderr and writes one audit line
  (action `ignored-setting-notice`) per name. The settings the reaper's `cloud.env` needs are NAMES only: the cluster server
  (`CW_CLOUD_SERVER`), the namespace (`CW_CLOUD_NAMESPACE`), the token file (`CW_CLOUD_TOKEN_FILE`), the vault names (`CW_VAULT_NAME`,
  `CW_VAULT_SUBSCRIPTION`), `CW_CLUSTER_ADMIN_SECRET` (the NAME of the vault secret, not its content), and optionally
  `CW_CLUSTER_TOKEN_DURATION`.
  The fixed kubectl and az lists are /opt/homebrew/bin, /usr/local/bin and /usr/bin: the check requires a regular executable that is not group- or world-writable and owned by root or the reaper's own user, and it does not check the parent directories. Homebrew's directory is writable by the installing user, so a process running as the same user can plant a user-owned executable there: a residual of any same-user service, not a fix.
  The reaper's az keeps HOME and AZURE_CONFIG_DIR from the reaper's environment: whoever sets that environment can change which login state az uses, but not which program runs.
  **The minter credential is LONG-LIVED.** The vault holds a long-lived minter token for ONE account's tokens (`cw-operator` in the cloud
  namespace): not cluster admin, but not short-lived. The Secret `cw-minter-token` is a `kubernetes.io/service-account-token` Secret, so the
  control plane fills it with a NON-EXPIRING bearer token for `cw-minter`. Whoever reads that vault secret can mint `cw-operator` tokens (up to
  the server's maximum lifetime) until the Secret is deleted. The Role bounds the ACCOUNT (only `create` on `serviceaccounts/token` for
  `cw-operator`), not the LIFETIME: a holder using the API directly can ask for a token longer than 60 minutes; the 60-minute cap is in the
  launcher code only, and this change does not enforce the server's maximum. Who holds the vault copy: the vault's readers, that is the operators
  and the launcher's settings route. A short-lived alternative exists in principle (an Entra login through `CW_CLUSTER_TOKEN_CMD` on the launch
  path); that is a later ask.
  *Rotate the minter token:* delete the Secret `cw-minter-token` and re-apply the manifest (`kubectl apply -f cloud/k8s/cw-minter.yaml`) so the
  control plane issues a new token; write the new kubeconfig into the vault under the same secret name by pipe (never printed); then check
  (the `can-i` and `create token` checks below).
  The credential behind the vault secret named by `CW_CLUSTER_ADMIN_SECRET` is a MINTER-ONLY kubeconfig: a ServiceAccount (`cw-minter`) whose
  only right is `create` on `serviceaccounts/token` for `cw-operator`. It used to be a cluster administrator's kubeconfig, and the code is
  safe under both. On this deployment the minter is live.
  *The minter manifest* is `cloud/k8s/cw-minter.yaml` (four objects in namespace `cw`, label `app: cw-minter`, no secret in the file: the
  ServiceAccount, a Role with the one rule, the RoleBinding and the token Secret that the cluster fills in). To apply it: run a server dry
  run first (`kubectl apply --dry-run=server -f cloud/k8s/cw-minter.yaml`), get the Chief of Staff's word, then
  `kubectl apply -f cloud/k8s/cw-minter.yaml`. Build the kubeconfig of `cw-minter` (the server, the cluster CA and the token of the Secret
  `cw-minter-token`) and put it in the vault under the secret NAME that `CW_CLUSTER_ADMIN_SECRET` names, by pipe, never printed. Check it:
  `kubectl auth can-i create serviceaccounts/token -n cw` with the minter's own kubeconfig answers yes (and `can-i` for pods answers no); a real `kubectl create token cw-operator` with the minter's kubeconfig works
  and the same for `default` is refused. Rollback: revert `CW_CLUSTER_ADMIN_SECRET` in the settings FIRST (point it back at the earlier secret name), then delete the minter
  objects (`kubectl -n cw delete -l app=cw-minter serviceaccount,role,rolebinding,secret`), then the vault secret.
  *Token file limits.* The token file's expiry is read from the token's own `exp` claim, which is NOT verified (the file is the person's, mode
  0600 and the user's own: a file that others can read, or that is not the user's, counts as expired and is replaced). A token with no
  readable `exp` (not a JWT) is accepted at mint time with no lifetime check, and the file then counts as expired on every read, so it is
  renewed at each retry gap (at most every 5 minutes). After a failed refresh the next try is no sooner than 300 s later; a clock that
  jumps back counts as expired and retries. `main` calls the refresh once before the loop and the loop's first pass checks again: harmless
  (the second is a no-op, the file is fresh).
- `end_hook.py`, installed in the image as `cw-end-hook`: WIP commit, push to `<worker>/wip`, one JSON line. `--prestop` (used by the container's `cw-prestop` hook) pushes with a plain push, never forced, and prints one plain line. The hook does not trust the repository's configuration: it refuses a repository whose local configuration has any key outside a CLOSED allow-list of named inert keys (no wildcard: `gc.*` and `pack.*` are refused because `gc.recentObjectsHook` runs a command; the keys are core.repositoryformatversion/filemode/bare/logallrefupdates/ignorecase/precomposeunicode/symlinks, user.name/email, remote.origin.url/pushurl/fetch, init.defaultbranch, receive.denycurrentbranch and the exact forms branch.NAME.remote (origin or .) and branch.NAME.merge (refs/heads/...); a clone made with `--filter` (partial clone) or git-lfs writes other keys and is therefore refused: no push for those repositories), runs every git call by an absolute path with automatic gc and maintenance pinned off, and prints one `cw-prestop:` line (it names the key and up to 50 unpushed file names, never a value; The line is the only trace of a refused run; it lives in the pod's log and ends with the pod unless the cluster ships logs elsewhere (nothing in the repository keeps it); the remote url is compared after userinfo is stripped, and the push goes to the URL built from CW_REPO whatever the remote says), ignores every global/system configuration, and pushes only to the explicit address of the worker's own repository with the pod's own credential helper; the honest limit: the pod token lives 60 minutes (until the reaper renews tokens) and the hook runs only while the token is valid. If the repository's configuration is odd or hostile the hook pushes nothing and the unpushed work is LOST when the pod ends (the work is NOT retained: the pod is deleted after the hook; the trade-off for not trusting that configuration); the one output line names the key only, never a value.
- `token_mint.py`, installed as `cw-token-mint`: mints a token at start and on demand, refuses more than 3600 s,
  writes it to a tmpfs file only.
- Tests: `bin/test-cloud-launcher` (fake `kubectl`, fake clock, real `git`, loopback HTTP; no cloud).

## What the image (slice A) must provide
`cw-end-hook` and `cw-worker-activity` (prints `{"busy": bool, "last_activity": "<ISO UTC>"}` from the worker's
own session state, never from inbound requests), `cw-token-mint` run at start, a readiness probe on `:4096/health`.

## Cluster context
Every `kubectl` call passes `--context "$CW_KUBE_CONTEXT"`, and `--kubeconfig "$CW_KUBECONFIG"` when that is set. If
`CW_KUBE_CONTEXT` is unset or empty, every command refuses to run (exit 2) and calls nothing: the active context is never
used, because it moves when you work in other clusters.

## Service-account login, per-run secrets, image pull secret
With `CW_CLOUD_SERVER` and `CW_CLOUD_TOKEN_FILE` set (and optionally `CW_CLOUD_CA_FILE`) the launcher logs in as the
`cw-operator` account of `cloud/k8s/operator-rbac.yaml` (one namespaced Role: pods, logs, exec, port-forward, secrets, and the StatefulSets rule of a persistent orchestrator; no
wildcard, nothing cluster-wide). Every `kubectl` call carries a generated `--kubeconfig` (mode 0600, private temp dir, removed at
exit) whose only credential is the token file's path. It never uses `--token` or an administrator kubeconfig, and refuses
if `CW_KUBECONFIG` or `CW_KUBE_CONTEXT` is also set. A missing or unreadable token file exits 3 (`token unavailable`) with no call.

`create --pull-secret NAME` sets `imagePullSecrets`. `create --run-secret-fd NAME=N` (repeatable) reads each value once from
descriptor `N`, pipes it to `kubectl` on stdin into one Secret `<pod>-run`, and mounts it read-only at `/run/cw/NAME` (0400).
The Secret goes with the pod at `stop`, `delete` and a failed or interrupted `create`; a pod kept because the end hook failed keeps it.

The reaper's pass also removes a per-run Secret whose pod is absent: `<pod>-run`, and the `<pod>-pw` of the same pod. It does so when the pod is absent now AND the Secret is more than 3600 seconds old (`ORPHAN_SECRET_AFTER_SECONDS`, one named constant, not a setting); that age is an upper bound of how long the pod has been gone, so a Secret may go at the first pass after the hour, not an hour after the pod ended. Each is deleted by its exact name through the launcher's own delete, with one audit line (action `orphan-secret-removed`: the Secret's name, its age in seconds, the reason). Never removed: a Secret whose pod is listed, a Secret younger than an hour, a persistent orchestrator's Secret (its pod is the name plus `-0`), the hub's Secrets and any Secret without the launcher's label; an unreadable list deletes nothing and is reported once. A lane that needs a Secret to outlive its pod must keep the pod (a stop that keeps the pod keeps its Secret). The age is read against the pass's own clock (the machine running the reaper) and the cluster's creation time, so a clock wrong by hours moves the hour by hours. A Secret older than an hour whose pod is absent at that moment is removed even if the same worker is launched again a moment later (a relaunch under the same name needs its Secrets made new: the exclusive create fails while an old Secret is there). For the persistent orchestrator the pod is NAME-0 and carries the label app=cw-worker, its Secrets are NAME-run (label cw/pod=NAME) and NAME-pw, so the rule that the Secret's pod name plus -0 is in the pod list keeps them while the pod is listed (a pod missing from the list for longer than the Secret's age loses them at the next pass).

Accepted scope of the role: `cw-operator` can get and list every secret in the workers namespace (a Role cannot limit `list` by label), so the namespace must hold only worker pods and their per-pod secrets; that is enforced in the deployment repository, not here.

**The one-verb node rule (`list` on `nodes`).** The `cw-operator` role of `cloud/k8s/operator-rbac.yaml` is namespaced: pods, their logs, exec, port-forward and secrets in the workers' namespace, and nothing cluster-wide. Reading the cluster's NODES needs one more rule, and it cannot live in that Role: a namespaced Role cannot grant a cluster-scoped resource. It is a `ClusterRole` with exactly ONE rule, `list` on `nodes` (the core API group), bound to the `cw-operator` service account by a `ClusterRoleBinding`: `list` on `nodes`, and nothing else (no `get`, no `watch`, no write, no wildcard). `kubectl get nodes -o json` is a list, so that verb is enough. It is the OWNER's step, applied apart from the code (its own manifest, its own pull request), and the code works with or without it: `cloud-worker snapshot` reads the pods either way, and when the node list is refused it says so (`nodes_read` false) instead of failing, and the switchboard's `status` then counts the nodes by the **pod placement** (the distinct node names of the pods) and says that in the line: it cannot see the idle nodes. Nothing else is asked of the cluster: the status read makes no write call at all.

Everything that renders `kubectl` output (errors, the end hook's text, audit reasons) passes through one `scrub()`: this run's secret values and any 8+ character piece of one, token-shaped strings, long base64/hex runs, an `Authorization` header of any scheme (any case and spacing) and the `user:password@` of a URL of any scheme are removed, then the text is cut (the launcher, the run record and the driver all use this one function). Limits: the Authorization shape removes the rest of its header line and its folded continuation lines; the URL shape removes the userinfo of a `scheme://` URL only inside its own part (the user and the password hold no `/ ? # @ :`, so host, path, query and fragment survive: scoped packages, `@user` paths, `?email=a@b`, a port), and an unencoded password with those characters only when a `:` follows the user and what follows is not a bare port (every quantifier bounded, so hostile text cannot slow the scan); a secret split by a newline is caught only for pieces of 8 or more characters (the existing rule); two known slip-throughs: a password that starts with digits and then holds `/`, `?` or `#` (it reads as a port), and a user part over 200 characters; a credential that is not in either shape and is not a registered value is not recognised. A failed `create`, `stop` or `delete` that leaves a per-run Secret says so once (audit and stderr) with its name and the exact `kubectl ... delete secret NAME` command, never a value.

## The persistent orchestrator (ask #1509)

`create --agent orchestrator --boss NAME --persistent` (the switchboard's `launch --cloud --agent orchestrator --persistent`) makes an always-on orchestrator: ONE StatefulSet (apps/v1, one replica, the headless agent service `cw-agents`), a pod template that is the worker pod with restart policy Always, NO `activeDeadlineSeconds`, no `cw/hard-deadline`, `cw/idle-seconds` or `cw/max-hard` annotation, and the annotation `cw/persistent: "true"`. Its pod is `NAME-0` (the hub entry holds that address). The cause: every launcher pod was a one-shot pod with a hard deadline, and the workload lookup needs a strict match to be safe, so `Kube.get_workload` reads only the exact not-found answer for the exact object as missing, reports the exact forbidden answer as the missing rule, and treats every other answer as unreadable.

- Valid only with `--agent orchestrator` and the per-run git-token Secret (`--run-secret-fd git-token=N`); refused (exit 2, nothing created) for a worker, with `--stack`, or without that route. The answer carries `persistent: true` and null idle and hard deadlines; the audit create line and the run record carry `persistent: true`.
- Settings maximum: `CW_MAX_PERSISTENT`, an integer 1 to 20, default 2 (a row of the settings table); a launch above it or with an unreadable count is refused (exit 2, nothing created). The maximum is a ceiling checked at launch, not a lock: two launches at the same moment can each count below the maximum and both succeed.
- The autoscaler's do-not-evict mark is NOT set by this change: the node of a persistent orchestrator is protected from a scale-down only once ask 1519 lands. There is no `cw/role` annotation on the template at this head (the token role of ask 1508 composes in a plain merge); renewal runs only for a pod judged owned by a readable StatefulSet, so a lost read stops renewal.
- `delete NAME --force` refuses a persistent orchestrator (exit status 2, naming the stop command). A stop or a delete of a worker whose pod is absent takes ONE strict read of the StatefulSet named like the worker and refuses, keeping everything, on every answer but the exact not-found; the Role rule for StatefulSets (the administrator's step) must therefore be applied BEFORE this change is installed, or every stop of a worker with a gone pod, a plain one too, fails until it is.
- The reaper never stops a persistent orchestrator: it is judged through its StatefulSet only. An unreadable or mismatching workload leaves the pod untouched and the pass reports one line `persistent workload unreadable: left alone`; that report fails the reaper's exit code on every pass until the workload is readable again (loud on purpose; nothing is stopped). The git token renewal finds the per-run Secret by the worker's name (a missing Secret is one report line); it never stops a pod.
- The stop: the end hook first (a failed push keeps the pod AND the workload), then the StatefulSet is deleted FIRST with `kubectl delete statefulset NAME --wait=true --timeout=120s`, then the pod, both Secrets and the hub entry. A delete that does not finish makes the stop fail (nothing else removed; one line names it; stop again retries). A pod of a persistent orchestrator is never deleted alone.
- Status: shown under the worker's name, persistent, with its age in hours and its accrued cost (age times the hourly estimate of its shape row).
- Cost: 24 times the hourly estimate of the shape row per day (default orchestrator shape `O`: USD 0.48 a day), UNBOUNDED IN TIME by design; only an explicit stop ends it.
- Owner step: the operator's Role in `cloud/k8s/operator-rbac.yaml` gains ONE rule (the `apps` group, `statefulsets`, get, list, watch, create, delete: five verbs; the launcher never patches a StatefulSet; watch is needed because the stop deletes the StatefulSet with kubectl's wait, which lists and watches the object); the administrator applies it, this change never does. Until the Role rule for StatefulSets is applied, the stop and the delete of ANY worker whose pod is gone keep the Secrets and say so; apply the Role rule BEFORE this change is installed.

## The run record and the report (slice 3)
The record is the launcher's `stop`'s, so every end gets one: `run-task` (normal end, failure, interrupt), the switchboard's `retire`
and a person running `cloud-worker stop`. Before the end hook and the delete, `stop` reads the pod's server password and run secrets from
the pod's own mounts, opens its own loopback port-forward, reads the session's messages and writes `$CW_RUN_RECORD_DIR/<run id>/`
(`--record-dir` overrides; default `runs/` beside the audit file; directory 0700, files 0600; a root that is a symbolic link is refused):
`transcript.jsonl` (each message one JSON line, every string value and key through the one scrub, so a line still parses; at most 5 MiB,
cut with a `TRANSCRIPT CUT` marker line; `CW_RECORD_MAX_BYTES` lowers it; the whole record phase has one deadline, `CW_RECORD_SECONDS`, default 90 s, maximum 240 s: past it the record says `transcript: unavailable (record timed out)` and the stop still deletes), `tally.json` (tool calls by tool name, turns; no content) and
`run.json` (worker, repository, start, end, exit reason, head sha when known; `transcript: unavailable` plus a reason when the server could
not be read, or its answer was over 8 MiB or nested deeper than 100 levels: checked before parsing). A failing record never holds the stop
back and a failing stop never deletes it; `--no-record` skips it. `stop` prints `run record: DIR` once and the audit reason names it. Once the end hook answers, `run.json` is rewritten atomically with `end_hook` (pushed, wip_branch, skipped, note, error); this holds for the reaper's stops too, whose pass output carries the same fields. A `reap` process writes one line `<UTC time> reaper exiting: WHY` when it ends.
Full contract: `docs/cloud-worker-interface.md`.

**What the scrub covers (and not).** Removed: a secret's whole value, base64, base64url, hex, percent-encoding and JSON escapes of the whole
value, and any piece of 8+ characters of those (split over fields, lines or 8-character pieces); token shapes; keys as well as values.
Not covered: per-character escapes (`\uXXXX` or `%XX` one character at a time) and pieces under 8 characters. Everything is reduced to
printable ASCII, so non-ASCII text in a transcript or report becomes `?`.

**Retention.** Records stay until you remove them. `cloud-worker prune-records [--days N]` (default 30, or `CW_RECORD_KEEP_DAYS`) removes
only this tool's per-run directories older than that; run it from cron for a rolling window.

The worker writes its final report as ONE line to `/home/worker/report` (the driver adds this to the brief). `cloud-worker report NAME`
returns it through `kubectl exec`: scrubbed, one line, at most 2000 printable ASCII characters (control characters, escapes, bidi marks and
non-ASCII become `?`), audited, with no switchboard command inside the pod. It refuses a symbolic link or any file that is not a regular
file (exit 3, `report refused`), and exits 3 (`no report yet`) when the file is missing or empty.

## Create is interrupt-safe
Ctrl-C, SIGTERM or any exception inside `create` deletes the per-run Secret and the pod it made and writes a
`create.interrupted` (or `create.failed`) audit line naming what was cleaned. If a delete fails, stderr and the audit line
say which pod or secret REMAINS, and the exit is non-zero (130 for a signal).

## The stack create and the fresh-node race

`create --stack` watches a Pending pod for a bounded window (`STACK_RACE_WINDOW_SECONDS`, 600 seconds, with a pause of `STACK_RACE_PAUSE_SECONDS`, 15 seconds, before each recreate; there is no attempt count) and recreates it, with the same
run id and nonce and without touching the per-run secrets, in two cases. First, the node's runtime handler is not yet
known (the exact `FailedCreatePodSandBox` message): the node's runtime is configured by the installer about 30 to 60
seconds after scheduling. Second, the pending pod vanishes: a get that saw the pod then says not found, which live run B
saw when that runtime restart took the Pending pod object with it. Each attempt writes one audit line (`attempt N`,
and `pod vanished` for the second case). Before a recreate the launcher checks that this call's own Secrets are still there: a missing one means an outside deletion (a stop, the reaper), which fails the create without recreating (the check also runs after a recreate and before ready; it narrows the race with a stop in flight and cannot close it, as the pod and Secret deletes are not one step: a stop deletes the pod first and the Secrets later, so the creator can recreate and the Secret deletes land after the last check; if that pod never starts, the create's own wait ends and its cleanup deletes it; if it started and was reported ready, the stop has finished and the only later catch is the reaper at `--hard` (or idle)). A pod that was never seen, and every other failure, is not retried. A recreate starts only if one more pause plus one poll (2 seconds, `WAIT_POLL_SECONDS`) fits in what is left of the window, and a retry's wait is cut to the time left, so the window bounds the wall time (the delete wait of up to 150 s per recreate aside). After the
window the create fails with one message that names the race or the vanish, the attempts made and the seconds spent. See `docs/cloud-worker-interface.md`.

## Driving a cloud worker from the switchboard (`launch --cloud`, `send`, `read`, `status`, `retire`)

The switchboard (`bin/cloud_worker.py`) calls this launcher; the settings below are read from the operator's environment.

| Setting | Meaning |
|---|---|
| `CW_ALLOWED_REPOS` | the repositories (`OWNER/NAME`, separated by commas; matched exactly, ASCII case-insensitively; empty means none; ONE malformed entry refuses the whole list, as the launcher's own `create` does; a malformed `CW_TOOLING_REPO` also refuses; checked before anything is created; `CW_TOOLING_REPO` is refused even if listed |
| `CW_CLOUD_SERVER` (`CW_CLOUD_CA_FILE`) | the cluster: an https URL whose host is a DNS name (`https://NAME[:PORT]`) |
| `CW_CLUSTER_TOKEN_CMD` | a command that prints a cluster token; when unset the default below is used |
| `CW_VAULT_SUBSCRIPTION`, `CW_VAULT_NAME` | the vault that holds the cluster administrator credential (secret `CW_CLUSTER_ADMIN_SECRET`, default `cw-cluster-admin-kubeconfig`; or a command in `CW_CLUSTER_ADMIN_CMD`) |
| `CW_SECRET_DIR` | optional: an absolute directory under the user's home (a real directory, owned by the user, mode 0700; an empty value is refused) of files `cw-app-id`, `cw-app-key`, `cw-minter-kubeconfig` (or the one `CW_CLUSTER_ADMIN_SECRET` names), `cw-stack-model-key`, `acr-token`: each mode 0600, owned by the user, not a link, at most 64 KiB, the raw secret; the vault reads then read these files instead of `az` (the command settings still win); unset, nothing changes (see `cloud/README.md`) |
| `CW_AZURE_CONFIG_DIR` | optional: the directory of the `az` sign-in that every vault read of a launch uses (an absolute path of an existing directory, no `..` segment; an empty value is refused); the launcher sets `AZURE_CONFIG_DIR` to it, replacing the caller's own value, so a shell with the default sign-in still reads the vault; unset, a launch is as before |
| `CW_CLUSTER_TOKEN_DURATION` | the token's requested life, default `20m`, at most `60m` (kubectl's own floor is 10 minutes) |
| `CW_GIT_TOKEN_CMD` | prints the one-hour git token for the repository on stdout (an override's contract); the default is `app_token.py OWNER/NAME --fd N`, which hands the token over a pipe the launcher reads and never prints it (same settings as `run_task.py`); the managed reaper runs the same command to renew the token every 30 minutes |
| `CW_OPENCODE_BIN` | the `opencode` program (default `opencode` on `PATH`); the launcher runs `opencode auth export` (fixed arguments, scrubbed environment, output through a pipe, in memory) and keeps only the one `github-copilot` entry, as a one-entry array. Refused by name: command missing or failing, no entry, two entries, an inactive entry, an entry that is not `oauth`; nothing is created |
| `CW_PULL_SECRET` | optional: the image pull secret name passed to `create` |
| `CW_HUB_CHANNEL_URL` | the address of the hub's channel an orchestrator or hub pod is told (`FLEET_CLOUD_CHANNEL_URL`); an `http` or `https` URL with a host, an optional port and an optional one-segment path; not a secret; default `http://cloud-hub.cw.svc:8443/message`. **Set (this or `CW_HUB_REGISTRY_SECRET`) = the hub setting is on: every launch registers** with the hub (a worker launch included), and a launch needs the headless Service `cw-agents` |
| `CW_HUB_REGISTRY_SECRET` | the NAME of the hub's registry Secret in the cloud namespace (never its content); a Kubernetes name; default `cloud-hub-registry`. **Set (this or `CW_HUB_CHANNEL_URL`) = the hub setting is on: every launch registers.** Unset, a worker launch is exactly what it was |
| `--agent` (not a setting) | `worker` (default) or `orchestrator`: the agent the pod runs, passed to the pod as `CW_AGENT`; any other value is refused before anything is made; `--agent orchestrator` needs `--boss NAME` |

- **A cluster token per use.** Every command that needs the cluster mints its own token at that moment: the administrator
  kubeconfig is read from the vault by command and given to `kubectl create token cw-operator` on a pipe (never a file or
  an argument). The token is checked (a JWT's `exp` and `iat` are read; a lifetime over 60 minutes is refused; for a token
  that is not a JWT the requested duration is trusted: a custom `CW_CLUSTER_TOKEN_CMD` that prints a non-JWT token is trusted at its
  requested life, so "never over 60 minutes" holds only when the token's `exp` can be read). It is written once to a 0600 file
  (`O_EXCL`) in a private 0700 directory `$TMPDIR/cwtok-<uid>/cmd-<pid>-<random>/` that the launcher's token-file login needs. The
  file lives for the WHOLE command (for `launch` that includes the tunnel phase, where the session and brief are sent): at most 20
  minutes of token (the requested life), not only until the last `kubectl` call. The directory is removed when the command ends,
  however it ends (normal, failure, SIGINT, SIGTERM, SIGHUP, SIGQUIT). `TMPDIR` of the caller's environment chooses where `cwtok-<uid>`
  goes; it is refused unless it is the user's own, mode 0700 and not a link, but an agent that can set `TMPDIR` can choose the place.
  A command killed with SIGKILL leaves its directory AND its tunnel until the next command: that command removes any directory of
  a dead process or older than an hour, stops the `kubectl port-forward` recorded in it (only while the pid still has the recorded
  start time and is a `kubectl port-forward` using that directory's kubeconfig; a reused pid is never signalled) and says so once.
  No token is cached or kept between commands. Nothing else (no other context or credential) is ever tried.
  A mint happens once per command; `status` mints one only when a cloud worker needs a probe (none for a broken record or a worker
  past its hard deadline), so a poller of `status` causes one vault read and one mint per call.
- `CW_CLUSTER_TOKEN_CMD` and `CW_CLUSTER_ADMIN_CMD` run through `sh -c` from the caller's environment, like `TMPDIR`: they are guardrails of the operator's own account, not a boundary against an agent that can set the environment.
- **A missing vault is a refusal.** When the vault is unreachable or the credential unreadable, the command exits 2 with a
  message naming the vault pre-check (`launch --cloud` runs the vault access check itself after a firewall refusal: see docs/cloud-operator-quickstart.md, section 2b) and makes no cluster call.
- **`launch --cloud`** creates the session in `/work` (the scratch volume; `--dir` overrides) and puts a setup preamble before the brief: clone the repository into `/work/repo`, switch to the task branch, work only there (the end hook pushes from `/work/repo`). It checks the allow-list, mints the token, reads the model entry and the git token, and hands both to
  `create` as per-run secrets through pipes (`--run-secret-fd`), then sends the session and the brief through a tunnel.
- **`send`, `read`, `status`** each open a `kubectl port-forward` to the pod for the length of the command and kill it
  (its whole process group) before returning, also on an interrupt. No tunnel is stored; the record's `url` is not used for traffic.
  What is visible while it runs: the loopback port number and the pod name are in the process's arguments (`ps`), and any local user can
  open a connection to the loopback port, but the server asks for the worker's password, which only this process sends. Nothing secret
  is in an argument or the environment (the kubeconfig holds only the path of the token file).
- **One name, one kind.** `launch --cloud NAME` is refused when a local agent has that name, and a local `launch NAME` is refused when
  a cloud record has it, so `send`, `read` and `retire` by name cannot be routed to the wrong one. A failed or cut `launch --cloud` stops
  the pod with the run id of its own `create` (`--run-id`); a launcher whose `stop` takes no `--run-id` yet is stopped by name and the audit line says so.
- **`retire`** runs the launcher's `stop` (end hook, then pod and secrets); a failing end hook keeps the pod. No token or tunnel is kept.
- **A second launch, `--no-wait`, a Failed pod (#1619).** A second launch of an existing worker returns it (one `exists: returned` line, `existing: true`, nothing created); the no-wait launch is finished by launching the same name again (`still starting: NAME` until the pod is ready, then the session and the brief once); `retire` deletes a Failed pod and its per-run Secrets unless it is kept. Details: `docs/cloud-worker-interface.md`, section 7.
- **The registry row (#1510).** The switchboard-side launch writes the agent's registry row at launch through the registry's own write function (`kind` cloud, no pane and no endpoint: the endpoint is not recorded because `send` by the registry has no fallback and no address a Mac lane can reach exists yet, ask #1587); `retire` and `cloud-clear` retire it once; the reaper's own stop of a pod writes nothing, the clear retires the row later. A registry failure never refuses a launch or keeps a pod: it is one line on standard error and one audit line.

**The cap on shape M per lane (ask #1640).** A lane may hold at most 10 shape-M cloud workers at once (`MAX_M_PER_LANE` in `bin/cloud_worker.py`), because a lane's batch of 4-CPU pods once filled the cluster and left every other lane's launches unplaceable. The refusal reads: `refused: lane LANE already holds 10 shape-M cloud workers (A, B, C, D, E, F, G, H, I, J): retire one (retire NAME) or launch a smaller shape (--shape S)`; it exits 2 before any token, launcher or cluster call. The count reads the record directory alone: a record counts while it exists, holds the shape M and its hard deadline has not passed (the lane is its `reports-to` boss, or `(no boss)`); a retire or a clear ends it. A launch of another shape, of a name that already has a record, or of a lane below the cap is unchanged. Limits: a launch still in flight has no record yet; two launches of one lane at the same moment can pass together; records written before this change hold no shape and are not counted.

## Where the test fixtures make their scratch directory

The fixtures of `bin/test-cloud-worker` make their scratch directory in the platform's temporary directory and never in the repository root, because an entry that judges the root runs beside the entries that load the fixture. At cleanup the fixture ends every child process that names its directory (end signal, wait at most 15 seconds, kill) and then removes the directory.

## How a member adds a test to the chain

Cause of the old merge rounds: the whole chain of `bin/test-cloud-launcher` was ONE shell line of more than forty commands joined by `&&`, and every member that added a test appended to that same line, so every pair of concurrent members conflicted on it.

The chain is now `bin/test-cloud-launcher.chain`, one path per line, sorted alphabetically, followed by one fixed last line (`cloud/worker/tests/test_cloud_prepush_preflight.py`) that no member edits. To add a test, add one line to bin/test-cloud-launcher.chain at its alphabetical place, above the fixed last line. A new entry that sorts AFTER the fixed last line still goes ABOVE it; the script fails if the last line is anything else. The order is deliberately sorted alphabetically for conflict-freedom, NOT the order of the old one-line chain; it changes which test fails first (the first red stops the run). The list holds the `bin/test-cloud-*` scripts too (the hub, relay and cost scripts), run without arguments.

The script runs each entry once, stops at the first red with `RESULT: FAIL`, and prints `ran N entries` and `RESULT: PASS` otherwise. Arguments given to the script are passed only to the ten entries that took them in the old one-line chain; every other entry runs without arguments. Its checks: every `test_*.py` is listed or named in `EXCEPTIONS` with a reason; every `bin/test-cloud-cost-*` script is listed; every `bin/test-cloud-*` script is listed or named in `BIN_EXCEPTIONS` (`own-ci-step` means a workflow step runs that script. Hub-relay, relay and relay-daemon are workflow steps since ask #1377, so they carry `own-ci-step` too. A test derives the reasons from the workflow files and fails when a reason is untrue); a list entry that is a symlink is refused; every listed entry exists, is not a duplicate and stays inside the repository; the list is not empty (an empty list is a failure, not a pass).

Residual risk: two members adding names that sort next to each other (the same place in the list) still conflict in git (adjacent inserts), and the first member to add in an empty gap next to the fixed last line conflicts with it. Only entries far apart merge cleanly. A test documents this limit.

CI shards (ask #2500): `bin/test-cloud-launcher --shard K/N` (or `CLOUD_LAUNCHER_SHARD=K/N`, which CI sets) runs only the entries at positions K, K+N, K+2N ... of the non-blank lines of the chain, so the chain stays the one list of files; `--shard K/N --list` prints a shard's entries. `bin/check-launcher-shards` reads the shard jobs of the workflow and fails, naming each file, when a chain entry is in no job or in two. The workflow change is waiting as `ci/proposed/test.yml.patch` (a worker token cannot push workflow files): `git apply ci/proposed/test.yml.patch` once, then delete that file.

A test that is not yet measured is named by one line in cloud/launcher/tests/chain_unmeasured.list (sorted, at its alphabetical place), never on the `Not yet measured:` README line; the residual risk is the same as above: two names at the same sorted place still conflict, and only names far apart merge cleanly.

## Chain times (ask #1390)

Cause: the whole chain of `bin/test-cloud-launcher` ran one entry after another. On the macOS `test-cloud` leg that took 24 to 30 minutes (24 on the default branch at batch 6, 25.7 on one pull request and 30.2 on another, whose step limit of 30 minutes then cut the leg with no test failing); on Ubuntu it took 15.6 minutes. The cost was the entries themselves, mostly real subprocess starts of the fake cluster client, not fixed sleeps, and the macOS runner is about twice as slow.

The fix is parallel lanes, not removing or moving a test: the entries named in `bin/test-cloud-launcher.parallel` (a subset of the chain, slowest first, each using its own temporary directory and no fixed port) run in three lanes beside the serial loop, each with its own output file replayed whole afterwards. Every chain entry still runs on BOTH systems: there is no macOS-only exception and no Ubuntu-only list, because the 22 entries that start no subprocess total about 150 seconds and moving them would lower macOS coverage for almost no time. A parallel entry that is not in the chain is refused, and `cloud/launcher/tests/test_chain_time.py` checks both lists. Each entry prints `RUN <entry>` and `TIME <entry> <seconds>`.

Chain time after the change: macOS 11.6 minutes, Ubuntu 5.1 minutes (one run of the pull request's head; the step timeout is 20 minutes). The per-entry seconds below are from that run, so they include the slowdown of running beside other entries.

Slowest five on macOS: `test_cloud_prestop.py` (314 s), `test_git_token_renewal.py` (310 s), `test_run_record.py` (239 s), `test_mint_roles.py` (177 s), `test_m_cap.py` (157 s).

Slowest five on Ubuntu: `test_run_record.py` (153 s), `test_git_token_renewal.py` (106 s), `test_driver.py` (93 s), `test_mint_roles.py` (80 s), `test_persistent_orchestrator.py` (79 s).

Not yet measured: the names are in cloud/launcher/tests/chain_unmeasured.list, one per line (a member adds a new chain test there).

A change that adds a chain entry adds its name to this line; the next measurement moves it into the tables.

Lane sums after ask #1695 (31 Oct 2026, computed from the macOS seconds above, not yet measured on CI): lane 0 785 s, lane 1 822 s, lane 2 773 s (from 696, 665, 596), after `test_cloud_split.py`, `test_m_cap.py`, `test_mint_roles.py` and `test_git_token_retry.py` moved from serial to the end of the parallel list (positions 22, 23, 24, 25 = lanes 0, 1, 2, 0); the Ubuntu seconds of those four are one run on an idle pod, not CI.

### macOS (per entry)

| Entry | Seconds | Lane |
|---|---|---|
| `bin/test-cloud-cost-report` | 1 | parallel |
| `bin/test-cloud-retired` | 66 | parallel |
| `cloud/launcher/tests/test_chain_list.py` | 5 | parallel |
| `cloud/launcher/tests/test_chain_time.py` | 2 | serial |
| `cloud/launcher/tests/test_cloud_end_alert.py` | 0 | parallel |
| `cloud/launcher/tests/test_cloud_turn_end.py` | 0 | parallel |
| `cloud/launcher/tests/test_stop_cause.py` | 0 | parallel |
| `cloud/launcher/tests/test_cloud_allowlist.py` | 1 | parallel |
| `cloud/launcher/tests/test_cloud_docs_wording.py` | 1 | parallel |
| `cloud/launcher/tests/test_cloud_hub_manifest.py` | 0 | serial |
| `cloud/launcher/tests/test_cloud_hub_network.py` | 0 | serial |
| `cloud/launcher/tests/test_cloud_pod_replaced.py` | 3 | parallel |
| `cloud/launcher/tests/test_cloud_pr_preflight.py` | 25 | parallel |
| `cloud/launcher/tests/test_cloud_preflight_quick.py` | 14 | parallel |
| `cloud/launcher/tests/test_cloud_preflight_wired.py` | 42 | parallel |
| `cloud/launcher/tests/test_cloud_quick_guards.py` | 7 | parallel |
| `cloud/launcher/tests/test_cloud_quick_selector.py` | 1 | parallel |
| `cloud/launcher/tests/test_cloud_settings.py` | 15 | parallel |
| `cloud/launcher/tests/test_cloud_shapes.py` | 27 | parallel |
| `cloud/launcher/tests/test_cloud_status_summary.py` | 22 | parallel |
| `cloud/launcher/tests/test_cluster_token_refresh.py` | 37 | parallel |
| `cloud/launcher/tests/test_cw_minter_manifest.py` | 0 | serial |
| `cloud/launcher/tests/test_cw_names.py` | 5 | parallel |
| `cloud/launcher/tests/test_docs_preflight_modes.py` | 0 | serial |
| `cloud/launcher/tests/test_model_credential.py` | 2 | parallel |
| `cloud/launcher/tests/test_orchestrator_agent.py` | 43 | parallel |
| `cloud/launcher/tests/test_reaper_managed.py` | 66 | parallel |
| `cloud/launcher/tests/test_refusal_label.py` | 3 | parallel |
| `cloud/launcher/tests/test_registry_endpoint.py` | 1 | parallel |
| `cloud/launcher/tests/test_retire_gone_pod.py` | 10 | parallel |
| `cloud/launcher/tests/test_stack_model_key.py` | 8 | parallel |
| `cloud/launcher/tests/test_stack_registry_check.py` | 2 | parallel |
| `cloud/launcher/tests/test_stack_registry_pod.py` | 1 | parallel |
| `cloud/launcher/tests/test_token_read_at_call.py` | 1 | serial |
| `cloud/launcher/tests/test_vault_check_pins.py` | 1 | parallel |
| `cloud/worker/tests/test_cloud_prepush.py` | 30 | parallel |
| `cloud/worker/tests/test_dockerfile_agent.py` | 0 | serial |
| `cloud/worker/tests/test_dockerfile_node.py` | 0 | serial |
| `cloud/worker/tests/test_dockerfile_go.py` | 0 | serial |
| `cloud/worker/tests/test_dockerfile_mise.py` | 0 | serial |
| `cloud/worker/tests/test_entrypoint_question.py` | 0 | parallel |
| `cloud/worker/tests/test_identity_image.py` | 4 | parallel |
| `cloud/worker/tests/test_identity_required.py` | 0 | serial |
| `cloud/worker/tests/test_question_denied.py` | 0 | serial |
| `cloud/worker/tests/test_root_scanner.py` | 6 | parallel |
| `cloud/worker/tests/test_scan_allowlist_node.py` | 1 | parallel |
| `cloud/worker/tests/test_stack_up.py` | 1 | parallel |
| `cloud/worker/tests/test_cloud_prepush_preflight.py` | 21 | serial |
| `cloud/launcher/tests/test_cloud_prestop.py` | 314 | parallel |
| `cloud/launcher/tests/test_git_token_renewal.py` | 310 | parallel |
| `cloud/launcher/tests/test_run_record.py` | 239 | parallel |
| `cloud/launcher/tests/test_driver.py` | 120 | parallel |
| `cloud/launcher/tests/test_cloud_stack_wait.py` | 117 | parallel |
| `cloud/launcher/tests/test_app_token.py` | 122 | parallel |
| `cloud/launcher/tests/test_orchestrator_hub_session.py` | 74 | parallel |
| `cloud/launcher/tests/test_cloud_worker.py` | 75 | parallel |
| `cloud/launcher/tests/test_cloud_k1.py` | 65 | parallel |
| `cloud/launcher/tests/test_preflight.py` | 65 | parallel |
| `cloud/launcher/tests/test_cloud_stack.py` | 54 | parallel |
| `cloud/launcher/tests/test_cloud_quick_bounds.py` | 46 | parallel |
| `cloud/launcher/tests/test_issues_read.py` | 45 | parallel |
| `cloud/launcher/tests/test_stub_cleanup.py` | 41 | parallel |
| `cloud/worker/tests/test_pod_rules.py` | 3 | serial |
| `cloud/worker/tests/test_pr_edit.py` | 41 | parallel |
| `cloud/worker/tests/test_pod_inspect.py` | 3 | parallel |
| `cloud/launcher/tests/test_cloud_quick_scans_run.py` | 34 | parallel |
| `cloud/worker/tests/test_cw_gh_comments.py` | 37 | parallel |
| `cloud/worker/tests/test_cloud_prepush_hardening.py` | 34 | parallel |
| `cloud/worker/tests/test_stack_pull.py` | 35 | parallel |
| `cloud/launcher/tests/test_cloud_split.py` | 49 | parallel |
| `cloud/launcher/tests/test_m_cap.py` | 157 | parallel |
| `cloud/launcher/tests/test_mint_roles.py` | 177 | parallel |
| `cloud/launcher/tests/test_git_token_retry.py` | 40 | parallel |
| `cloud/launcher/tests/test_preflight_repo_read.py` | 21 | parallel |
| `cloud/launcher/tests/test_pdb.py` | 42 | parallel |
| `cloud/launcher/tests/test_persistent_orchestrator.py` | 79 | parallel |
| `cloud/launcher/tests/test_scrub_linear.py` | 59 | parallel |
| `cloud/worker/tests/test_cloud_prepush_background.py` | 48 | parallel |
| `cloud/launcher/tests/test_persistent_merge_fix.py` | 50 | parallel |
| `cloud/launcher/tests/test_brief_header.py` | 54 | parallel |
| `cloud/launcher/tests/test_failed_pod_record.py` | 36 | parallel |
| `cloud/launcher/tests/test_stall_structural.py` | 39 | parallel |
| `cloud/worker/tests/test_plan_check_in_pod.py` | 36 | parallel |
| `cloud/launcher/tests/test_stop_no_checkout.py` | 33 | parallel |
| `cloud/launcher/tests/test_worker_copies.py` | 25 | parallel |
| `cloud/launcher/tests/test_vault_block.py` | 26 | parallel |
| `cloud/launcher/tests/test_reap_concurrent.py` | 23 | parallel |
| `cloud/launcher/tests/test_cloud_model_served.py` | 18 | parallel |
| `cloud/launcher/tests/test_retire_gone_exact.py` | 21 | parallel |
| `cloud/worker/tests/test_cw_run.py` | 19 | parallel |
| `cloud/launcher/tests/test_proof_operator_kubectl.py` | 18 | parallel |
| `cloud/launcher/tests/test_known_forms.py` | 14 | parallel |
| `cloud/launcher/tests/test_untracked_report.py` | 14 | parallel |
| `cloud/launcher/tests/test_launch_idempotent.py` | 13 | parallel |
| `cloud/launcher/tests/test_token_at_limit.py` | 12 | parallel |
| `cloud/launcher/tests/test_app_token_route.py` | 16 | parallel |
| `cloud/launcher/tests/test_app_token_service.py` | 5 | parallel |
| `cloud/launcher/tests/test_cloud_default_model.py` | 2 | parallel |
| `cloud/launcher/tests/test_cloud_inspect.py` | 4 | parallel |
| `cloud/launcher/tests/test_cloud_tests_write_tmp.py` | 19 | parallel |
| `cloud/launcher/tests/test_copilot_front.py` | 6 | parallel |
| `cloud/launcher/tests/test_create_says_why.py` | 4 | parallel |
| `cloud/launcher/tests/test_hub_entry_keys.py` | 14 | parallel |
| `cloud/launcher/tests/test_idle_default_note.py` | 10 | parallel |
| `cloud/launcher/tests/test_image_proof_launch.py` | 8 | parallel |
| `cloud/launcher/tests/test_kept_expiry.py` | 48 | parallel |
| `cloud/launcher/tests/test_kept_failed_once.py` | 16 | parallel |
| `cloud/launcher/tests/test_kept_running_once.py` | 4 | parallel |
| `cloud/launcher/tests/test_m_cap_stopped.py` | 7 | parallel |
| `cloud/launcher/tests/test_needs_docker_hermetic.py` | 11 | parallel |
| `cloud/launcher/tests/test_orchestrator_row.py` | 5 | parallel |
| `cloud/launcher/tests/test_preflight_step.py` | 12 | parallel |
| `cloud/launcher/tests/test_reaper_audit_tail.py` | 4 | parallel |
| `cloud/launcher/tests/test_repo_min_shape.py` | 12 | parallel |
| `cloud/launcher/tests/test_results_own_run.py` | 12 | parallel |
| `cloud/launcher/tests/test_results_own_run_wiring.py` | 5 | parallel |
| `cloud/launcher/tests/test_stop_failed_pod.py` | 5 | parallel |
| `cloud/launcher/tests/test_token_service.py` | 7 | parallel |
| `cloud/launcher/tests/test_wip_save.py` | 6 | parallel |
| `cloud/worker/tests/test_activity.py` | 7 | parallel |
| `cloud/worker/tests/test_activity_message.py` | 4 | parallel |
| `cloud/worker/tests/test_cw_gh.py` | 10 | parallel |
| `cloud/worker/tests/test_cw_run_wake.py` | 12 | parallel |
| `cloud/launcher/tests/test_scratch_clean.py` | 45 | parallel |
| `cloud/launcher/tests/test_render_namespace.py` | 22 | parallel |
| `cloud/worker/tests/test_land_gate_enforce.py` | 30 | parallel |
| `cloud/worker/tests/test_pod_notes_log.py` | 2 | parallel |
| `cloud/worker/tests/test_pre_push_hook.py` | 24 | parallel |
| `cloud/worker/tests/test_scan_dpkg_skip.py` | 29 | parallel |
| `cloud/launcher/tests/test_launcher_shards.py` | 31 | parallel |
| `cloud/launcher/tests/test_reaper_restart.py` | 16 | parallel |
| `cloud/launcher/tests/test_end_hook_nothing_to_push.py` | 20 | parallel |
| `cloud/launcher/tests/test_fixture_root.py` | 21 | parallel |
| `cloud/worker/tests/test_shell_check.py` | 15 | parallel |
| `cloud/launcher/tests/test_pod_state.py` | 7 | parallel |
| `cloud/launcher/tests/test_image_gate.py` | 3 | parallel |
| `cloud/launcher/tests/test_nudge_reused.py` | 12 | parallel |
| `cloud/launcher/tests/test_final_note.py` | 19 | parallel |
| `cloud/launcher/tests/test_wip_rebasable.py` | 4 | parallel |
| `cloud/launcher/tests/test_reaper_unauthorized.py` | 1 | parallel |
| `cloud/launcher/tests/test_l_hard_default.py` | 6 | parallel |
| `cloud/launcher/tests/test_land_report.py` | 1 | parallel |
| `cloud/launcher/tests/test_mint_retry.py` | 7 | parallel |
| `cloud/launcher/tests/test_orphan_secrets.py` | 4 | parallel |
| `cloud/launcher/tests/test_pr_label_reaper.py` | 9 | parallel |
| `cloud/launcher/tests/test_reaper_reload.py` | 4 | parallel |
| `cloud/launcher/tests/test_wip_root.py` | 1 | parallel |
| `cloud/launcher/tests/test_startup_taint.py` | 3 | parallel |
| `cloud/launcher/tests/test_infra_bicep.py` | 1 | parallel |

| `cloud/launcher/tests/test_all_reds.py` | 1 | parallel |
| `cloud/launcher/tests/test_azure_config_dir.py` | 1 | parallel |
| `cloud/launcher/tests/test_cloud_quick_budget.py` | 1 | parallel |
| `cloud/launcher/tests/test_council_url_render.py` | 1 | parallel |
| `cloud/launcher/tests/test_end_hook_pr_ready.py` | 1 | parallel |
| `cloud/launcher/tests/test_end_hook_run_files.py` | 1 | parallel |
| `cloud/launcher/tests/test_hub_restart_client.py` | 1 | parallel |
| `cloud/launcher/tests/test_idle_default_60.py` | 1 | parallel |
| `cloud/launcher/tests/test_idle_nudge.py` | 1 | parallel |
| `cloud/launcher/tests/test_image_roll.py` | 1 | parallel |
| `cloud/launcher/tests/test_load_part.py` | 1 | parallel |
| `cloud/launcher/tests/test_long_run_setting.py` | 1 | parallel |
| `cloud/launcher/tests/test_no_commit_mark.py` | 1 | parallel |
| `cloud/launcher/tests/test_reaper_renewal.py` | 1 | parallel |
| `cloud/launcher/tests/test_reaper_row.py` | 1 | parallel |
| `cloud/launcher/tests/test_secret_dir.py` | 1 | parallel |
| `cloud/launcher/tests/test_secret_dir_publish.py` | 1 | parallel |
| `cloud/launcher/tests/test_fleetkit_staging.py` | 5 | parallel |
| `cloud/launcher/tests/test_stall_watch.py` | 1 | parallel |
| `cloud/worker/tests/test_base_merge_base.py` | 1 | parallel |
| `cloud/worker/tests/test_dockerfile_pg_bundle.py` | 1 | parallel |
| `cloud/worker/tests/test_entrypoint.py` | 1 | parallel |
| `cloud/worker/tests/test_entrypoint_long_run.py` | 1 | parallel |
| `cloud/worker/tests/test_pr_label.py` | 1 | parallel |
| `cloud/worker/tests/test_pr_record.py` | 1 | parallel |
| `cloud/worker/tests/test_reach.py` | 1 | parallel |
| `cloud/worker/tests/test_token_table.py` | 1 | parallel |

### Ubuntu (per entry)

| Entry | Seconds | Lane |
|---|---|---|
| `bin/test-cloud-cost-report` | 0 | parallel |
| `bin/test-cloud-retired` | 33 | parallel |
| `cloud/launcher/tests/test_chain_list.py` | 1 | parallel |
| `cloud/launcher/tests/test_chain_time.py` | 1 | serial |
| `cloud/launcher/tests/test_cloud_end_alert.py` | 0 | parallel |
| `cloud/launcher/tests/test_cloud_turn_end.py` | 0 | parallel |
| `cloud/launcher/tests/test_stop_cause.py` | 0 | parallel |
| `cloud/launcher/tests/test_cloud_allowlist.py` | 1 | parallel |
| `cloud/launcher/tests/test_cloud_docs_wording.py` | 0 | parallel |
| `cloud/launcher/tests/test_cloud_hub_manifest.py` | 0 | serial |
| `cloud/launcher/tests/test_cloud_hub_network.py` | 0 | serial |
| `cloud/launcher/tests/test_cloud_pod_replaced.py` | 1 | parallel |
| `cloud/launcher/tests/test_cloud_pr_preflight.py` | 10 | parallel |
| `cloud/launcher/tests/test_cloud_preflight_quick.py` | 6 | parallel |
| `cloud/launcher/tests/test_cloud_preflight_wired.py` | 5 | parallel |
| `cloud/launcher/tests/test_cloud_quick_guards.py` | 2 | parallel |
| `cloud/launcher/tests/test_cloud_quick_selector.py` | 1 | parallel |
| `cloud/launcher/tests/test_cloud_settings.py` | 10 | parallel |
| `cloud/launcher/tests/test_cloud_shapes.py` | 11 | parallel |
| `cloud/launcher/tests/test_cloud_status_summary.py` | 16 | parallel |
| `cloud/launcher/tests/test_cluster_token_refresh.py` | 7 | parallel |
| `cloud/launcher/tests/test_cw_minter_manifest.py` | 0 | serial |
| `cloud/launcher/tests/test_cw_names.py` | 2 | parallel |
| `cloud/launcher/tests/test_docs_preflight_modes.py` | 0 | serial |
| `cloud/launcher/tests/test_model_credential.py` | 1 | parallel |
| `cloud/launcher/tests/test_orchestrator_agent.py` | 17 | parallel |
| `cloud/launcher/tests/test_reaper_managed.py` | 23 | parallel |
| `cloud/launcher/tests/test_refusal_label.py` | 3 | parallel |
| `cloud/launcher/tests/test_registry_endpoint.py` | 1 | parallel |
| `cloud/launcher/tests/test_retire_gone_pod.py` | 5 | parallel |
| `cloud/launcher/tests/test_stack_model_key.py` | 3 | parallel |
| `cloud/launcher/tests/test_stack_registry_check.py` | 1 | parallel |
| `cloud/launcher/tests/test_stack_registry_pod.py` | 1 | parallel |
| `cloud/launcher/tests/test_token_read_at_call.py` | 0 | serial |
| `cloud/launcher/tests/test_vault_check_pins.py` | 0 | parallel |
| `cloud/worker/tests/test_cloud_prepush.py` | 15 | parallel |
| `cloud/worker/tests/test_dockerfile_agent.py` | 0 | serial |
| `cloud/worker/tests/test_dockerfile_node.py` | 0 | serial |
| `cloud/worker/tests/test_dockerfile_go.py` | 0 | serial |
| `cloud/worker/tests/test_dockerfile_mise.py` | 0 | serial |
| `cloud/worker/tests/test_entrypoint_question.py` | 0 | parallel |
| `cloud/worker/tests/test_identity_image.py` | 1 | parallel |
| `cloud/worker/tests/test_identity_required.py` | 0 | serial |
| `cloud/worker/tests/test_question_denied.py` | 0 | serial |
| `cloud/worker/tests/test_root_scanner.py` | 1 | parallel |
| `cloud/worker/tests/test_scan_allowlist_node.py` | 1 | parallel |
| `cloud/worker/tests/test_stack_up.py` | 0 | parallel |
| `cloud/worker/tests/test_cloud_prepush_preflight.py` | 15 | serial |
| `cloud/launcher/tests/test_cloud_prestop.py` | 29 | parallel |
| `cloud/launcher/tests/test_git_token_renewal.py` | 106 | parallel |
| `cloud/launcher/tests/test_run_record.py` | 153 | parallel |
| `cloud/launcher/tests/test_driver.py` | 93 | parallel |
| `cloud/launcher/tests/test_cloud_stack_wait.py` | 58 | parallel |
| `cloud/launcher/tests/test_app_token.py` | 31 | parallel |
| `cloud/launcher/tests/test_orchestrator_hub_session.py` | 4 | parallel |
| `cloud/launcher/tests/test_cloud_worker.py` | 23 | parallel |
| `cloud/launcher/tests/test_cloud_k1.py` | 32 | parallel |
| `cloud/launcher/tests/test_preflight.py` | 28 | parallel |
| `cloud/launcher/tests/test_cloud_stack.py` | 29 | parallel |
| `cloud/launcher/tests/test_cloud_quick_bounds.py` | 45 | parallel |
| `cloud/launcher/tests/test_issues_read.py` | 10 | parallel |
| `cloud/launcher/tests/test_stub_cleanup.py` | 36 | parallel |
| `cloud/worker/tests/test_pod_rules.py` | 3 | serial |
| `cloud/worker/tests/test_pr_edit.py` | 5 | parallel |
| `cloud/worker/tests/test_pod_inspect.py` | 2 | parallel |
| `cloud/launcher/tests/test_cloud_quick_scans_run.py` | 30 | parallel |
| `cloud/worker/tests/test_cw_gh_comments.py` | 1 | parallel |
| `cloud/worker/tests/test_cloud_prepush_hardening.py` | 24 | parallel |
| `cloud/worker/tests/test_stack_pull.py` | 0 | parallel |
| `cloud/launcher/tests/test_cloud_split.py` | 8 | parallel |
| `cloud/launcher/tests/test_m_cap.py` | 11 | parallel |
| `cloud/launcher/tests/test_mint_roles.py` | 80 | parallel |
| `cloud/launcher/tests/test_git_token_retry.py` | 2 | parallel |
| `cloud/launcher/tests/test_preflight_repo_read.py` | 21 | parallel |
| `cloud/launcher/tests/test_pdb.py` | 42 | parallel |
| `cloud/launcher/tests/test_persistent_orchestrator.py` | 79 | parallel |
| `cloud/launcher/tests/test_scrub_linear.py` | 59 | parallel |
| `cloud/worker/tests/test_cloud_prepush_background.py` | 48 | parallel |
| `cloud/launcher/tests/test_persistent_merge_fix.py` | 50 | parallel |
| `cloud/launcher/tests/test_brief_header.py` | 54 | parallel |
| `cloud/launcher/tests/test_failed_pod_record.py` | 36 | parallel |
| `cloud/launcher/tests/test_stall_structural.py` | 39 | parallel |
| `cloud/worker/tests/test_plan_check_in_pod.py` | 36 | parallel |
| `cloud/launcher/tests/test_stop_no_checkout.py` | 33 | parallel |
| `cloud/launcher/tests/test_worker_copies.py` | 25 | parallel |
| `cloud/launcher/tests/test_vault_block.py` | 26 | parallel |
| `cloud/launcher/tests/test_reap_concurrent.py` | 23 | parallel |
| `cloud/launcher/tests/test_cloud_model_served.py` | 18 | parallel |
| `cloud/launcher/tests/test_retire_gone_exact.py` | 21 | parallel |
| `cloud/worker/tests/test_cw_run.py` | 19 | parallel |
| `cloud/launcher/tests/test_proof_operator_kubectl.py` | 18 | parallel |
| `cloud/launcher/tests/test_known_forms.py` | 14 | parallel |
| `cloud/launcher/tests/test_untracked_report.py` | 14 | parallel |
| `cloud/launcher/tests/test_launch_idempotent.py` | 13 | parallel |
| `cloud/launcher/tests/test_token_at_limit.py` | 12 | parallel |
| `cloud/launcher/tests/test_app_token_route.py` | 16 | parallel |
| `cloud/launcher/tests/test_app_token_service.py` | 5 | parallel |
| `cloud/launcher/tests/test_cloud_default_model.py` | 2 | parallel |
| `cloud/launcher/tests/test_cloud_inspect.py` | 4 | parallel |
| `cloud/launcher/tests/test_cloud_tests_write_tmp.py` | 19 | parallel |
| `cloud/launcher/tests/test_copilot_front.py` | 6 | parallel |
| `cloud/launcher/tests/test_create_says_why.py` | 4 | parallel |
| `cloud/launcher/tests/test_hub_entry_keys.py` | 14 | parallel |
| `cloud/launcher/tests/test_idle_default_note.py` | 10 | parallel |
| `cloud/launcher/tests/test_image_proof_launch.py` | 8 | parallel |
| `cloud/launcher/tests/test_kept_expiry.py` | 48 | parallel |
| `cloud/launcher/tests/test_kept_failed_once.py` | 16 | parallel |
| `cloud/launcher/tests/test_kept_running_once.py` | 4 | parallel |
| `cloud/launcher/tests/test_m_cap_stopped.py` | 7 | parallel |
| `cloud/launcher/tests/test_needs_docker_hermetic.py` | 11 | parallel |
| `cloud/launcher/tests/test_orchestrator_row.py` | 5 | parallel |
| `cloud/launcher/tests/test_preflight_step.py` | 12 | parallel |
| `cloud/launcher/tests/test_reaper_audit_tail.py` | 4 | parallel |
| `cloud/launcher/tests/test_repo_min_shape.py` | 12 | parallel |
| `cloud/launcher/tests/test_results_own_run.py` | 12 | parallel |
| `cloud/launcher/tests/test_results_own_run_wiring.py` | 5 | parallel |
| `cloud/launcher/tests/test_stop_failed_pod.py` | 5 | parallel |
| `cloud/launcher/tests/test_token_service.py` | 7 | parallel |
| `cloud/launcher/tests/test_wip_save.py` | 6 | parallel |
| `cloud/worker/tests/test_activity.py` | 7 | parallel |
| `cloud/worker/tests/test_activity_message.py` | 4 | parallel |
| `cloud/worker/tests/test_cw_gh.py` | 10 | parallel |
| `cloud/worker/tests/test_cw_run_wake.py` | 12 | parallel |
| `cloud/launcher/tests/test_scratch_clean.py` | 45 | parallel |
| `cloud/launcher/tests/test_render_namespace.py` | 22 | parallel |
| `cloud/worker/tests/test_land_gate_enforce.py` | 30 | parallel |
| `cloud/worker/tests/test_pod_notes_log.py` | 2 | parallel |
| `cloud/worker/tests/test_pre_push_hook.py` | 24 | parallel |
| `cloud/worker/tests/test_scan_dpkg_skip.py` | 29 | parallel |
| `cloud/launcher/tests/test_launcher_shards.py` | 31 | parallel |
| `cloud/launcher/tests/test_reaper_restart.py` | 16 | parallel |
| `cloud/launcher/tests/test_end_hook_nothing_to_push.py` | 20 | parallel |
| `cloud/launcher/tests/test_fixture_root.py` | 21 | parallel |
| `cloud/worker/tests/test_shell_check.py` | 15 | parallel |
| `cloud/launcher/tests/test_pod_state.py` | 7 | parallel |
| `cloud/launcher/tests/test_image_gate.py` | 3 | parallel |
| `cloud/launcher/tests/test_nudge_reused.py` | 12 | parallel |
| `cloud/launcher/tests/test_final_note.py` | 19 | parallel |
| `cloud/launcher/tests/test_wip_rebasable.py` | 4 | parallel |
| `cloud/launcher/tests/test_reaper_unauthorized.py` | 1 | parallel |
| `cloud/launcher/tests/test_l_hard_default.py` | 6 | parallel |
| `cloud/launcher/tests/test_land_report.py` | 1 | parallel |
| `cloud/launcher/tests/test_mint_retry.py` | 7 | parallel |
| `cloud/launcher/tests/test_orphan_secrets.py` | 4 | parallel |
| `cloud/launcher/tests/test_pr_label_reaper.py` | 9 | parallel |
| `cloud/launcher/tests/test_reaper_reload.py` | 4 | parallel |
| `cloud/launcher/tests/test_wip_root.py` | 1 | parallel |
| `cloud/launcher/tests/test_startup_taint.py` | 3 | parallel |
| `cloud/launcher/tests/test_infra_bicep.py` | 1 | parallel |

| `cloud/launcher/tests/test_all_reds.py` | 1 | parallel |
| `cloud/launcher/tests/test_azure_config_dir.py` | 1 | parallel |
| `cloud/launcher/tests/test_cloud_quick_budget.py` | 1 | parallel |
| `cloud/launcher/tests/test_council_url_render.py` | 1 | parallel |
| `cloud/launcher/tests/test_end_hook_pr_ready.py` | 1 | parallel |
| `cloud/launcher/tests/test_end_hook_run_files.py` | 1 | parallel |
| `cloud/launcher/tests/test_hub_restart_client.py` | 1 | parallel |
| `cloud/launcher/tests/test_idle_default_60.py` | 1 | parallel |
| `cloud/launcher/tests/test_idle_nudge.py` | 1 | parallel |
| `cloud/launcher/tests/test_image_roll.py` | 1 | parallel |
| `cloud/launcher/tests/test_load_part.py` | 1 | parallel |
| `cloud/launcher/tests/test_long_run_setting.py` | 1 | parallel |
| `cloud/launcher/tests/test_no_commit_mark.py` | 1 | parallel |
| `cloud/launcher/tests/test_reaper_renewal.py` | 1 | parallel |
| `cloud/launcher/tests/test_reaper_row.py` | 1 | parallel |
| `cloud/launcher/tests/test_secret_dir.py` | 1 | parallel |
| `cloud/launcher/tests/test_secret_dir_publish.py` | 1 | parallel |
| `cloud/launcher/tests/test_fleetkit_staging.py` | 5 | parallel |
| `cloud/launcher/tests/test_stall_watch.py` | 1 | parallel |
| `cloud/worker/tests/test_base_merge_base.py` | 1 | parallel |
| `cloud/worker/tests/test_dockerfile_pg_bundle.py` | 1 | parallel |
| `cloud/worker/tests/test_entrypoint.py` | 1 | parallel |
| `cloud/worker/tests/test_entrypoint_long_run.py` | 1 | parallel |
| `cloud/worker/tests/test_pr_label.py` | 1 | parallel |
| `cloud/worker/tests/test_pr_record.py` | 1 | parallel |
| `cloud/worker/tests/test_reach.py` | 1 | parallel |
| `cloud/worker/tests/test_token_table.py` | 1 | parallel |

## Static bearer (ACA)

When `TOKEN_MINT_BEARER` (>= 32 characters) is set on the token service, the caller is authenticated by that shared secret (`Authorization: Bearer <secret>`, or `X-Caller-Token`) instead of the cluster TokenReview, which is not called. The static caller is the operator account only: it cannot mint the `lander` role. The secret is compared in constant time and never logged. A shorter value fails closed (503; the service exits at startup). Unset keeps the TokenReview.

## The vault block (ask #1427)

Cause: when the vault's firewall refused this machine's address, every caller started its own `az keyvault secret show`. The three callers are the cluster launch, each pass of the reaper loop (every minute) and each token mint. Nothing told a later caller that the answer was already known, so about ten vault calls were in flight at once, each took tens of seconds to fail, and the same refusals were repeated for hours.

What the block is: after a firewall refusal (the vault's own `Forbidden` or `ForbiddenByFirewall` answer, and only that: a timeout, a missing secret, a login problem or a malformed answer never creates one) the launcher writes one small private file holding the time, a one-line reason and the retry time. It holds no secret, no address and no vault name. While it lasts, every command that needs the vault (launch, stop, retire, the token mint and the model-secret read of a stack launch) refuses at once with one line that names the reason and the retry time, and starts no `az` call. The reaper loop skips its pass and logs one line.

Where it lives: the file `vault-block.json` in the switchboard's state directory (`$XDG_STATE_HOME/` the switchboard's directory, default `~/.local/state`), mode 0600, written by rename. Beside it, `vault-block.lock` is the probe lock.

How long: ten minutes by default. The setting `CW_VAULT_BLOCK_DURATION` in the launcher's settings file (`cloud.env`) sets it, from 1m to 60m (for example `10m` or `1h`).

After the time: exactly one command probes the vault (it takes the lock file; a lock older than a vault call can last is ignored). A success removes the block and a refusal renews it. A command that arrives during the probe uses the block and starts no call. With no block yet, callers that arrive together take the lock one after another, so a refusing vault is asked once and the others find the block.

How to clear it by hand: delete the file `vault-block.json` in the switchboard state directory (for example when the firewall was opened and waiting is not wanted).

Never longer than the setting from now, and the probe lock: a block never outlasts the setting measured from now (its end is the earliest of the file's modification time, its change time and now, plus the setting's length), so a system clock that was set back, which leaves the file's times in the future, cannot make a block last until the clock catches up: such a file's time is reset to now and the block ends one setting's length later. The probe lock is opened without following a symbolic link and without blocking, and counts only when it is a plain file of this user. A lock that is anything else (a named pipe, a symbolic link, a directory, a file of another user) is replaced at once, with ONE line on stderr that names it (when it cannot be removed, the command goes on without a lock and makes at most one vault call); to clear it by hand, delete `vault-block.lock`. A plain lock left by a process that is gone is ignored silently, and a lock dated far from now is ignored too. No wait loop runs without a sleep and a bound.

## Decisions (for the PR description)
**v2 server auth/TLS (the contract's OPEN item).** Per-worker random password (32 bytes, `secrets`), stored only as
a cluster Secret scoped to the pod and mounted at `/run/cw/server-password` (0600); Basic auth, as the local v2
service. The worker listens inside the pod network; a TLS-terminating proxy at `https://worker-<pod>.<domain>:4096`
presents a certificate from the platform's internal CA over a private network. The switchboard verifies it against that
CA bundle, and sends the password only to the `https` host named in the endpoint record. Rejected: a mesh with
per-pod mTLS (more moving parts for one client), and a shared password (one leak opens every worker).
The password reaches slice C once, on a file descriptor it passes with `--password-fd`; never in stdout, args or audit.

**Other choices where the contract was silent.** Deadlines live on the pod as annotations (`cw/hard-deadline`,
`cw/idle-seconds`); the reaper honours the record's `hard_deadline` read-only when `CW_CLOUD_RECORD_DIR` is set.
**The cluster-side floor.** Every pod from `render_pod` (the one builder; shapes XS, S and M, with or without a pull secret or run secrets) sets
`spec.activeDeadlineSeconds` = the `--max-hard` cap + `POD_DEADLINE_GRACE_SECONDS` (300 s). The cap, not the initial hard limit, because
Kubernetes cannot raise the field on a running pod, so `extend` within the cap must stay legal; the grace lets the reaper (record, end hook)
act first. The cap's default is 8h, so the floor is always finite. A pod past it is `Failed` with reason `DeadlineExceeded`; `stop` and the
reaper delete a `Failed` pod and its Secrets (the record is still written). The kubelet counts from the pod's start, a little after
the create's own clock, so the floor can trail the stored cap by scheduling time: that is within the grace by design.
`extend` and `max-hard` are measured from the pod's start. A pod whose hook failed is annotated `cw/kept`;
`delete` needs `cw/hook-ran` or `--force` (exit 6). The reaper retries a kept pod each pass (the OPEN item on
exceeding the hard limit and alerting is not decided: it exits 1 from `reap` so a scheduler can alert). A worker name with `_` maps to `-` plus a 4-hex
hash for the pod name. Shape rates are placeholders (`XS` 0.05, `S` 0.10, `M` 0.20, `L` 0.34 USD/hour; XS, 1 CPU and 2 GiB, is what a worker gets from a non-stack create; an orchestrator with no `--shape` gets `O`, the orchestrator row: `O` (250m CPU, 768 MiB, 0.02 USD/hour), requests equal limits, no nested Docker; cost per day of one always-on orchestrator: 24 x 0.02 = 0.48 USD a day, a list-price estimate, not a billed figure, the node's own price not included; `--shape O` is meant for an orchestrator: a worker on it has 250m and 768 MiB and is likely to be killed for memory); `create` refuses a spec with a stored credential.

**Not in this slice.** Automatic detection of a node drain notice: the end hook runs on `stop`, the idle stop and the hard limit; a drain is handled today by the operator running `stop --reason "node drain"`. The `cw-worker` service account's cloud identity and what it may do belong to the image/cluster setup (slice A and the platform), not here. `bin/test-cloud-launcher` is not yet wired into CI (the suite lists are CI's own).

**Old names.** The launcher reads and writes only the neutral `cw` names (one table in `tests/test_cw_names.py`). No worker exists under an earlier name, and none is read: a pod or secret left under an old name is invisible to `status` and `reap` and must be removed by hand.

## The git token and its renewal

**The cause.** The token a worker pushes with is a one-hour GitHub App installation token (`app_token.py` refuses anything over 61 minutes),
minted once at launch and stored as the `git-token` key of the per-run Secret `<worker>-run`. Nothing used to renew it, so a worker whose
hard limit is one hour or more would lose push, and the end hook would lose its retire-time push, when that first hour ended.

### How the git token is renewed

The managed reaper's loop (`reap --loop`) does it, as one more step of each pass (`Launcher.renew_git_tokens`):

- **When.** For each running pod, when the token is `GIT_TOKEN_RENEW_AFTER_SECONDS` (1800, so 30 minutes of its life are left) old. The age is the Secret's
  `cw/git-token-minted` annotation, or the Secret's creation time when it has none. A pass that finds the token older than an hour (the machine slept) renews at once.
- **How.** It mints through the SAME route as the launch (`run_git_token_cmd`: `CW_GIT_TOKEN_CMD`, else `app_token.py OWNER/NAME` with a pipe named by `--fd`), so one repository, the exact
  permissions and the 61-minute cap hold by construction, and replaces only the `git-token` key by one merge patch whose body goes on standard input. The patch is bound to the exact Secret that was checked: its body carries that Secret's `metadata.uid` and `metadata.resourceVersion`, so the API server refuses it (Conflict) if the Secret changed or was made again while the mint ran (a relaunch of the same worker gets the same names); the labels are read again after the mint as a second guard. A refusal keeps the old state, writes one audit line (`the secret changed during the mint: not renewed`), names the worker in the report and is retried at the next pass. The token is
  never in an argument, an environment value, a file, an output, an audit line or a record. The pod needs no change: its credential helper and `gh` wrapper read the file at every
  call, and the file is a whole-directory projected volume (no `subPath`) that the kubelet refreshes, usually within a minute or two.
- **For which repository.** The pod's `CW_REPO` must equal the `repo` of the switchboard's worker record (read only, `CW_CLOUD_RECORD_DIR`, which the renewal therefore needs in the reaper's
  environment) and be on `CW_ALLOWED_REPOS`. A missing or unreadable record, a mismatch, a pod that is not running or past its hard limit, or a Secret that is not this run's stops the renewal.
- **The reaper's own needs.** It runs the mint, so it reads the vault settings (`CW_VAULT_SUBSCRIPTION`, `CW_VAULT_NAME`, from the settings file as the launcher does) and needs a signed-in `az` session and a network path the vault accepts.
  Without them every renewal fails closed (below) and workers behave as before: they lose push at one hour.
- **When it fails** (the vault, the lookup, the mint or the patch): the old token stays, one audit line (`action: renew-git-token`, `ok: false`, the reason, never a value) is written, and the next pass tries again. The worker is
  named in the pass's report as `git token not renewed: ...` with exit 1, so its lane can retire it before the token ends. A failure that persists is audited once per CHANGE of reason, not every pass (the report still names the worker every pass); a renewal writes one `ok: true` line, which also marks a failure as cleared, and a `git token renewed` entry.
- **Clock skew.** The age is judged by the reaper's clock against the stamp the reaper itself wrote (or the cluster's creation time): a skew of a few minutes between them shifts the renewal by that much, and a stamp from the future is not trusted (it is renewed at once). The 30-minute margin absorbs a skew of several minutes; a larger one is a clock to fix.

**The token at its limit (#1354).** **Cause.** Workers ended with unpushed work because the one-hour git token had ended before the push: the reaper's renewal (30 minutes left) can miss, when the reaper sleeps, the vault refuses or the kubelet projects late, and the end hook's push is then refused. Two changes, both on the launcher side; the pod gets no new credential (it holds none for the minter and never will).

- **The note at minute 40.** The reaper's pass sends each worker ONE note when its pod is 40 minutes old (the `cw/wip-note` pod annotation is set before the send, so a second pass sends none): it names the branch `<worker>/wip` and the exact command `git push origin HEAD:refs/heads/<worker>/wip` (plain, never forced). It reaches the worker's own session through `kubectl exec` of a short program that reads the same server password file the activity probe reads; no image change is needed.
- **One refresh and one retry.** The rule is exactly one refresh and one retry. When the end hook's `fetch` or `push` is refused because the token had ended, the hook answers `refresh: needed` (a fixed word; nothing of the remote's text) and the STOP side, not the pod, mints through the renewal's route (`run_git_token_cmd`), replaces ONLY the `git-token` key of the per-run Secret, waits (at most 120 seconds) until the pod's file shows the new token (a digest comes back, never the token), and runs the hook once more. A refused refresh means no second attempt and no loop; a refusal for any other reason (a rejected ref, a hostile configuration, the network) asks for no refresh. A second token end during the retry loses the work: the pod is kept as for any hook failure.
- **Scope.** The new token is for the same repository and the same permissions, with the same one-hour life (the minter's own checks and its 61-minute refusal are unchanged) and is checked once more with GitHub before the Secret is patched: exactly the pod's one repository, push and pull, never admin or maintain; anything unreadable is a refusal and the old file is kept. The token is never printed or written to a log, record or audit line. The pod's token file is replaced by a temporary file and a rename: that is the kubelet's own projection of the Secret; nothing added here writes the file.
- **The word.** The stop's audit line carries one word, refresh: used, refused or none (a word, never a value), and so does the `end_hook` part of the run record.
- **The word, in full.** The audit word `used` is returned even when the wait for the new value to appear in the pod timed out: the Secret then holds the new token, and `used` does not prove that the pod's file shows it.

Not run in a cluster: the live check (a real pod with an ended token, and the note reaching a real session) is the operator's, after merge.

#### Acting on an object later, by name

A place that reads a Secret or pod and acts on it later by name either carries a precondition or says why not. Names come back: a stopped worker's pod and Secret names are
the next run's names.

| Place | Reads | Acts | Precondition, or why none |
| --- | --- | --- | --- |
| The git token renewal | the per-run Secret (labels, `uid`, `resourceVersion`) | one merge patch, by name, after a mint of up to a minute | Yes: the patch body carries the `uid` and `resourceVersion`; the labels are read again after the mint |
| The launcher's cleanup of a failed create (`_cleanup`) | the object's run id (`_mine`) | deletes it by name | Accepted: the run id is read immediately before each delete (no mint, no hook, no wait between), and a create of that name is refused while the old object exists |
| `stop` and the reaper's idle and hard-limit stops (`_remove`) | the pod (its `uid`) at the start, then each object's run id again (`_mine`) | deletes by name, after the end hook (which can take minutes) | Yes for the pod: the delete carries the `uid` read at the start as a precondition (`DeleteOptions.preconditions.uid`), so a pod that took the name meanwhile (the old one was removed by a node loss, an eviction, a preemption, a manual delete, or another stop) is left whole with one refused audit line, with or without a run id. The Secrets are matched by run id just before each delete (a few milliseconds); a stop with NO run id has no id to compare, so a Secret of the same name made in that gap is deleted by name |
| `stop`: `annotate kept` and `annotate hook-ran` | the pod (its `uid`) at the start | one merge patch by name after the hook | Yes: the patch body carries the `uid` (the API server refuses a mismatch). A changed pod is not marked, with one audit line: for `hook-ran` that leaves `delete` refusing (the safe side), for `kept` the failed hook's error is reported with it |
| `delete` (no run id given) | the pod (its `uid`) | deletes the pod (bound to that `uid`) and both Secrets | The pod delete is bound; the two Secrets are deleted by name, by the operator's explicit command, with no run id to compare (`--force` is its own statement). Note: `delete` without `--force` trusts the `hook-ran` marker, which a stop now writes only onto the pod it read |
| `extend` | the pod (its `uid`) | annotates the deadline, bound to that `uid` | Yes: a changed pod is not extended (run it again) |

## The reaper's own cluster login (unattended)

**The cause.** The reaper logs in to the cluster with the namespaced operator's token file (`CW_CLOUD_TOKEN_FILE`,
with `CW_CLOUD_SERVER` and `CW_CLOUD_NAMESPACE`). A token of that account lives at most sixty minutes
(`MAX_TOKEN_SECONDS`). Nothing in this repository used to create or refresh that file: the only minting,
`cluster_token` in the launch wiring, runs in memory for a launch and never reached the reaper's driver. So an
installed reaper stopped working within the hour: every pass failed the cluster call, the reaper exited with an
`error:` line and the service restarted it every 30 seconds.

**The fix.** The reaper keeps its own login fresh, without a person. At the start of every pass, when the token
file is missing or has less than `CLUSTER_TOKEN_REFRESH_MARGIN_SECONDS` (1200, so 20 minutes) of life left, the
reaper makes a fresh short-lived token for the namespaced operator account itself, by the same route the launch
uses in memory: the cluster administrator kubeconfig is read from the vault (`CW_VAULT_SUBSCRIPTION` and
`CW_VAULT_NAME` for the vault, `CW_CLUSTER_ADMIN_SECRET` for the name of the secret inside it) into memory and
handed to the one `kubectl create token cw-operator` command over a pipe (`/dev/fd/N`: never a file, never an
argument, never printed), and the administrator value is dropped when that command ends. The token is written to
the token file with mode `0600`, by an atomic replace (a temp file in the same directory, then `os.replace`), so
there is never a moment with another mode and the old file stays whole if anything fails. The token that lands in
the file holds the operator account's own rights in the namespace and nothing more.

**What it reads.** The token file (`CW_CLOUD_TOKEN_FILE`), the cluster (`CW_CLOUD_SERVER`), the namespace
(`CW_CLOUD_NAMESPACE`), the vault (`CW_VAULT_SUBSCRIPTION`, `CW_VAULT_NAME`) and the name of the secret inside it
(`CW_CLUSTER_ADMIN_SECRET`). No new setting name is added: the margin and the requested life (60 minutes, the
cap) are constants of the launcher. The reaper's service file and its environment still carry names and paths
only; no token and no administrator value ever reaches them.

**When it fails.** The old file stays as it is, one audit line names the reason (`refresh-cluster-token`, one line
per change of reason), the pass report names the failure (`cluster token not refreshed: WHY`), and the next
attempt follows the retry gap (`CLUSTER_TOKEN_RETRY_SECONDS`, 300): the vault is read at most once every five
minutes, so a failing vault never spins. A vault that refuses this machine is named as such, and the reaper never
runs the vault access check (that check belongs to the launch path alone). Another login is never touched:
`CW_KUBE_CONTEXT` and `CW_KUBECONFIG` are left alone, and no other credential is ever tried.

**The manual install comment on the installer ask is superseded**: it recorded that a person had to refresh the
token file by hand. The reaper does that now, by itself, and runs unattended for days.

## Server-side guards: `app_token.py` and `preflight.py`

A guard is enforced where the action takes effect (the repository's rules, the token's scope), not in a wrapper.
These two programs are the server side of that. The mint writes a file only when a person names `--out` (one new file, mode 0600); the preflight writes none; neither prints a secret.

**The cause (ask #1043):** the mint printed the one-hour repository token on standard output, where terminals, transcripts and logs capture it; two recorded cases (a misordered redirect, and a debugging run of a clone) each showed a live token.
**`app_token.py OWNER/REPO`** now mints a one-hour GitHub App installation token for that one repository and writes it only to a route the
caller names, never to stdout or stderr. The fix removes stdout as a delivery channel. The routes (exactly one per run):

- `--fd N`: a descriptor (3 or more, open, writable, not a terminal) the caller passes down, normally a pipe the launcher reads. No file exists. This is the route for programs.
- `--out PATH`: a new file, mode 0600, created only after every check passed, in a directory you own with no group or world access; it is refused when PATH exists and never overwritten. This is the route for a person.
- no route: the token is minted, then revoked (nobody received it), and stderr says one line with the token's byte count; stdout stays empty, exit 0.

A bad route (0, 1 or 2, a closed or read-only descriptor, a terminal, a second descriptor of the very file or pipe that standard output or standard error is (`3>&1`, `3>&2`), both routes, a bad directory, a symbolic link in any part of the directory path) exits 2 before anything is minted. The path route accepts the system's own root-owned links in a directory others cannot write, or a sticky one (such as `/var` and `/tmp` on a Mac); a `..` component and every other link are refused. A delivery
that fails revokes the token and exits non-zero. Success is silent. It refuses (exit 1, one line on stderr naming the key, never a value) to deliver a token unless:

- the installation is found, not stored: the mint asks GitHub (`GET /repos/OWNER/REPO/installation`, signed with the App's
  own short-lived token) which installation covers the repository, and refuses unless that answer is one installation whose
  account is the repository owner (case-insensitive) and which is not suspended. A repository the App is not installed on
  is refused with a message that says so, before any pod exists. To cover a new repository, install the App on the account
  that owns it and add the repository to that installation (an App installed on two accounts mints for each of them);
- the answer lists exactly the one repository and expires within 61 minutes; and
- its `permissions` equal exactly `contents: write`, `pull_requests: write`, `issues: read`, `metadata: read` (the one table, `EXPECTED_PERMISSIONS`; the request asks for the same four
  and the answer is checked again): no extra key, no higher level, none missing.

The worker can now read issues and their comments of its own repository (its ask and plan), through `issues: read`.
It cannot write issues, labels, merges or settings; `issues: read` opens no write path, and the worker's client (`cw-gh`) has no code for such a write (the token's own scope and the repository's rules are the guard). The one owner step, in this order: merge the
change, then add `issues: read` to the App's permissions and accept it on each installation. Until then a launch is refused
before any pod exists, with one line that names `issues` and the owner step (the mint fails closed rather than also
accepting the old set). The exact refusal GitHub gives for a permission granted but not yet accepted is not verified live.

The private key travels only through a pipe to `openssl`; only `https://api.github.com` is used (`CW_GITHUB_API_BASE`
may name a loopback `http` address, for tests).

**Why no token could be minted (the label).** When the mint cannot print a token, the repository preflight says so with one label of a closed list and the mint's own reason, scrubbed by the launcher's one `scrub()`, with addresses and long numbers replaced, cut to 160 characters, never the provider's own text: `preflight: cannot read: no token could be minted (<label>): <line>`. The mint decides the label where it refuses (`app_token.die(msg, label)`); the preflight reads it from the mint's exit and never matches text. The launch is still refused (exit 2) before anything is created. The vault's own answer is read only to choose `vault firewall` (its forbidden-client-address refusal) or `vault auth` (a missing sign-in), and is never printed, stored or audited.

| Label | What it means | What it asks, of whom |
|---|---|---|
| `vault firewall` | the vault refused this machine's address | the vault owner adds this machine's address to the vault's firewall (the address is not printed: read it from the vault's own answer by running the vault command by hand) |
| `vault auth` | the vault command is not signed in | the person running the launch signs in to the vault tool, then launches again |
| `vault other` | the vault command did not run, printed nothing, printed too much, or the vault settings are missing | the person running the launch checks `CW_VAULT_SUBSCRIPTION`, `CW_VAULT_NAME` and the vault command |
| `App key` | the App id is not a number, or the App key could not sign | the vault owner checks the `cw-app-id` and `cw-app-key` secrets |
| `installation` | the App is not installed on the repository's account, the repository is not in the installation, or the installation is not the right one | the App owner installs the App on the account and adds the repository |
| `permissions` | the token's permissions are not exactly the table, or GitHub refused a requested permission | the App owner grants and accepts the permission named in the line |
| `GitHub error` | GitHub answered an error, too much, nothing usable, or too slowly | the person running the launch waits and launches again; a rate limit names its wait |
| `other` | any refusal that fits none of the above (for example a wrong API address or a bad call) | the person running the launch reads the mint's own line (`app_token.py OWNER/REPO`, standard error) |
The revoke covers the whole span from the mint to the end of the delivery: any exception or signal (an interrupt, SIGTERM, SIGHUP, a broken pipe, a full disk, an error in the code between the mint and the route) revokes the token once with its own value, removes the file this run created (only that one) and exits non-zero.
A path over the file system's name or path limit is refused before anything is minted (exit 2, no request to GitHub); the limit is the smaller of the file system's `PC_NAME_MAX` and `PC_PATH_MAX` names and a fixed cap of 4096 bytes in total.
A revoke that fails (GitHub refuses the DELETE or the connection fails) prints one line on stderr, `app-token: the token could not be revoked (status N)`, where N is the HTTP status or the word `unreachable` (never the token), and the exit status is non-zero, for the no-route run and the failed-delivery run; a good revoke prints no such line.
The no-route run revokes the token before it forgets it: the kept token is dropped only after the revoke call has ended, and the token is kept from the moment the mint knows it.
An interrupt of any kind ends with the token revoked and the interrupted status (130 for Ctrl-C, 143 for SIGTERM, 129 for SIGHUP): an interrupt during the revoke request makes the revoke once more and is then raised again, never swallowed; a revoke that still did not complete prints the one line above.
Two more same-user limits of the path route, stated: a root-owned link accepted in a directory another non-root user owns is inside the same-user limit F1; a signal between creating the file and its guarding try leaves an empty 0600 file with no token.
Two same-user limits remain, stated rather than fixed (a complete fix walks every path component with a directory descriptor and touches the link allowance above, so it is not cheap): F1, an ancestor of the path swapped for a link by the same user after the check redirects the delivery, and F2, the cleanup removes whatever is at the file's name. The attacker would already hold the caller's own user id, can read the delivered file and trace the mint: no new access.

### Running the mint by hand

Run it only with the file route, in a private directory you own, and never with a redirect or a command substitution (a slip there is
how a token reached a screen):

```
mkdir -m 700 "$HOME/.cw-token-dir"
python3 cloud/launcher/app_token.py acme-org/widget-service --out "$HOME/.cw-token-dir/token"
# use the file (for example: read it into the program that needs it), then remove it:
rm -r "$HOME/.cw-token-dir"
```

The run prints nothing on success. With no route it only reports a byte count and revokes the token, so it is a safe way to check that the
mint works. The one line on stderr (here for a token of 49 bytes; the count is the token's own) reads:

```
app-token: minted a token of 49 bytes and did not deliver it: name a route with --fd N or --out PATH
```
 The file is created with mode 0600 and the mint refuses an existing path. Do not print the file in a shared session or a log.

**`preflight.py OWNER/REPO [--branch NAME] [--accept-classic]`** reads, with GET only, whether the default branch
refuses direct pushes (a `pull_request` rule that requires at least one approving review, or a `merge_queue` rule, in an active ruleset that covers the branch; `evaluate` and `disabled` rulesets and rulesets not covering the branch are refused by name; ref patterns follow GitHub: `*` stops at `/`, `**` crosses it, and a pattern the program does not understand, such as a character class, covers nothing), force-pushes (`non_fast_forward`) and deletion
(`deletion`). Exit 0 prints `preflight ok: <rules>` (with `; WARN open: <actions>` when a new check is open: an App bypass actor, auto-merge, no required status check, a merge queue; each also has its own `preflight: WARN open action <name>: ...` line, and the launch continues; the one table `CHECK_MODES` in `preflight.py` decides WARN or BLOCK, and a flip to BLOCK is a reviewed change); exit 1 names each missing rule; exit 2 means the answer could not
be read. A branch protected only by classic branch protection fails closed (a read-only token cannot see its review
requirement); `--accept-classic` is the explicit, owner-approved override and prints a warning. It overrides only that one failure (the review requirement on a branch GitHub reports as protected), never an unreadable answer, an unprotected branch, or a missing `non_fast_forward` or `deletion` rule. Redirects are never followed, and `OWNER/REPO` may not contain a `.` or `..` segment. It cannot see bypass
actors: the live refusal check on a disposable repository is the real proof.

*Organization rulesets.* An organization ruleset is read at repository level (`GET /repos/<owner>/<repo>/rulesets/<id>?includes_parents=true`) with the token the preflight already uses, because that token cannot read it by the organization's own path (HTTP 403; GitHub asks for the organization `Administration` permission, which this project does not grant). The answer carries no bypass list, so the bypass actors of organization rulesets are not returned to this token and are not seen. A counted organization ruleset is named by its identifier on one line of the output, `organization ruleset <id>: read at repository level, counted`; a repository ruleset prints nothing new. When the read of an organization
ruleset is refused with HTTP 403, that ruleset is not counted and the output says so, one line each:
`organization ruleset <id>: not readable with this token, not counted`. The repository passes on the rules the
preflight can verify. If it fails only because those rules are not counted (exit 1: `protection comes from an
organization ruleset this token cannot read; an owner approval entry is needed`), it is enabled by one entry in
`cloud/launcher/repo-approvals.json`, which ships as `{}` (nothing is enabled). The launcher and the preflight run from
the operator's main checkout, so a changed copy in a worker's branch is not the one that counts. The file is read from the
real location of the program (a symlink to it is followed, and a file beside the link is ignored): there is no setting, flag or other path for it, and an approval can arrive only through a pull request that
changes that file, which needs the owner's clear. To add one, compute the key (the repository is public, so only a hash
of the lowercased `owner/name` is stored; the hash is not a secret: it avoids listing names in clear but discloses that a
named repository is approved):

```sh
python3 -c 'import hashlib;print(hashlib.sha256(b"owner/name".lower()).hexdigest())'
```

```json
{"<that hash>": {"approved_by": "<the owner's login>", "approved_at": "2026-10-16", "reason": "<one neutral line>", "pr": "<the number of the pull request that adds this entry>"}}
```

All four fields must be non-empty one-line strings (no control or bidirectional characters); a repeated key, at any level, makes the file unreadable (exit 2). The file is read only when the sole reason for failing is the
unreadable organization rulesets (everything missing would be supplied by the rules they carry). A matching entry passes
with a line on every run: `preflight ok: protection NOT VERIFIED (organization ruleset <id> unreadable); owner-approved
by <who> on <date> (pr #<n>): <reason>`. A file or matching entry that cannot be read exits 2; an entry for another
repository is ignored. The approval never covers a rule the preflight can see is missing, an unprotected repository, or
a readable ruleset that is not enforced. Any other failed read (404, 500, a dropped connection, odd JSON, too large) of
any ruleset, and a 403 on a repository's own ruleset, still exits 2.

Residual: an agent that runs as the owner's operating-system user can edit any local file, including this installed
program. The approvals file is no weaker than the code itself; the repository's review gate and the owner's clear are
what protect both.

Settings (environment): `CW_APP_ID_CMD`, `CW_APP_KEY_CMD` (each a command printing the
value; otherwise read from the vault; `CW_APP_INSTALLATION_CMD` and the vault secret `cw-app-installation-id` are obsolete: accepted, never run), `CW_VAULT_SUBSCRIPTION` and `CW_VAULT_NAME` (no defaults), `CW_OPENSSL`,
`CW_GITHUB_API_BASE` (tests), `CW_PREFLIGHT_TOKEN_CMD` (tests: replaces the mint in the preflight).

**Repository allow-list.** `create` (and the driver, `run-task`, through the same function `check_repo_allowed`) launches only for a repository the owner listed. `CW_ALLOWED_REPOS` is a comma-separated list of `OWNER/NAME`, compared exactly and case-insensitively; no wildcard. Unset, empty, or any entry that is not `OWNER/NAME` shaped (a dot segment, a space, a `*`, an extra slash) refuses everything (fail closed). `CW_TOOLING_REPO` (`OWNER/NAME`) names the tooling's own repository, which is refused even when it is listed; unset adds no extra check, malformed refuses. A refused repository exits `2` with `refused: <repo> is not on the cloud allow-list` before any `kubectl` call, so nothing is created. Both settings are read from the environment of whoever runs the launcher or the driver, like the other `CW_` settings: the operator exports them in the shell (or the service unit) that starts it. An agent running as the same user could set them for a command it runs, so the list is a mistake-guard for the operator, not a boundary; the stops are the token's one-repository scope and the repository's own rules. The check compares spellings: a renamed or transferred repository is not matched by its old name, and an entry or tooling value ending in `.git` is malformed and refuses. The guard table is `docs/cloud-guard-parity.md`.

**Token roles.** The mint takes a role (`app_token.py OWNER/REPO --role ROLE`, default `worker`; an unknown role is refused before any network call) from one table of permission sets, `PERMISSIONS_BY_ROLE` in `cloud/launcher/app_token.py`. The worker role asks for, and accepts, exactly `contents: write, pull_requests: write, issues: read, metadata: read`. The orchestrator role asks for, and accepts, exactly `issues: write, pull_requests: read, checks: read, metadata: read` (no `contents` key at all). A launch with `--agent orchestrator` mints under the orchestrator role and records it on the pod as the annotation `cw/role: orchestrator` (a worker pod carries no annotation: its spec is unchanged); the reaper's renewal mints under the role the annotation names, and a pod made before the annotation renews as a worker. A custom mint command (`CW_GIT_TOKEN_CMD`) ignores the role, so the guarantee that an orchestrator never holds contents write holds only for the default mint command. An orchestrator pod made before this change has no role annotation and renews as a worker until it ends, so it is relaunched to take the narrower set. The orchestrator pod holds no App key, App id, vault setting or mint command.

The App already holds checks: read (the owner confirmed it on 29 October), so the orchestrator set needs no App change today; if a later set needs a permission the App lacks, the owner adds it and accepts it on each installation, never this change.

**What the orchestrator's token can and cannot do.** It can read issues, pull requests, check results and repository metadata, and it can write to issues only. It cannot push, create a branch, read a file, open, edit, approve or merge a pull request, change a workflow, a setting, a secret or a ruleset, or mint a token.

### A passing failure of the mint (ask #1621)

A passing failure of the preflight's mint (the vault command, a network error or timeout, an HTTP 5xx or 429 answer, or a 403 with a Retry-After) is retried inside the preflight: 4 tries, with waits of 2, 5 and 10 seconds between them, one line on standard error per retry (`mint try N of 4 failed: <reason>; trying again in S seconds`, never a value); a Retry-After over 10 seconds ends the retries at once. A refusal (a 404, a 422, a 403 without Retry-After, any `refusing:` check, the expiry or permission checks) is never retried: it ends after one try. A launch that still cannot mint says its tries and the last reason (`no token could be minted after 4 tries: <reason>`) and writes one audit line (action `create.failed`, reason `preflight: ...`) through the launcher's own audit file.

The launch's own mint of the pod's git token runs a command (`app_token.py`, or `CW_GIT_TOKEN_CMD`): `app_token.py` exits with status 75 for a passing failure (the vault command, a network error or timeout, an HTTP 5xx or 429 answer, or a 403 with a Retry-After) and keeps its old status for every refusal. The launch retries the command only on status 75: up to 4 tries with waits of 2, 5 and 10 seconds, one line on standard error per retry (`git token try N of 4 failed: <last line>; trying again in S seconds`, never a value), and a final refusal that says `after 4 tries`; a Retry-After over 10 seconds cannot be read from an exit status, so it does not end the retries early. A custom token command is retried only when it exits with 75; a command that exits with any other status is never retried.
## Retire of a gone worker (ask #1327)

Cause: the name-freeing change (a retire of a worker whose pod is already gone frees its name) was read on its own and left six gaps. (1) The stop audit did not name the Secrets it removed, so the trail of what a stop deleted was incomplete. (2) The not-found match was a substring match: any error text that held `NotFound` and the object name read as gone. (3) The Secret read still used the loose match. (4) A name with a trailing newline passed the name pattern, because the end anchor `$` matches before a final newline. (5) The record was not bound to a pod identity, so a retire that raced a relaunch under the same name could delete the new pod's Secrets. (6) The hub entry of a gone orchestrator was left behind.

What each part does now, in plain sentences:

- The stop audit names the Secrets it removed: when the pod is gone, the audit line of `stop` ends with `secrets removed: ` and the names (`cw-NAME-pw`, `cw-NAME-run`), or `none`. Names only, never content.
- The not-found match is anchored to the whole message of the one object asked for. The text of the cluster client, after one trailing newline is trimmed, must equal `Error from server (NotFound): <kind> "<exact name>" not found` for the pod read and for both Secret reads. Any other text, such as another object, another kind, extra words after it or the words inside another sentence, raises and never reads as gone.
- A name with a trailing newline is refused: every name check uses a full match, in the launcher and in the switchboard's record and password paths, so such a name reaches no cluster call and no file path. Every valid name is still accepted.
- The worker record carries the pod's uid and a retire acts only on the pod with that uid. The uid is read when `create` made the pod (`pod_uid` in the create answer); `retire` hands it to `stop --pod-uid UID`: a new pod under the same name is left whole with its Secrets (exit `6`, nothing deleted). A pod that reads as gone is retired by name only when a second read finds no live pod. A record without a uid acts by name, as before. Known residual: a relaunch of the same worker name that has created its Secrets but not yet its pod, between the second read of the retire and its Secret delete, can lose the new run's Secrets; the lane launches again.
- A create whose read of the new pod fails or gives no usable uid cannot record the pod's uid: it says so in one stderr line and in its audit line, the worker record holds no pod identity, and a retire acts by name. A usable uid is 1 to 64 letters, digits, dots, dashes or underscores; anything else (no pod, text, a list, no uid, an empty, spaced, control-character or over-long one) is the same case. A successful `launch --cloud` shows that line once on its own stderr (the launcher's create answer carries it as `identity_note`).
- A signal (an interrupt or a termination request) during that read of the new pod's uid ends the create with its usual cleanup: the pod and its Secrets are removed once, the audit line of the failed create is written and the interrupted exit status is kept; an ordinary failure of the read gives the note and no cleanup, and the pod is kept.
- A retire of a gone orchestrator removes its hub entry and reports a failure to do so. The switchboard sends `--hub-entry` for a record whose agent is `orchestrator`, and the launcher calls the same unregister call the live path uses. A failure of that call exits non-zero with an `ok: false` audit line and the record kept, and is never swallowed; a second retire finishes the work.

Test: `cloud/launcher/tests/test_retire_gone_exact.py` (against the fake cluster of the launcher tests, with a mutant for the uid and one for the hub entry).


**A repository's smallest pod shape (`CW_REPO_MIN_SHAPE`, #1443).** What it is: one optional key of the launcher's settings file, a comma-separated list of `OWNER/NAME=SHAPE` pairs (SHAPE is `XS`, `S` or `M`; the repository is compared exactly and case-insensitively, like `CW_ALLOWED_REPOS`; for example `acme-org/widget-service=S`). The shape is a floor for that repository's launches. Why it exists: `check_shape` chose the pod shape from the launch's own flags only (`--shape`, `--stack`, the orchestrator agent) and never from the repository, so three pods of one large repository were killed for memory (exit 137, OOMKilled) on the light shape (1 CPU, 2 GiB) within 2.5 to 7.3 minutes of starting. The rule: for a listed repository a launch with no `--shape` gets the larger of the floor and the shape the flags would give (a stack launch or an orchestrator stays at least `S`); a `--shape` smaller than the floor is refused before anything is created (exit 2, one line naming the repository, the floor and `CW_REPO_MIN_SHAPE`); the same or a larger shape is accepted; an unlisted repository, or an unset setting, changes nothing. How to set it: add one line `CW_REPO_MIN_SHAPE=OWNER/NAME=SHAPE` (more pairs after commas) to the settings file, or export it when there is no file; an entry without `=`, with an unknown shape, a malformed repository or a repeated repository refuses the whole file, naming the key and no value. This change holds no repository name: the entry for a real repository is the operator's own line in the settings file.

## A pod that ends Failed (ask #1442)

Cause. A cloud pod that ended in the Failed phase (for example a container killed for memory, exit 137, or a pod evicted by its node) showed only
"does not answer" in `status`, because every read of a worker goes through the agent inside the pod. The reaper asked the dead pod for its activity,
found it unreadable, reported `activity unreadable` every minute and kept the pod for two hours, until its hard limit. No run record was written,
because the stop path that writes it is never reached for a pod nobody can enter, so nobody could see why the pod had failed. The missing read was
the pod's own status and events (`get_pod` and `pod_events`), which the launcher already could make and did not make for a Failed pod.

What the record holds. The first reaper pass or `status` that sees the pod Failed reads, once, the pod's reason, each container's terminated reason
and exit code, and the last 10 events (each cut to 300 characters), every text through the launcher's own scrub, and writes a run record
(`run.json`, exit reason `pod failed`) with the reason, the exit code and the events. A later pass finds that record by the run id of the pod and
does nothing for it: no activity read, no second record, no second report. A Failed pod without the `kept` annotation is deleted ten minutes
after its record; one that holds unpushed work (`kept`) stays.

How a lane reads it. `status` prints `pod failed: <reason>` (the reason cut to 160 characters, for example `OOMKilled (exit 137)`) for such a pod,
instead of `does not answer`; the full reason, exit code and events are in the record's `run.json` under the run record directory.

Two limits of what `status` and the reaper do. The switchboard prints the launcher's reason on one line: every control character removed, scrubbed once more by its own scrub, and a `pod_failed` value that is not text is treated like an answer it cannot read (the line for an unavailable launcher status), never an error. The reaper reads, records and deletes only a pod that carries a worker annotation: a pod with the launcher's label and none is left alone; a record that cannot be written leaves the pod in place, is reported once as `record not written`, and is written on the first pass that can.

Three more limits of the record of a Failed pod. A record written when the pod could not be read has, as its reason, the text of the read error (not the pod's own reason) and is not refreshed: the pod is read once. The worker annotation of a pod is checked against the worker-name rule (the switchboard's agent name rule) before it becomes a part of a path: a pod whose annotation does not match is treated as a pod with no annotation, never read, recorded or deleted. The reaper's told-once set (the reports of an unwritable record, of an unreadable deadline and of a record time that cannot be read) clears the entry of an unwritable record when that record is written; a pod deleted by someone else leaves a few bytes in the set until the process ends. The event text stored in the record is not stripped of control characters (the JSON escapes them); only the status line prints, and it is stripped.

## A worker lost with its node

**Cause: inferred until these reads are made.** On 29 October four pods that sat on one node were killed in the same second (the event `Killing: Stopping container worker`, no other event) while pods on other nodes were untouched, and the launcher's audit has no stop line for them. The cause is INFERRED to be the removal or disturbance of that node. The launcher's own login cannot read nodes (it may not list them), so the holder of the ADMINISTRATOR login confirms the cause with these read-only commands (placeholders in capitals):

```
kubectl get events --all-namespaces --field-selector involvedObject.kind=Node
kubectl describe node NODE_NAME
kubectl get pods --all-namespaces -o wide
kubectl -n kube-system get configmap cluster-autoscaler-status -o yaml
az aks nodepool show --resource-group RESOURCE_GROUP_NAME --cluster-name CLUSTER_NAME --name NODEPOOL_NAME
az aks nodepool list --resource-group RESOURCE_GROUP_NAME --cluster-name CLUSTER_NAME
az monitor activity-log list --resource-group RESOURCE_GROUP_NAME --start-time START_TIME --end-time END_TIME
```

Also read the API server's audit log of pod deletes in the window through the cloud's log query (a query such as `AUDIT_LOG_QUERY` over the diagnostic logs, which names who deleted each pod). Read the Events, Conditions and Taints parts of `kubectl describe node`.

The alternative causes and the read that rules each in or out:

- A person's delete or another operator's cleanup: the audit log of pod deletes names the requester.
- An eviction for node pressure: the event says `Evicted`, not `Killing`, and the pod is Failed.
- The autoscaler's scale-down: the node would be gone; the status record and the node events confirm or rule it out.
- A reboot, a drain or an image upgrade: the node survives; the node pool's recent operations, the node's events and conditions confirm it.
- A taint eviction after the node was NotReady: the node events say not ready and the taints show it.

**What the annotation does.** Every pod the launcher renders (a worker, a stack worker, and an orchestrator) carries `cluster-autoscaler.kubernetes.io/safe-to-evict: "false"`. It protects ONLY against the autoscaler's scale-down. It does not protect against a node upgrade or maintenance eviction (only a pod disruption budget limits those, a separate cluster-wide object this change does not add), a reboot, a drain for an upgrade, a node failure, a taint eviction or a spot eviction.

**What it costs.** A node that holds a worker is not scaled down until the worker ends: an idle worker ends at its idle limit (`--idle`), a worker at its hard limit, at most the maximum hard limit (8 hours by default), and a pod the reaper cannot end at the cluster-side deadline floor (the maximum hard limit plus five minutes). A persistent orchestrator has no deadline: once ask 1509 (the persistent orchestrator) lands, its pod template is rendered by the same function and carries the mark, and its node is then not scaled down while it lives.

**What is saved.** The pre-stop hook (`cw-prestop`) pushes unpushed work to the worker's `wip` branch when the pod is deleted, but no stop line and no run record is written. A worker lost with its node is told apart from one the launcher stopped by the cloud end alert of ask 1480 (pull request 1486), which reports a created worker whose pod is gone with no stop line as a gone pod after that ask's own waiting rule.

**Review comment (optional, per repository).** `cloud/launcher/repo-review-comments.json` (beside the launcher; absent by default, so no comment is posted anywhere) maps a lowercased `OWNER/NAME` to one line of text (at most 500 characters, no control characters, no credential shape). `launch` passes that text into the pod as `CW_REVIEW_COMMENT`; when the end hook marks the pod's draft pull request ready it posts the text once as a comment. A repository with no entry gets no variable and no comment. An owner sets it by a reviewed pull request that adds the entry: `{"owner/name": "/review"}`.
