"""Test classes moved out of bin/test-switchboard (text unchanged): cases_24."""
import argparse
import ast
import traceback
import base64
import calendar
import collections
import concurrent.futures
import multiprocessing
import contextlib
import errno
import copy
import datetime as _dt
import fcntl
import gzip
import fnmatch
import hashlib
import hmac
import importlib.machinery
import importlib.util
import inspect
import http.client
import io
import itertools
import select
import json
import os
from pathlib import Path
import re
from urllib.parse import unquote
import shlex
import shutil
import textwrap
import zipfile
import signal
import socket
import stat
import tarfile
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
import types
import unittest
import uuid
import urllib.parse
from unittest import mock
from support.core import Base, SAFE_PATH
from support.fake_jev import GIT_SHIM, SHIM
from support.installs_and_keys import GOOD_DONE_WHEN, GOOD_PLAN
from support.loader import SWITCHBOARD, SWITCHBOARD_SOURCE_FILES, captured, sb, switchboard_source
from support.paths import BIN, REPO
from support.installer_tables import ORIGINAL_MEMORY_READING, ORIGINAL_PROCESS_TABLE
from support.orders_and_adapters import FakePruneDocker, janitor_review
from support.wire_fakes import FAKE_HERDR, FAKE_OPENCODE
from support.herdr_world import World
from support.wire_fakes import EPOCH, _record_keys, fact
from support.baseline_adapters import baseline_assign_ids
from support.fake_hubs import FakeTriageHub, tri_issue
from support.import_fakes import load_judge_eval
from support.installs_and_keys import DECISIONS_PLUGIN
from support.orders_and_adapters import baseline_golden
from support.panel_harnesses import CAPTAIN_ROW_HARNESS, LAYOUT_HARNESS, LINK_HARNESS, NOTICE_HARNESS, ORDER_PANEL_HARNESS, STYLED_UNIT_HARNESS
from support.policy_and_import import FORBIDDEN_IN_PUBLIC_TEXT, NODE
from support.scenario_and_delivery import VIEW_HARNESS
from support.orders_and_adapters import BoundedOut
from support.orders_and_adapters import BoundedList
from support.herdr_world import StandInPids
from support.orders_and_adapters import report
from support.wire_fakes import SimClock
from support.process_and_ci import EXEC_CHILD
from support.service_and_merge import V2TransportBase
from support.service_and_merge import feed_line
from support.helper_fakes2 import StubHub
from support.import_fakes import ALERT_BAD_SHAPES
from support.installs_and_keys import FakeDaemons
from support.policy_and_doc_tables import CRED_CRITERIA, CRED_DOC_PATH, CRED_TOKEN_PATTERNS, IMPACT_TABLE, cred_doc_sections
from support.process_and_ci import USE_COMMANDS, ci_run
from support.scenario_and_delivery import DECISIONS_HARNESS
from support.scenario_roles import FAKE_GH
from support.service_and_merge import FakeMergedGh
from support.source_scans import load_check_public_names


from support.bodies_and_comments import converted_body
from support.core import FakeRunner
from support.fake_jev import FakeJev, noul_answers
from support.import_fakes import fake_import_problems
from support.panel_harnesses import HARNESS_CASES
from support.policy_and_doc_tables import CUTOVER_DOC, POLICY_CASES
from support.policy_and_import import FLEET_HOOKS, HARNESS
from support.process_and_ci import SHELL_HOOK_CASES, _alive, parse_plugin_manifest
from support.wire_fakes import SES
from support.bodies_and_comments import sb_form_arg_names, sb_form_args
from support.import_fakes import _fixture_path
from support.loader import _load, sc
from support.offline_fakes import OfflineRun, run_scenario
from support.policy_and_doc_tables import PR4_CATALOG, derived_forms, measured_table
from support.scenario_and_delivery import DELIVERY_FIXTURE, IDLE_CASES, _clock_at, delivery_fixture
from support.scenario_roles import format_scenario_report
from support.wire_fakes import FORBIDDEN_HERDR, FakeHTTP, FakeV2, herdr_typing_violations
from support.herdr_world import made_up_pid
from support.source_scans import _url_tail, urllib_query
from support.scenario_roles import GH_BIN, GH_REPO
from support.loader import class_source, with_http_head
from support.bodies_and_comments import edited_body
from support.orders_and_adapters import pr_view_json


class FakeProc:
    """A forwarder child: alive until it exits or is told to stop."""

    _pids = iter(made_up_pid, None)   # a number no live process has (#886)

    def __init__(self, argv):
        self.argv, self.code, self.pid = list(argv), None, next(FakeProc._pids)
        self.secret = next(a for a in argv if a.startswith("--secret="))[len("--secret="):]

    def poll(self):
        return self.code

    def terminate(self):
        self.code = -15

    def exit(self, code=1):
        self.code = code


class FakeGitHub:
    """GitHub's objects, `gh api` over them, and `gh webhook forward` as processes.

    `runner` is what the hub runs for `gh api`; `spawn` is what it runs for the
    forwarder. A forwarder that is alive carries each event to the hub, signed
    with the secret from its own argv; with none alive an event is lost, and
    only a later `gh api` read finds it. `occupied` makes every forwarder die
    at once with "Hook already exists".
    """

    def __init__(self, clock, repo=GH_REPO):
        self.clock, self.repo, self.hub = clock, repo, None
        self.issues, self.comments, self.pulls, self.reviews, self.suites, self.runs = {}, [], {}, {}, [], []
        self.procs, self.api_calls, self.occupied, self.hook_calls = [], [], False, []   # hook_calls: the daemon's own list/delete of the forwarder's cli webhooks (#2397), apart from the reads the tests bound
        self.api_down, self.spawn_error, self.exit_text = False, None, "error: Hook already exists on %s\n" % repo
        self.token, self.exists, self.webhook_ok = None, True, True  # PR 15: who may read it, whether it is there
        self.leak = False

    def stamp(self):
        return sb.iso(self.clock.now())

    # -- objects
    def issue(self, number, title="an issue", parent=None, body="", labels=(), age=30 * 86400):
        """An issue that existed `age` seconds ago and has not changed since: outside the look-back window."""
        obj = {"id": 9000 + number, "number": number, "title": title, "body": body, "state": "open",
               "updated_at": sb.iso(self.clock.now() - age), "user": {"login": "owner"}, "labels": [{"name": n} for n in labels]}
        if parent:
            obj["parent_issue_url"] = "https://api.github.com/repos/%s/issues/%d" % (self.repo, parent)
        self.issues[number] = obj
        return obj

    def set_label(self, number, name, on, title=None):
        """PR 14: put a label on an issue or take it off, and send the `issues` event GitHub would."""
        issue = self.issues.get(number) or self.issue(number)
        names = [label["name"] for label in issue["labels"] if label["name"] != name] + ([name] if on else [])
        issue["labels"] = [{"name": n} for n in names]
        if title:
            issue["title"] = title
        issue["updated_at"] = self.stamp()
        return self.send("issues", {"action": "labeled" if on else "unlabeled", "issue": dict(issue),
                                    "label": {"name": name}})

    def pull(self, number, closes=(), title="a change", state="open", merged=False):
        body = " ".join("Closes #%d." % n for n in closes)
        self.pulls[number] = {"id": 7000 + number, "number": number, "title": title, "body": body, "state": state,
                              "merged": merged, "updated_at": self.stamp(), "user": {"login": "coder"},
                              "head": {"sha": "sha%d" % number}}
        return self.pulls[number]

    def comment(self, number, body, cid, login="octocat", forward=True):
        issue = self.issues.get(number) or self.issue(number)
        stamp = self.stamp()
        comment = {"id": cid, "body": body, "user": {"login": login}, "created_at": stamp, "updated_at": stamp,
                   "issue_url": "https://api.github.com/repos/%s/issues/%d" % (self.repo, number)}
        self.comments.append(comment)
        issue["updated_at"] = stamp
        if forward:
            return self.send("issue_comment", {"action": "created", "issue": dict(issue), "comment": comment})

    # -- the webhook side
    def forwarder(self):
        alive = [p for p in self.procs if p.poll() is None]
        return alive[-1] if alive else None

    def send(self, event, payload, delivery="d-1"):
        """GitHub sends an event. Returns the hub's (status, text), or None when nobody forwards."""
        proc = self.forwarder()
        if proc is None:
            return None
        body = json.dumps(dict(payload, repository={"full_name": self.repo})).encode()
        headers = {"X-Hub-Signature-256": sb.sign_body(proc.secret, body), "X-GitHub-Event": event,
                   "X-GitHub-Delivery": delivery}
        return self.hub.receive("/github", headers, body)

    def kill_forwarder(self):
        proc = self.forwarder()
        if proc is not None:
            proc.exit(1)

    def spawn(self, argv, log_path, env=None):
        if self.spawn_error:
            raise OSError(self.spawn_error)
        proc = FakeProc(argv)
        proc.env = env
        self.procs.append(proc)
        if self.occupied:
            Path(log_path).write_text(self.exit_text)
            proc.exit(1)
        elif not self.exists:
            Path(log_path).write_text("error: HTTP 404: Not Found (https://api.github.com/repos/%s/hooks)\n" % self.repo)
            proc.exit(1)
        elif not self.webhook_ok:
            Path(log_path).write_text("error: Must have admin rights to Repository.\n")
            proc.exit(1)
        elif self.token is not None and (env or {}).get("GH_TOKEN") != self.token:
            Path(log_path).write_text("error: HTTP 401: Bad credentials\n")
            proc.exit(1)
        return proc

    # -- gh api
    def runner(self, argv, **kwargs):
        return with_http_head(self.runner_plain, argv, kwargs, self.__dict__.setdefault("http", {}))

    def runner_plain(self, argv, kwargs):
        if argv[0] != GH_BIN or argv[1] != "api":
            raise AssertionError("a test reached for a real binary: %r" % argv[:2])
        path = argv[-1]
        (self.hook_calls if re.match(r"repos/[^/]+/[^/]+/hooks", path) else self.api_calls).append(path)   # a webhook call is not a read of the repo's items
        if not self.exists or (self.token is not None and (kwargs.get("env") or {}).get("GH_TOKEN") != self.token):
            if self.leak:  # a hostile gh that echoes the credential it was given into its error
                return subprocess.CompletedProcess(argv, 1, "", "gh: HTTP 401 bad credentials %s\n"
                                                   % (kwargs.get("env") or {}).get("GH_TOKEN"))
            return subprocess.CompletedProcess(argv, 1, "", "gh: Not Found (HTTP 404)\n")
        if self.api_down:
            return subprocess.CompletedProcess(argv, 1, "", "gh: HTTP 502\n")
        bare = path.split("?")[0][len("repos/%s/" % self.repo):]
        found = re.match(r"^issues/(\d+)/(parent|sub_issues)$", bare)
        if found:  # PR 15: what the Intent reader asks (GET only)
            number, which = int(found.group(1)), found.group(2)
            mine = self.issues.get(number, {})
            children = [i for i in self.issues.values()
                        if str(i.get("parent_issue_url", "")).endswith("/issues/%d" % number)]
            parent = self.issues.get(_url_tail(mine.get("parent_issue_url")))
            if which == "parent" and parent is None:
                return subprocess.CompletedProcess(argv, 1, "", "gh: Not Found (HTTP 404)\n")
            data = parent if which == "parent" else children
        else:
            query = urllib_query(path)
            data = self.answer(bare, query)
            if isinstance(data, list) and "page" in query and "--paginate" not in argv:  # GitHub's own paging
                size = int(query.get("per_page", 30))
                data = data[(int(query["page"]) - 1) * size:int(query["page"]) * size]
            elif isinstance(data, dict) and "page" in query:
                for field in ("workflow_runs", "check_suites"):
                    if isinstance(data.get(field), list):
                        size = int(query.get("per_page", 30))
                        data = {field: data[field][(int(query["page"]) - 1) * size:int(query["page"]) * size]}
        pages = data if "--paginate" in argv and isinstance(data, list) else [data]
        if isinstance(data, list):
            pages = [[item] for item in data] if "--paginate" in argv else [data]
        return subprocess.CompletedProcess(argv, 0, "\n".join(json.dumps(p) for p in pages), "")

    def since(self, items, query, field="updated_at"):
        floor = query.get("since", "")
        return [i for i in items if i.get(field, "") >= floor]

    def answer(self, path, query):
        parts = path.split("/")
        if path == "issues/comments":
            return self.since(self.comments, query)
        if path == "issues":
            as_issue = [dict(p, pull_request={"url": "https://api.github.com/repos/x/pulls/%d" % p["number"]})
                        for p in self.pulls.values()]
            found = self.since(list(self.issues.values()) + as_issue, query)
            if "labels" in query:  # PR 14: the read of the issues that carry one label
                wanted = urllib.parse.unquote(query["labels"])
                found = [i for i in found if wanted in [label["name"] for label in i.get("labels") or []]]
            if query.get("state") == "open":
                found = [i for i in found if i.get("state", "open") == "open"]
            return found
        if parts[0] == "issues" and len(parts) == 2:
            number = int(parts[1])
            if number in self.issues:
                return self.issues[number]
            return dict(self.pulls[number], pull_request={"url": "x"}) if number in self.pulls else {"number": number}
        if path == "pulls":
            return sorted(self.pulls.values(), key=lambda p: p["updated_at"], reverse=True)
        if parts[0] == "pulls" and len(parts) == 2:
            return self.pulls.get(int(parts[1]), {})
        if parts[0] == "pulls" and parts[2:] == ["reviews"]:
            return self.reviews.get(int(parts[1]), [])
        if parts[0] == "pulls" and parts[2:] == ["comments"]:
            return self.since(self.__dict__.setdefault("inline", {}).get(int(parts[1]), []), query)
        if parts[0] == "commits" and parts[2:] == ["check-suites"]:
            return {"check_suites": [s for s in self.suites if s["sha"] == parts[1]]}
        if path == "actions/runs":
            return {"workflow_runs": self.runs}
        raise AssertionError("fake gh api: no route for %r" % path)


