"""Ask #8: a person's comment review and PR comments wake the lane that owns the PR; inline diff comments are read by catch-up; with ignore_unowned_github a PR no lane can own costs no per-PR read."""
import json
import subprocess

from support.core import Base
from support.loader import sb
from support.scenario_roles import GH_REPO
from test_cases_24 import GithubRig

AGENTS = {"platform": {"role": "orchestrator", "charter": 1},
          "coder": {"role": "coder", "issue": 12, "reports_to": "platform"}}


class PrCommentsBase(Base):
    config = {"sweep": False, "triage": False}

    def setUp(self):
        super().setUp()
        self.start(self.config)

    def start(self, config):
        self.rig = GithubRig(self, agents=AGENTS, config=config)
        self.gh, self.hub, self.world = self.rig.gh, self.rig.hub, self.rig.world
        self.world.clock.t += 7200
        self.gh.issue(1)
        self.gh.issue(12, parent=1)
        self.hub.tick()

    def pr(self, number, body="", ref="a-branch"):
        pull = self.gh.pull(number)
        pull["body"], pull["head"]["ref"] = body, ref
        return pull

    def inline(self, number, cid, body="please rename this", login="alice", signed=False):
        text = "%s\n%s" % (sb.fleet_mark("coder"), body) if signed else body
        stamp = self.gh.stamp()
        self.gh.__dict__.setdefault("inline", {}).setdefault(number, []).append(
            {"id": cid, "body": text, "path": "src/widget.py", "user": {"login": login, "type": "User"},
             "created_at": stamp, "updated_at": stamp})

    def catch_up(self):
        self.gh.api_calls.clear()
        items, errors = self.hub.catch_up_items(GH_REPO, self.world.clock.now())
        return items, errors, [c.split("?")[0] for c in self.gh.api_calls]

    def per_pr_reads(self, reads, number):
        return [r for r in reads if ("/pulls/%d/" % number) in r or ("/commits/sha%d/" % number) in r]


class TestHumanCommentActionable(PrCommentsBase):
    def test_a_persons_comment_review_and_pr_comment_are_both_actionable(self):   # S1
        pr = self.pr(40)
        review = sb._review_item(GH_REPO, {"id": 1, "state": "COMMENTED", "body": "looks odd", "user": {"login": "alice", "type": "User"}}, pr, 0)
        comment = sb._comment_item(GH_REPO, {"id": 2, "body": "please rename", "user": {"login": "alice", "type": "User"}},
                                   dict(pr, pull_request={"url": "x"}), 0)
        self.assertEqual([i.actionable for i in (review, comment)], [True, True])

    def test_a_bots_review_and_a_fleet_signed_comment_do_not_wake(self):   # U1
        pr = self.pr(40)
        bot = sb._review_item(GH_REPO, {"id": 1, "state": "COMMENTED", "body": "coverage 90%", "user": {"login": "cov[bot]", "type": "Bot"}}, pr, 0)
        signed = sb._comment_item(GH_REPO, {"id": 2, "body": "%s\nmine" % sb.fleet_mark("coder"), "user": {"login": "alice"}},
                                  dict(pr, pull_request={"url": "x"}), 0)
        self.assertFalse(bot.actionable)
        self.assertIsNone(signed)
        approved = sb._review_item(GH_REPO, {"id": 3, "state": "APPROVED", "body": "ok", "user": {"login": "alice", "type": "User"}}, pr, 0)
        self.assertFalse(approved.actionable)

    def test_a_comment_review_on_a_noticed_pr_reaches_the_noticing_lane(self):   # S2
        self.pr(40)
        sb.record_pr_notice(self.world.state, GH_REPO, 40, "coder", "ready", self.world.clock.now(), "platform")
        self.gh.send("pull_request_review", {"action": "submitted", "pull_request": self.gh.pulls[40], "review": {
            "id": 6001, "state": "commented", "body": "one question", "user": {"login": "alice", "type": "User"}}})
        self.assertEqual({f.key: f.recipient for f in self.hub.facts()}, {"github.review:6001": "coder"})


