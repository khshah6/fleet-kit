"""Static and behavioural checks of fsm/FleetCommandFsm/DecisionCustody.lean and its vectors.

The Lean file is the source; the python reference below only checks the JSON vectors.
"""
import json
import re
import unittest
from pathlib import Path

fcd_ROOT = Path(__file__).resolve().parents[2]
fcd_LEAN = fcd_ROOT / "fsm" / "FleetCommandFsm" / "DecisionCustody.lean"
fcd_JSON = fcd_ROOT / "fsm" / "FleetCommandFsm" / "vectors" / "DecisionCustody.json"
fcd_THEOREMS = ["no_double_submit", "stale_version_fences_commit", "tier_isolation",
                "prevent_repeat_records_standing_order"]
fcd_TIERS = ["cos", "caretaker", "worker"]


def fcd_step(s, a):
    t = a["tier"]
    e = s[t]
    orders = s["orders"]
    new_e, new_o, eff = e, orders, None
    if a["kind"] == "raise":
        if {"tier": t, "topic": a["topic"]} in orders:
            eff = "suppressed"
        elif e is not None:
            eff = "occupied"
        else:
            new_e, eff = {"submitted": False, "topic": a["topic"], "ver": 0}, "raised"
    elif a["kind"] == "submit":
        if e is None:
            eff = "notFound"
        elif e["submitted"]:
            eff = "alreadySubmitted"
        elif e["ver"] != a["ver"]:
            eff = "stale"
        else:
            new_e, eff = dict(e, ver=e["ver"] + 1, submitted=True), "submitted"
    else:
        order = {"tier": t, "topic": e["topic"]} if e else None
        if e is None:
            eff = "notFound"
        elif not e["submitted"]:
            eff = "notSubmitted"
        elif order in orders:
            eff = "alreadyCodified"
        else:
            new_o, eff = [order] + orders, "codified"
    new = dict(s, orders=new_o)
    new[t] = new_e
    return new, [{"kind": eff, "tier": t}]


def fcd_exc(e):
    if e is None:
        return "none"
    return "(some { topic := %d, ver := %d, submitted := %s })" % (
        e["topic"], e["ver"], "true" if e["submitted"] else "false")


def fcd_state(s):
    orders = ", ".join("{ tier := .%s, topic := %d }" % (o["tier"], o["topic"]) for o in s["orders"])
    return "{ cos := %s, caretaker := %s, worker := %s, orders := [%s] }" % (
        fcd_exc(s["cos"]), fcd_exc(s["caretaker"]), fcd_exc(s["worker"]), orders)


def fcd_action(a):
    if a["kind"] == "raise":
        return ".raise .%s %d" % (a["tier"], a["topic"])
    if a["kind"] == "submit":
        return ".submit .%s %d" % (a["tier"], a["ver"])
    return ".preventRepeat .%s" % a["tier"]


def fcd_lean_vector(v):
    effs = ", ".join(".%s .%s" % (e["kind"], e["tier"]) for e in v["expected"]["effects"])
    return ('{ id := "%s", initial := %s,\n    action := (%s),\n    state := %s,\n'
            '    effects := [%s] }') % (v["id"], fcd_state(v["initial"]), fcd_action(v["action"]),
                                        fcd_state(v["expected"]["state"]), effs)


class fcd_TestFcmdDecisionCustody(unittest.TestCase):
    def setUp(self):
        self.text = fcd_LEAN.read_text()
        self.raw = fcd_JSON.read_text()
        self.obj = json.loads(self.raw)

    def test_lean_theorems_and_tokens(self):
        for name in fcd_THEOREMS:
            self.assertRegex(self.text, r"theorem %s\b" % name)
        self.assertNotIn("PENDING PROOF", self.text)
        for tok in ["sorry", "admit", "native_decide", "axiom", "partial", "unsafe"]:
            self.assertIsNone(re.search(r"\b%s\b" % tok, self.text), tok)
        self.assertTrue(self.text.isascii())
        self.assertIn("vectors_count : vectors.length = 35", self.text)

    def test_json_shape_and_determinism(self):
        self.assertEqual(self.raw, json.dumps(self.obj, indent=2, sort_keys=True) + "\n")
        self.assertTrue(self.raw.isascii())
        vs = self.obj["vectors"]
        self.assertEqual(self.obj["module"], "DecisionCustody")
        self.assertEqual([v["id"] for v in vs], ["DecisionCustody-%03d" % n for n in range(1, 36)])
        for v in vs:
            self.assertIn("initial", v)
            self.assertIn("action", v)
            self.assertIn("state", v["expected"])
            self.assertIn("effects", v["expected"])
        for name in fcd_THEOREMS:
            self.assertTrue(any(name in v["name"] for v in vs), name)

    def test_vectors_match_reference_and_theorem_properties(self):
        for v in self.obj["vectors"]:
            s, a = v["initial"], v["action"]
            state, effects = fcd_step(s, a)
            self.assertEqual({"state": state, "effects": effects}, v["expected"], v["id"])
            kind = effects[0]["kind"]
            for other in fcd_TIERS:  # tier_isolation
                if other != a["tier"]:
                    self.assertEqual(state[other], s[other], v["id"])
            if kind == "stale":  # stale_version_fences_commit: nothing changes
                self.assertEqual(state, s, v["id"])
            if a["kind"] == "submit" and kind == "submitted":  # no_double_submit
                for ver in range(0, 5):
                    again, eff2 = fcd_step(state, dict(a, ver=ver))
                    self.assertEqual(again, state, v["id"])
                    self.assertEqual(eff2[0]["kind"], "alreadySubmitted", v["id"])
            if kind == "codified":  # prevent_repeat_records_standing_order
                order = state["orders"][0]
                self.assertEqual(state["orders"][1:], s["orders"], v["id"])
                _, eff3 = fcd_step(state, {"kind": "raise", "tier": order["tier"], "topic": order["topic"]})
                self.assertEqual(eff3[0]["kind"], "suppressed", v["id"])

    def test_lean_vectors_are_the_json_vectors(self):
        for v in self.obj["vectors"]:
            self.assertIn(fcd_lean_vector(v), self.text, v["id"])
        self.assertEqual(self.text.count('{ id := "DecisionCustody-'), 35)

    def test_every_rule_covered(self):
        kinds = {e["kind"] for v in self.obj["vectors"] for e in v["expected"]["effects"]}
        self.assertEqual(kinds, {"raised", "suppressed", "occupied", "submitted", "alreadySubmitted",
                                 "stale", "notFound", "notSubmitted", "alreadyCodified", "codified"})
        tiers = {v["action"]["tier"] for v in self.obj["vectors"]}
        self.assertEqual(tiers, set(fcd_TIERS))


if __name__ == "__main__":
    unittest.main()
