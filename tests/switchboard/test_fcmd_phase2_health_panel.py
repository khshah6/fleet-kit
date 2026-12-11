"""Static facts about the fleet-command-views health panel; runs cargo when it is installed."""
import shutil
import subprocess
import unittest
from pathlib import Path

fh_ROOT = Path(__file__).resolve().parents[2]
fh_CRATE = fh_ROOT / "crates" / "fleet-command-views"


class fh_TestFcmdPhase2HealthPanel(unittest.TestCase):
    def test_source_is_real(self):
        text = (fh_CRATE / "src" / "health.rs").read_text()
        self.assertNotIn("STUB", text)
        self.assertIn('pub const PANEL_ID: &str = "health";', text)
        self.assertIn("pub fn panel(l: &fleet_command_core::fleetliveness::State) -> crate::Panel", text)
        for bad in ("unwrap(", "expect(", "unsafe", "todo!", "SystemTime", "Instant", "std::fs", "std::net"):
            self.assertNotIn(bad, text)

    def test_rust_tests_present(self):
        text = (fh_CRATE / "tests" / "health_panel.rs").read_text()
        self.assertGreaterEqual(text.count("#[test]"), 6)

    def test_cargo_when_present(self):
        if not shutil.which("cargo"):
            self.skipTest("no cargo")
        r = subprocess.run(["cargo", "test", "--offline", "--manifest-path",
                            str(fh_CRATE / "Cargo.toml"), "--test", "health_panel"],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-2000:])
