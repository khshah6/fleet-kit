"""#5: per-worktree cache isolation at launch, Bazel build output, a bounded `bazel clean --expunge` before a reclaim, isolated cache teardown, and
the linked worktrees inside an agent's scratch directory.

build() gives the tests the fixtures of bin/test-switchboard (HOST is that module, set by its loader line). Bazel is a small script on a private PATH
(it records its arguments and XDG_CACHE_HOME); every worktree is a temporary repository. Nothing here pins an exact set or size.
"""
import os
import stat
import subprocess
import time
from pathlib import Path
from unittest import mock

from support.loader import captured, sb

HOST = None   # set by bin/test-switchboard
AGENT = "acme-agent"
FAKE = """#!/bin/sh
echo "$*|$XDG_CACHE_HOME|$PWD" >> "$FAKE_BAZEL_LOG"
case "$FAKE_BAZEL_MODE" in
  hang) exec sleep 30 ;;
  fail) echo "boom" >&2; exit 3 ;;
esac
exit 0
"""


def build():
    host = HOST

    class TestBazelReclaim(host.TestLaunch):
        """The inherited tests are switched off below: only the tests of this file run."""

        def rig(self, bazel=None, mode="ok"):
            self.write_config({"opencode": host.FAKE_OPENCODE, "herdr": host.FAKE_HERDR})
            self.make_repo()
            self.engine = self.world.new_engine("cli")
            self.engine.state_dir = self.world.state
            self.log = Path(self.home) / "bazel.log"
            patcher = mock.patch.dict(os.environ, {"FAKE_BAZEL_LOG": str(self.log), "FAKE_BAZEL_MODE": mode})
            patcher.start()
            self.addCleanup(patcher.stop)
            if bazel:
                fake = Path(self.home) / "fakebin"
                fake.mkdir(exist_ok=True)
                (fake / "bazel").write_text(FAKE)
                (fake / "bazel").chmod(0o755)
                os.environ["PATH"] = "%s%s%s" % (fake, os.pathsep, os.environ["PATH"])

        def calls(self):
            return self.log.read_text().splitlines() if self.log.exists() else []

        def wt(self, name, marker=True, **kinds):
            path = self.add_worktree(name, **kinds)
            if marker:
                (path / "MODULE.bazel").write_text("module(name='widget-service')\n")
                (path / ".gitignore").write_text("bazel-*\n.bazel\n.env\n")
                self.git(path, "add", ".")
                self.git(path, "commit", "-qm", "bazel")
                self.git(path, "push", "-q", "origin", name)
            return path

        def reclaim(self, path):
            return sb.reclaim_worktree(self.engine, subprocess.run, str(path), {"agent": AGENT}, True)

        def cache(self, path, fill=True):
            root = sb.agent_cache_env(self.engine, AGENT, str(path))
            self.assertTrue(root, msg="a linked worktree gets a cache root")
            root = Path(root["FLEET_AGENT_CACHE"])
            if fill:
                (root / "install").mkdir()
                (root / "install" / "f").write_text("x\n")
            return root

        def test_s1_each_launched_worktree_gets_its_own_cache_root_under_its_agent_scratch_area(self):
            self.rig()
            a, b = self.wt("w-a", marker=False), self.wt("w-b", marker=False)
            ea, eb = sb.agent_cache_env(self.engine, AGENT, str(a)), sb.agent_cache_env(self.engine, AGENT, str(b))
            self.assertNotEqual(ea["FLEET_AGENT_CACHE"], eb["FLEET_AGENT_CACHE"])
            scratch = str(Path(self.world.state) / "scratch" / AGENT)
            for env in (ea, eb):
                self.assertTrue(env["FLEET_AGENT_CACHE"].startswith(scratch + os.sep), msg=env)
                self.assertEqual(env["XDG_CACHE_HOME"], env["FLEET_AGENT_CACHE"])
                self.assertTrue(os.path.isdir(env["FLEET_AGENT_CACHE"]))
            self.assertEqual(sb.agent_cache_env(self.engine, AGENT, str(a)), ea, msg="the root is derived, so a resume finds the same one")
            self.assertEqual(sb.agent_cache_env(self.engine, AGENT, str(self.repo_main)), {}, msg="a main checkout is not isolated")

        def test_s2_bazel_output_is_build_output_only(self):
            self.rig()
            path = self.wt("w-out")
            outside = Path(self.home) / "outside"
            outside.mkdir()
            for name in (".bazel", "bazel-bin", "bazel-out", "bazel-testlogs"):
                (path / name).mkdir() if name == ".bazel" else os.symlink(str(outside), str(path / name))
            os.symlink(str(outside), str(path / "bazel-widget"))
            facts = sb.worktree_facts(subprocess.run, str(path))
            self.assertEqual(facts["ignored"], [])
            self.assertEqual(facts["dirty"], [])

        def test_u1_a_non_bazel_ignored_file_still_keeps_the_worktree(self):
            self.rig(bazel=True)
            path = self.wt("w-env")
            (path / ".env").write_text("SECRET=1\n")
            status, line = self.reclaim(path)
            self.assertEqual(status, "kept")
            self.assertIn(".env", line)
            self.assertTrue(path.exists())
            self.assertEqual(self.calls(), [], msg="nothing is run for a worktree that is kept")

        def test_s3_a_bazel_symlink_pointing_outside_is_never_followed(self):
            self.rig(bazel=True)
            outside = Path(self.home) / "outside"
            outside.mkdir()
            (outside / "precious.txt").write_text("mine\n")
            ignored, untracked = self.wt("w-ign"), self.wt("w-unt", marker=False)
            os.symlink(str(outside), str(ignored / "bazel-out"))
            os.symlink(str(outside), str(untracked / "bazel-out"))
            for path in (ignored, untracked):
                status, line = self.reclaim(path)
                self.assertEqual(status, "removed", msg=line)
                self.assertFalse(path.exists())
            self.assertEqual([p.name for p in outside.iterdir()], ["precious.txt"])

        def test_s4_expunge_runs_once_before_the_removal_in_the_isolated_root(self):
            self.rig(bazel=True)
            path = self.wt("w-bz")
            root = self.cache(path)
            seen = {}
            real = sb._git

            def watching(runner, where, *args):
                if args[:2] == ("worktree", "remove"):
                    seen["before"] = list(self.calls())
                return real(runner, where, *args)
            with mock.patch.dict(sb.reclaim_worktree.__globals__, {"_git": watching}):
                status, line = self.reclaim(path)
            self.assertEqual(status, "removed", msg=line)
            self.assertEqual(len(seen["before"]), 1, msg="one bazel call, made before git removed the worktree")
            self.assertIn("clean --expunge", seen["before"][0])
            self.assertIn(str(root), seen["before"][0])
            self.assertEqual(len(self.calls()), 1)

        def test_s5_only_the_reclaimed_worktrees_cache_root_is_removed(self):
            self.rig(bazel=True)
            first, second = self.wt("w-one"), self.wt("w-two")
            r1, r2 = self.cache(first), self.cache(second)
            status, line = self.reclaim(first)
            self.assertEqual(status, "removed", msg=line)
            self.assertFalse(r1.exists())
            self.assertTrue((r2 / "install" / "f").exists())
            self.assertTrue(r2.parent.exists(), msg="the shared parent stays")

        def test_s5b_a_read_only_cache_tree_is_removed(self):
            self.rig(bazel=True)
            path = self.wt("w-ro")
            root = self.cache(path)
            (root / "install" / "f").chmod(0o400)
            (root / "install").chmod(0o500)
            status, line = self.reclaim(path)
            self.assertEqual(status, "removed", msg=line)
            self.assertFalse(root.exists())

        def kept_by_bazel(self, mode):
            self.rig(bazel=True, mode=mode)
            path = self.wt("w-%s" % mode)
            root = self.cache(path)
            started = time.time()
            with mock.patch.dict(sb.reclaim_worktree.__globals__, {"BAZEL_SECONDS": 1}):
                status, line = self.reclaim(path)
            self.assertLess(time.time() - started, 15)
            self.assertEqual(status, "kept", msg=line)
            self.assertIn("bazel", line)
            self.assertTrue(path.exists() and root.exists())

        def test_s6_a_hanging_bazel_is_cut_at_its_timeout_and_keeps_the_worktree_and_the_cache(self):
            self.kept_by_bazel("hang")

        def test_s6_a_failing_bazel_keeps_the_worktree_and_the_cache(self):
            self.kept_by_bazel("fail")

        def test_s7_scratch_worktrees_are_reclaimed_only_when_clean_and_pushed(self):
            self.rig()
            base = Path(os.path.realpath(self.world.state)) / "scratch" / AGENT
            base.mkdir(parents=True)

            def scratch(name, push=True, dirty=False, unpushed=False):
                path = base / name
                self.git(self.repo_main, "worktree", "add", "-q", "-b", name, str(path))
                if push:
                    self.git(path, "push", "-q", "origin", name)
                if unpushed:
                    (path / "n.txt").write_text("x\n")
                    self.git(path, "add", ".")
                    self.git(path, "commit", "-qm", "local")
                if dirty:
                    (path / "d.txt").write_text("x\n")
                return path
            ok1, ok2 = scratch("s-ok1"), scratch("s-ok2")
            dirty, unpushed = scratch("s-dirty", dirty=True), scratch("s-unpushed", push=False, unpushed=True)
            lines = sb.reclaim_for_agent(self.engine, subprocess.run, AGENT)
            self.assertFalse(ok1.exists() or ok2.exists(), msg=lines)
            self.assertTrue(dirty.exists() and unpushed.exists(), msg=lines)
            self.assertFalse([l for l in lines if "--force" in l])
            self.assertEqual(sb.reclaim_for_agent(self.engine, subprocess.run, AGENT, apply=False) and len(sb.scratch_worktrees(self.engine, AGENT)), 2)

        def test_s8_no_marker_or_no_bazel_means_no_call_and_the_cache_root_is_still_removed(self):
            self.rig(bazel=True)
            plain = self.wt("w-plain", marker=False)
            rp = self.cache(plain)
            self.assertEqual(self.reclaim(plain)[0], "removed")
            self.assertEqual(self.calls(), [])
            self.assertFalse(rp.exists())
            marked = self.wt("w-nobazel")
            rm = self.cache(marked)
            with mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}):
                status, line = self.reclaim(marked)
            self.assertEqual(status, "removed", msg=line)
            self.assertEqual(self.calls(), [])
            self.assertFalse(rm.exists())

        def test_s11_and_u2_a_missing_cache_root_is_not_an_error_and_a_neighbour_is_untouched(self):
            self.rig(bazel=True)
            neighbour = self.wt("w-neighbour")
            rn = self.cache(neighbour)
            path = self.wt("w-none")
            status, line = self.reclaim(path)
            self.assertEqual(status, "removed", msg=line)
            self.assertIn("no isolated cache root", line)
            self.assertTrue((rn / "install" / "f").exists())

        def test_u2_an_unusable_cache_area_leaves_the_prior_environment_and_says_why(self):
            self.rig()
            path = self.wt("w-u2", marker=False)
            scratch = Path(self.world.state) / "scratch"
            scratch.mkdir(parents=True, exist_ok=True)
            (scratch / AGENT).write_text("not a directory\n")
            with captured() as (out, err):
                env = sb.agent_cache_env(self.engine, AGENT, str(path))
            self.assertEqual(env, {})
            self.assertIn("no isolated cache root", err.getvalue())

    for name in dir(host.TestLaunch):
        if name.startswith("test") and name not in vars(TestBazelReclaim):
            setattr(TestBazelReclaim, name, None)
    return TestBazelReclaim
