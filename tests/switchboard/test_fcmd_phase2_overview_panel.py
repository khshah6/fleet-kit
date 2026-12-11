"""Static facts about the Overview view-model; runs cargo when it is installed."""
import shutil
import subprocess
import unittest
from pathlib import Path

fo_ROOT = Path(__file__).resolve().parents[2]
fo_CRATE = fo_ROOT / "crates" / "fleet-command-views"
fo_SIG = ("panel(life: &fleet_command_core::initiativelifecycle::State, "
          "progress: &fleet_command_core::initiativeprogress::State)")


class fo_TestFcmdPhase2OverviewPanel(unittest.TestCase):
    def test_stub_gone_and_id(self):
        text = (fo_CRATE / "src" / "overview.rs").read_text()
        self.assertNotIn("STUB", text)
        self.assertIn('pub const PANEL_ID: &str = "overview";', text)

    def test_signature(self):
        text = (fo_CRATE / "src" / "overview.rs").read_text()
        flat = " ".join(text.split()).replace("( ", "(").replace(", )", ")").replace(",)", ")")
        self.assertIn(fo_SIG, flat)

    def test_no_forbidden_tokens(self):
        text = (fo_CRATE / "src" / "overview.rs").read_text()
        for t in ("unwrap(", "expect(", "unsafe", "todo!", "SystemTime", "Instant",
                  "std::fs", "std::net"):
            self.assertNotIn(t, text)

    def test_enough_rust_tests(self):
        text = (fo_CRATE / "tests" / "overview_panel.rs").read_text()
        self.assertGreaterEqual(text.count("#[test]"), 6)

    def test_cargo_when_present(self):
        if not shutil.which("cargo"):
            self.skipTest("no cargo")
        r = subprocess.run(["cargo", "test", "--offline", "--manifest-path",
                            str(fo_CRATE / "Cargo.toml"), "--test", "overview_panel"],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-2000:])