class GithubRig:
    """A hub on fake GitHub, attached to an engine on the fake fleet, on one simulated clock."""

    def __init__(self, test, agents=None, config=None, repos=(GH_REPO,)):
        if not isinstance(test, Base):
            raise sb.RealStateRefused("GithubRig in %s: a rig with no state of its own is the real state directory; derive the test from Base (isolating)" % type(test).__name__)
        raw = {"github_repos": list(repos), "gh": GH_BIN}
        raw.update(config or {})
        self.world = World(test, agents=(), config=raw)
        for name, fleet in (agents if agents is not None else
                            {"platform": {"role": "orchestrator", "charter": 1}}).items():
            self.world.add_agent(name, fleet=fleet)
        self.gh = FakeGitHub(self.world.clock)
        self.hub = sb.GitHubHub(self.world.config, self.world.state, sb.AuditLog(self.world.audit_path),
                                self.gh.runner, self.gh.spawn, self.world.clock.now)
        self.hub.autostart, self.hub.port, self.gh.hub = False, 4711, self.hub
        self.world.engine = self.hub.attach(self.world.new_engine())

    def pump(self, seconds, every=5):
        """Simulated time: the supervisor ticks, then a pass runs, every `every` seconds."""
        for _ in range(0, int(seconds), every):
            self.world.tick(every)
            self.hub.tick()
            self.world.engine.run_pass()

    def watch(self, repo=GH_REPO):
        return self.hub.watches[repo]

    def keys(self):
        return sorted(item.key for item in self.hub.queue.values())

    def delivered(self, name="platform"):
        return sorted(k for a in self.world.admissions(name) for k in a["keys"])

    def state_text(self):
        """Every byte under the state directory, the audit log included."""
        return "\n".join(p.read_text(errors="replace") for p in sorted(self.world.state.rglob("*")) if p.is_file())


class TestPrEventFill(Base):
    """#354: `pr-state` is filled from the forwarder's verified pull_request events: a PR of a watched repo (not under plan_gates) is known from open."""

    def setUp(self):
        super().setUp()
        self.rig = GithubRig(self)
        self.hub, self.gh, self.engine = self.rig.hub, self.rig.gh, self.rig.world.engine
        self.hub.tick()
        self.secret = self.gh.procs[-1].secret
        self.ref = "%s#31" % GH_REPO

    def event(self, action="opened", number=31, head="a" * 40, labels=(), draft=False, merged=False, state="open", secret=None, repo=GH_REPO, signature="auto", raw=None):
        payload = {"action": action, "number": number, "repository": {"full_name": repo},
                   "pull_request": {"number": number, "head": {"sha": head}, "draft": draft, "merged": merged, "state": state,
                                    "labels": [{"name": n} for n in labels]}}
        body = raw if raw is not None else json.dumps(payload).encode()
        headers = {"X-GitHub-Event": "pull_request", "X-GitHub-Delivery": "d-%s-%s" % (action, number)}
        if signature == "auto":
            signature = sb.sign_body(secret or self.secret, body)
        if signature is not None:
            headers["X-Hub-Signature-256"] = signature
        return self.hub.receive("/github", headers, body)

    def snapshot_entry(self, ref=None):
        sb.pr_events_pass(self.engine, self.rig.world.clock.now())
        body, why = sb.pr_state_read(self.rig.world.state, self.rig.world.clock.now())
        self.assertIsNone(why)
        return body["prs"].get(ref or self.ref)

    def test_an_opened_event_for_a_never_seen_pr_is_known_with_head_draft_and_labels_and_no_gh_call(self):
        calls = len(self.gh.api_calls)
        self.assertEqual(self.event("opened", labels=("bug", "ready")), (202, "accepted"))
        entry = self.snapshot_entry()
        self.assertEqual((entry["state"], entry["head"], entry["labels"]), ("open", "a" * 40, ["bug", "ready"]))
        body, _ = sb.pr_state_read(self.rig.world.state, self.rig.world.clock.now())
        line = sb.pr_state_line(sb.pr_state_view(self.ref, body, [], self.rig.world.clock.now()))
        self.assertIn("open", line)
        self.assertIn("head aaaaaaaa", line)
        self.assertEqual(len(self.gh.api_calls), calls, "no read of GitHub")
        self.rig.world.tick(sb.PR_STATE_WRITE_GAP + 1)
        self.event("opened", number=32, draft=True)
        self.assertEqual(self.snapshot_entry("%s#32" % GH_REPO)["state"], "draft")

    def test_later_events_update_the_entry_in_turn(self):
        self.event("opened")
        self.rig.world.tick(sb.PR_STATE_WRITE_GAP + 1)
        self.event("synchronize", head="b" * 40)
        self.assertEqual(self.snapshot_entry()["head"], "b" * 40)
        self.rig.world.tick(sb.PR_STATE_WRITE_GAP + 1)
        self.event("labeled", head="b" * 40, labels=("hold",))
        self.assertEqual(self.snapshot_entry()["labels"], ["hold"])
        self.rig.world.tick(sb.PR_STATE_WRITE_GAP + 1)
        self.event("converted_to_draft", head="b" * 40, labels=("hold",), draft=True)
        self.assertEqual(self.snapshot_entry()["state"], "draft")
        self.rig.world.tick(sb.PR_STATE_WRITE_GAP + 1)
        self.event("closed", head="b" * 40, merged=True, state="closed")
        entry = self.snapshot_entry()
        self.assertEqual(entry["state"], "merged")
        self.assertIn("webhook", entry["why"])

    def test_an_examination_at_the_same_head_is_kept_and_a_new_head_clears_it(self):
        self.event("opened")
        state = self.engine.__dict__.setdefault("ci_record_state", sb.CiRecordState())
        self.snapshot_entry()
        state.pr_state[self.ref].update({"checks": [{"name": "t", "conclusion": "success"}, {"name": "u", "conclusion": "success"}], "ci": "green", "examined_head": "a" * 40, "examined_at": 1})
        self.rig.world.tick(sb.PR_STATE_WRITE_GAP + 1)
        self.event("labeled", labels=("x",))        # the same head
        self.assertEqual(len(self.snapshot_entry()["checks"]), 2)
        self.rig.world.tick(sb.PR_STATE_WRITE_GAP + 1)
        self.event("synchronize", head="c" * 40)    # a new head
        self.assertNotIn("checks", self.snapshot_entry())

    def test_an_unsigned_a_foreign_and_a_malformed_event_change_nothing(self):
        self.assertEqual(self.event("opened", signature=None)[0], 401)
        self.assertEqual(self.event("opened", signature="sha256=00")[0], 401)
        self.assertEqual(self.event("opened", repo="other/unwatched")[0], 202)    # names another repo than the one it was verified for
        self.assertEqual(self.event("opened", raw=b"not json")[0], 400)
        self.assertEqual(self.hub.pr_event_snapshot(), {})
        self.assertEqual(self.event("opened", number=-4)[0], 202)
        self.assertEqual(self.event("assigned")[0], 202)
        self.assertEqual(self.hub.pr_event_snapshot(), {})

    def test_the_picture_stays_bounded_and_private_when_events_exceed_the_cap(self):
        for n in range(1, sb.PR_STATE_MAX + 51):
            self.hub.note_pr_event("pull_request", GH_REPO, {"action": "opened", "pull_request": {"number": n, "head": {"sha": "d" * 40}}})
            self.rig.world.tick(1)
        self.assertEqual(len(self.hub.pr_event_snapshot()), sb.PR_STATE_MAX)
        sb.pr_events_pass(self.engine, self.rig.world.clock.now())
        path = self.rig.world.state / sb.PR_STATE_FILE
        self.assertEqual(oct(path.stat().st_mode & 0o777), "0o600")
        self.assertEqual(len(json.loads(path.read_text())["prs"]), sb.PR_STATE_MAX)

    def test_a_list_read_older_than_an_event_does_not_undo_it_and_a_newer_one_does(self):
        self.event("opened", head="e" * 40)
        state = self.engine.__dict__.setdefault("ci_record_state", sb.CiRecordState())
        self.snapshot_entry()
        old_at = self.rig.world.clock.now() - 100
        state.lists["fleet/scratch"] = (old_at, [{"number": 31, "head": {"sha": "f" * 40}, "labels": []}])
        sb.pr_state_from_lists(state, [GH_REPO])
        self.assertEqual(state.pr_state[self.ref]["head"], "e" * 40)
        state.lists["fleet/scratch"] = (self.rig.world.clock.now() + 100, [{"number": 31, "head": {"sha": "f" * 40}, "labels": []}])
        sb.pr_state_from_lists(state, [GH_REPO])
        self.assertEqual(state.pr_state[self.ref]["head"], "f" * 40)

    def test_the_pure_rule(self):
        pe = sb.load_pr_events()
        self.assertIsNone(pe.entry_for(None, "issues", {"action": "opened"}, 1))
        self.assertIsNone(pe.entry_for(None, "pull_request", {"action": "assigned", "pull_request": {"number": 1}}, 1))
        number, entry = pe.entry_for(None, "pull_request", {"action": "opened", "pull_request": {"number": 5, "head": {"sha": "x"}, "labels": [{"name": "a\x1b[31mb"}]}}, 7)
        self.assertEqual((number, entry["state"], entry["labels"], entry["at"], entry["listed_at"]), (5, "open", ["a [31mb"], 7, 7))
        picture = {"r#1": {"at": 5, "head": "h", "labels": []}}
        self.assertEqual(pe.fold(picture, {"r#1": {"at": 3, "head": "old"}, "r#2": {"at": 9, "head": "n"}}, 10), 1)
        self.assertEqual((picture["r#1"]["head"], picture["r#2"]["head"]), ("h", "n"))


