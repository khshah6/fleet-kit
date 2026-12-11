"""Static checks for the kernel registry (Lean is not compiled in this sandbox; never run)."""
import re
import unittest
from pathlib import Path

fkr_ROOT = Path(__file__).resolve().parents[2]


def fkr_read(p):
    return (fkr_ROOT / p).read_text()


def fkr_adapters():
    return sorted(p.stem for p in (fkr_ROOT / "fsm/FleetKernel/Json").glob("*.lean"))


def fkr_entries():
    body = fkr_read("fsm/FleetKernel/Registry.lean").split("def machines : List Machine := [", 1)[1].split("]", 1)[0]
    return re.findall(r"FleetKernel\.Json\.(\w+)\.machine", body)


def fkr_imports(p):
    return re.findall(r"^import FleetKernel\.Json\.(\w+)$", fkr_read(p), re.M)


class fkr_TestRegistry(unittest.TestCase):
    def test_entries_are_the_adapter_files(self):
        self.assertEqual(sorted(fkr_entries()), fkr_adapters())

    def test_no_duplicates(self):
        e = fkr_entries()
        self.assertEqual(len(e), len(set(e)))

    def test_alphabetical(self):
        e = fkr_entries()
        self.assertEqual(e, sorted(e))

    def test_imports_match_entries(self):
        self.assertEqual(sorted(fkr_imports("fsm/FleetKernel/Registry.lean")), sorted(fkr_entries()))

    def test_adapters_exist_and_nonempty(self):
        self.assertTrue(fkr_adapters())

    def test_machine_name_matches_adapter(self):
        for n in fkr_adapters():
            self.assertIn(f'name := "{n}"', fkr_read(f"fsm/FleetKernel/Json/{n}.lean"))

    def test_machine_is_a_lean_module(self):
        for n in fkr_entries():
            a = (fkr_ROOT / f"fsm/FleetCommandFsm/{n}.lean").exists()
            b = (fkr_ROOT / f"fsm/FleetKitFsm/{n}.lean").exists()
            self.assertTrue(a or b, n)

    def test_every_vector_file_has_a_machine(self):
        vecs = sorted(p.stem for d in ("FleetCommandFsm", "FleetKitFsm")
                      for p in (fkr_ROOT / "fsm" / d / "vectors").glob("*.json"))
        for v in vecs:
            self.assertIn(v, fkr_entries())

    def test_root_reaches_every_adapter_only_through_registry(self):
        self.assertEqual(fkr_imports("fsm/FleetKernel.lean"), [])
        self.assertEqual(sorted(fkr_imports("fsm/FleetKernel/Registry.lean")), fkr_adapters())

    def test_root_imports_registry_and_rpc(self):
        r = fkr_read("fsm/FleetKernel.lean")
        for m in ("Machine", "Registry", "Rpc"):
            self.assertIn(f"import FleetKernel.{m}\n", r)

    def test_plan_modules_not_imported(self):
        for p in ("fsm/FleetKernel.lean", "fsm/FleetKernel/Registry.lean"):
            self.assertNotIn("FleetKernel.Plan", fkr_read(p))

    def test_find_machine_unchanged(self):
        self.assertIn("machines.find? (fun m => m.name == name)", fkr_read("fsm/FleetKernel/Registry.lean"))
