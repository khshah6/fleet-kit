"""Static checks for the CanonicalViewModel kernel adapter (Lean is not compiled in this sandbox)."""
import json
import re
import unittest
from pathlib import Path

fka_canonicalviewmodel_ROOT = Path(__file__).resolve().parents[2]
fka_canonicalviewmodel_ADAPTER = "fsm/FleetKernel/Json/CanonicalViewModel.lean"


def fka_canonicalviewmodel_read(p):
    return (fka_canonicalviewmodel_ROOT / p).read_text()


def fka_canonicalviewmodel_vectors():
    return json.loads(fka_canonicalviewmodel_read("fsm/FleetCommandFsm/vectors/CanonicalViewModel.json"))["vectors"]


def fka_canonicalviewmodel_walk(x, acc):
    """Collect every key, every action/effect/edge kind and every enum string under known fields."""
    if isinstance(x, dict):
        acc["keys"].update(x)
        if "kind" in x:
            acc["kinds"].add(x["kind"])
        for f in ("repo", "stage", "view", "attention"):
            if isinstance(x.get(f), str):
                acc["enums"].add(x[f])
        for v in x.values():
            fka_canonicalviewmodel_walk(v, acc)
    elif isinstance(x, list):
        for v in x:
            fka_canonicalviewmodel_walk(v, acc)


def fka_canonicalviewmodel_collect():
    acc = {"keys": set(), "kinds": set(), "enums": set()}
    for v in fka_canonicalviewmodel_vectors():
        for part in (v["initial"], v["action"], v["expected"]["state"], v["expected"]["effects"]):
            fka_canonicalviewmodel_walk(part, acc)
    return acc


def fka_canonicalviewmodel_decode(state):
    """Independent shadow decoder written from the vectors."""
    assert set(state) == {"model", "ui"}, state
    assert set(state["model"]) == {"initiatives"}
    inits = []
    for i in state["model"]["initiatives"]:
        assert set(i) == {"cid", "iid", "workers"}
        ws = []
        for w in i["workers"]:
            assert set(w) == {"repo", "stage", "wid"}
            ws.append((w["wid"], w["stage"], w["repo"]))
        inits.append((i["iid"], i["cid"], ws))
    ui = state["ui"]
    assert set(ui) == {"focus", "view"}
    assert ui["view"] in ("home", "graph")
    assert ui["focus"] is None or isinstance(ui["focus"], int)
    return (inits, ui["view"], ui["focus"])


def fka_canonicalviewmodel_encode(t):
    inits, view, focus = t
    return {"model": {"initiatives": [
        {"cid": c, "iid": i, "workers": [{"repo": r, "stage": s, "wid": w} for w, s, r in ws]}
        for i, c, ws in inits]}, "ui": {"focus": focus, "view": view}}