class TestGithubReceive(Base):
    def setUp(self):
        super().setUp()
        self.rig = GithubRig(self)
        self.hub, self.gh = self.rig.hub, self.rig.gh
        self.hub.tick()  # starts the forwarder: a secret exists now
        self.secret = self.gh.procs[-1].secret
        self.gh.issue(12, parent=1)

    def post(self, event="issue_comment", payload=None, secret=None, signature="auto", path="/github", raw=None):
        payload = payload if payload is not None else {
            "action": "created", "issue": self.gh.issues[12],
            "comment": {"id": 5001, "body": "hi", "user": {"login": "octocat"}},
            "repository": {"full_name": GH_REPO}}
        body = raw if raw is not None else json.dumps(payload).encode()
        headers = {"X-GitHub-Event": event, "X-GitHub-Delivery": "d-1"}
        if signature == "auto":
            signature = sb.sign_body(secret or self.secret, body)
        if signature is not None:
            headers["X-Hub-Signature-256"] = signature
        return self.hub.receive(path, headers, body)

    def rejected(self):
        return [e for e in self.rig.world.audit() if e["event"] == "github.rejected"]

    def pr_payload(self, action, **pr):
        return {"action": action, "pull_request": dict({"id": 91, "number": 9, "body": "Closes #12", "state": "open", "title": "t"}, **pr),
                "repository": {"full_name": GH_REPO}}

    def test_a_pull_request_push_and_a_comment_through_the_hub_leave_one_movement_row(self):
        self.assertEqual(self.post()[0], 202)
        self.assertEqual(self.post("pull_request", self.pr_payload("synchronize"))[0], 202)
        rows = sb.load_fleet_health().read_moves(str(self.rig.world.state), 0)
        self.assertEqual([(r["kind"], r["numbers"], r["repo"]) for r in rows], [("push", [9, 12], GH_REPO)])
        self.assertEqual(stat.S_IMODE((self.rig.world.state / "ask-moves.jsonl").stat().st_mode), 0o600)

    def test_a_movement_row_that_cannot_be_written_is_audited_and_the_delivery_still_succeeds(self):
        with mock.patch.object(sb.load_fleet_health(), "append_moves", side_effect=OSError("disk full")):
            self.assertEqual(self.post("pull_request", self.pr_payload("opened"))[0], 202)
        failed = [e for e in self.rig.world.audit() if e["event"] == "load.moves_failed"]
        self.assertEqual(len(failed), 1)
        self.assertIn("disk full", failed[0]["detail"]["error"])

    def test_a_closed_issue_delivery_marks_the_repository_stale_and_a_comment_does_not(self):
        health = sb.load_fleet_health()
        self.assertEqual(self.post()[0], 202)                                              # a comment
        self.assertIsNone(health.stale_since(str(self.rig.world.state), GH_REPO))
        self.assertEqual(self.post("issues", {"action": "closed", "issue": self.gh.issues[12], "repository": {"full_name": GH_REPO}})[0], 202)
        self.assertIsNotNone(health.stale_since(str(self.rig.world.state), GH_REPO))
        self.assertEqual(stat.S_IMODE((self.rig.world.state / health.STALE_MARK_FILE).stat().st_mode), 0o600)

    def test_a_stale_mark_that_cannot_be_written_is_audited_and_the_delivery_still_succeeds(self):
        with mock.patch.object(sb.load_fleet_health(), "mark_stale", side_effect=OSError("disk full")):
            self.assertEqual(self.post("issues", {"action": "closed", "issue": self.gh.issues[12], "repository": {"full_name": GH_REPO}})[0], 202)
        self.assertEqual(len([e for e in self.rig.world.audit() if e["event"] == "load.stale_failed"]), 1)

    def test_a_signed_event_is_accepted_and_queued_by_its_object_id(self):
        self.assertEqual(self.post()[0], 202)
        self.assertEqual(self.rig.keys(), ["github.comment:5001"])

    def test_the_github_received_entry_keeps_a_few_ids_and_a_count_not_every_key(self):
        self.assertEqual(self.post()[0], 202)
        (one,) = [e for e in self.rig.world.audit() if e["event"] == "github.received"]
        self.assertEqual((one["detail"]["delivery"], one["detail"]["count"], one["detail"]["keys"]), ("d-1", 1, ["github.comment:5001"]))
        many = [sb.GitHubItem("github.comment:%d" % (7000 + n) + "x" * 100, "github.comment", "c", GH_REPO, [], [], None, 1.0, [], False) for n in range(8)]
        with mock.patch.object(sb, "webhook_items", lambda event, payload, now: many):
            self.assertEqual(self.post()[0], 202)
        last = [e for e in self.rig.world.audit() if e["event"] == "github.received"][-1]["detail"]
        self.assertEqual(last["count"], 8)
        self.assertEqual(len(last["keys"]), 5)
        self.assertTrue(all(len(k) <= 80 for k in last["keys"]))

    def test_an_unsigned_event_is_refused_audited_and_ingests_nothing(self):
        self.assertEqual(self.post(signature=None)[0], 401)
        self.assertEqual(self.rig.keys(), [])
        self.assertEqual([e["detail"]["reason"] for e in self.rejected()], ["signature missing"])

    def test_a_wrongly_signed_event_is_refused_audited_and_ingests_nothing(self):
        for what, kwargs in (("another secret", {"secret": "z" * 64}), ("garbage", {"signature": "sha256=00"}),
                             ("a stale secret", {})):
            with self.subTest(what=what):
                if what == "a stale secret":
                    self.gh.kill_forwarder()
                    self.rig.pump(10)
                    self.assertNotEqual(self.gh.procs[-1].secret, self.secret)
                code, _ = self.post(**kwargs) if what != "a stale secret" else self.post(secret=self.secret)
                self.assertEqual(code, 401)
                self.assertEqual(self.rig.keys(), [])
        self.assertEqual({e["detail"]["reason"] for e in self.rejected()}, {"signature does not match"})

    def test_the_signature_is_checked_before_the_body_is_read(self):
        # A body that is not JSON gets 401 when unsigned, and 400 only once it is signed.
        self.assertEqual(self.post(raw=b"{not json", signature=None)[0], 401)
        self.assertEqual(self.post(raw=b"{not json")[0], 400)
        self.assertEqual(self.post(raw=b"[1]")[0], 400)

    def test_only_the_github_path_answers(self):
        self.assertEqual(self.post(path="/other")[0], 404)
        self.assertEqual(self.rig.keys(), [])

    def test_an_event_for_another_repo_is_ignored(self):
        payload = {"action": "created", "issue": self.gh.issues[12], "comment": {"id": 5002},
                   "repository": {"full_name": "someone/else"}}
        self.assertEqual(self.post(payload=payload)[0], 202)
        self.assertEqual(self.rig.keys(), [])

    def test_events_nobody_handles_ingest_nothing(self):
        self.assertEqual(self.post(event="ping", payload={"zen": "x", "repository": {"full_name": GH_REPO}})[0], 202)
        self.assertEqual(self.post(event="push", payload={"repository": {"full_name": GH_REPO}})[0], 202)
        self.assertEqual(self.rig.keys(), [])

    def test_a_flood_of_bad_signatures_is_mostly_counted_not_audited(self):
        for _ in range(sb.GITHUB_REJECT_AUDITS + 30):
            self.post(signature="sha256=00")
        self.assertEqual(len(self.rejected()), sb.GITHUB_REJECT_AUDITS)
        self.rig.world.clock.t += 61
        self.post(signature="sha256=00")
        self.assertEqual(self.rejected()[-1]["detail"]["also_rejected"], 30)

    def test_a_redelivery_with_a_new_delivery_id_is_one_item(self):
        for delivery in ("d-1", "d-2"):
            self.gh.send("issue_comment", {"action": "created", "issue": self.gh.issues[12],
                                           "comment": {"id": 5001, "body": "hi"}}, delivery)
        self.assertEqual(self.rig.keys(), ["github.comment:5001"])


class TestGithubSecret(Base):
    """Invariant 7: the secret lives in memory and in the forwarder's argv, nowhere else."""

    def setUp(self):
        super().setUp()
        self.rig = GithubRig(self)
        self.hub, self.gh, self.world = self.rig.hub, self.rig.gh, self.rig.world
        self.gh.issue(12, parent=1)

    def test_each_start_gets_a_new_secret_in_argv_only(self):
        secrets_ = []
        for _ in range(3):
            self.hub.tick()
            secrets_.append(self.gh.procs[-1].secret)
            self.assertIn("--secret=%s" % secrets_[-1], self.gh.procs[-1].argv)
            self.gh.kill_forwarder()
            self.world.clock.t += 400
            self.hub.tick()  # sees the exit
            self.world.clock.t += 400
        self.assertEqual(len(set(secrets_)), 3)
        self.assertTrue(all(len(s) == 64 for s in secrets_))

    def test_a_dead_forwarder_leaves_no_secret_to_sign_with(self):
        self.hub.tick()
        self.gh.kill_forwarder()
        self.hub.tick()
        self.assertIsNone(self.rig.watch().secret)

    def run_everything(self):
        self.hub.tick()
        self.gh.comment(12, "hello", 5001)
        self.rig.pump(120)
        self.gh.kill_forwarder()
        self.rig.pump(30)
        return self.gh.procs[0].secret

    def test_the_secret_is_in_no_file_audit_status_or_error(self):
        first = self.run_everything()
        secrets_ = [p.secret for p in self.gh.procs]
        self.assertGreater(len(secrets_), 1)
        texts = [self.rig.state_text(), json.dumps(self.hub.describe()),
                 "\n".join(sb.format_github(sb.github_status(self.world.config, self.world.state)))]
        for secret in secrets_:
            for text in texts:
                self.assertNotIn(secret, text)
        self.assertNotIn(first, json.dumps(self.world.audit()))

    def test_a_secret_a_child_prints_is_scrubbed_from_what_we_report(self):
        self.hub.tick()
        proc = self.gh.procs[-1]
        self.hub.log_path(self.rig.watch()).write_text("fatal: bad secret %s\n" % proc.secret)
        proc.exit(2)
        self.hub.tick()
        watch = self.rig.watch()
        self.assertIn("exited with code 2", watch.last_error)
        self.assertNotIn(proc.secret, watch.last_error)
        self.assertNotIn(proc.secret, json.dumps(self.world.audit()))
        self.assertIn("[redacted]", watch.last_error)

    def test_a_failed_catch_up_names_no_secret_either(self):
        self.hub.tick()
        self.gh.api_down = True
        self.world.clock.t += 20
        self.hub.tick()
        self.assertIn("HTTP 502", self.rig.watch().catch_up_error)
        self.assertNotIn(self.gh.procs[-1].secret, json.dumps(self.hub.describe()))

    def test_the_hub_never_writes_the_secret_anywhere_but_memory_and_argv(self):
        source = class_source("GitHubHub")
        self.assertEqual(source.count("secrets.token_hex"), 1)
        for line in source.splitlines():
            if "watch.secret" in line:
                self.assertNotIn("audit", line)
                self.assertNotIn("write", line)

    def test_the_snapshot_status_reads_has_no_secret_and_is_private(self):
        self.hub.tick()
        path = self.world.state / sb.WATCH_FILE
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertNotIn(self.gh.procs[-1].secret, path.read_text())


class TestGithubListener(Base):
    def setUp(self):
        super().setUp()
        self.rig = GithubRig(self)
        self.hub, self.gh = self.rig.hub, self.rig.gh
        self.addCleanup(self.hub.stop)

    def post(self, port, body, headers):
        import http.client
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        connection.request("POST", "/github", body=body, headers=headers)
        reply = connection.getresponse()
        reply.read()
        connection.close()
        return reply.status

    def test_it_binds_localhost_only(self):
        port = self.hub.open_listener()
        self.assertEqual(self.hub.server.server_address[0], "127.0.0.1")
        self.assertEqual(self.hub.server.server_address[1], port)

    def test_it_can_be_pinned_to_a_port(self):
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        rig = GithubRig(self, config={"github_port": port})
        rig.hub.port = port
        self.addCleanup(rig.hub.stop)
        self.assertEqual(rig.hub.open_listener(), port)

    def test_a_request_over_the_socket_is_verified_like_any_other(self):
        self.hub.port = 0
        port = self.hub.open_listener()
        self.hub.tick()
        self.gh.issue(12, parent=1)
        body = json.dumps({"action": "created", "issue": self.gh.issues[12], "comment": {"id": 5001, "body": "x"},
                           "repository": {"full_name": GH_REPO}}).encode()
        headers = {"X-GitHub-Event": "issue_comment", "Content-Type": "application/json"}
        self.assertEqual(self.post(port, body, headers), 401)
        self.assertEqual(self.post(port, body, dict(headers, **{"X-Hub-Signature-256": "sha256=00"})), 401)
        self.assertEqual(self.rig.keys(), [])
        signed = dict(headers, **{"X-Hub-Signature-256": sb.sign_body(self.gh.procs[-1].secret, body)})
        self.assertEqual(self.post(port, body, signed), 202)
        self.assertEqual(self.rig.keys(), ["github.comment:5001"])

    def test_the_forwarders_url_names_the_bound_port_on_localhost(self):
        self.hub.port = 0
        port = self.hub.open_listener()
        self.hub.tick()
        argv = self.gh.procs[-1].argv
        self.assertEqual(argv[:3], [GH_BIN, "webhook", "forward"])
        self.assertIn("--url=http://127.0.0.1:%d/github" % port, argv)
        self.assertIn("--repo=%s" % GH_REPO, argv)
        self.assertIn("--events=issues,issue_comment,sub_issues,pull_request,pull_request_review,"
                      "check_suite,workflow_run", argv)

    def test_the_source_never_binds_another_address(self):
        source = inspect.getsource(sb.GitHubHub.open_listener)
        self.assertIn('("127.0.0.1", self.port)', source)
        for wide in ("0.0.0.0", '("", ', "('', ", "localhost", "::"):
            self.assertNotIn(wide, source)

    def test_stop_ends_the_listener_and_the_forwarders(self):
        self.hub.open_listener()
        self.hub.tick()
        proc = self.gh.procs[-1]
        self.hub.stop()
        self.assertEqual(proc.poll(), -15)
        self.assertIsNone(self.hub.server)


