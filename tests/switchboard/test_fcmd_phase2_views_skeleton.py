"""Static facts about the fleet-command-views skeleton; runs cargo when it is installed."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

fv2_ROOT = Path(__file__).resolve().parents[2]
fv2_CRATE = fv2_ROOT / "crates" / "fleet-command-views"
fv2_NAMES = ["overview", "board", "dispatch", "decisions", "health", "thread"]


class fv2_TestFcmdPhase2ViewsSkeleton(unittest.TestCase):
    def test_single_path_dependency(self):
        text = (fv2_CRATE / "Cargo.toml").read_text()
        deps = text.split("[dependencies]")[1]
        lines = [x.strip() for x in deps.splitlines() if x.strip()]
        self.assertEqual(lines, ['fleet-command-core = { path = "../fleet-command-core" }'])

    def test_lib_declares_modules_and_types(self):
        text = (fv2_CRATE / "src" / "lib.rs").read_text()
        self.assertIn("#![forbid(unsafe_code)]", text)
        self.assertEqual(re.findall(r"(?m)^pub mod (\w+);", text), fv2_NAMES)
        for t in ("pub enum Tone", "pub struct Line", "pub struct Panel", "pub const PANEL_IDS"):
            self.assertIn(t, text)

    def test_stubs_have_panel_id(self):
        for n in fv2_NAMES:
            text = (fv2_CRATE / "src" / (n + ".rs")).read_text()
            self.assertIn('pub const PANEL_ID: &str = "%s";' % n, text)

    def test_plan_exists(self):
        self.assertTrue((fv2_ROOT / "docs" / "plans" / "fleet-command-phase2-plan.md").is_file())

    def test_cargo_when_present(self):
        if not shutil.which("cargo"):
            self.skipTest("no cargo")
        r = subprocess.run(["cargo", "test", "--offline", "--manifest-path",
                            str(fv2_CRATE / "Cargo.toml")], capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-2000:])
