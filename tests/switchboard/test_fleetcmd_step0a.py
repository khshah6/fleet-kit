"""Tests of the Fleet Command skeleton: tier1.sh, mise.toml, the Lean library entry (temp trees only)."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

fc0_ROOT = Path(__file__).resolve().parents[2]


def fc0_run(args, env_extra=None, path=None):
    env = dict(os.environ)
    env.pop("FLEET_TIER1_ROOT", None)
    if path is not None:
        env["PATH"] = path
    env.update(env_extra or {})
    return subprocess.run(["bash", str(fc0_ROOT / "tier1.sh")] + args, capture_output=True, text=True, env=env, timeout=60)


def fc0_bare_path():
    """A PATH holding only the tools the script needs, and no lake or cargo."""
    d = tempfile.mkdtemp()
    for tool in ("bash", "dirname", "find", "xargs", "grep", "cat", "env"):
        src = subprocess.run(["bash", "-c", f"command -v {tool}"], capture_output=True, text=True).stdout.strip()
        if src:
            os.symlink(src, os.path.join(d, tool))
    return d


class fc0_TestSkeleton(unittest.TestCase):
    def test_script_parses(self):
        self.assertEqual(subprocess.run(["bash", "-n", str(fc0_ROOT / "tier1.sh")]).returncode, 0)

    def test_help(self):
        r = fc0_run(["--help"])
        self.assertEqual(r.returncode, 0)
        self.assertIn("--strict", r.stdout)

    def test_unknown_step_is_refused(self):
        self.assertNotEqual(fc0_run(["--only", "nope"]).returncode, 0)

    def test_lean_skips_without_lake_and_strict_fails(self):
        p = fc0_bare_path()
        self.addCleanup(shutil.rmtree, p, True)
        r = fc0_run(["--only", "lean"], path=p)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("SKIP lean", r.stdout)
        s = fc0_run(["--only", "lean", "--strict"], path=p)
        self.assertNotEqual(s.returncode, 0)
        self.assertIn("FAIL lean", s.stdout)

    def _tokens(self, text):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "fsm").mkdir()
            (Path(t) / "fsm" / "A.lean").write_text(text)
            return fc0_run(["--only", "forbidden-tokens"], env_extra={"FLEET_TIER1_ROOT": t})

    def test_forbidden_tokens_fail_and_pass(self):
        for bad in ("theorem t : True := sorry\n", "axiom a : Nat\n", "example := by admit\n", "by native_decide\n"):
            r = self._tokens(bad)
            self.assertNotEqual(r.returncode, 0, bad)
            self.assertIn("FAIL forbidden-tokens", r.stdout)
        r = self._tokens("def x : Nat := 1\n")
        self.assertEqual(r.returncode, 0)
        self.assertIn("PASS forbidden-tokens", r.stdout)

    def test_unreadable_lean_file_fails_closed(self):
        if os.geteuid() == 0:
            self.skipTest("root reads any file")
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "fsm" / "A.lean"
            f.parent.mkdir()
            f.write_text("def x := 1\n")
            f.chmod(0)
            r = fc0_run(["--only", "forbidden-tokens"], env_extra={"FLEET_TIER1_ROOT": t})
            f.chmod(0o600)
        self.assertNotEqual(r.returncode, 0)

    def test_mise_has_no_tools_table(self):
        text = (fc0_ROOT / "mise.toml").read_text()
        self.assertIsNone(re.search(r"^\s*\[tools[\].]", text, re.M))
        try:
            import tomllib
        except ImportError:
            self.assertIn("[tasks.tier1]", text)
            return
        data = tomllib.loads(text)
        self.assertNotIn("tools", data)
        self.assertIn("tier1.sh", data["tasks"]["tier1"]["run"])

    def test_lakefile_names_both_libs(self):
        text = (fc0_ROOT / "fsm" / "lakefile.toml").read_text()
        self.assertIn('name = "FleetKitFsm"', text)
        self.assertIn('name = "FleetCommandFsm"', text)

    def test_root_module_is_clean(self):
        text = (fc0_ROOT / "fsm" / "FleetCommandFsm.lean").read_text()
        self.assertIsNone(re.search(r"\b(sorry|admit|axiom)\b", text))


if __name__ == "__main__":
    unittest.main()