class fka_canonicalviewmodel_TestAdapter(unittest.TestCase):
    def setUp(self):
        self.src = fka_canonicalviewmodel_read(fka_canonicalviewmodel_ADAPTER)

    def test_declares_entry_points(self):
        for n in ["def machine", "def decodeState", "def decodeAction", "def encodeState", "def encodeEffect"]:
            self.assertIn(n, self.src)

    def test_every_kind_and_key_mentioned(self):
        acc = fka_canonicalviewmodel_collect()
        self.assertTrue(acc["keys"] and acc["kinds"])
        for w in acc["keys"] | acc["kinds"]:
            self.assertIn(f'"{w}"', self.src, w)

    def fn(self, name):
        m = re.search(r"(?ms)^def " + name + r"\b.*?(?=^def |\Z)", self.src)
        self.assertTrue(m, name)
        return m.group(0)

    def test_every_enum_string_in_its_own_decoder_and_encoder(self):
        enums = {f: set() for f in ("repo", "stage", "view", "attention")}
        for v in fka_canonicalviewmodel_vectors():
            for part in (v["initial"], v["action"], v["expected"]["state"], v["expected"]["effects"]):
                def grab(x):
                    if isinstance(x, dict):
                        for f in enums:
                            if isinstance(x.get(f), str):
                                enums[f].add(x[f])
                        for y in x.values():
                            grab(y)
                    elif isinstance(x, list):
                        for y in x:
                            grab(y)
                grab(part)
        self.assertTrue(all(enums.values()))
        for f, name in (("repo", "Repo"), ("stage", "Stage"), ("view", "View")):
            for w in enums[f]:
                self.assertIn(f'"{w}"', self.fn("decode" + name), w)
                self.assertIn(f'"{w}"', self.fn("encode" + name), w)
        for w in enums["attention"]:
            self.assertIn(f'"{w}"', self.fn("encodeAttention"), w)

    def test_action_kinds_in_decoder_and_effect_kinds_in_encoders(self):
        dec = self.fn("decodeAction")
        for k in ("showHome", "showGraph", "load"):
            self.assertIn(f'kind == "{k}"', dec)
        enc = self.fn("encodeEffect") + self.fn("encodeEdge")
        for k in ("homeView", "graphView", "notFound", "initCaretaker", "caretakerWorker", "workerRepo"):
            self.assertIn(f'"{k}"', enc)

    def test_no_sorry_unsafe_or_bare_partial(self):
        self.assertNotRegex(self.src, r"(?m)^[^-\n]*\bsorry\b")
        self.assertNotIn("unsafe", self.src)
        lines = self.src.split("\n")
        for i, ln in enumerate(lines):
            if "partial def" in ln:
                self.assertTrue(i > 0 and lines[i - 1].lstrip().startswith("--"), ln)

    def test_imports(self):
        imps = re.findall(r"(?m)^import (\S+)", self.src)
        self.assertEqual(set(imps), {"Lean.Data.Json", "FleetCommandFsm.CanonicalViewModel", "FleetKernel.Machine"})

    def test_python_shadow_decoder_shape_check_only(self):
        vs = fka_canonicalviewmodel_vectors()
        self.assertTrue(vs)
        for v in vs:
            fka_canonicalviewmodel_decode(v["initial"])
            self.assertIn("kind", v["action"])
            exp = v["expected"]["state"]
            self.assertEqual(fka_canonicalviewmodel_encode(fka_canonicalviewmodel_decode(exp)), exp)

    def test_null_focus_is_in_vectors_and_handled(self):
        self.assertTrue(any(v["initial"]["ui"]["focus"] is None for v in fka_canonicalviewmodel_vectors()))
        self.assertIn("Json.null => .ok none", self.fn("decodeFocus"))
        self.assertIn("getNat?", self.fn("decodeFocus"))
        self.assertIn("| none => Json.null", self.fn("encodeFocus"))
        self.assertIn("| some n => Json.num n", self.fn("encodeFocus"))

    def test_registered(self):
        self.assertIn("CanonicalViewModel", fka_canonicalviewmodel_read("fsm/FleetKernel/Registry.lean"))

    def test_module_name_matches_machine(self):
        self.assertIn("namespace FleetKernel.Json.CanonicalViewModel", self.src)
        self.assertIn("import FleetCommandFsm.CanonicalViewModel", self.src)
        self.assertIn("open FleetCommandFsm.CanonicalViewModel", self.src)
        self.assertIn('name := "CanonicalViewModel"', self.src)
        mod = json.loads(fka_canonicalviewmodel_read("fsm/FleetCommandFsm/vectors/CanonicalViewModel.json"))["module"]
        self.assertEqual(mod, "CanonicalViewModel")

    def test_each_enum_string_is_paired_with_its_own_constructor(self):
        camel = {"acme/web-app": "webApp", "acme/api-core": "apiCore", "acme/data-pipe": "dataPipe"}
        for fn, fnenc in (("decodeRepo", "encodeRepo"), ("decodeStage", "encodeStage"), ("decodeView", "encodeView")):
            dec = re.findall(r's == "([^"]+)" then \.ok \.(\w+)', self.fn(fn))
            enc = re.findall(r'\| \.(\w+) => "([^"]+)"', self.fn(fnenc))
            self.assertTrue(dec and enc, fn)
            for s, c in dec:
                self.assertEqual(camel.get(s, s), c, s)
            for c, s in enc:
                self.assertEqual(camel.get(s, s), c, s)
            self.assertEqual({(s, c) for s, c in dec}, {(s, c) for c, s in enc})
        att = re.findall(r'\| \.(\w+) => "([^"]+)"', self.fn("encodeAttention"))
        self.assertEqual(sorted(att), [("calm", "calm"), ("needsYou", "needsYou")])