class TestGithubSupervisor(Base):
    def setUp(self):
        super().setUp()
        self.rig = GithubRig(self)
        self.hub, self.gh, self.world = self.rig.hub, self.rig.gh, self.rig.world
        self.watch = self.rig.watch()

    def at(self, seconds):
        self.world.clock.t = EPOCH + seconds
        self.hub.tick()

    def test_a_forwarder_is_started_for_each_watched_repo_and_none_other(self):
        rig = GithubRig(self, repos=("a/one", "b/two"))
        rig.hub.tick()
        self.assertEqual(sorted(a for p in rig.gh.procs for a in p.argv if a.startswith("--repo=")),
                         ["--repo=a/one", "--repo=b/two"])

    def test_it_restarts_with_exponential_backoff_up_to_a_cap(self):
        self.at(0)
        waits, now = [], 0
        for _ in range(8):
            self.gh.kill_forwarder()
            now += 1
            self.at(now)  # notices the exit
            self.assertEqual(self.watch.state, "backoff")
            waits.append(self.watch.next_start - (EPOCH + now))
            now = self.watch.next_start - EPOCH
            self.at(now)
            self.assertEqual(self.watch.state, "running")
        self.assertEqual(waits, [5, 10, 20, 40, 80, 160, 300, 300])

    def test_a_forwarder_that_stayed_up_starts_the_backoff_over(self):
        self.at(0)
        for now in (1, 7, 18):  # three quick failures
            self.gh.kill_forwarder()
            self.at(now)
            self.at(self.watch.next_start - EPOCH)
        self.assertEqual(self.watch.failures, 3)
        self.at(self.watch.started - EPOCH + sb.GITHUB_STABLE + 1)
        self.assertEqual(self.watch.failures, 0)
        self.gh.kill_forwarder()
        self.at(self.watch.started - EPOCH + sb.GITHUB_STABLE + 2)
        self.assertEqual(self.watch.next_start - self.world.clock.now(), 5)

    def test_it_does_not_restart_before_the_backoff_has_passed(self):
        self.at(0)
        self.gh.kill_forwarder()
        self.at(1)
        self.at(4)
        self.assertEqual((len(self.gh.procs), self.watch.state), (1, "backoff"))

    def test_hook_already_exists_marks_a_conflict_and_waits_long(self):
        self.gh.occupied = True
        self.at(0)
        self.at(5)
        self.assertEqual(self.watch.state, "conflict")
        self.assertIn(sb.CONFLICT_TEXT, self.watch.last_error)
        self.assertEqual(self.watch.next_start, EPOCH + 5 + sb.GITHUB_CONFLICT_RETRY)
        self.at(sb.GITHUB_CONFLICT_RETRY - 1)
        self.assertEqual(len(self.gh.procs), 1)
        self.at(5 + sb.GITHUB_CONFLICT_RETRY)
        self.assertEqual(len(self.gh.procs), 2, "it tries again once the interval has passed")

    def test_a_conflict_clears_when_the_other_forwarder_goes(self):
        self.gh.occupied = True
        self.at(0)
        self.at(5)
        self.gh.occupied = False
        self.at(5 + sb.GITHUB_CONFLICT_RETRY)
        self.assertEqual(self.watch.state, "running")

    def test_a_plain_failure_is_not_a_conflict(self):
        self.at(0)
        self.hub.log_path(self.watch).write_text("error: websocket closed\n")
        self.gh.procs[-1].exit(1)
        self.at(1)
        self.assertEqual(self.watch.state, "backoff")
        self.assertIn("websocket closed", self.watch.last_error)

    def test_a_gh_that_cannot_start_backs_off_and_says_so(self):
        self.gh.spawn_error = "No such file or directory"
        self.at(0)
        self.assertEqual((self.watch.state, self.watch.failures), ("backoff", 1))
        self.assertIn("cannot start %s" % GH_BIN, self.watch.last_error)
        self.assertIsNone(self.watch.secret)

    def test_a_tick_that_raises_is_recorded_and_the_next_still_runs(self):
        self.at(0)
        self.gh.procs[-1].poll = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
        self.at(1)
        self.assertEqual(self.watch.last_error, "boom")
        self.assertTrue(any(e["event"] == "github.error" for e in self.world.audit()))

    def test_state_changes_are_audited_once_each(self):
        self.at(0)
        self.gh.kill_forwarder()
        self.at(1)
        states = [e["detail"]["state"] for e in self.world.audit() if e["event"] == "github.watch"]
        self.assertEqual(states, ["running", "backoff"])

    def test_the_supervisor_thread_ticks_until_stopped(self):
        self.hub.autostart = False
        ticks = []
        self.hub.tick = lambda: ticks.append(1)
        real_wait = self.hub.stopping.wait
        self.hub.stopping.wait = lambda t: real_wait(0.001)
        self.hub._thread(self.hub._supervise)
        time.sleep(0.05)
        self.hub.stopping.set()
        self.assertGreater(len(ticks), 2)


class TestGithubKeys(Base):
    """Keys come from GitHub object ids, so a webhook and a catch-up of one object agree."""

    def setUp(self):
        super().setUp()
        self.rig = GithubRig(self, agents={"platform": {"role": "orchestrator", "charter": 1},
                                           "coder": {"role": "coder", "issue": 12}})
        self.gh, self.hub, self.world = self.rig.gh, self.rig.hub, self.rig.world
        self.world.clock.t += 3600
        self.gh.issue(1, title="charter")
        self.gh.issue(12, title="the work", parent=1)
        self.hub.tick()

    def catch_up_keys(self):
        items, errors = self.hub.catch_up_items(GH_REPO, self.world.clock.now())
        self.assertEqual(errors, [])
        return sorted(i.key for i in items)

    def test_a_comment(self):
        self.gh.comment(12, "hello", 5001)
        self.assertEqual(self.rig.keys(), ["github.comment:5001"])
        self.assertEqual(self.catch_up_keys(), ["github.comment:5001"])

    def test_an_issue_edit_by_its_updated_at(self):
        self.gh.issues[12]["updated_at"] = "2027-02-01T00:00:00Z"
        self.gh.issues[12]["title"] = "renamed"
        self.gh.send("issues", {"action": "edited", "issue": self.gh.issues[12]})
        self.assertEqual(self.rig.keys(), ["github.issue:9012:2027-02-01T00:00:00Z"])
        self.assertIn("github.issue:9012:2027-02-01T00:00:00Z", self.catch_up_keys())

    def test_a_label_change_and_awaiting_user_removal_is_an_event_of_interest(self):
        self.gh.issues[1]["updated_at"] = "2027-02-02T00:00:00Z"
        self.gh.send("issues", {"action": "unlabeled", "issue": self.gh.issues[1], "label": {"name": "awaiting-user"}})
        (item,) = self.hub.queue.values()
        self.assertEqual(item.key, "github.issue:9001:2027-02-02T00:00:00Z")
        self.assertIn("label awaiting-user removed", item.summary)

    def test_a_pull_request_by_its_state(self):
        self.gh.pull(30, closes=(12,))
        self.gh.send("pull_request", {"action": "opened", "pull_request": self.gh.pulls[30]})
        self.assertEqual(self.rig.keys(), ["github.pr:7030:open"])
        self.assertIn("github.pr:7030:open", self.catch_up_keys())
        merged = self.gh.pull(30, closes=(12,), state="closed", merged=True)
        self.gh.send("pull_request", {"action": "closed", "pull_request": merged})
        self.assertIn("github.pr:7030:merged", self.rig.keys())

    def test_a_review(self):
        pr = self.gh.pull(30, closes=(12,))
        review = {"id": 6001, "state": "APPROVED", "body": "ship it", "user": {"login": "rev"},
                  "submitted_at": self.gh.stamp()}
        self.gh.reviews[30] = [review]
        self.gh.send("pull_request_review", {"action": "submitted", "review": review, "pull_request": pr})
        self.assertIn("github.review:6001", self.rig.keys())
        self.assertIn("github.review:6001", self.catch_up_keys())

    def test_a_check_suite_and_a_workflow_run(self):
        pr = self.gh.pull(30, closes=(12,))
        suite = {"id": 8001, "conclusion": "failure", "sha": "sha30", "updated_at": self.gh.stamp(),
                 "pull_requests": [{"number": 30}]}
        run = {"id": 8101, "name": "ci", "conclusion": "success", "updated_at": self.gh.stamp(),
               "pull_requests": [{"number": 30}]}
        self.gh.suites, self.gh.runs = [suite], [run]
        self.gh.send("check_suite", {"action": "completed", "check_suite": suite})
        self.gh.send("workflow_run", {"action": "completed", "workflow_run": run})
        self.assertEqual(self.rig.keys(), ["github.check:8001:failure", "github.check:run-8101:success"])
        self.assertEqual(self.catch_up_keys(), ["github.check:8001:failure", "github.check:run-8101:success",
                                                "github.pr:7030:open"])

    def test_unfinished_checks_and_unhandled_actions_make_nothing(self):
        suite = {"id": 8002, "conclusion": None, "pull_requests": [{"number": 30}]}
        self.gh.send("check_suite", {"action": "requested", "check_suite": suite})
        self.gh.send("check_suite", {"action": "completed", "check_suite": suite})
        self.gh.send("issue_comment", {"action": "deleted", "issue": self.gh.issues[12], "comment": {"id": 1}})
        self.gh.send("pull_request", {"action": "synchronize", "pull_request": self.gh.pull(30)})
        self.assertEqual(self.rig.keys(), [])

    def test_a_sub_issue_event(self):
        self.gh.send("sub_issues", {"action": "sub_issue_added", "parent_issue": self.gh.issues[1],
                                    "sub_issue": self.gh.issues[12]})
        self.assertEqual(self.rig.keys(), ["github.subissue:9001:9012:sub_issue_added"])

    def test_the_delivery_id_never_makes_a_key(self):
        self.gh.send("issue_comment", {"action": "created", "issue": self.gh.issues[12],
                                       "comment": {"id": 5001, "body": "x"}}, delivery="delivery-xyz")
        self.assertFalse(any("delivery" in key for key in self.rig.keys()))

    def test_a_comment_bumping_an_issue_is_not_also_reported_as_an_issue_update(self):
        self.gh.comment(12, "hello", 5001, forward=False)
        self.assertEqual(self.catch_up_keys(), ["github.comment:5001"])

    def test_only_the_look_back_window_is_read(self):
        self.gh.comment(12, "old", 5001, forward=False)
        self.world.clock.t += 24 * 3600 + 10
        self.gh.comment(12, "new", 5002, forward=False)
        self.assertEqual(self.catch_up_keys(), ["github.comment:5002"])
        self.assertIn("since=%s" % sb.iso(self.world.clock.now() - 24 * 3600), "".join(self.gh.api_calls))


