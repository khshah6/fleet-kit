"""Static facts about the integration of the eight Rust ports; runs cargo when it is installed."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

fi1_ROOT = Path(__file__).resolve().parents[2]
fi1_CRATE = fi1_ROOT / "crates" / "fleet-command-core"
fi1_VEC = fi1_ROOT / "fsm" / "FleetCommandFsm" / "vectors"
fi1_ELEVEN = ["canonicalviewmodel", "completedledger", "decisioncustody", "dispatchqueue", "fleetliveness",
              "initiativelifecycle", "initiativeprogress", "json", "registry", "scopedcosthread", "vectors"]
fi1_PORTS = [m for m in fi1_ELEVEN if m not in ("json", "registry", "vectors")]


def fi1_struct(module):
    text = (fi1_CRATE / "src" / (module + ".rs")).read_text()
    return re.search(r"pub struct (\w+Machine);", text).group(1)


class fi1_TestFcmdPhase1Integration(unittest.TestCase):
    def test_lib_declares_eleven_modules(self):
        text = (fi1_CRATE / "src" / "lib.rs").read_text()
        self.assertIn("#![forbid(unsafe_code)]", text)
        self.assertEqual(re.findall(r"(?m)^pub mod (\w+);", text), fi1_ELEVEN)

    def test_files_exist(self):
        for m in fi1_PORTS:
            self.assertTrue((fi1_CRATE / "src" / (m + ".rs")).is_file(), m)
            self.assertTrue((fi1_CRATE / "tests" / (m + "_vectors.rs")).is_file(), m)
        self.assertTrue((fi1_CRATE / "tests" / "all_machines.rs").is_file())

    def test_registry_names_and_counts(self):
        text = (fi1_CRATE / "src" / "registry.rs").read_text()
        self.assertIn("275", text)
        total = 0
        for m in fi1_PORTS:
            self.assertIn(fi1_struct(m), text)
            f = [q for q in fi1_VEC.glob("*.json") if q.stem.lower() == m][0]
            data = json.loads(f.read_text())
            n = len(data["vectors"])
            total += n
            self.assertRegex(text, r'"%s", Box::new\(%s\), %d\)' % (data["module"], fi1_struct(m), n))
        self.assertEqual(total, 275)

    def test_no_placeholders_or_unsafe(self):
        for p in list((fi1_CRATE / "src").glob("*.rs")) + list((fi1_CRATE / "tests").glob("*.rs")):
            text = p.read_text()
            for bad in ("unsafe ", "todo!", "unimplemented!"):
                if p.name == "lib.rs" and bad == "unsafe ":
                    continue
                self.assertNotIn(bad, text.replace("forbid(unsafe_code)", ""), p.name)

    def test_cargo_test(self):
        if not shutil.which("cargo"):
            self.skipTest("cargo not installed: the CI job runs it")
        r = subprocess.run(["cargo", "test", "--offline", "--manifest-path", str(fi1_CRATE / "Cargo.toml")],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-3000:])
