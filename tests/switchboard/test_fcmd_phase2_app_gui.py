"""Static facts about the GUI crate; runs cargo only when it can resolve offline."""
import shutil
import subprocess
import unittest
from pathlib import Path

fag_ROOT = Path(__file__).resolve().parents[2]
fag_CRATE = fag_ROOT / "crates" / "fleet-command-gui"


class fag_TestFcmdPhase2AppGui(unittest.TestCase):
    def test_manifest_detached_with_gpui(self):
        text = (fag_CRATE / "Cargo.toml").read_text()
        self.assertIn("\n[workspace]\n", text)
        self.assertIn("gpui =", text)

    def test_not_a_root_member(self):
        self.assertNotIn("fleet-command-gui", (fag_ROOT / "Cargo.toml").read_text())

    def test_only_main_mentions_gpui(self):
        for f in (fag_CRATE / "src").glob("*.rs"):
            if f.name != "main.rs":
                self.assertNotIn("gpui", f.read_text(), f.name)
        self.assertIn("gpui", (fag_CRATE / "src" / "main.rs").read_text())

    def test_model_is_clean(self):
        text = (fag_CRATE / "src" / "model.rs").read_text()
        for t in ("gpui", "unwrap(", "expect(", "unsafe"):
            self.assertNotIn(t, text)
        self.assertGreaterEqual(text.count("#[test]"), 8)

    def test_main_marks_unverified(self):
        self.assertIn("UNVERIFIED-GPUI", (fag_CRATE / "src" / "main.rs").read_text())

    def test_cargo_when_resolvable(self):
        if not shutil.which("cargo"):
            self.skipTest("no cargo")
        m = str(fag_CRATE / "Cargo.toml")
        r = subprocess.run(["cargo", "metadata", "--offline", "--manifest-path", m],
                           capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            self.skipTest("dependencies do not resolve offline")
        r = subprocess.run(["cargo", "test", "--offline", "--manifest-path", m],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-2000:])
