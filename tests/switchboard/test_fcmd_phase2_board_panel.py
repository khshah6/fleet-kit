"""Static facts about the Board view-model; runs cargo when it is installed."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

fbs_ROOT = Path(__file__).resolve().parents[2]
fbs_CRATE = fbs_ROOT / "crates" / "fleet-command-views"
fbs_SIG = "pub fn panel(s: &State) -> crate::Panel"


class fbs_TestFcmdPhase2BoardPanel(unittest.TestCase):
    def test_id_and_signature(self):
        text = (fbs_CRATE / "src" / "board.rs").read_text()
        self.assertIn('pub const PANEL_ID: &str = "board";', text)
        self.assertIn(fbs_SIG, text)

    def test_lib_declares_module_and_panel_ids_unchanged(self):
        text = (fbs_CRATE / "src" / "lib.rs").read_text()
        self.assertIn("pub mod board;", text)
        m = re.search(r"PANEL_IDS: \[&str; (\d+)\]", text)
        self.assertEqual(m.group(1), "5")
        self.assertNotIn("board::PANEL_ID", text)

    def test_no_forbidden_tokens(self):
        text = (fbs_CRATE / "src" / "board.rs").read_text()
        for t in ("unwrap(", "expect(", "unsafe", "todo!", "SystemTime", "Instant",
                  "std::fs", "std::net"):
            self.assertNotIn(t, text)

    def test_enough_rust_tests(self):
        text = (fbs_CRATE / "tests" / "board_panel.rs").read_text()
        self.assertGreaterEqual(text.count("#[test]"), 6)

    def test_cargo_when_present(self):
        if not shutil.which("cargo"):
            self.skipTest("no cargo")
        r = subprocess.run(["cargo", "test", "--offline", "--manifest-path",
                            str(fbs_CRATE / "Cargo.toml"), "--test", "board_panel"],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-2000:])
