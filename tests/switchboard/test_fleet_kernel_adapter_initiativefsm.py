"""Static checks for the InitiativeFsm kernel adapter (Lean is not compiled in this sandbox).

Most tests are source-text PRESENCE checks, not proof of behaviour; the shadow decoder test checks the vectors only.
"""
import json
import re
import unittest
from pathlib import Path

fka_initiativefsm_ROOT = Path(__file__).resolve().parents[2]
fka_initiativefsm_ADAPTER = "fsm/FleetKernel/Json/InitiativeFsm.lean"
fka_initiativefsm_VEC = "fsm/FleetKitFsm/vectors/InitiativeFsm.json"


def fka_initiativefsm_read(p):
    return (fka_initiativefsm_ROOT / p).read_text()


def fka_initiativefsm_vectors():
    return json.loads(fka_initiativefsm_read(fka_initiativefsm_VEC))["vectors"]


def fka_initiativefsm_dec_state(j):
    """Shadow decoder written from the vectors: names are prefix letter plus number."""
    assert set(j) == {"role", "krs", "deps", "phase", "strikes", "budget_used", "pending"}
    assert j["role"] in ("repo", "lane")
    assert j["phase"] in ("Active", "Waiting", "Escalated", "Sleeping", "Retired")
    krs = []
    for k, st in j["krs"].items():
        assert re.fullmatch(r"k\d+", k) and st in ("open", "done", "blocked_human")
        krs.append((int(k[1:]), st))
    deps = []
    for d in j["deps"]:
        assert re.fullmatch(r"d\d+", d)
        deps.append(int(d[1:]))
    assert isinstance(j["pending"], bool)
    assert all(isinstance(j[k], int) for k in ("strikes", "budget_used"))
    return (j["role"], krs, deps, j["phase"], j["strikes"], j["budget_used"], j["pending"])


def fka_initiativefsm_enc_state(s):
    role, krs, deps, phase, strikes, budget, pending = s
    return {"role": role, "krs": {f"k{n}": st for n, st in krs}, "deps": [f"d{n}" for n in deps],
            "phase": phase, "strikes": strikes, "budget_used": budget, "pending": pending}


def fka_initiativefsm_dec_action(a):
    shapes = {"KrDone": {"kind", "k"}, "KrReopened": {"kind", "k"}, "KrBlocked": {"kind", "k"},
              "KrUnblocked": {"kind", "k"}, "KrAdded": {"kind", "k"}, "DepAdded": {"kind", "d"},
              "DepResolved": {"kind", "d"}, "ProgressObserved": {"kind", "progress"},
              "SelfWakeFired": {"kind"}, "WindowRolled": {"kind"}, "PersonReplied": {"kind"}}
    assert set(a) == shapes[a["kind"]]
    return a


