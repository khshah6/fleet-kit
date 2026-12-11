"""Static checks for the ScopedCosThread kernel adapter (Lean is not compiled in this sandbox)."""
import json
import re
import unittest
from pathlib import Path

fka_scopedcosthread_ROOT = Path(__file__).resolve().parents[2]
fka_scopedcosthread_ADAPTER = "fsm/FleetKernel/Json/ScopedCosThread.lean"
fka_scopedcosthread_VEC = "fsm/FleetCommandFsm/vectors/ScopedCosThread.json"


def fka_scopedcosthread_read(p):
    return (fka_scopedcosthread_ROOT / p).read_text()


def fka_scopedcosthread_vectors():
    return json.loads(fka_scopedcosthread_read(fka_scopedcosthread_VEC))["vectors"]


def fka_scopedcosthread_walk(x, out):
    if isinstance(x, dict):
        for k, v in x.items():
            out.add(k)
            fka_scopedcosthread_walk(v, out)
    elif isinstance(x, list):
        for v in x:
            fka_scopedcosthread_walk(v, out)


def fka_scopedcosthread_dec_state(j):
    assert set(j) == {"drafts"}
    out = []
    for d in j["drafts"]:
        assert set(d) == {"entity", "id", "launched", "rev"}
        assert isinstance(d["launched"], bool)
        assert all(isinstance(d[k], int) for k in ("entity", "id", "rev"))
        out.append((d["id"], d["entity"], d["rev"], d["launched"]))
    return out


def fka_scopedcosthread_enc_state(s):
    return {"drafts": [{"entity": e, "id": i, "launched": l, "rev": r} for (i, e, r, l) in s]}


def fka_scopedcosthread_dec_action(a):
    shapes = {"openDraft": {"kind", "id", "entity"}, "editDraft": {"kind", "id"},
              "ownerApprove": {"kind", "id"}, "retarget": {"kind", "id", "entity"}}
    assert set(a) == shapes[a["kind"]]
    return a


class fka_scopedcosthread_TestAdapter(unittest.TestCase):
    def setUp(self):
        self.full = fka_scopedcosthread_read(fka_scopedcosthread_ADAPTER)
        code = re.sub(r"/-.*?-/", "", self.full, flags=re.S)
        self.code = re.sub(r"--[^\n]*", "", code)
        self.src = self.full

    def test_declares_entry_points(self):
        for n in ["def machine", "def decodeState", "def decodeAction", "def encodeState", "def encodeEffect"]:
            self.assertIn(n, self.src)

    def test_every_kind_and_key_is_mentioned(self):
        ak, ek, keys = set(), set(), set()
        for v in fka_scopedcosthread_vectors():
            ak.add(v["action"]["kind"])
            for e in v["expected"]["effects"]:
                ek.add(e["effect"])
            fka_scopedcosthread_walk(v["initial"], keys)
            fka_scopedcosthread_walk(v["expected"]["state"], keys)
            fka_scopedcosthread_walk(v["action"], keys)
            fka_scopedcosthread_walk(v["expected"]["effects"], keys)
        self.assertTrue(ak and ek and keys)
        for s in ak | ek | keys:
            self.assertIn(f'"{s}"', self.code)
        for k in ak:
            self.assertIn(f'kind == "{k}"', self.code)
        enc = re.search(r"def encodeEffect\b.*?(?=\n\ndef |\Z)", self.code, re.S).group(0)
        for k in ek:
            self.assertRegex(enc, rf'\| \.{k} [^\n]*\("effect", Json\.str "{k}"\)')

    def test_every_enum_string_is_mentioned(self):
        reasons = set()
        for v in fka_scopedcosthread_vectors():
            for e in v["expected"]["effects"]:
                if "reason" in e:
                    reasons.add(e["reason"])
        self.assertTrue(reasons)
        for t in reasons:
            self.assertIn(f'"{t}"', self.code)

    def test_no_sorry_unsafe_or_bare_partial(self):
        self.assertNotRegex(self.src, r"\bsorry\b|\bunsafe\b")
        lines = self.src.splitlines()
        for i, ln in enumerate(lines):
            if re.search(r"\bpartial def\b", ln):
                self.assertTrue(i > 0 and lines[i - 1].strip().startswith("--"), ln)

    def test_imports(self):
        imps = re.findall(r"^import (\S+)", self.src, re.M)
        self.assertEqual(sorted(imps), sorted(["Lean.Data.Json", "FleetCommandFsm.ScopedCosThread",
                                               "FleetKernel.Machine"]))

    def test_python_shadow_shapes_of_vectors_are_self_consistent(self):
        vs = fka_scopedcosthread_vectors()
        self.assertTrue(vs)
        for v in vs:
            fka_scopedcosthread_dec_state(v["initial"])
            fka_scopedcosthread_dec_action(v["action"])
            st = v["expected"]["state"]
            self.assertEqual(fka_scopedcosthread_enc_state(fka_scopedcosthread_dec_state(st)), st)

    def test_decoders_reject_unknown_members(self):
        for fn in ["decodeDraft", "decodeState", "decodeAction"]:
            m = re.search(rf"def {fn}\b.*?(?=\n\ndef |\Z)", self.code, re.S)
            self.assertIsNotNone(m, fn)
            self.assertIn("onlyKeys j", m.group(0), fn)
        self.assertRegex(self.code, r'\| \.error _ => \.error s!"missing field')
        self.assertIn("unknown action kind", self.code)
        # every action branch checks its own member set, taken from the vectors
        shapes = {}
        for v in fka_scopedcosthread_vectors():
            shapes.setdefault(v["action"]["kind"], set(v["action"]))
        for kind, keys in shapes.items():
            m = re.search(rf'kind == "{kind}" then\s*onlyKeys j \[([^\]]*)\]', self.code)
            self.assertIsNotNone(m, kind)
            self.assertEqual(set(re.findall(r'"(\w+)"', m.group(1))), keys, kind)

    def test_registered(self):
        reg = fka_scopedcosthread_read("fsm/FleetKernel/Registry.lean")
        self.assertIn("ScopedCosThread", reg)

    def test_module_name_matches_machine(self):
        mod = json.loads(fka_scopedcosthread_read(fka_scopedcosthread_VEC))["module"]
        lean = f"FleetCommandFsm.{mod}"
        self.assertIn(f"import {lean}\n", self.src)
        self.assertTrue((fka_scopedcosthread_ROOT / "fsm" / (lean.replace(".", "/") + ".lean")).is_file())
        self.assertIn(f"namespace FleetKernel.Json.{mod}", self.src)
        self.assertIn(f"open {lean}", self.src)
        self.assertIn(f'name := "{mod}"', self.src)


if __name__ == "__main__":
    unittest.main()
