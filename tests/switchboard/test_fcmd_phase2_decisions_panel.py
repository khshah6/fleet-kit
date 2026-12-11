"""Static facts about the Decisions view-model; runs cargo when it is installed."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

fdp_ROOT = Path(__file__).resolve().parents[2]
fdp_CRATE = fdp_ROOT / "crates" / "fleet-command-views"


class fdp_TestFcmdPhase2DecisionsPanel(unittest.TestCase):
    def test_stub_is_gone_and_id_kept(self):
        text = (fdp_CRATE / "src" / "decisions.rs").read_text()
        self.assertNotIn("STUB", text)
        self.assertIn('pub const PANEL_ID: &str = "decisions";', text)

    def test_signature_present(self):
        text = (fdp_CRATE / "src" / "decisions.rs").read_text()
        self.assertIn("pub fn panel(d: &fleet_command_core::decisioncustody::State) -> Panel", text)

    def test_no_forbidden_constructs(self):
        text = (fdp_CRATE / "src" / "decisions.rs").read_text()
        for bad in ("unwrap(", "expect(", "unsafe", "todo!", "SystemTime", "Instant", "std::fs", "std::net"):
            self.assertNotIn(bad, text)

    def test_enough_rust_tests(self):
        text = (fdp_CRATE / "tests" / "decisions_panel.rs").read_text()
        self.assertGreaterEqual(len(re.findall(r"#\[test\]", text)), 6)

    def test_cargo_when_present(self):
        if not shutil.which("cargo"):
            self.skipTest("no cargo")
        r = subprocess.run(["cargo", "test", "--offline", "--manifest-path",
                            str(fdp_CRATE / "Cargo.toml"), "--test", "decisions_panel"],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-2000:])
