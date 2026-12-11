"""Static facts about the Dispatch view; runs cargo when it is installed."""
import shutil
import subprocess
import unittest
from pathlib import Path

fd_ROOT = Path(__file__).resolve().parents[2]
fd_CRATE = fd_ROOT / "crates" / "fleet-command-views"
fd_SRC = fd_CRATE / "src" / "dispatch.rs"
fd_TESTS = fd_CRATE / "tests" / "dispatch_panel.rs"
fd_BANNED = ["unwrap(", "expect(", "unsafe", "todo!", "SystemTime", "Instant", "std::fs", "std::net"]


class fd_TestFcmdPhase2DispatchPanel(unittest.TestCase):
    def test_stub_is_gone_and_panel_id(self):
        text = fd_SRC.read_text()
        self.assertNotIn("STUB", text)
        self.assertIn('pub const PANEL_ID: &str = "dispatch";', text)

    def test_signature(self):
        self.assertIn("pub fn panel(q: &fleet_command_core::dispatchqueue::State) -> crate::Panel",
                      fd_SRC.read_text())

    def test_no_banned_words(self):
        text = fd_SRC.read_text()
        for b in fd_BANNED:
            self.assertNotIn(b, text)

    def test_enough_tests(self):
        self.assertGreaterEqual(fd_TESTS.read_text().count("#[test]"), 6)

    def test_cargo_when_present(self):
        if not shutil.which("cargo"):
            self.skipTest("no cargo")
        r = subprocess.run(["cargo", "test", "--offline", "--manifest-path",
                            str(fd_CRATE / "Cargo.toml"), "--test", "dispatch_panel"],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-2000:])