class TestIntentEditWiring(Base):
    """The trial edited an ask's Done-when on GitHub and the Chief of Staff heard nothing: PR 6's change item
    and toast existed but no webhook called them, and the cached Intent kept the old lines in headers."""

    OLD, NEW = edited_body("Add /health", "returns 200"), edited_body("Add /health", "returns 200 and JSON")

    def setUp(self):
        super().setUp()
        self.rig = GithubRig(self, agents={"platform": {"role": "orchestrator", "charter": 1},
                                           "cos": {"role": "chief-of-staff"}})
        self.gh, self.hub = self.rig.gh, self.rig.hub
        self.gh.issue(1)
        self.gh.issue(12, parent=1)
        self.hub.tick()
        self.invalidated = []
        self.rig.world.engine.intents = types.SimpleNamespace(invalidate=lambda n, repo=None: self.invalidated.append((n, repo)))

    def edit(self, old=None, new=None, changes=None):
        issue = dict(self.gh.issues[12], body=new or self.NEW, updated_at=sb.iso(self.rig.world.clock.now()))
        payload = {"action": "edited", "issue": issue, "sender": {"login": "you"},
                   "changes": changes if changes is not None else {"body": {"from": old or self.OLD}}}
        return self.gh.send("issues", payload)

    def intent_facts(self):
        return [f for f in self.hub.facts() if f.kind == "intent.edit"]

    def test_an_intent_edit_is_an_old_to_new_item_for_the_chief_of_staff(self):
        self.assertEqual(self.edit()[0], 202)
        (fact,) = self.intent_facts()
        self.assertEqual((fact.recipient, fact.issue, fact.sender), ("cos", 12, "you"))
        self.assertIn("Done when: returns 200 -> returns 200 and JSON", fact.summary)

    def test_it_also_asks_for_a_toast_through_the_one_toast_path(self):
        self.edit()
        ((who, reason, title, body),) = self.hub.toasts()
        self.assertEqual((who, title), ("cos", "Intent changed on #12"))
        self.assertIn("returns 200 and JSON", body)
        self.assertIn("intent edit #12", reason)

    def test_an_edit_that_leaves_the_intent_alone_is_not_surfaced(self):
        self.edit(new=self.OLD, old=self.OLD)
        self.edit(changes={"title": {"from": "old title"}})
        self.assertEqual((self.intent_facts(), self.hub.toasts()), ([], []))

    def test_every_edit_drops_the_cached_intent_so_the_next_header_is_fresh(self):
        self.edit(changes={"title": {"from": "old title"}})
        self.assertEqual(self.invalidated, [(12, GH_REPO)])

    def test_delivering_it_forgets_it(self):
        self.edit()
        (fact,) = self.intent_facts()
        self.hub.acknowledge([fact.key])
        self.assertEqual((self.intent_facts(), self.hub.toasts()), ([], []))

    def test_without_a_chief_of_staff_nothing_is_made_up(self):
        rig = GithubRig(self, agents={"platform": {"role": "orchestrator", "charter": 1}})
        rig.gh.issue(1)
        rig.gh.issue(12, parent=1)
        rig.hub.tick()
        rig.world.engine.intents = None
        issue = dict(rig.gh.issues[12], body=self.NEW, updated_at=sb.iso(rig.world.clock.now()))
        rig.gh.send("issues", {"action": "edited", "issue": issue, "changes": {"body": {"from": self.OLD}}})
        self.assertEqual(([f for f in rig.hub.facts() if f.kind == "intent.edit"], rig.hub.toasts()), ([], []))

    def test_through_a_pass_the_chief_of_staff_is_told_once_and_you_get_one_toast(self):
        self.rig.world.engine.intents = None  # headers are PR 6's own tests; this is about delivery
        self.edit()
        self.rig.pump(200)
        self.rig.pump(100)
        told = [k for a in self.rig.world.admissions("cos") for k in a["keys"] if k.startswith("intent.edit:")]
        self.assertEqual(len(told), 1)
        shown = [a for a in self.rig.world.herdr.calls if a[1:3] == ["notification", "show"]]
        self.assertEqual(len(shown), 1)
        self.assertIn("Intent changed on #12", shown[0][3])


class TestIntentEditFilter(TestIntentEditWiring):
    """An Intent edit wakes the Chief of Staff only for our own charters' chain, or by the owner."""

    def setUp(self):
        super().setUp()
        self.gh.issue(30)                 # another team's issue: no parent, no charter of ours
        self.gh.issue(31, parent=30)

    def edit_issue(self, number, login="someone-else"):
        issue = dict(self.gh.issues[number], body=self.NEW, updated_at=sb.iso(self.rig.world.clock.now()))
        return self.gh.send("issues", {"action": "edited", "issue": issue, "sender": {"login": login},
                                       "changes": {"body": {"from": self.OLD}}})

    def audit_edits(self):
        return [e for e in self.rig.world.audit() if e["event"] == "intent.edit"]

    def test_an_ask_a_work_item_and_the_charter_itself_wake(self):
        self.gh.issue(13, parent=12)
        for number in (12, 13, 1):
            self.edit_issue(number)
        self.assertEqual(sorted(f.issue for f in self.intent_facts()), [1, 12, 13])
        self.assertEqual(len(self.hub.toasts()), 3)

    def test_another_teams_issue_is_only_audited_and_gives_no_toast(self):
        self.edit_issue(30)
        self.edit_issue(31)
        self.assertEqual((self.intent_facts(), self.hub.toasts()), ([], []))
        self.assertEqual([(e["detail"]["issue"], e["detail"]["woke"]) for e in self.audit_edits()],
                         [(30, False), (31, False)])
        self.intent_facts()
        self.assertEqual(len(self.audit_edits()), 2)  # decided and audited once

    def test_an_edit_by_the_owner_always_wakes(self):
        self.rig.world.engine.config["owner_logins"] = ["the-owner"]
        self.hub.config = self.rig.world.engine.config
        self.edit_issue(30, login="The-Owner")
        (fact,) = self.intent_facts()
        self.assertEqual(fact.issue, 30)
        self.assertEqual(self.audit_edits()[0]["detail"]["why"], "edited by the owner")

    def test_a_chain_that_cannot_be_read_wakes_labelled_never_loses_the_edit(self):
        self.gh.issue(40)
        del self.gh.issues[40]
        orig = self.hub._resolve

        def broken(*args, **kwargs):
            raise sb.GitHubUnavailable("down")
        self.hub._resolve = broken
        self.edit_issue(12)
        (fact,) = self.intent_facts()
        self.assertIn("chain unreadable: woken to be safe", fact.summary)
        self.hub._resolve = orig

    def test_the_owner_logins_are_validated_like_the_ignored_authors(self):
        base = {"opencode": FAKE_OPENCODE, "herdr": FAKE_HERDR}
        self.assertEqual(sb.validate_config(dict(sb.load_config(), owner_logins=["a-b"]))["owner_logins"], ["a-b"])
        with self.assertRaises(sb.ConfigError):
            sb.validate_config(dict(sb.load_config(), owner_logins="me"))


class TestGithubRouting(Base):
    def setUp(self):
        super().setUp()
        self.rig = GithubRig(self, agents={"platform": {"role": "orchestrator", "charter": 1},
                                           "web": {"role": "orchestrator", "charter": 2},
                                           "coder": {"role": "coder", "issue": 12}})
        self.gh, self.hub = self.rig.gh, self.rig.hub
        self.gh.issue(1)
        self.gh.issue(2)
        self.gh.issue(12, parent=1)
        self.gh.issue(13, parent=2)
        self.gh.issue(20)
        self.hub.tick()

    def routed(self):
        return {f.key: f.recipient for f in self.hub.facts()}

    def test_a_comment_on_a_sub_issue_goes_to_the_charters_orchestrator_not_the_worker(self):
        self.gh.comment(12, "hi", 5001)
        self.assertEqual(self.routed(), {"github.comment:5001": "platform"})

    def test_a_comment_on_the_charter_itself(self):
        self.gh.comment(1, "hi", 5001)
        self.assertEqual(self.routed(), {"github.comment:5001": "platform"})

    def test_another_orchestrators_issue_goes_to_that_one(self):
        self.gh.comment(13, "hi", 5001)
        self.assertEqual(self.routed(), {"github.comment:5001": "web"})

    def test_a_worker_alone_owning_the_issue_gets_it(self):
        self.gh.issue(40)
        self.gh.issues[40]["parent_issue_url"] = None
        agents = {"coder": {"role": "coder", "issue": 40}}
        rig = GithubRig(self, agents=agents)
        rig.gh.issue(40)
        rig.hub.tick()
        rig.gh.comment(40, "hi", 5001)
        self.assertEqual({f.key: f.recipient for f in rig.hub.facts()}, {"github.comment:5001": "coder"})

    def test_an_issue_nobody_owns_goes_to_the_chief_of_staff_and_is_audited_once(self):
        # ask #2484, #2545: only a chief-of-staff lane takes it (the orchestrators here do not); two of them: the first by name, the reason names both
        self.rig.world.add_agent("chief-b", fleet={"role": "chief-of-staff"}); self.rig.world.add_agent("chief-a", fleet={"role": "chief-of-staff"}); self.gh.comment(20, "hi", 5001)
        self.assertEqual(self.routed(), {"github.comment:5001": "chief-a"})
        self.hub.facts()
        self.assertEqual([e for e in self.rig.world.audit() if e["event"] == "github.unrouted"], [])
        lines = [e for e in self.rig.world.audit() if e["event"] == "github.comment.chief_unknown"]
        self.assertEqual(len(lines), 1)

    def test_nothing_is_dropped_while_the_fleet_cannot_be_read(self):
        self.gh.comment(12, "hi", 5001)
        self.rig.world.herdr.down = True
        self.assertEqual(self.routed(), {})
        self.assertEqual(self.rig.keys(), ["github.comment:5001"])
        self.rig.world.herdr.down = False
        self.assertEqual(self.routed(), {"github.comment:5001": "platform"})

    def test_a_pull_request_goes_to_the_owner_of_an_issue_it_closes(self):
        self.gh.pull(30, closes=(13,))
        self.gh.send("pull_request", {"action": "opened", "pull_request": self.gh.pulls[30]})
        self.assertEqual(self.routed(), {"github.pr:7030:open": "web"})

    def test_closing_keywords(self):
        self.assertEqual(sb.closing_numbers("Fixes #4, resolved: #5. closes fleet/scratch#6 and also see #7"),
                         [4, 5, 6])
        self.assertEqual(sb.closing_numbers(None), [])

    def test_a_pull_request_that_closes_nothing_owned_is_dropped(self):
        self.gh.pull(31, closes=(20,))
        self.gh.send("pull_request", {"action": "opened", "pull_request": self.gh.pulls[31]})
        self.assertEqual(self.routed(), {})

    def test_a_check_suite_is_routed_through_the_prs_in_its_payload(self):
        self.gh.pull(30, closes=(12,))
        suite = {"id": 8001, "conclusion": "failure", "pull_requests": [{"number": 30}]}
        self.gh.send("check_suite", {"action": "completed", "check_suite": suite})
        self.assertEqual(self.routed(), {"github.check:8001:failure": "platform"})
        self.assertIn("repos/%s/pulls/30" % GH_REPO, self.gh.api_calls)

    def test_a_check_for_a_pr_nobody_owns_is_dropped(self):
        self.gh.pull(32, closes=(20,))
        self.gh.send("check_suite", {"action": "completed", "check_suite": {
            "id": 8002, "conclusion": "success", "pull_requests": [{"number": 32}]}})
        self.gh.send("check_suite", {"action": "completed", "check_suite": {
            "id": 8003, "conclusion": "success", "pull_requests": []}})
        self.assertEqual(self.routed(), {})

    def test_lookups_are_made_only_when_the_payload_does_not_settle_it(self):
        self.gh.comment(12, "hi", 5001)  # the payload names the parent: no gh api
        self.routed()
        self.assertEqual(self.gh.api_calls, [])

    def test_a_lookup_that_fails_keeps_the_item_and_is_not_repeated_every_pass(self):
        self.gh.pull(30, closes=(12,))
        self.gh.send("check_suite", {"action": "completed", "check_suite": {
            "id": 8001, "conclusion": "failure", "pull_requests": [{"number": 30}]}})
        self.gh.api_down = True
        self.assertEqual(self.routed(), {})
        self.assertEqual(self.rig.keys(), ["github.check:8001:failure"])
        calls = len(self.gh.api_calls)
        self.routed()
        self.assertEqual(len(self.gh.api_calls), calls, "retried only after the retry interval")
        self.gh.api_down = False
        self.rig.world.clock.t += sb.GITHUB_LOOKUP_RETRY + 1
        self.assertEqual(self.routed(), {"github.check:8001:failure": "platform"})

    def test_a_looked_up_parent_chain_is_followed(self):
        self.gh.issue(14, parent=12)           # a grandchild; its webhook payload names no parent
        self.gh.issues[14].pop("parent_issue_url")
        self.gh.issues[14]["parent_issue_url"] = None
        self.gh.comments.append({"id": 5009, "body": "deep", "user": {"login": "x"}, "issue_url":
                                 "https://api.github.com/repos/%s/issues/14" % GH_REPO,
                                 "updated_at": self.gh.stamp()})
        self.gh.issues[14]["parent_issue_url"] = "https://api.github.com/repos/%s/issues/12" % GH_REPO
        items, _ = self.hub.catch_up_items(GH_REPO, self.rig.world.clock.now())
        self.hub.enqueue(items)
        self.assertEqual(self.routed(), {"github.comment:5009": "platform"})

    def test_an_item_older_than_the_look_back_window_expires(self):
        self.gh.comment(12, "hi", 5001)
        self.rig.world.clock.t += 24 * 3600 + 1
        self.assertEqual(self.routed(), {})
        self.assertEqual(self.rig.keys(), [])

    def test_the_nearest_issue_wins_between_orchestrators(self):
        agents = {"outer": {"role": "orchestrator", "charter": 1}, "inner": {"role": "orchestrator", "charter": 12}}
        rig = GithubRig(self, agents=agents)
        rig.gh.issue(12, parent=1)
        rig.hub.tick()
        rig.gh.comment(12, "hi", 5001)
        self.assertEqual({f.key: f.recipient for f in rig.hub.facts()}, {"github.comment:5001": "inner"})

    def test_the_fact_carries_the_issue_the_author_and_a_summary(self):
        self.gh.comment(12, "please look\nat this", 5001, login="octocat")
        (fact_,) = self.hub.facts()
        self.assertEqual((fact_.issue, fact_.sender, fact_.kind), (12, "octocat", "github.comment"))
        self.assertEqual(fact_.summary, "@octocat commented on #12: please look at this")


