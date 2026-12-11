"""Static checks for the fleet-kernel Lean skeleton (Lean is not compiled in this sandbox)."""
import json
import re
import subprocess
import unittest
from pathlib import Path

fks_ROOT = Path(__file__).resolve().parents[2]
fks_FILES = ["fsm/FleetKernel/Rpc.lean", "fsm/FleetKernel/Machine.lean", "fsm/FleetKernel/Registry.lean",
             "fsm/FleetKernel/Json/DispatchQueue.lean", "fsm/FleetKernel.lean", "fsm/FleetKernelMain.lean",
             "docs/plans/fleet-kernel.md"]


def fks_read(p):
    return (fks_ROOT / p).read_text()


def fks_decoder_keys():
    d = json.loads(fks_read("fsm/FleetCommandFsm/vectors/DispatchQueue.json"))
    ks = set()
    for v in d["vectors"]:
        ks.update(v["action"].keys())
        ks.update(v["initial"].keys())
        for it in v["initial"]["queue"]:
            ks.update(it.keys())
    return ks


def fks_keys():
    d = json.loads(fks_read("fsm/FleetCommandFsm/vectors/DispatchQueue.json"))
    ks = set()

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                ks.add(k)
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    for v in d["vectors"]:
        walk(v["initial"])
        walk(v["action"])
        walk(v["expected"]["state"])
        walk(v["expected"]["effects"])
    return ks


class fks_TestFleetKernelSkeleton(unittest.TestCase):
    def test_files_exist(self):
        for f in fks_FILES:
            self.assertTrue((fks_ROOT / f).is_file(), f)

    def test_lakefile(self):
        t = fks_read("fsm/lakefile.toml")
        for n in ["FleetKitFsm", "FleetCommandFsm", "fsm-export"]:
            self.assertIn(f'"{n}"', t)
        self.assertEqual(len(re.findall(r'name = "FleetKernel"', t)), 1)
        self.assertEqual(len(re.findall(r'name = "fleet-kernel"', t)), 1)
        self.assertIn('root = "FleetKernelMain"', t)
        dt = [ln for ln in t.splitlines() if ln.startswith("defaultTargets")]
        self.assertEqual(len(dt), 1)
        self.assertNotIn("FleetKernel", dt[0])
        self.assertEqual(len(re.findall(r"\[\[lean_lib\]\]", t)), 3)
        self.assertEqual(len(re.findall(r"\[\[lean_exe\]\]", t)), 2)

    def test_rpc_and_main(self):
        r = fks_read("fsm/FleetKernel/Rpc.lean")
        for m in ["kernel.hello", "kernel.step", "kernel.replay", "kernel.shutdown",
                  "-32700", "-32600", "-32601", "-32602"]:
            self.assertIn(m, r)
        body = r.split('method == "kernel.step"')[1].split('method == "kernel.replay"')[0]
        self.assertIn("-32602", body)
        mn = fks_read("fsm/FleetKernelMain.lean")
        self.assertIn("--version", mn)
        self.assertIn("--replay", mn)

    def test_adapter_has_every_vector_key(self):
        a = fks_read("fsm/FleetKernel/Json/DispatchQueue.lean")
        a = re.sub(r"/-.*?-/", "", a, flags=re.S)
        a = re.sub(r"--[^\n]*", "", a)
        for k in fks_decoder_keys():
            self.assertRegex(a, r'onlyKeys j \[[^\]]*"%s"' % k)
        for k in fks_keys():
            self.assertRegex(a, r'(?:onlyKeys|field|natField|strField)[^\n]*"%s"|\("%s",' % (k, k))

    def test_hygiene(self):
        for f in [x for x in fks_FILES if x.endswith(".lean")]:
            lines = fks_read(f).splitlines()
            for i, ln in enumerate(lines):
                self.assertNotRegex(ln, r"\b(sorry|admit|unsafe)\b", f)
                if re.search(r"\bpartial def\b", ln):
                    self.assertIn("partial:", lines[i - 1] if i else "", f)

    def test_doc(self):
        d = fks_read("docs/plans/fleet-kernel.md")
        self.assertIn("DEL-GATE POLICY", d)
        self.assertLess(len(d.splitlines()), 100)

    def test_public_names(self):
        p = subprocess.run(["python3", str(fks_ROOT / "bin/check-public-names")], cwd=fks_ROOT)
        self.assertEqual(p.returncode, 0)


if __name__ == "__main__":
    unittest.main()
