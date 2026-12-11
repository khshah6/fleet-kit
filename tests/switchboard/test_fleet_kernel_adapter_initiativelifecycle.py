"""Static checks for the InitiativeLifecycle kernel adapter (Lean is not compiled in this sandbox)."""
import json
import re
import unittest
from pathlib import Path

fka_initiativelifecycle_ROOT = Path(__file__).resolve().parents[2]
fka_initiativelifecycle_ADAPTER = "fsm/FleetKernel/Json/InitiativeLifecycle.lean"


def fka_initiativelifecycle_read(p):
    return (fka_initiativelifecycle_ROOT / p).read_text()


def fka_initiativelifecycle_vectors():
    return json.loads(fka_initiativelifecycle_read("fsm/FleetCommandFsm/vectors/InitiativeLifecycle.json"))["vectors"]


def fka_initiativelifecycle_decode(state):
    """Independent shadow decoder written from the vectors."""
    keys = set(fka_initiativelifecycle_vectors()[0]["initial"])
    assert set(state) == keys, state
    assert state["status"] in fka_initiativelifecycle_collect()[3]
    for d in state["drafts"]:
        assert set(d) == {"id", "approved"} and isinstance(d["approved"], bool)
    for k in ("queue", "held", "workers", "ledger"):
        assert all(isinstance(n, int) for n in state[k])
    return (state["status"], state["rev"], state["note"], [(d["id"], d["approved"]) for d in state["drafts"]],
            state["queue"], state["held"], state["workers"], state["ledger"])


def fka_initiativelifecycle_encode(t):
    st, rev, note, ds, q, h, w, l = t
    return {"status": st, "rev": rev, "note": note, "drafts": [{"id": i, "approved": a} for i, a in ds],
            "queue": q, "held": h, "workers": w, "ledger": l}


def fka_initiativelifecycle_collect():
    ak, ek, sk, enums = set(), set(), set(), set()
    for v in fka_initiativelifecycle_vectors():
        ak.add(v["action"]["kind"])
        sk.update(v["initial"])
        for e in v["expected"]["effects"]:
            ek.add(e["kind"])
        enums.add(v["initial"]["status"])
        enums.add(v["expected"]["state"]["status"])
    return ak, ek, sk, enums


class fka_initiativelifecycle_TestAdapter(unittest.TestCase):
    def setUp(self):
        self.src = fka_initiativelifecycle_read(fka_initiativelifecycle_ADAPTER)

    def test_declares_entry_points(self):
        for n in ["def machine", "def decodeState", "def decodeAction", "def encodeState", "def encodeEffect"]:
            self.assertIn(n, self.src)

    def test_every_kind_and_key_mentioned(self):
        ak, ek, sk, _ = fka_initiativelifecycle_collect()
        self.assertTrue(ak and ek and sk)
        for w in ak | ek | sk:
            self.assertIn(f'"{w}"', self.src, w)

    def test_every_enum_string_mentioned(self):
        _, _, _, enums = fka_initiativelifecycle_collect()
        for w in enums:
            self.assertIn(f'"{w}"', self.src, w)

    def test_no_sorry_unsafe_or_bare_partial(self):
        self.assertNotRegex(self.src, r"(?m)^[^-\n]*\bsorry\b")
        self.assertNotIn("unsafe", self.src)
        lines = self.src.split("\n")
        for i, ln in enumerate(lines):
            if "partial def" in ln:
                self.assertTrue(i > 0 and lines[i - 1].lstrip().startswith("--"), ln)

    def test_imports(self):
        imps = re.findall(r"(?m)^import (\S+)", self.src)
        self.assertEqual(set(imps), {"Lean.Data.Json", "FleetCommandFsm.InitiativeLifecycle", "FleetKernel.Machine"})

    def test_shadow_decoder_round_trip(self):
        vs = fka_initiativelifecycle_vectors()
        self.assertTrue(vs)
        for v in vs:
            fka_initiativelifecycle_decode(v["initial"])
            self.assertIn("kind", v["action"])
            exp = v["expected"]["state"]
            self.assertEqual(fka_initiativelifecycle_encode(fka_initiativelifecycle_decode(exp)), exp)

    def test_registered(self):
        self.assertIn("InitiativeLifecycle", fka_initiativelifecycle_read("fsm/FleetKernel/Registry.lean"))

    def test_module_name_matches_machine(self):
        self.assertIn("namespace FleetKernel.Json.InitiativeLifecycle", self.src)
        self.assertIn("import FleetCommandFsm.InitiativeLifecycle", self.src)
        self.assertIn("open FleetCommandFsm.InitiativeLifecycle", self.src)
        self.assertIn('name := "InitiativeLifecycle"', self.src)
        mod = json.loads(fka_initiativelifecycle_read("fsm/FleetCommandFsm/vectors/InitiativeLifecycle.json"))["module"]
        self.assertIn("InitiativeLifecycle", mod)

    def test_encoder_pairs_each_constructor_with_its_own_tag(self):
        pairs = re.findall(r"(?m)^  \| \.(\w+)(?: n)? => (?:withN|bare) \"(\w+)\"", self.src)
        self.assertTrue(pairs)
        for ctor, tag in pairs:
            self.assertEqual(ctor, tag)
        _, ek, _, _ = fka_initiativelifecycle_collect()
        self.assertTrue(ek <= {t for _, t in pairs})

    def test_decoder_pairs_each_kind_with_its_own_constructor(self):
        pairs = re.findall(r'kind == "(\w+)" then(?: return)? \.(\w+)', self.src)
        pairs += re.findall(r'kind == "(\w+)" then\n(?:    onlyKeys[^\n]*\n)?    return \.(\w+)', self.src)
        self.assertTrue(pairs)
        for kind, ctor in pairs:
            self.assertEqual(kind, ctor)
        ak, _, _, _ = fka_initiativelifecycle_collect()
        self.assertTrue(ak <= {k for k, _ in pairs})