class TestGithubPrRouting(Base):
    """PR 52: events on a PR the fleet opened reach the agent responsible for it, without a closing reference."""

    def setUp(self):
        super().setUp()
        self.agents = {"platform": {"role": "orchestrator", "charter": 1},
                       "coder": {"role": "coder", "issue": 12, "reports_to": "platform"}}
        self.start()

    def start(self, config=None):
        self.rig = GithubRig(self, agents=self.agents, config=config)
        self.gh, self.hub, self.world = self.rig.gh, self.rig.hub, self.rig.world
        self.gh.issue(1)
        self.gh.issue(12, parent=1)
        self.gh.issue(13, parent=1)
        self.gh.issue(20)
        self.hub.tick()

    def pr(self, number, title="a change", body="", ref="a-branch"):
        pull = self.gh.pull(number, title=title)
        pull["body"], pull["head"]["ref"] = body, ref
        return pull

    def notice(self, number, sender="coder", boss="platform"):
        return sb.record_pr_notice(self.world.state, GH_REPO, number, sender, "ready", self.world.clock.now(), boss)

    def check(self, number, conclusion="failure", cid=8001, event="check_suite"):
        self.gh.send(event, {"action": "completed", event: {"id": cid, "conclusion": conclusion, "name": "ci",
                                                           "pull_requests": [{"number": number}]}})

    def routed(self):
        return {f.key: f.recipient for f in self.hub.facts()}

    def audit(self, event):
        return [e for e in self.world.audit() if e["event"] == event]

    def routed_by(self):
        return {k: e["detail"]["routed_by"] for e in self.audit("github.routed") for k in e["detail"]["keys"]}

    # -- the links

    def test_a_pr_with_a_notice_goes_to_its_sender(self):
        self.pr(40)
        self.notice(40)
        self.check(40)
        self.assertEqual(self.routed(), {"github.check:8001:failure": "coder"})
        self.assertEqual(self.routed_by(), {"github.check:8001:failure": "notice"})

    def test_a_notice_whose_sender_is_gone_goes_to_the_senders_boss(self):
        self.pr(40)
        self.notice(40, sender="ghost", boss="platform")
        self.check(40)
        self.assertEqual(self.routed(), {"github.check:8001:failure": "platform"})
        self.assertEqual(self.routed_by(), {"github.check:8001:failure": "notice"})

    def test_a_notice_whose_sender_and_boss_are_gone_is_unrouted_and_the_audit_names_the_pr(self):
        self.pr(40)
        self.notice(40, sender="ghost", boss="ghost-boss")
        self.check(40)
        self.assertEqual(self.routed(), {})
        (line,) = self.audit("github.unrouted")
        self.assertEqual((line["subject"], line["detail"]["prs"], line["detail"]["count"]), (GH_REPO, [40], 1))

    def test_after_a_withdraw_a_comment_on_the_pr_no_longer_routes_to_the_old_sender(self):
        self.pr(40)
        self.notice(40)
        self.assertEqual(sb.withdraw_pr_notice(self.world.state, GH_REPO, 40, "coder")[0], "withdrawn")
        self.check(40)
        self.assertEqual(self.routed(), {}, "no notice, so no notice link")
        (line,) = self.audit("github.unrouted")
        self.assertEqual(line["detail"]["prs"], [40])

    def test_after_a_drop_the_pr_routes_as_a_pr_with_no_notice(self):
        self.pr(41, body="This is the work for #12, no keyword.")
        self.notice(41, sender="stray-agent", boss="platform")
        sb.write_pr_notices(self.world.state, [])  # what apply_notice_effects does for a dropped entry
        self.check(41)
        self.assertEqual(self.routed(), {"github.check:8001:failure": "platform"}, "the PR's own references decide, not a notice")
        self.assertEqual(self.routed_by(), {"github.check:8001:failure": "reference"})

    def test_the_notice_records_the_senders_boss_and_a_resend_keeps_it(self):
        item, _ = self.notice(40)
        self.assertEqual(item["boss"], "platform")
        item, refreshed = sb.record_pr_notice(self.world.state, GH_REPO, 40, "coder", "again", 1.0)
        self.assertEqual((refreshed, item["boss"]), (True, "platform"))

    def test_a_pr_with_one_plain_reference_goes_to_the_owner_of_that_issue(self):
        self.pr(41, body="This is the work for #12, no keyword.")
        self.check(41)
        self.assertEqual(self.routed(), {"github.check:8001:failure": "platform"})
        self.assertEqual(self.routed_by(), {"github.check:8001:failure": "reference"})

    def test_a_pr_with_two_plain_references_stays_unrouted(self):
        self.pr(41, title="for #12", body="and also #13")
        self.check(41)
        self.assertEqual(self.routed(), {})
        self.assertEqual(self.audit("github.unrouted")[0]["detail"]["prs"], [41])

    def test_a_reference_to_an_issue_nobody_owns_stays_unrouted(self):
        self.pr(41, body="about #20")
        self.check(41)
        self.assertEqual(self.routed(), {})

    def test_an_issue_number_in_the_head_branch_name_is_a_reference(self):
        self.pr(42, ref="drift12")
        self.check(42)
        self.assertEqual(self.routed(), {"github.check:8001:failure": "platform"})
        self.assertEqual(self.routed_by(), {"github.check:8001:failure": "reference"})

    def test_a_closing_keyword_still_wins_over_a_notice(self):
        self.gh.pull(30, closes=(12,))
        self.notice(30, sender="coder")
        self.check(30)
        self.assertEqual(self.routed(), {"github.check:8001:failure": "platform"})
        self.assertEqual(self.routed_by(), {"github.check:8001:failure": "closing"})

    def test_a_pr_that_closes_something_is_not_given_a_weak_reference(self):
        self.pr(43, body="Closes #20. Related to #12.")
        self.check(43)
        self.assertEqual(self.routed(), {})

    # -- which events are delivered

    def test_success_checks_and_workflow_runs_are_not_delivered_on_the_new_links(self):
        self.pr(40)
        self.notice(40)
        self.check(40, "success", 8001)
        self.check(40, "success", 8002, event="workflow_run")
        self.check(40, "skipped", 8003)
        self.assertEqual(self.routed(), {})
        self.assertEqual(self.audit("github.unrouted"), [])
        (line,) = self.audit("github.not_delivered")
        self.assertEqual((line["detail"]["routed_by"], line["detail"]["count"]), ("notice", 3))

    def test_a_success_on_a_pr_that_routes_by_a_closing_keyword_is_still_delivered(self):
        self.gh.pull(30, closes=(12,))
        self.check(30, "success")
        self.assertEqual(self.routed(), {"github.check:8001:success": "platform"})

    def test_failed_cancelled_and_timed_out_checks_and_runs_are_delivered(self):
        self.pr(40)
        self.notice(40)
        self.check(40, "failure", 8001)
        self.check(40, "cancelled", 8002)
        self.check(40, "timed_out", 8003, event="workflow_run")
        self.assertEqual(self.routed(), {"github.check:8001:failure": "coder", "github.check:8002:cancelled": "coder",
                                         "github.check:run-8003:timed_out": "coder"})

    def review(self, number, state, rid):
        pull = self.gh.pulls[number]
        self.gh.send("pull_request_review", {"action": "submitted", "pull_request": pull, "review": {
            "id": rid, "state": state, "body": "see the notes", "user": {"login": "rev"}}})

    def test_a_review_that_asks_for_changes_is_delivered_and_an_approval_is_not(self):
        self.pr(40)
        self.notice(40)
        self.review(40, "approved", 6001)
        self.review(40, "changes_requested", 6002)
        self.assertEqual(self.routed(), {"github.review:6002": "coder"})

    def pr_comment(self, number, body, cid, login="alice", user_type="User"):
        issue = dict(self.gh.pulls[number], pull_request={"url": "x"})
        self.gh.send("issue_comment", {"action": "created", "issue": issue, "comment": {
            "id": cid, "body": body, "user": {"login": login, "type": user_type}}})

    def test_a_persons_comment_is_delivered_and_a_bots_and_the_fleets_are_not(self):
        self.pr(40)
        self.notice(40)
        self.pr_comment(40, "please rename this", 5001)
        self.pr_comment(40, "coverage 90%", 5002, login="codecov[bot]", user_type="Bot")
        self.pr_comment(40, "preview ready", 5003, login="deploy-helper", user_type="Bot")
        self.pr_comment(40, "%s\nmy own words" % sb.fleet_mark("coder"), 5004)
        self.assertEqual(self.routed(), {"github.comment:5001": "coder"})

    def test_an_author_in_the_ignore_list_is_not_delivered(self):
        self.start({"github_ignore_authors": ["shared-account"]})
        self.pr(40)
        self.notice(40)
        self.pr_comment(40, "from the agents' own account", 5001, login="shared-account")
        self.assertEqual(self.routed(), {})

    def test_a_bot_comment_on_a_closing_routed_pr_is_delivered_as_before(self):
        self.gh.pull(30, closes=(12,))
        self.pr_comment(30, "coverage 90%", 5002, login="codecov[bot]", user_type="Bot")
        self.assertEqual(self.routed(), {"github.comment:5002": "platform"})

    def test_a_redelivered_event_is_one_item(self):
        self.pr(40)
        self.notice(40)
        for delivery in ("d-1", "d-2"):
            self.check(40)
            self.gh.send("check_suite", {"action": "completed", "check_suite": {
                "id": 8001, "conclusion": "failure", "pull_requests": [{"number": 40}]}}, delivery)
        self.assertEqual(self.routed(), {"github.check:8001:failure": "coder"})
        self.assertEqual(len(self.hub.queue), 1)

    # -- merge conflicts

    def held(self, number, head, mergeable="CONFLICTING", state="open"):
        key = "%s#%d" % (GH_REPO, number)
        self.world.engine.notice_facts[key] = {"at": self.world.clock.now(), "stale": False, "error": None,
                                               "facts": {"state": state, "mergeable": mergeable, "head": head}}

    def test_the_notice_read_asks_for_the_merge_state_and_keeps_it(self):
        self.assertIn("mergeable", sb.PR_VIEW_FIELDS)
        self.assertIn("headRefOid", sb.PR_VIEW_FIELDS)
        facts = sb.pr_facts_from(dict(json.loads(pr_view_json()), mergeable="conflicting", headRefOid="abc123"))
        self.assertEqual((facts["mergeable"], facts["head"]), ("CONFLICTING", "abc123"))

    def test_a_conflict_on_a_pr_with_a_notice_is_routed_once_per_head_commit(self):
        self.pr(40)
        self.notice(40)
        self.held(40, "aaa1111")
        self.assertEqual(self.routed(), {"github.conflict:%s#40:aaa1111" % GH_REPO: "coder"})
        self.assertEqual(self.routed_by(), {"github.conflict:%s#40:aaa1111" % GH_REPO: "notice"})
        self.hub.acknowledge(["github.conflict:%s#40:aaa1111" % GH_REPO])
        self.assertEqual(self.routed(), {}, "read again, delivered, and not queued a second time")
        self.held(40, "bbb2222")
        self.assertEqual(list(self.routed()), ["github.conflict:%s#40:bbb2222" % GH_REPO])

    def test_a_pr_that_merges_cleanly_or_is_unknown_or_closed_is_no_conflict(self):
        self.pr(40)
        self.notice(40)
        for mergeable, state in (("MERGEABLE", "open"), ("UNKNOWN", "open"), ("CONFLICTING", "merged")):
            self.held(40, "aaa1111", mergeable, state)
            self.assertEqual(self.routed(), {})

    def test_a_pr_event_that_carries_the_state_gives_a_conflict_without_a_notice(self):
        self.pr(41, body="for #12")
        self.gh.pulls[41]["mergeable_state"] = "dirty"
        self.gh.send("pull_request", {"action": "opened", "pull_request": self.gh.pulls[41]})
        self.assertIn("github.conflict:%s#41:sha41" % GH_REPO, self.routed())
        self.gh.send("pull_request", {"action": "reopened", "pull_request": self.gh.pulls[41]}, "d-2")
        self.assertEqual([k for k in self.hub.queue if k.startswith("github.conflict")],
                         ["github.conflict:%s#41:sha41" % GH_REPO], "the same head is the same item")
        self.gh.pulls[41]["mergeable_state"] = "clean"
        self.gh.send("pull_request", {"action": "reopened", "pull_request": self.gh.pulls[41]}, "d-3")
        self.assertEqual(len([k for k in self.hub.queue if k.startswith("github.conflict")]), 1)

    # -- the audit

    def test_the_unrouted_audit_line_names_the_prs_and_the_repo(self):
        self.pr(50)
        self.pr(51)
        self.check(50, cid=8001)
        self.check(51, cid=8002)
        self.routed()
        (line,) = self.audit("github.unrouted")
        self.assertEqual((line["subject"], line["detail"]["prs"], line["detail"]["count"]), (GH_REPO, [50, 51], 2))


