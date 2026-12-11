"""Static and behavioural checks of fsm/FleetCommandFsm/InitiativeProgress.lean and its vectors.

The Lean file is the source; the python reference below only checks the JSON vectors.
"""
import json
import re
import unittest
from pathlib import Path

fcp_ROOT = Path(__file__).resolve().parents[2]
fcp_LEAN = fcp_ROOT / "fsm" / "FleetCommandFsm" / "InitiativeProgress.lean"
fcp_JSON = fcp_ROOT / "fsm" / "FleetCommandFsm" / "vectors" / "InitiativeProgress.json"
fcp_THEOREMS = ["progress_never_exceeds_verified_facts", "no_silent_block", "progress_bounds_exact"]
fcp_EFFECT = {"verify": ("factVerified", "factCapped"), "advance": ("advanced", "refusedUnverified"),
              "retract": ("retracted", "refusedNoFact"), "unblock": ("unblocked", "refusedNotBlocked")}


def fcp_step(s, kind):
    f, v, b = s["filled"], s["verified"], s["blocked"]
    if kind == "block":
        return {"blocked": True, "filled": f, "verified": v}, ["blockedShown"]
    ok = {"verify": v < 4, "advance": f < v, "retract": v > 0, "unblock": b}[kind]
    if not ok:
        return s, [fcp_EFFECT[kind][1]]
    if kind == "verify":
        v += 1
    elif kind == "advance":
        f += 1
    elif kind == "retract":
        v -= 1
        f = min(f, v)
    else:
        b = False
    return {"blocked": b, "filled": f, "verified": v}, [fcp_EFFECT[kind][0]]


class fcp_TestFcmdInitiativeProgress(unittest.TestCase):
    def setUp(self):
        self.text = fcp_LEAN.read_text()
        self.raw = fcp_JSON.read_text()
        self.obj = json.loads(self.raw)

    def test_lean_theorems_and_tokens(self):
        for name in fcp_THEOREMS:
            self.assertRegex(self.text, r"theorem %s\b" % name)
        for tok in ["sorry", "admit", "native_decide", "axiom", "partial", "unsafe"]:
            self.assertIsNone(re.search(r"\b%s\b" % tok, self.text), tok)
        self.assertTrue(self.text.isascii())
        self.assertIn("vectors_count : vectors.length = 35", self.text)

    def test_json_shape_and_determinism(self):
        self.assertEqual(self.raw, json.dumps(self.obj, indent=2, sort_keys=True) + "\n")
        self.assertTrue(self.raw.isascii())
        vs = self.obj["vectors"]
        self.assertEqual(self.obj["module"], "InitiativeProgress")
        self.assertEqual([v["id"] for v in vs], ["InitiativeProgress-%03d" % n for n in range(1, 36)])
        for v in vs:
            self.assertIn("initial", v)
            self.assertIn("action", v)
            self.assertIn("state", v["expected"])
            self.assertIn("effects", v["expected"])
        for name in fcp_THEOREMS:
            self.assertTrue(any(name in v["name"] for v in vs), name)

    def test_vectors_match_reference_and_theorems(self):
        for v in self.obj["vectors"]:
            state, effects = fcp_step(v["initial"], v["action"]["kind"])
            self.assertEqual({"state": state, "effects": [{"kind": k} for k in effects]}, v["expected"], v["id"])
            i = v["initial"]
            self.assertLessEqual(i["filled"], i["verified"])  # valid start
            self.assertLessEqual(state["filled"], state["verified"], v["id"])  # never exceeds facts
            self.assertLessEqual(state["verified"], 4, v["id"])  # bounds
            if v["action"]["kind"] == "block":  # no silent block
                self.assertTrue(state["blocked"])
                self.assertEqual(state["filled"], i["filled"])

    def test_lean_vectors_are_the_json_vectors(self):
        st = lambda s: "{ filled := %d, verified := %d, blocked := %s }" % (
            s["filled"], s["verified"], str(s["blocked"]).lower())
        for v in self.obj["vectors"]:
            effs = ", ".join("." + e["kind"] for e in v["expected"]["effects"])
            lean = ('{ id := "%s", initial := %s,\n    action := (.%s),\n    state := %s,\n'
                    '    effects := [%s] }') % (v["id"], st(v["initial"]), v["action"]["kind"],
                                                st(v["expected"]["state"]), effs)
            self.assertIn(lean, self.text, v["id"])
        self.assertEqual(self.text.count('{ id := "InitiativeProgress-'), 35)

    def test_every_rule_covered(self):
        kinds = {e["kind"] for v in self.obj["vectors"] for e in v["expected"]["effects"]}
        self.assertEqual(kinds, {k for p in fcp_EFFECT.values() for k in p} | {"blockedShown"})


if __name__ == "__main__":
    unittest.main()
