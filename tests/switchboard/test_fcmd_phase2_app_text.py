"""Static facts about the Fleet Command text app; runs cargo when it is installed."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

fat_ROOT = Path(__file__).resolve().parents[2]
fat_CRATE = fat_ROOT / "crates" / "fleet-command-app"


def fat_deps(text):
    out = []
    on = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("["):
            on = s == "[dependencies]"
            continue
        if on and s:
            out.append(s)
    return out


class fat_TestFcmdPhase2AppText(unittest.TestCase):
    def test_two_path_dependencies_and_no_gpui(self):
        text = (fat_CRATE / "Cargo.toml").read_text()
        deps = fat_deps(text)
        self.assertEqual(len(deps), 2)
        for d in deps:
            self.assertIn("path =", d)
        self.assertNotIn("gpui", text)

    def test_workspace_lists_the_crate(self):
        self.assertIn('"crates/fleet-command-app"', (fat_ROOT / "Cargo.toml").read_text())

    def test_main_is_tiny(self):
        lines = (fat_CRATE / "src" / "main.rs").read_text().splitlines()
        self.assertLess(len(lines), 12)

    def test_lib_defines_the_contract(self):
        text = (fat_CRATE / "src" / "lib.rs").read_text()
        for t in ("pub struct Snapshot", "pub fn demo_snapshot", "pub fn panels",
                  "pub fn render_all", "pub fn run"):
            self.assertIn(t, text)

    def test_no_unwrap_or_expect_in_lib(self):
        text = (fat_CRATE / "src" / "lib.rs").read_text()
        text = re.split(r"#\[cfg\(test\)\]", text)[0]
        self.assertNotIn("unwrap(", text)
        self.assertNotIn("expect(", text)

    def test_cargo_when_present(self):
        if not shutil.which("cargo"):
            self.skipTest("no cargo")
        r = subprocess.run(["cargo", "test", "--offline", "-p", "fleet-command-app"],
                           cwd=str(fat_ROOT), capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-2000:])