class TestGithubDelivery(Base):
    """The queue holds an item until the engine has delivered it; nothing else is stored."""

    def setUp(self):
        super().setUp()
        self.rig = GithubRig(self)
        self.gh, self.hub, self.world = self.rig.gh, self.rig.hub, self.rig.world
        self.gh.issue(12, parent=1)
        self.hub.tick()

    def test_a_webhook_is_delivered_once_after_its_utc_bucket_and_leaves_the_queue(self):
        self.world.tick(100); self.gh.comment(12, "hello", 5001)   # past the :00 boundary, so the bucket is the next :30
        self.rig.pump(60)
        self.assertEqual(self.rig.delivered(), [])
        self.assertEqual(self.rig.keys(), ["github.comment:5001"], "held in memory until delivered")
        self.rig.pump(1800)
        self.assertEqual(self.rig.delivered(), ["github.comment:5001"])
        self.assertEqual(self.rig.keys(), [])

    def test_an_item_that_is_held_stays_queued(self):
        self.world.herdr.panes[self.world.panes["platform"]]["status"] = "blocked"
        self.gh.comment(12, "hello", 5001)
        self.rig.pump(200)
        self.assertEqual(self.rig.delivered(), [])
        self.assertEqual(self.rig.keys(), ["github.comment:5001"])

    def test_the_same_object_seen_again_after_delivery_is_not_delivered_again(self):
        self.gh.comment(12, "hello", 5001)
        self.rig.pump(120)
        self.gh.send("issue_comment", {"action": "created", "issue": self.gh.issues[12],
                                       "comment": self.gh.comments[0]}, "d-2")
        self.assertEqual(self.rig.keys(), ["github.comment:5001"], "queued again: the queue stores nothing")
        self.rig.pump(200)
        self.assertEqual(self.rig.delivered(), ["github.comment:5001"])
        self.assertEqual(self.rig.keys(), [], "the transcript already had it, so it was acknowledged")

    def test_the_repeat_is_delivered_again_when_dedupe_is_off(self):
        os.environ[sb.FAULT_ENV] = "no-dedupe"
        self.gh.comment(12, "hello", 5001)
        self.rig.pump(120)
        self.gh.send("issue_comment", {"action": "created", "issue": self.gh.issues[12],
                                       "comment": self.gh.comments[0]}, "d-2")
        self.gh.comment(12, "another", 5002)  # a new key makes a new message id, so v2 admits the repeat
        self.rig.pump(1900)
        self.assertEqual(self.rig.delivered(), ["github.comment:5001"] * 2 + ["github.comment:5002"])

    def test_a_restart_loses_the_queue_and_the_catch_up_gets_it_back(self):
        self.gh.comment(12, "hello", 5001)
        self.assertEqual(self.rig.keys(), ["github.comment:5001"])
        stored = [p for p in self.world.state.rglob("*") if p.is_file() and p.name != "audit.jsonl"]
        for path in stored:
            self.assertNotIn("github.comment:5001", path.read_text(errors="replace"), path.name)
        (self.world.state / sb.READ_MARKER_FILE).write_text(json.dumps({GH_REPO: sb.iso(self.world.clock.now() - 600)}))
        restarted = GithubRig(self)  # a new process: nothing in memory but the marker it left
        self.assertEqual(restarted.keys(), [])
        restarted.gh.comments, restarted.gh.issues = self.gh.comments, self.gh.issues
        restarted.world.clock.t = self.world.clock.now()
        restarted.hub.tick()
        restarted.pump(15)
        self.assertEqual(restarted.keys() + restarted.delivered(), ["github.comment:5001"], "the catch-up read brings it back")

    def test_a_sent_key_is_acknowledged_even_when_only_the_delivery_path_saw_it(self):
        self.gh.comment(12, "hello", 5001)
        self.rig.pump(120)
        self.assertEqual(self.rig.keys(), [])
        source = inspect.getsource(sb.Switchboard.deliver)
        self.assertIn("self._acknowledge(keys)", source)

    def test_facts_the_source_has_are_the_engines_and_status_reads_them_without_acknowledging(self):
        self.gh.comment(12, "hello", 5001)
        engine = self.hub.attach(self.world.new_engine(writable=False))
        facts, problems = engine.collect_facts()
        self.assertEqual(([f.key for f in facts], problems), (["github.comment:5001"], []))
        self.assertEqual(self.rig.keys(), ["github.comment:5001"])


class TestGithubCatchUp(Base):
    def setUp(self):
        super().setUp()
        self.rig = GithubRig(self, config={"sweep": False, "triage": False})  # this class counts every read: the sweep's are not its subject
        self.gh, self.hub, self.world = self.rig.gh, self.rig.hub, self.rig.world
        self.world.clock.t += 7200
        self.gh.issue(12, parent=1)

    def test_one_read_follows_each_start_and_nothing_polls(self):
        self.hub.tick()
        self.assertEqual(self.gh.api_calls, [], "not before the forwarder has had time to connect")
        self.rig.pump(10)
        first = len(self.gh.api_calls)
        self.assertGreater(first, 0)
        self.rig.pump(3000, every=60)   # 50 passes over the same 3000 simulated seconds
        self.assertEqual(len(self.gh.api_calls), first, "a quiet, healthy forwarder is never polled")

    def test_a_restarted_forwarder_is_followed_by_another_read_that_recovers_the_gap(self):
        self.rig.pump(15)
        self.gh.kill_forwarder()
        self.gh.comment(12, "while down", 5001)
        self.assertEqual(self.rig.keys(), [], "the event was lost: nobody was forwarding")
        self.rig.pump(5)  # exit seen, backoff
        self.rig.pump(20)  # restart, then the read
        self.assertEqual(self.rig.keys() or self.rig.delivered(), ["github.comment:5001"])

    def test_a_webhook_and_a_catch_up_of_one_object_are_one_delivery(self):
        self.rig.pump(15)
        self.gh.comment(12, "both ways", 5001)  # webhook now
        self.gh.kill_forwarder()
        self.rig.pump(30)  # restart + catch-up reads the same comment
        self.rig.pump(1900)
        self.assertEqual(self.rig.delivered(), ["github.comment:5001"])

    def test_a_failed_read_is_retried_and_reported(self):
        self.gh.api_down = True
        self.rig.pump(15)
        self.assertIn("HTTP 502", self.rig.watch().catch_up_error)
        self.gh.comment(12, "later", 5001, forward=False)
        self.gh.api_down = False
        self.rig.pump(sb.GITHUB_LOOKUP_RETRY + 10)
        self.assertIsNone(self.rig.watch().catch_up_error)
        self.assertEqual(self.rig.keys() or self.rig.delivered(), ["github.comment:5001"])

    def test_one_failing_read_does_not_stop_the_others(self):
        self.gh.comment(12, "x", 5001, forward=False)
        original = self.gh.answer

        def answer(path, query):
            if path == "pulls":
                raise AssertionError("never mind")
            return original(path, query)

        self.gh.answer = lambda path, query: (_ for _ in ()).throw(sb.GitHubUnavailable("pulls down")) \
            if path == "pulls" else original(path, query)
        self.gh.runner_original = self.gh.runner
        self.hub.runner = lambda argv, **kw: (subprocess.CompletedProcess(argv, 1, "", "gh: HTTP 500")
                                              if argv[-1].split("?")[0].endswith("/pulls") else self.gh.runner(argv))
        items, errors = self.hub.catch_up_items(GH_REPO, self.world.clock.now())
        self.assertEqual([i.key for i in items], ["github.comment:5001"])
        self.assertEqual(len(errors), 1)
        self.assertIn("pulls", errors[0])

    def test_paginated_output_is_read_page_by_page(self):
        self.assertEqual(sb.decode_json_stream('[{"a": 1}]\n[{"a": 2}]\n{"b": 3}'), [[{"a": 1}], [{"a": 2}], {"b": 3}])
        self.assertEqual(sb.decode_json_stream(""), [])
        with self.assertRaises(ValueError):
            sb.decode_json_stream("[{")
        self.gh.comment(12, "a", 5001, forward=False)
        self.gh.comment(12, "b", 5002, forward=False)
        items, errors = self.hub.catch_up_items(GH_REPO, self.world.clock.now())
        self.assertEqual(sorted(i.key for i in items), ["github.comment:5001", "github.comment:5002"])

    def test_gh_that_cannot_run_or_answers_nonsense_is_an_unavailable_read(self):
        for runner in (lambda argv, **kw: (_ for _ in ()).throw(FileNotFoundError("no gh")),
                       lambda argv, **kw: subprocess.CompletedProcess(argv, 0, "<html>", ""),
                       lambda argv, **kw: (_ for _ in ()).throw(subprocess.TimeoutExpired(argv, 5))):
            self.hub.runner = runner
            with self.assertRaises(sb.GitHubUnavailable):
                self.hub.gh_api("repos/x/y/issues")


