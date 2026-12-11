"""Static and behavioural checks of fsm/FleetCommandFsm/CanonicalViewModel.lean and its vectors.

The Lean file is the source; the python reference below only checks the JSON vectors.
"""
import json
import re
import unittest
from pathlib import Path

fcw_ROOT = Path(__file__).resolve().parents[2]
fcw_LEAN = fcw_ROOT / "fsm" / "FleetCommandFsm" / "CanonicalViewModel.lean"
fcw_JSON = fcw_ROOT / "fsm" / "FleetCommandFsm" / "vectors" / "CanonicalViewModel.json"
fcw_THEOREMS = ["home_card_has_exact_five_fields", "graph_three_hop_topology_complete",
                "ui_is_pure_projection"]
fcw_REPO = {"acme/web-app": "webApp", "acme/api-core": "apiCore", "acme/data-pipe": "dataPipe"}


def fcw_card(x):
    ws = x["workers"]
    n = sum(1 for w in ws if w["stage"] == "blocked")
    return {"iid": x["iid"], "workers": len(ws), "blocked": n,
            "done": sum(1 for w in ws if w["stage"] == "done"),
            "attention": "calm" if n == 0 else "needsYou"}


def fcw_edges(x):
    out = [{"kind": "initCaretaker", "iid": x["iid"], "cid": x["cid"]}]
    for w in x["workers"]:
        out.append({"kind": "caretakerWorker", "cid": x["cid"], "wid": w["wid"], "stage": w["stage"]})
        out.append({"kind": "workerRepo", "wid": w["wid"], "repo": w["repo"]})
    return out


def fcw_step(s, a):
    home = {"focus": None, "view": "home"}
    if a["kind"] == "showHome":
        return {"model": s["model"], "ui": home}, [{"kind": "homeView", "cards": [fcw_card(x) for x in s["model"]["initiatives"]]}]
    if a["kind"] == "load":
        return ({"model": a["model"], "ui": home},
                [{"kind": "homeView", "cards": [fcw_card(x) for x in a["model"]["initiatives"]]}])
    found = [x for x in s["model"]["initiatives"] if x["iid"] == a["iid"]]
    if not found:
        return s, [{"kind": "notFound", "iid": a["iid"]}]
    return ({"model": s["model"], "ui": {"focus": a["iid"], "view": "graph"}},
            [{"kind": "graphView", "edges": fcw_edges(found[0])}])


def fcw_lean_state(s):
    def wk(w):
        return "{ wid := %d, stage := .%s, repo := .%s }" % (w["wid"], w["stage"], fcw_REPO[w["repo"]])

    def ini(x):
        return "{ iid := %d, cid := %d, workers := [%s] }" % (x["iid"], x["cid"], ", ".join(map(wk, x["workers"])))
    f = s["ui"]["focus"]
    return "{ model := %s, ui := { view := .%s, focus := %s } }" % (
        fcw_lean_model(s["model"]), s["ui"]["view"], "none" if f is None else "(some %d)" % f)


def fcw_lean_model(m):
    def wk(w):
        return "{ wid := %d, stage := .%s, repo := .%s }" % (w["wid"], w["stage"], fcw_REPO[w["repo"]])
    ini = lambda x: "{ iid := %d, cid := %d, workers := [%s] }" % (
        x["iid"], x["cid"], ", ".join(map(wk, x["workers"])))
    return "{ initiatives := [%s] }" % ", ".join(map(ini, m["initiatives"]))


def fcw_lean_action(a):
    if a["kind"] == "showHome":
        return ".showHome"
    if a["kind"] == "showGraph":
        return ".showGraph %d" % a["iid"]
    return ".load %s" % fcw_lean_model(a["model"])


def fcw_lean_effect(e):
    if e["kind"] == "notFound":
        return ".notFound %d" % e["iid"]
    if e["kind"] == "homeView":
        return ".homeView [%s]" % ", ".join(
            "{ iid := %d, workers := %d, blocked := %d, done := %d, attention := .%s }" % (
                c["iid"], c["workers"], c["blocked"], c["done"], c["attention"]) for c in e["cards"])

    def ed(d):
        if d["kind"] == "initCaretaker":
            return ".initCaretaker %d %d" % (d["iid"], d["cid"])
        if d["kind"] == "caretakerWorker":
            return ".caretakerWorker %d %d .%s" % (d["cid"], d["wid"], d["stage"])
        return ".workerRepo %d .%s" % (d["wid"], fcw_REPO[d["repo"]])
    return ".graphView [%s]" % ", ".join(map(ed, e["edges"]))


