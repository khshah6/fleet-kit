"""Static facts about crates/fleet-command-core, and a cargo run when cargo is installed."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

fc1s_ROOT = Path(__file__).resolve().parents[2]
fc1s_CRATE = fc1s_ROOT / "crates" / "fleet-command-core"
fc1s_MODULES = sorted(p.stem for p in (fc1s_ROOT / "fsm" / "FleetCommandFsm" / "vectors").glob("*.json"))


class fc1s_TestFcmdPhase1Skeleton(unittest.TestCase):
    def test_files_exist(self):
        for rel in ["Cargo.toml", "src/lib.rs", "src/json.rs", "src/vectors.rs", "tests/json_roundtrip.rs"]:
            self.assertTrue((fc1s_CRATE / rel).is_file(), rel)

    def test_cargo_manifest(self):
        text = (fc1s_CRATE / "Cargo.toml").read_text()
        self.assertIn('edition = "2021"', text)
        self.assertIn("publish = false", text)
        self.assertNotRegex(text, r"(?m)^\[(dev-|build-)?dependencies")

    def test_lib_declares_json_and_vectors(self):
        text = (fc1s_CRATE / "src" / "lib.rs").read_text()
        self.assertIn("#![forbid(unsafe_code)]", text)
        self.assertEqual(re.findall(r"(?m)^pub mod (\w+);", text), ["json", "vectors"])

    def test_no_placeholders(self):
        for p in (fc1s_CRATE / "src").glob("*.rs"):
            text = p.read_text()
            self.assertNotIn("todo!", text, p.name)
            self.assertNotIn("unimplemented!", text, p.name)

    def test_roundtrip_names_modules_and_total(self):
        text = (fc1s_CRATE / "tests" / "json_roundtrip.rs").read_text()
        self.assertEqual(len(fc1s_MODULES), 8)
        for m in fc1s_MODULES:
            self.assertRegex(text, r'\("%s", \d+\)' % m)
        self.assertRegex(text, r"assert_eq!\(total, 275\)")

    def test_cargo_test(self):
        if not shutil.which("cargo"):
            self.skipTest("cargo not installed: the CI job runs it")
        r = subprocess.run(["cargo", "test", "--offline", "--manifest-path",
                            str(fc1s_CRATE / "Cargo.toml")], capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-3000:])
