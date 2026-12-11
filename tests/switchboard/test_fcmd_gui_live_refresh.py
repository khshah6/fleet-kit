"""Static checks for GUI live refresh (Rust is not compiled here)."""
import re
import unittest
from pathlib import Path

fgl_ROOT = Path(__file__).resolve().parents[2]
fgl_GUI = fgl_ROOT / "crates" / "fleet-command-gui"


def fgl_read(p):
    return Path(p).read_text()


def fgl_non_test(text):
    return text.split("#[cfg(test)]")[0]


class fgl_TestFcmdGuiLiveRefresh(unittest.TestCase):
    def test_only_main_mentions_gpui(self):
        for f in (fgl_GUI / "src").glob("*.rs"):
            if f.name != "main.rs":
                self.assertNotIn("gpui", fgl_read(f), f.name)

    def test_model_has_new_api_and_keys(self):
        m = fgl_read(fgl_GUI / "src" / "model.rs")
        for n in ("refresh_due", "apply_reload", "cursor_down", "cursor_up", "selected_line", "help_lines"):
            self.assertIn("fn " + n, m)
        for k in ('"r"', '"down"', '"j"', '"up"', '"k"', '"?"'):
            self.assertIn(k, m)

    def test_model_has_no_unsafe_calls_outside_tests(self):
        m = fgl_non_test(fgl_read(fgl_GUI / "src" / "model.rs"))
        for bad in ("unwrap(", "expect(", "unsafe", "todo!"):
            self.assertNotIn(bad, m)

    def test_model_test_count(self):
        m = fgl_read(fgl_GUI / "src" / "model.rs")
        self.assertGreaterEqual(len(re.findall(r"#\[test\]", m)), 30)

    def test_main_is_read_only(self):
        m = fgl_read(fgl_GUI / "src" / "main.rs")
        for bad in ("std::process::Command", "std::net", "TcpStream"):
            self.assertNotIn(bad, m)

    def test_doc_section(self):
        d = fgl_read(fgl_ROOT / "docs" / "plans" / "fleet-command-gui.md")
        self.assertIn("## Live refresh and navigation", d)
        self.assertIn("Mutating actions are out of scope", d)
        self.assertLess(len(d.splitlines()), 90)

    def test_gui_crate_detached(self):
        root = fgl_read(fgl_ROOT / "Cargo.toml")
        members = root.split("members", 1)[-1].split("]", 1)[0]
        self.assertNotIn("fleet-command-gui", members)
