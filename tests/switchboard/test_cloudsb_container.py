"""The cloud switchboard container definition: non-root, health-checked, pinned, no secret, only fleetkit/ copied."""
import re
import unittest
from pathlib import Path

cbk_DIR = Path(__file__).resolve().parents[2] / "cloud" / "switchboard"


class CbkContainer(unittest.TestCase):
    def setUp(self):
        self.docker = (cbk_DIR / "Dockerfile").read_text()
        self.lines = [l.strip() for l in self.docker.splitlines() if l.strip() and not l.strip().startswith("#")]

    def test_non_root_user_is_set_last(self):
        users = [l for l in self.lines if l.startswith("USER ")]
        self.assertTrue(users)
        self.assertNotIn(users[-1].split()[1], ("root", "0"))

    def test_healthcheck_uses_python_not_curl(self):
        hc = [l for l in self.lines if l.startswith("HEALTHCHECK")]
        self.assertEqual(len(hc), 1)
        self.assertIn("/healthz", hc[0])
        self.assertNotIn("curl", self.docker.lower().replace("no curl", ""))

    def test_base_is_pinned_not_latest(self):
        froms = [l for l in self.lines if l.startswith("FROM ")]
        self.assertTrue(froms)
        for f in froms:
            self.assertRegex(f, r"FROM \S+:\d+\.\d+(-\S+)?(\s|$)")
        self.assertNotIn("latest", self.docker.lower())

    def test_no_secret_in_the_image(self):
        self.assertIsNone(re.search(r"TOKEN\w*\s*=\s*\S", self.docker, re.I))
        self.assertNotIn("password", self.docker.lower())

    def test_copies_only_the_package(self):
        copies = [l for l in self.lines if l.startswith(("COPY ", "ADD "))]
        self.assertTrue(copies)
        for c in copies:
            self.assertEqual(c.split()[1], "fleetkit/")

    def test_entrypoint_names_the_server_module(self):
        ep = [l for l in self.lines if l.startswith("ENTRYPOINT")]
        self.assertEqual(len(ep), 1)
        self.assertIn("fleetkit.switchboard.remote_server", ep[0])
        for part in ("EXPOSE 8080", "VOLUME /data", "ENV PYTHONUNBUFFERED=1"):
            self.assertIn(part, self.lines)

    def test_dockerignore_leaves_out_tests_docs_and_git(self):
        names = (cbk_DIR / ".dockerignore").read_text().split()
        for n in (".git", "tests", "docs", "bin/test-switchboard"):
            self.assertIn(n, names)

    def test_readme_names_the_variable_and_the_gate(self):
        text = (cbk_DIR / "README.md").read_text()
        self.assertLess(len(text.splitlines()), 40)
        self.assertIn("FLEET_SWITCHBOARD_TOKENS", text)
        self.assertRegex(text.lower(), r"owner-gated")
        self.assertIn("build", text.lower())

    def test_entrypoint_module_when_present_serves_main_and_healthz(self):
        ep = [l for l in self.lines if l.startswith("ENTRYPOINT")][0]
        mod = re.search(r"fleetkit(?:\.\w+)+", ep).group(0)
        src = cbk_DIR.parents[1].joinpath(*mod.split(".")).with_suffix(".py")
        if not src.is_file():
            self.skipTest("the server module is delivered by the server slice; checked once it exists")
        text = src.read_text()
        self.assertIn("def main(", text)
        self.assertIn("/healthz", text)
