"""Static facts about the Fleet Command snapshot JSON slice; runs cargo when installed."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

fsj_ROOT = Path(__file__).resolve().parents[2]
fsj_CRATE = fsj_ROOT / "crates" / "fleet-command-app"


class fsj_TestFcmdPhase2SnapshotJson(unittest.TestCase):
    def test_files_exist(self):
        for p in (fsj_CRATE / "src" / "snapshot_json.rs", fsj_CRATE / "tests" / "snapshot_json.rs",
                  fsj_ROOT / "docs" / "plans" / "fleet-command-snapshot-format.md"):
            self.assertTrue(p.is_file(), str(p))

    def test_lib_declares_module_and_functions(self):
        text = (fsj_CRATE / "src" / "lib.rs").read_text()
        for t in ("pub mod snapshot_json;", "pub fn run_with_snapshot"):
            self.assertIn(t, text)
        mod = (fsj_CRATE / "src" / "snapshot_json.rs").read_text()
        for t in ("pub fn snapshot_to_json", "pub fn snapshot_from_json"):
            self.assertIn(t, mod)

    def test_doc_points_at_the_key_list(self):
        text = (fsj_ROOT / "docs" / "plans" / "fleet-command-snapshot-format.md").read_text()
        self.assertIn("snapshot_json::KEYS", text)
        self.assertIn("pub const KEYS", (fsj_CRATE / "src" / "snapshot_json.rs").read_text())

    def test_enough_rust_tests(self):
        text = (fsj_CRATE / "tests" / "snapshot_json.rs").read_text()
        self.assertGreaterEqual(text.count("#[test]"), 8)

    def test_no_unwrap_or_expect_outside_tests(self):
        text = (fsj_CRATE / "src" / "snapshot_json.rs").read_text()
        text = re.split(r"#\[cfg\(test\)\]", text)[0]
        self.assertNotIn("unwrap(", text)
        self.assertNotIn("expect(", text)

    def test_cargo_when_present(self):
        if not shutil.which("cargo"):
            self.skipTest("no cargo")
        r = subprocess.run(["cargo", "test", "--offline", "-p", "fleet-command-app"],
                           cwd=str(fsj_ROOT), capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-2000:])
