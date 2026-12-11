"""Static checks for the DecisionCustody kernel adapter (Lean is not compiled in this sandbox)."""
import json
import re
import unittest
from pathlib import Path

fka_decisioncustody_ROOT = Path(__file__).resolve().parents[2]
fka_decisioncustody_ADAPTER = "fsm/FleetKernel/Json/DecisionCustody.lean"
fka_decisioncustody_VEC = "fsm/FleetCommandFsm/vectors/DecisionCustody.json"


def fka_decisioncustody_read(p):
    return (fka_decisioncustody_ROOT / p).read_text()


def fka_decisioncustody_vectors():
    return json.loads(fka_decisioncustody_read(fka_decisioncustody_VEC))["vectors"]


def fka_decisioncustody_walk(x, out):
    if isinstance(x, dict):
        for k, v in x.items():
            out.add(k)
            fka_decisioncustody_walk(v, out)
    elif isinstance(x, list):
        for v in x:
            fka_decisioncustody_walk(v, out)


class fka_decisioncustody_TestAdapter(unittest.TestCase):
    def setUp(self):
        self.full = fka_decisioncustody_read(fka_decisioncustody_ADAPTER)
        code = re.sub(r"/-.*?-/", "", self.full, flags=re.S)
        self.code = re.sub(r"--[^\n]*", "", code)
        self.src = self.full

    def test_declares_entry_points(self):
        for n in ["def machine", "def decodeState", "def decodeAction", "def encodeState", "def encodeEffect"]:
            self.assertIn(n, self.src)

    def test_every_kind_and_key_is_mentioned(self):
        ak, ek, keys = set(), set(), set()
        for v in fka_decisioncustody_vectors():
            ak.add(v["action"]["kind"])
            for e in v["expected"]["effects"]:
                ek.add(e["kind"])
            fka_decisioncustody_walk(v["initial"], keys)
            fka_decisioncustody_walk(v["expected"]["state"], keys)
            fka_decisioncustody_walk(v["action"], keys)
        self.assertTrue(ak and ek and keys)
        for s in ak | ek | keys:
            self.assertIn(f'"{s}"', self.code)
        for k in ak:
            self.assertIn(f'kind == "{k}"', self.code)
            self.assertRegex(self.code, rf'kind == "{k}" then(?s:.*?)return \.{k} ')
        for k in ek:
            self.assertRegex(self.code, rf'\| \.{k} t => \("{k}", t\)')

    def test_every_enum_string_is_mentioned(self):
        tiers = set()
        for v in fka_decisioncustody_vectors():
            tiers.add(v["action"]["tier"])
            for o in v["initial"]["orders"] + v["expected"]["state"]["orders"]:
                tiers.add(o["tier"])
            for e in v["expected"]["effects"]:
                tiers.add(e["tier"])
        self.assertTrue(tiers)
        for t in tiers:
            self.assertIn(f'"{t}"', self.code)

    def test_no_sorry_unsafe_or_bare_partial(self):
        self.assertNotRegex(self.src, r"\bsorry\b|\bunsafe\b")
        lines = self.src.splitlines()
        for i, ln in enumerate(lines):
            if re.search(r"\bpartial def\b", ln):
                self.assertTrue(i > 0 and lines[i - 1].strip().startswith("--"), ln)

    def test_imports(self):
        imps = re.findall(r"^import (\S+)", self.src, re.M)
        self.assertEqual(sorted(imps), sorted(["Lean.Data.Json", "FleetCommandFsm.DecisionCustody",
                                               "FleetKernel.Machine"]))

    def test_vector_shapes_are_self_consistent(self):
        vs = fka_decisioncustody_vectors()
        self.assertTrue(vs)
        for v in vs:
            self.assertEqual(set(v["initial"]), set(v["expected"]["state"]))
            self.assertEqual(json.loads(json.dumps(v["expected"]["state"])), v["expected"]["state"])
            for e in v["expected"]["effects"]:
                self.assertIn("kind", e)

    def test_decoders_reject_unknown_and_missing_members(self):
        # Structural: each object decoder calls onlyKeys, members come from the strict `field`
        # reader (an error when absent), and only an explicit JSON null is an empty slot.
        for fn in ["decodeExc", "decodeOrder", "decodeState", "decodeAction"]:
            m = re.search(rf"def {fn}\b.*?(?=\n\ndef |\Z)", self.code, re.S)
            self.assertIsNotNone(m, fn)
            self.assertIn("onlyKeys j", m.group(0), fn)
        self.assertRegex(self.code, r'\| \.error _ => \.error s!"missing field')
        slot = re.search(r"def decodeSlot\b.*?(?=\n\ndef |\Z)", self.code, re.S).group(0)
        self.assertIn("Json.null => .ok none", slot)
        self.assertNotRegex(self.code, r"getObjValD|\.getD|getObjVal\?[^\n]*\| \.error _ => \.ok")

    def test_registered(self):
        reg = fka_decisioncustody_read("fsm/FleetKernel/Registry.lean")
        self.assertIn("DecisionCustody", reg)

    def test_module_name_matches_machine(self):
        mod = json.loads(fka_decisioncustody_read(fka_decisioncustody_VEC))["module"]
        lean = f"FleetCommandFsm.{mod}"
        self.assertIn(f"import {lean}\n", self.src)
        self.assertTrue((fka_decisioncustody_ROOT / "fsm" / (lean.replace(".", "/") + ".lean")).is_file())
        self.assertIn(f"namespace FleetKernel.Json.{mod}", self.src)
        self.assertIn(f"open {lean}", self.src)
        self.assertIn(f'name := "{mod}"', self.src)


if __name__ == "__main__":
    unittest.main()