class TestInlineCommentsCatchUp(PrCommentsBase):
    def test_an_owned_pr_inline_comment_is_read_and_delivered(self):   # S3
        self.pr(40, body="Closes #12.")
        self.inline(40, 9001)
        items, errors, reads = self.catch_up()
        self.assertEqual(errors, [])
        self.assertTrue(any(r.endswith("pulls/40/comments") for r in reads))
        self.assertEqual([i.key for i in items if i.key.startswith("github.inline:")], ["github.inline:9001"])
        self.assertTrue(next(i for i in items if i.key == "github.inline:9001").actionable)

    def test_the_same_comment_twice_is_one_delivery_and_a_signed_one_none(self):   # S4
        self.pr(40, body="Closes #12.")
        self.inline(40, 9001)
        self.inline(40, 9002, signed=True)
        for _ in range(2):
            items, _, _ = self.catch_up()
            self.hub.enqueue(items)
        keys = [k for k in self.rig.keys() if k.startswith("github.inline:")]
        self.assertEqual(keys, ["github.inline:9001"])

    def test_a_bots_inline_comment_does_not_wake(self):
        self.pr(40, body="Closes #12.")
        self.inline(40, 9003, login="lint[bot]")
        items, _, _ = self.catch_up()
        self.assertFalse(next(i for i in items if i.key == "github.inline:9003").actionable)

    def test_failing_and_corrupt_secondary_reads_keep_the_other_items(self):   # U3
        self.pr(40, body="Closes #12.")
        real = self.gh.runner

        def runner(argv, **kw):
            path = argv[-1].split("?")[0]
            if path.endswith("/pulls/40/reviews"):
                return subprocess.CompletedProcess(argv, 1, "", "gh: HTTP 500")
            if path.endswith("/pulls/40/comments"):
                return subprocess.CompletedProcess(argv, 0, "<html>", "")
            return real(argv, **kw)

        self.hub.runner = runner
        items, errors = self.hub.catch_up_items(GH_REPO, self.world.clock.now())
        self.assertIn("github.pr:7040:open", [i.key for i in items])
        self.assertTrue(any("reviews" in e for e in errors))
        self.assertTrue(any("inline comments" in e for e in errors))


class TestUnownedPrReads(PrCommentsBase):
    config = {"sweep": False, "triage": False, "ignore_unowned_github": True}

    def many(self, unowned=(41, 42, 43)):
        self.pr(40, body="Closes #12.")
        for n in unowned:
            self.pr(n)
            self.inline(n, 9100 + n)
        self.inline(40, 9001)

    def test_only_the_owned_pr_costs_its_three_reads(self):   # S5, S6
        self.many(range(41, 70))
        items, errors, reads = self.catch_up()
        self.assertEqual(errors, [])
        self.assertEqual(len(self.per_pr_reads(reads, 40)), 3)
        for n in range(41, 70):
            self.assertEqual(self.per_pr_reads(reads, n), [])
        self.assertIn("github.inline:9001", [i.key for i in items])

    def test_a_noticed_pr_and_a_referencing_pr_stay_covered(self):
        self.many()
        sb.record_pr_notice(self.world.state, GH_REPO, 41, "coder", "ready", self.world.clock.now(), "platform")
        self.hub._notices = self.hub._load_notices()
        self.pr(44, body="for #12")
        _, _, reads = self.catch_up()
        self.assertEqual(len(self.per_pr_reads(reads, 41)), 3)
        self.assertEqual(len(self.per_pr_reads(reads, 44)), 3)
        self.assertEqual(self.per_pr_reads(reads, 42), [])

    def test_with_the_switch_off_every_updated_pr_is_read_as_before(self):   # U2
        self.start({"sweep": False, "triage": False})
        self.many()
        _, _, reads = self.catch_up()
        for n in (40, 41, 42, 43):
            self.assertEqual(len(self.per_pr_reads(reads, n)), 3)
