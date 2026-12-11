"""Static checks for the GUI snapshot wiring (Rust is not compiled here)."""
import re
import unittest
from pathlib import Path

fgs_ROOT = Path(__file__).resolve().parents[2]
fgs_GUI = fgs_ROOT / "crates" / "fleet-command-gui"


def fgs_read(p):
    return Path(p).read_text()


class fgs_TestFcmdPhase2GuiSnapshot(unittest.TestCase):
    def test_only_main_mentions_gpui(self):
        for f in (fgs_GUI / "src").glob("*.rs"):
            if f.name != "main.rs":
                self.assertNotIn("gpui", fgs_read(f), f.name)

    def test_model_has_functions_and_no_unsafe_calls(self):
        m = fgs_read(fgs_GUI / "src" / "model.rs")
        self.assertIn("pub fn parse_args", m)
        self.assertIn("pub fn load_panels", m)
        for bad in ("unwrap(", "expect(", "unsafe"):
            self.assertNotIn(bad, m.replace("unwrap_or(", ""))

    def test_model_test_count(self):
        m = fgs_read(fgs_GUI / "src" / "model.rs")
        self.assertGreaterEqual(len(re.findall(r"#\[test\]", m)), 16)

    def test_main_marker_and_wiring(self):
        s = fgs_read(fgs_GUI / "src" / "main.rs")
        self.assertIn("UNVERIFIED-GPUI", s)
        self.assertIn("parse_args", s)
        self.assertIn("load_panels", s)
        self.assertIn("cannot read", s)
        # order: args, file read, load, shell, start panel, error shown, window
        marks = ["parse_args(", "read_to_string(", "load_panels(", "Shell::new(",
                 "select_id(", "shell.error = load_error", "Application::new()"]
        pos = [s.find(m) for m in marks]
        self.assertNotIn(-1, pos)
        self.assertEqual(pos, sorted(pos))
        self.assertRegex(s.replace("\n", " "), r"fn fail_usage.{0,80}exit\(2\)")
        self.assertIn("shell.error.as_ref()", s)
        self.assertIn('colour("alert")', s)

    def test_gui_crate_detached(self):
        self.assertIn("[workspace]", fgs_read(fgs_GUI / "Cargo.toml"))
        root = fgs_read(fgs_ROOT / "Cargo.toml")
        self.assertNotIn("fleet-command-gui", root)

    def test_docs_section(self):
        d = fgs_read(fgs_ROOT / "docs" / "plans" / "fleet-command-gui.md")
        self.assertIn("## Snapshot", d)
        self.assertLess(len(d.splitlines()), 60)


if __name__ == "__main__":
    unittest.main()