class TestGithubStatus(Base):
    def setUp(self):
        super().setUp()
        self.rig = GithubRig(self)
        self.hub, self.gh, self.world = self.rig.hub, self.rig.gh, self.rig.world

    def status(self):
        return sb.github_status(self.world.config, self.world.state)

    def test_no_watched_repo_adds_no_lines(self):
        self.assertEqual(sb.format_github(sb.github_status(sb.validate_config({}), self.world.state)), [])

    def test_without_a_daemon_it_says_the_state_is_unknown(self):
        lines = sb.format_github(self.status())
        self.assertIn("older events are lost", lines[0])
        self.assertIn("daemon not running", lines[1])

    def test_a_snapshot_of_a_live_daemon_shows_each_watch(self):
        self.hub.tick()
        report = self.status()
        self.assertTrue(report["daemon"])
        self.assertEqual([(w["repo"], w["state"]) for w in report["watches"]], [(GH_REPO, "running")])
        self.assertIn("%s" % GH_REPO, sb.format_github(report)[1])

    def test_a_conflict_is_reported_as_one(self):
        self.gh.occupied = True
        self.hub.tick()
        self.world.clock.t += 5
        self.hub.tick()
        text = "\n".join(sb.format_github(self.status()))
        self.assertIn("conflict", text)
        self.assertIn("catch-up reads only", text)

    def test_repeated_failures_show(self):
        self.gh.spawn_error = "nope"
        for _ in range(3):
            self.world.clock.t += 400
            self.hub.tick()
        self.assertIn("3 failure(s)", "\n".join(sb.format_github(self.status())))

    def test_a_live_forwarder_shows_up_age_and_a_recovered_drop_as_history(self):
        self.hub.tick()
        w = self.hub.watches[GH_REPO]
        self.world.clock.t += 100
        self.gh.kill_forwarder()
        self.hub.tick()
        self.world.clock.t += 10
        self.hub.tick()
        text = "\n".join(sb.format_github(self.status()))
        self.assertIn("live, up", text)
        self.assertIn("1 in the last hour", text)
        self.assertNotIn("ALARM", text)
        self.assertNotIn("failure(s)", text)
        self.assertNotIn("exited with code", text)

    def test_health_alarms_on_long_down_and_on_flapping(self):
        now = 10000.0
        down = {"mode": "backoff", "down_since": now - 301, "drops": [[now - 301, 100]]}
        self.assertIn("down for", sb.forwarder_health(down, now)["alarm"])
        brief = {"mode": "backoff", "down_since": now - 100, "drops": [[now - 100, 100]]}
        self.assertIsNone(sb.forwarder_health(brief, now)["alarm"])
        flap = {"mode": "forwarder", "started": sb.iso(now - 5), "drops": [[now - 60 * i, 200] for i in range(1, 8)]}
        self.assertIn("flapping", sb.forwarder_health(flap, now)["alarm"])
        short = {"mode": "forwarder", "started": sb.iso(now - 5), "drops": [[now - 60 * i, 20] for i in range(1, 4)]}
        self.assertIn("under 60s", sb.forwarder_health(short, now)["alarm"])
        calm = {"mode": "forwarder", "started": sb.iso(now - 5), "drops": [[now - 3000, 5]]}
        self.assertIsNone(sb.forwarder_health(calm, now)["alarm"])
        self.assertIsNone(sb.forwarder_health(dict(down, mode="polling"), now)["alarm"])

    def test_conflict_is_a_quiet_state_not_an_alarm(self):
        now = 10000.0
        conflict = {"mode": "conflict", "down_since": now - 4000, "drops": [[now - 60 * i, 5] for i in range(1, 9)]}
        health = sb.forwarder_health(conflict, now)
        self.assertIsNone(health["alarm"])
        self.assertEqual(health["quiet"], "conflict")
        self.gh.occupied = True
        self.hub.tick()
        self.world.clock.t += 5000
        self.hub.tick()
        report = sb.github_status(self.world.config, self.world.state, None, self.world.clock.now())
        text = "\n".join(sb.format_github(report))
        self.assertIn("conflict", text)
        self.assertNotIn("ALARM", text)
        self.assertNotIn(", down ", text)

    def test_a_spawn_failure_sets_down_since_and_alarms(self):
        self.gh.spawn_error = "nope"
        self.hub.tick()
        self.assertIsNotNone(self.hub.watches[GH_REPO].down_since)
        self.world.clock.t += 400
        self.hub.tick()
        report = sb.github_status(self.world.config, self.world.state, None, self.world.clock.now())
        text = "\n".join(sb.format_github(report))
        self.assertIn("ALARM: forwarder down for", text)

    def test_a_snapshot_of_a_dead_pid_is_not_believed(self):
        self.hub.tick()
        path = self.world.state / sb.WATCH_FILE
        data = json.loads(path.read_text())
        data["pid"] = 2 ** 22 + 1234567
        path.write_text(json.dumps(data))
        self.assertFalse(self.status()["daemon"])

    def test_stop_marks_the_snapshot_as_no_daemon(self):
        self.hub.tick()
        self.hub.stop()
        self.assertFalse(self.status()["daemon"])

    def test_a_snapshot_for_other_repos_is_not_shown(self):
        self.hub.tick()
        other = sb.validate_config({"github_repos": ["x/y"]})
        self.assertEqual(sb.github_status(other, self.world.state)["watches"], [])

    def test_the_status_command_includes_github(self):
        self.write_config({"opencode": FAKE_OPENCODE, "herdr": FAKE_HERDR, "github_repos": [GH_REPO]})
        with captured() as (out, _):
            code = sb.main(["status", "--json"], runner=self.world.route, now=self.world.clock.now)
        report = json.loads(out.getvalue())
        self.assertEqual((code, report["github"]["repos"]), (0, [GH_REPO]))
        with captured() as (out, _):
            sb.main(["status"], runner=self.world.route, now=self.world.clock.now)
        self.assertIn("github", out.getvalue())


class TestGithubDaemon(Base):
    def setUp(self):
        super().setUp()
        self.world = World(self, agents=("platform",))
        self.write_config({"opencode": FAKE_OPENCODE, "herdr": FAKE_HERDR})

    def racing_calls(self, locked):
        """Two threads record() into a gate whose counter has ONE stale entry. A deque that makes both threads look at the stale head at the same moment
        (a barrier) forces the check-then-act interleaving a GIL alone does not: with the lock the second thread waits; without it both trim."""
        barrier = threading.Barrier(2)

        class Racy(collections.deque):
            def __getitem__(self, i):
                value = super().__getitem__(i)
                if i == 0 and value[0] < 500:   # the stale entry: both threads see it before either removes it
                    try:
                        barrier.wait(0.5)
                    except threading.BrokenBarrierError:
                        pass
                return value
        accounts = sb.GhAccounts({"gh": "gh", "call_timeout_seconds": 5}, lambda *a, **k: None, lambda: 1000.0, environ={})
        accounts.calls = Racy([(0.0, "default", "old", False)])
        if not locked:
            accounts.lock = contextlib.nullcontext()   # the mutant: the same gate with its lock removed
        errors = []

        def work():
            try:
                accounts.record("relay")
            except BaseException as err:
                errors.append(err)
        threads = [threading.Thread(target=work) for _ in range(2)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        return len(accounts.calls), errors

    def test_gh_accounts_counter_is_safe_for_two_threads(self):
        # PC-6/U10: the pass thread and the relay thread count through ONE GhAccounts: the check-then-trim of its counter is under its lock
        self.assertEqual(self.racing_calls(True), (2, []))
        self.assertNotEqual(self.racing_calls(False), (2, []))   # without the lock one thread's entry is trimmed away (or it raises): the test can fail

    def test_gh_accounts_records_once_inside_read_and_checks_any_pause(self):
        accounts = sb.GhAccounts({"gh": "gh", "call_timeout_seconds": 5}, lambda *a, **k: None, self.world.clock.now, environ={})
        done = subprocess.CompletedProcess([], 0, "{}", "")

        def inner(*a, **k):
            accounts.check_pause()
            accounts.record("relay")   # a call made by a caller that runs inside `read`: read counts it, not record
            return done
        accounts.read(inner, "repos/o/r/pulls/1", "o/r", 5)
        self.assertEqual(len(accounts.calls), 1)
        accounts.record("relay")
        self.assertEqual(len(accounts.calls), 2)
        accounts.paused["some-account"] = self.world.clock.now() + 600
        with self.assertRaises(sb.GhRateLimited):
            accounts.check_pause()

    def test_the_relay_engine_does_not_own_the_v2_link_file(self):
        daemon = sb.build_engine(self.world.route, self.world.clock.now, "daemon")[0]
        relay = sb.build_engine(self.world.route, self.world.clock.now, "daemon", owns_link=False)[0]
        self.assertIsNotNone(daemon.v2.state_dir)   # the daemon's own client writes v2-link.json
        self.assertIsNone(relay.v2.state_dir)   # the relay thread's does not: one writer, no flapping
        self.assertEqual(relay.actor, "daemon")   # its audit lines are still the daemon's

    def test_no_repo_means_a_hub_with_no_watches_that_opens_and_starts_nothing(self):
        # PR 15: the watched set is derived on every pass, so the hub always exists; with nothing to watch it idles
        engine, state, config = sb.build_engine(self.world.route, self.world.clock.now, "daemon")
        with mock.patch.object(sb.signal, "signal"):
            hub = sb.attach_github(engine, config, state, self.world.route, self.world.clock.now)
        self.assertIsNotNone(hub)
        self.assertEqual(hub.watches, {})
        with mock.patch.object(sb.GitHubHub, "open_listener") as opened:
            engine.run_pass()
        opened.assert_not_called()

    def test_with_repos_the_hub_is_a_fact_source_and_the_daemon_starts_it_only_inside_its_lock(self):
        self.write_config({"opencode": FAKE_OPENCODE, "herdr": FAKE_HERDR, "github_repos": [GH_REPO]})
        started = []
        with mock.patch.object(sb, "spawn_forwarder", side_effect=lambda *a: started.append(a)), \
                mock.patch.object(sb.signal, "signal"), mock.patch.object(sb.GitHubHub, "open_listener", return_value=1):
            with sb.single_instance(self.world.state):
                with captured():
                    code = sb.main(["run"], runner=self.world.route, now=self.world.clock.now)
            self.assertEqual((code, started), (1, []), "the lock is refused before anything starts")

    def test_the_daemon_runs_the_hub_alongside_the_passes_and_stops_it_at_the_end(self):
        self.write_config({"opencode": FAKE_OPENCODE, "herdr": FAKE_HERDR, "github_repos": [GH_REPO]})
        gh = FakeGitHub(self.world.clock)
        sleeps = []

        def sleep(sock, seconds):
            sleeps.append(seconds)
            if len(sleeps) == 2:
                raise KeyboardInterrupt

        runner = lambda argv, **kw: self.world.route(argv, **kw) if argv[0] != "gh" else gh.runner(argv)
        with mock.patch.object(sb, "spawn_forwarder", side_effect=gh.spawn), \
                mock.patch.object(sb.signal, "signal") as handler, \
                mock.patch.object(sb.GitHubHub, "open_listener", return_value=4711), \
                mock.patch.object(sb.GitHubHub, "_supervise"), mock.patch.object(sb.GitHubHub, "_thread"):
            code = sb.main(["run"], runner=runner, now=self.world.clock.now, wait=sleep)
        self.assertEqual((code, sleeps), (0, [5, 5]))
        self.assertEqual(handler.call_args[0][0], sb.signal.SIGTERM)
        self.assertTrue((self.world.state / sb.WATCH_FILE).exists())
        self.assertIsNone(json.loads((self.world.state / sb.WATCH_FILE).read_text())["pid"], "stopped")

    def test_run_once_never_starts_a_forwarder(self):
        self.write_config({"opencode": FAKE_OPENCODE, "herdr": FAKE_HERDR, "github_repos": [GH_REPO]})
        with mock.patch.object(sb, "spawn_forwarder") as spawn:
            code = sb.main(["run", "--once"], runner=self.world.route, now=self.world.clock.now)
        self.assertEqual(code, 0)
        spawn.assert_not_called()

    def test_the_engine_never_types_into_a_pane_for_github_either(self):
        self.assertEqual(herdr_typing_violations(switchboard_source()), [])
