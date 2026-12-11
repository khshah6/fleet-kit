"""Static checks for the FleetLiveness kernel adapter (Lean is not compiled in this sandbox)."""
import json
import re
import unittest
from pathlib import Path

fka_fleetliveness_ROOT = Path(__file__).resolve().parents[2]
fka_fleetliveness_ADAPTER = "fsm/FleetKernel/Json/FleetLiveness.lean"


def fka_fleetliveness_read(p):
    return (fka_fleetliveness_ROOT / p).read_text()


def fka_fleetliveness_vectors():
    return json.loads(fka_fleetliveness_read("fsm/FleetCommandFsm/vectors/FleetLiveness.json"))["vectors"]


def fka_fleetliveness_walk(x, acc):
    if isinstance(x, dict):
        for k, v in x.items():
            acc.setdefault(k, set())
            if isinstance(v, str):
                acc[k].add(v)
            fka_fleetliveness_walk(v, acc)
    elif isinstance(x, list):
        for v in x:
            fka_fleetliveness_walk(v, acc)


def fka_fleetliveness_fields():
    acc = {}
    for v in fka_fleetliveness_vectors():
        for part in (v["initial"], v["action"], v["expected"]["state"], v["expected"]["effects"]):
            fka_fleetliveness_walk(part, acc)
    return acc


class fka_fleetliveness_TestAdapter(unittest.TestCase):
    def setUp(self):
        self.t = fka_fleetliveness_read(fka_fleetliveness_ADAPTER)

    def test_declares_entry_points(self):
        for n in ["def machine", "def decodeState", "def decodeAction", "def encodeState", "def encodeEffect"]:
            self.assertIn(n, self.t)

    def test_every_kind_and_key_mentioned(self):
        f = fka_fleetliveness_fields()
        kinds = set(f["kind"])
        self.assertTrue({"report", "setOwner", "remove", "rollup", "verdict", "removed", "notFound", "pill"} <= kinds)
        for k in kinds | set(f):
            self.assertIn(f'"{k}"', self.t, k)

    def test_every_enum_string_mentioned(self):
        f = fka_fleetliveness_fields()
        for field in ("beat", "act", "sev", "pill"):
            self.assertTrue(f[field], field)
            for s in f[field]:
                self.assertIn(f'"{s}"', self.t, s)

    def test_no_unsafe_constructs(self):
        self.assertNotRegex(self.t, r"\bsorry\b")
        self.assertNotIn("unsafe", self.t)
        lines = self.t.splitlines()
        for i, ln in enumerate(lines):
            if "partial def" in ln:
                self.assertTrue(i > 0 and lines[i - 1].lstrip().startswith("--"), ln)

    def test_imports_only_machine_and_core(self):
        imps = re.findall(r"^import (\S+)", self.t, flags=re.M)
        self.assertEqual(sorted(imps), sorted(["Lean.Data.Json", "FleetCommandFsm.FleetLiveness", "FleetKernel.Machine"]))

    def test_shapes_match_vectors_and_arms_exist(self):
        vs = fka_fleetliveness_vectors()
        self.assertTrue(vs)
        code = "\n".join(ln for ln in self.t.splitlines() if not ln.lstrip().startswith("--"))
        code = re.sub(r"/-.*?-/", "", code, flags=re.S)
        keysets = {}
        for v in vs:
            st = v["expected"]["state"]
            self.assertEqual(set(st), {"rows", "pill"})
            for r in st["rows"]:
                self.assertEqual(set(r), {"id", "beat", "act", "owner"})
                self.assertIsInstance(r["owner"], bool)
            keysets.setdefault(v["action"]["kind"], set()).add(frozenset(v["action"]))
            for e in v["expected"]["effects"]:
                keysets.setdefault("E" + e["kind"], set()).add(frozenset(e))
        for kind in keysets:
            self.assertEqual(len(keysets[kind]), 1, kind)
        for s in ("fresh", "stale", "gone", "busy", "idle", "blocked", "ok", "silent", "dead"):
            self.assertRegex(code, r"\.%s\s*=>\s*\"%s\"" % (s, s))
            self.assertRegex(code, r"s == \"%s\"" % s)
        for k in ("report", "setOwner", "remove", "rollup"):
            self.assertRegex(code, r'kind == "%s"' % k)
        for k in ("verdict", "removed", "notFound", "pill"):
            self.assertRegex(code, r'\("kind", Json\.str "%s"\)' % k)

    def test_registered(self):
        self.assertIn("FleetLiveness", fka_fleetliveness_read("fsm/FleetKernel/Registry.lean"))

    def test_module_names_match_machine(self):
        m = fka_fleetliveness_read("fsm/FleetCommandFsm/FleetLiveness.lean")
        self.assertIn("namespace FleetCommandFsm.FleetLiveness", m)
        self.assertIn("namespace FleetKernel.Json.FleetLiveness", self.t)
        self.assertIn("open FleetCommandFsm.FleetLiveness", self.t)
        self.assertIn('name := "FleetLiveness"', self.t)
        self.assertEqual(json.loads(fka_fleetliveness_read(
            "fsm/FleetCommandFsm/vectors/FleetLiveness.json"))["module"], "FleetLiveness")
