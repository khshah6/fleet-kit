"""Static checks for the InitiativeProgress kernel adapter (Lean is not compiled in this sandbox)."""
import json
import re
import unittest
from pathlib import Path

fka_initiativeprogress_ROOT = Path(__file__).resolve().parents[2]
fka_initiativeprogress_ADAPTER = "fsm/FleetKernel/Json/InitiativeProgress.lean"


def fka_initiativeprogress_read(p):
    return (fka_initiativeprogress_ROOT / p).read_text()


def fka_initiativeprogress_vectors():
    return json.loads(fka_initiativeprogress_read("fsm/FleetCommandFsm/vectors/InitiativeProgress.json"))["vectors"]


def fka_initiativeprogress_decode(state):
    """Independent shadow decoder written from the vectors."""
    keys = set(fka_initiativeprogress_vectors()[0]["initial"])
    assert set(state) == keys, state
    assert isinstance(state["blocked"], bool)
    assert all(isinstance(state[k], int) and not isinstance(state[k], bool) for k in ("filled", "verified"))
    return (state["filled"], state["verified"], state["blocked"])


def fka_initiativeprogress_encode(t):
    f, v, b = t
    return {"blocked": b, "filled": f, "verified": v}


def fka_initiativeprogress_collect():
    ak, ek, sk = set(), set(), set()
    for v in fka_initiativeprogress_vectors():
        ak.add(v["action"]["kind"])
        sk.update(v["initial"])
        for e in v["expected"]["effects"]:
            ek.add(e["kind"])
    return ak, ek, sk


class fka_initiativeprogress_TestAdapter(unittest.TestCase):
    def setUp(self):
        self.src = fka_initiativeprogress_read(fka_initiativeprogress_ADAPTER)

    def test_declares_entry_points(self):
        for n in ["def machine", "def decodeState", "def decodeAction", "def encodeState", "def encodeEffect"]:
            self.assertIn(n, self.src)

    def test_every_kind_and_key_mentioned(self):
        ak, ek, sk = fka_initiativeprogress_collect()
        self.assertTrue(ak and ek and sk)
        for w in ak | ek | sk:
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
        self.assertEqual(set(imps), {"Lean.Data.Json", "FleetCommandFsm.InitiativeProgress", "FleetKernel.Machine"})

    def test_shadow_decoder_round_trip(self):
        vs = fka_initiativeprogress_vectors()
        self.assertTrue(vs)
        for v in vs:
            fka_initiativeprogress_decode(v["initial"])
            self.assertIn("kind", v["action"])
            exp = v["expected"]["state"]
            # the Lean decoder must accept exactly the members the shadow knows
            only = re.search(r"onlyKeys j \[([^\]]*)\]", self.src).group(1)
            self.assertEqual(set(re.findall(r'"(\w+)"', only)), set(exp))
            self.assertEqual(fka_initiativeprogress_encode(fka_initiativeprogress_decode(exp)), exp)

    def test_registered(self):
        self.assertIn("InitiativeProgress", fka_initiativeprogress_read("fsm/FleetKernel/Registry.lean"))

    def test_module_name_matches_machine(self):
        self.assertIn("namespace FleetKernel.Json.InitiativeProgress", self.src)
        self.assertIn("import FleetCommandFsm.InitiativeProgress", self.src)
        self.assertIn("open FleetCommandFsm.InitiativeProgress", self.src)
        self.assertIn('name := "InitiativeProgress"', self.src)
        mod = json.loads(fka_initiativeprogress_read("fsm/FleetCommandFsm/vectors/InitiativeProgress.json"))["module"]
        self.assertIn("InitiativeProgress", mod)

    def test_encoder_pairs_each_constructor_with_its_own_tag(self):
        pairs = re.findall(r"(?m)^  \| \.(\w+) => bare \"(\w+)\"", self.src)
        self.assertTrue(pairs)
        for ctor, tag in pairs:
            self.assertEqual(ctor, tag)
        _, ek, _ = fka_initiativeprogress_collect()
        self.assertTrue(ek <= {t for _, t in pairs})

    def test_decoder_pairs_each_kind_with_its_own_constructor(self):
        pairs = re.findall(r'kind == "(\w+)" then return \.(\w+)', self.src)
        self.assertTrue(pairs)
        for kind, ctor in pairs:
            self.assertEqual(kind, ctor)
        ak, _, _ = fka_initiativeprogress_collect()
        self.assertTrue(ak <= {k for k, _ in pairs})