def fcw_lean_vector(v):
    return ('{ id := "%s", initial := %s,\n    action := (%s),\n    state := %s,\n'
            '    effects := [%s] }') % (
        v["id"], fcw_lean_state(v["initial"]), fcw_lean_action(v["action"]),
        fcw_lean_state(v["expected"]["state"]),
        ", ".join(map(fcw_lean_effect, v["expected"]["effects"])))


class fcw_TestFcmdCanonicalViewModel(unittest.TestCase):
    def setUp(self):
        self.text = fcw_LEAN.read_text()
        self.raw = fcw_JSON.read_text()
        self.obj = json.loads(self.raw)

    def test_lean_theorems_and_tokens(self):
        for name in fcw_THEOREMS:
            self.assertTrue(re.search(r"theorem %s\b" % name, self.text), name)
        for tok in ["sorry", "admit", "native_decide", "axiom", "partial", "unsafe"]:
            self.assertIsNone(re.search(r"\b%s\b" % tok, self.text), tok)
        self.assertTrue(self.text.isascii())
        self.assertIn("vectors_count : vectors.length = 35", self.text)

    def test_json_shape_and_determinism(self):
        self.assertEqual(self.raw, json.dumps(self.obj, indent=2, sort_keys=True) + "\n")
        self.assertTrue(self.raw.isascii())
        vs = self.obj["vectors"]
        self.assertEqual(self.obj["module"], "CanonicalViewModel")
        self.assertEqual([v["id"] for v in vs], ["CanonicalViewModel-%03d" % n for n in range(1, 36)])
        for v in vs:
            self.assertIn("initial", v)
            self.assertIn("action", v)
            self.assertIn("state", v["expected"])
            self.assertIn("effects", v["expected"])
        for name in fcw_THEOREMS:
            self.assertTrue(any(name in v["name"] for v in vs), name)

    def test_vectors_match_reference_and_invariants(self):
        for v in self.obj["vectors"]:
            state, effects = fcw_step(v["initial"], v["action"])
            self.assertEqual({"state": state, "effects": effects}, v["expected"], v["id"])
            self.assertEqual(len(effects), 1, v["id"])
            e, kind = effects[0], v["action"]["kind"]
            if e["kind"] == "homeView":
                for c in e["cards"]:  # exactly five fields, calm iff nothing blocked
                    self.assertEqual(sorted(c), ["attention", "blocked", "done", "iid", "workers"])
                    self.assertEqual(c["attention"] == "calm", c["blocked"] == 0, v["id"])
            if e["kind"] == "graphView":  # three hops: initiative, caretaker 1:1, worker+stage, repo
                x = [i for i in state["model"]["initiatives"] if i["iid"] == v["action"]["iid"]][0]
                es = e["edges"]
                self.assertEqual([d for d in es if d["kind"] == "initCaretaker"], es[:1])
                for w in x["workers"]:
                    self.assertIn({"kind": "caretakerWorker", "cid": x["cid"], "wid": w["wid"],
                                   "stage": w["stage"]}, es)
                    self.assertIn({"kind": "workerRepo", "wid": w["wid"], "repo": w["repo"]}, es)
                self.assertEqual(len(es), 1 + 2 * len(x["workers"]))
            if kind != "load":  # the UI never changes the model
                self.assertEqual(state["model"], v["initial"]["model"], v["id"])
            if e["kind"] == "notFound":
                self.assertEqual(state, v["initial"], v["id"])

    def test_lean_vectors_are_the_json_vectors(self):
        for v in self.obj["vectors"]:
            self.assertIn(fcw_lean_vector(v), self.text, v["id"])
        self.assertEqual(self.text.count('{ id := "CanonicalViewModel-'), 35)

    def test_every_rule_covered(self):
        vs = self.obj["vectors"]
        self.assertEqual({v["action"]["kind"] for v in vs}, {"showHome", "showGraph", "load"})
        self.assertEqual({v["expected"]["effects"][0]["kind"] for v in vs},
                         {"homeView", "graphView", "notFound"})
        cards = [c for v in vs for e in v["expected"]["effects"] if e["kind"] == "homeView" for c in e["cards"]]
        self.assertEqual({c["attention"] for c in cards}, {"calm", "needsYou"})


if __name__ == "__main__":
    unittest.main()
