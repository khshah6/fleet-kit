"""Static facts about the Thread view; runs cargo when it is installed."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ft_ROOT = Path(__file__).resolve().parents[2]
ft_CRATE = ft_ROOT / "crates" / "fleet-command-views"
ft_SIG = ("pub fn panel(t: &fleet_command_core::scopedcosthread::State, "
          "ledger: &fleet_command_core::completedledger::State) -> crate::Panel")


class ft_TestFcmdPhase2ThreadPanel(unittest.TestCase):
    def test_stub_gone_and_id(self):
        text = (ft_CRATE / "src" / "thread.rs").read_text()
        self.assertNotIn("STUB", text)
        self.assertIn('pub const PANEL_ID: &str = "thread";', text)
        self.assertIn(ft_SIG, text)

    def test_no_forbidden_constructs(self):
        text = (ft_CRATE / "src" / "thread.rs").read_text()
        for bad in ("unwrap(", "expect(", "unsafe", "todo!", "SystemTime", "Instant",
                    "std::fs", "std::net"):
            self.assertNotIn(bad, text)

    def test_enough_rust_tests(self):
        text = (ft_CRATE / "tests" / "thread_panel.rs").read_text()
        self.assertGreaterEqual(len(re.findall(r"#\[test\]", text)), 6)

    def test_cargo_when_present(self):
        if not shutil.which("cargo"):
            self.skipTest("no cargo")
        r = subprocess.run(["cargo", "test", "--offline", "--manifest-path",
                            str(ft_CRATE / "Cargo.toml"), "--test", "thread_panel"],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-2000:])
