"""Ask #28: with ignore_unowned_github, an unowned comment that @mentions a configured gh_users login wakes the Chief of Staff; every other unowned comment still drops."""
from support.core import Base
from support.loader import sb
from support.scenario_roles import GH_REPO
from test_cases_24 import GithubRig

AGENTS = {"chief": {"role": "chief-of-staff", "charter": 1},
          "coder": {"role": "coder", "issue": 12, "reports_to": "chief"}}
USER = {"login": "bob_eng", "type": "User"}


class TestUnownedMentionWake(Base):
    def setUp(self):
        super().setUp()
        self.rig = GithubRig(self, agents=AGENTS, config={"sweep": False, "triage": False, "ignore_unowned_github": True,
                                                          "gh_users": {GH_REPO: "alice_dev"}})
        self.gh, self.hub, self.world = self.rig.gh, self.rig.hub, self.rig.world
        self.hub.accounts.token_for = lambda account: "x"
        self.world.clock.t += 7200
        for number in (1, 12, 30):
            self.gh.issue(number)
        self.gh.issues[30]["user"]["login"] = "carol"
        self.hub.tick()

    def told(self):
        return {f.key: f.recipient for f in self.hub.facts()}

    def issue_comment(self, body, cid, login="bob_eng"):
        self.gh.comment(30, body, cid, login=login)
        return self.told().get("github.comment:%d" % cid)

    def test_a_mention_on_an_unowned_issue_wakes_the_chief_in_any_case_and_with_punctuation(self):
        for cid, body in enumerate(("hi @alice_dev", "HI @ALICE_DEV", "Hey @alice_dev.", "(@alice_dev), ok"), 100):
            self.assertEqual(self.issue_comment(body, cid), "chief", body)

    def test_a_mention_on_an_unowned_pr_conversation_comment_wakes_the_chief(self):
        self.gh.issue(31)["pull_request"] = {"url": "x"}
        self.gh.issues[31]["user"]["login"] = "carol"
        self.gh.comment(31, "@alice_dev please look", 200, login="bob_eng")
        self.assertEqual(self.told().get("github.comment:200"), "chief")

    def test_a_mention_in_an_unowned_review_or_inline_comment_wakes_the_chief(self):
        pr, now = self.gh.pull(40), self.world.clock.now()
        inline = sb._inline_comment_item(GH_REPO, {"id": 301, "body": "@alice_dev rename?", "path": "a.py", "user": USER}, pr, now)
        review = sb._review_item(GH_REPO, {"id": 302, "state": "approved", "body": "@alice_dev lgtm", "user": USER}, pr, now)
        plain = sb._inline_comment_item(GH_REPO, {"id": 303, "body": "rename?", "path": "a.py", "user": USER}, pr, now)
        self.hub.enqueue([inline, review, plain])
        got = self.told()
        self.assertEqual({k: got.get(k) for k in ("github.inline:301", "github.review:302")}, {"github.inline:301": "chief", "github.review:302": "chief"})
        self.assertNotIn("github.inline:303", got)

    def test_an_unrelated_unowned_comment_is_still_dropped(self):
        self.assertIsNone(self.issue_comment("nothing to see @someone_else", 400))

    def test_a_substring_or_an_email_does_not_match(self):
        for cid, body in enumerate(("@alice_dev2", "@alice_dev_bot", "@my_alice_dev", "a@alice_dev.com", "a.b@alice_dev.com"), 500):
            self.assertIsNone(self.issue_comment(body, cid), body)

    def test_a_fleet_login_or_a_signed_comment_does_not_wake(self):
        self.assertIsNone(self.issue_comment("note to @alice_dev", 600, login="alice_dev"))
        self.assertIsNone(self.issue_comment("%s\nnote to @alice_dev" % sb.fleet_mark("coder"), 601))