class fka_initiativefsm_TestAdapter(unittest.TestCase):
    def setUp(self):
        self.full = fka_initiativefsm_read(fka_initiativefsm_ADAPTER)
        code = re.sub(r"/-.*?-/", "", self.full, flags=re.S)
        self.code = re.sub(r"--[^\n]*", "", code)
        self.src = self.full

    def test_declares_entry_points(self):
        for n in ["def machine", "def decodeState", "def decodeAction", "def encodeState", "def encodeEffect"]:
            self.assertIn(n, self.src)

    def test_every_kind_and_key_is_mentioned(self):
        ak, ek, keys, words = set(), set(), set(), set()
        for v in fka_initiativefsm_vectors():
            ak.add(v["action"]["kind"])
            for e in v["expected"]["effects"]:
                ek.add(e["kind"])
                words.update(str(x) for k, x in e.items() if k in ("channel", "reason"))
            for st in (v["initial"], v["expected"]["state"]):
                keys.update(st)
                words.update([st["role"], st["phase"]])
                words.update(st["krs"].values())
            keys.update(v["action"])
            for e in v["expected"]["effects"]:
                keys.update(e)
        self.assertTrue(ak and ek and keys and words)
        for s in ak | ek | keys | words:
            self.assertIn(f'"{s}"', self.code)
        for k in ak:
            self.assertIn(f'kind == "{k}"', self.code)

    def test_sleep_effect_is_exact(self):
        self.assertIn('| .Sleep => Json.mkObj [("kind", Json.str "sleep"), ("until", Json.null), '
                      '("timer_seconds", Json.num 0)]', self.code)
        sl = [e for v in fka_initiativefsm_vectors() for e in v["expected"]["effects"] if e["kind"] == "sleep"]
        self.assertTrue(sl)
        for e in sl:
            self.assertEqual(e, {"kind": "sleep", "until": None, "timer_seconds": 0})

    def test_no_sorry_unsafe_or_bare_partial(self):
        self.assertNotRegex(self.src, r"\bsorry\b|\bunsafe\b")
        lines = self.src.splitlines()
        for i, ln in enumerate(lines):
            if re.search(r"\bpartial def\b", ln):
                self.assertTrue(i > 0 and lines[i - 1].strip().startswith("--"), ln)

    def test_imports(self):
        imps = re.findall(r"^import (\S+)", self.src, re.M)
        self.assertEqual(sorted(imps), sorted(["Lean.Data.Json", "FleetKitFsm.InitiativeFsm",
                                               "FleetKernel.Machine"]))

    def test_python_shadow_decoder_accepts_every_vector(self):
        vs = fka_initiativefsm_vectors()
        self.assertTrue(vs)
        for v in vs:
            self.assertNotIn("params", v)
            fka_initiativefsm_dec_state(v["initial"])
            fka_initiativefsm_dec_action(v["action"])
            st = v["expected"]["state"]
            self.assertEqual(fka_initiativefsm_enc_state(fka_initiativefsm_dec_state(st)), st)

    def test_decoders_reject_unknown_members(self):
        m = re.search(r"def decodeState\b.*?(?=\n\ndef |\Z)", self.code, re.S)
        self.assertIsNotNone(m)
        self.assertIn("onlyKeys j", m.group(0))
        self.assertRegex(self.code, r'\| \.error _ => \.error s!"missing field')
        self.assertIn("unknown action kind", self.code)
        shapes = {}
        for v in fka_initiativefsm_vectors():
            shapes.setdefault(v["action"]["kind"], set(v["action"]))
        for kind, keys in shapes.items():
            if keys == {"kind"}:
                continue
            m = re.search(rf'kind == "{kind}" then\s*onlyKeys j \[([^\]]*)\]', self.code)
            self.assertIsNotNone(m, kind)
            self.assertEqual(set(re.findall(r'"(\w+)"', m.group(1))), keys, kind)

    def test_uses_default_params_and_says_so(self):
        self.assertIn("FleetKitFsm.InitiativeFsm.step defaultParams s a", self.code)
        self.assertIn("default constant", self.full)

    def test_in_registry(self):
        reg = fka_initiativefsm_read("fsm/FleetKernel/Registry.lean")
        self.assertIn("FleetKernel.Json.InitiativeFsm.machine", reg)
        self.assertIn("import FleetKernel.Json.InitiativeFsm\n", reg)

    def test_module_name_matches_machine(self):
        mod = json.loads(fka_initiativefsm_read(fka_initiativefsm_VEC))["module"]
        lean = f"FleetKitFsm.{mod}"
        self.assertIn(f"import {lean}\n", self.src)
        self.assertTrue((fka_initiativefsm_ROOT / "fsm" / (lean.replace(".", "/") + ".lean")).is_file())
        self.assertIn(f"namespace FleetKernel.Json.{mod}", self.src)
        self.assertIn(f"open {lean}", self.src)
        self.assertIn(f'name := "{mod}"', self.src)


if __name__ == "__main__":
    unittest.main()
