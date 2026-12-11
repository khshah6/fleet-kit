"""Static text checks of the toolchain and library pins. They prove the files agree with each other only:
Lake resolution and a Lean build are NOT checked here (no network or toolchain in the sandbox)."""
import re
import unittest
from pathlib import Path

fkt_ROOT = Path(__file__).resolve().parents[2]
fkt_LIBS = ["FleetKitFsm", "FleetCommandFsm", "FleetKernel"]
fkt_EXES = ["fsm-export", "fleet-kernel"]


def fkt_read(p):
    return (fkt_ROOT / p).read_text()


def fkt_sha():
    return re.search(r'rev = "([0-9a-f]{40})"', fkt_read("fsm/lakefile.toml")).group(1)


def fkt_tool():
    return fkt_read("fsm/lean-toolchain").strip()


def fkt_requires():
    return re.findall(r"\[\[require\]\](.*?)(?=\n\[\[|\Z)", fkt_read("fsm/lakefile.toml"), re.S)


class fkt_TestFleetKernelToolchainPins(unittest.TestCase):
    def test_toolchain_file(self):
        self.assertRegex(fkt_read("fsm/lean-toolchain"), r"\Aleanprover/lean4:v4\.36\.0\n\Z")

    def test_targets_kept(self):
        t = fkt_read("fsm/lakefile.toml")
        libs = re.findall(r'\[\[lean_lib\]\]\s*name = "([^"]+)"', t)
        exes = re.findall(r'\[\[lean_exe\]\]\s*name = "([^"]+)"', t)
        for n in fkt_LIBS:
            self.assertIn(n, libs)
        for n in fkt_EXES:
            self.assertIn(n, exes)

    def test_two_git_requires(self):
        r = fkt_requires()
        self.assertEqual(len([x for x in r if "git =" in x]), 2)
        self.assertEqual(len(r), 2)

    def test_revisions(self):
        for x in fkt_requires():
            m = re.search(r'rev = "([0-9a-f]{40})"', x)
            self.assertTrue(m)
            self.assertEqual(m.group(1), fkt_sha())

    def test_subdirs(self):
        got = {}
        for x in fkt_requires():
            got[re.search(r'name = "([^"]+)"', x).group(1)] = re.search(r'subDir = "([^"]+)"', x).group(1)
        self.assertEqual(got.get("vbm-jsonrpc"), "lib/vbm-jsonrpc")
        self.assertEqual(got.get("vbm-dispatcher"), "lib/vbm-dispatcher")

    def test_no_lower_requires(self):
        names = [re.search(r'name = "([^"]+)"', x).group(1) for x in fkt_requires()]
        for n in ["vbm-json", "vbm-work", "vbm-simd"]:
            self.assertNotIn(n, names)

    def test_no_manifest(self):
        self.assertFalse((fkt_ROOT / "fsm/lake-manifest.json").exists())

    def test_doc_names_commit_and_libs(self):
        d = fkt_read("docs/plans/fleet-kernel-toolchain.md")
        self.assertIn(fkt_sha(), d)
        for n in ["vbm-json", "vbm-jsonrpc", "vbm-work", "vbm-dispatcher"]:
            self.assertIn("`" + n + "`", d)

    def test_doc_toolchain_equals_file(self):
        d = fkt_read("docs/plans/fleet-kernel-toolchain.md")
        m = re.search(r"Toolchain pin: `([^`]+)`", d)
        self.assertEqual(m.group(1), fkt_tool())

    def test_no_old_toolchain_under_fsm(self):
        for p in (fkt_ROOT / "fsm").rglob("*"):
            if p.is_file() and ".lake" not in p.parts and p.suffix in (".lean", ".toml", ".md", "") :
                self.assertNotIn("v4.12", p.read_text(errors="ignore"), str(p))


if __name__ == "__main__":
    unittest.main()
