"""Static and behavioural checks of fsm/FleetCommandFsm/DispatchQueue.lean and its vectors.

The Lean file is the source; the python reference below only checks the JSON vectors.
"""
import json
import re
import unittest
from pathlib import Path

fcq_ROOT = Path(__file__).resolve().parents[2]
fcq_LEAN = fcq_ROOT / "fsm" / "FleetCommandFsm" / "DispatchQueue.lean"
fcq_JSON = fcq_ROOT / "fsm" / "FleetCommandFsm" / "vectors" / "DispatchQueue.json"
fcq_THEOREMS = ["dispatch_idempotent_by_client_id", "no_silent_drop", "priority_order_total"]


def fcq_ins(x, q):
    for i, y in enumerate(q):
        if y["prio"] < x["prio"]:
            return q[:i] + [x] + q[i:]
    return q + [x]


def fcq_step(s, a):
    q, seen, c, k = s["queue"], s["seen"], a["cid"], a["kind"]
    if k == "dispatch":
        if c in seen:
            return s, [{"cid": c, "kind": "duplicate"}]
        item = {"cid": c, "prio": a["prio"], "target": a["target"]}
        return {"queue": fcq_ins(item, q), "seen": [c] + seen}, [{"cid": c, "kind": "accepted"}]
    old = [i for i in q if i["cid"] == c]
    if not old:
        return s, [{"cid": c, "kind": "notFound"}]
    rest = [i for i in q if i["cid"] != c]
    if k == "cancel":
        return {"queue": rest, "seen": seen}, [{"cid": c, "kind": "cancelled"}]
    item = {"cid": c, "prio": a["prio"], "target": old[0]["target"]}
    return {"queue": fcq_ins(item, rest), "seen": seen}, [{"cid": c, "kind": "reprioritized"}]


class fcq_TestFcmdDispatchQueue(unittest.TestCase):
    def setUp(self):
        self.text = fcq_LEAN.read_text()
        self.raw = fcq_JSON.read_text()
        self.obj = json.loads(self.raw)

    def test_lean_theorems_and_tokens(self):
        for name in fcq_THEOREMS:
            self.assertRegex(self.text, r"theorem %s\b" % name)
        for tok in ["sorry", "admit", "native_decide", "axiom", "partial", "unsafe"]:
            self.assertIsNone(re.search(r"\b%s\b" % tok, self.text), tok)
        self.assertTrue(self.text.isascii())
        self.assertIn("vectors_count : vectors.length = 30", self.text)

    def test_json_shape_and_determinism(self):
        self.assertEqual(self.raw, json.dumps(self.obj, indent=2, sort_keys=True) + "\n")
        self.assertTrue(self.raw.isascii())
        vs = self.obj["vectors"]
        self.assertEqual(self.obj["module"], "DispatchQueue")
        self.assertEqual([v["id"] for v in vs], ["DispatchQueue-%03d" % n for n in range(1, 31)])
        for v in vs:
            self.assertIn("initial", v)
            self.assertIn("action", v)
            self.assertIn("state", v["expected"])
            self.assertIn("effects", v["expected"])
        for name in fcq_THEOREMS:
            self.assertTrue(any(name in v["name"] for v in vs), name)

    def test_vectors_match_reference_and_invariants(self):
        for v in self.obj["vectors"]:
            state, effects = fcq_step(v["initial"], v["action"])
            self.assertEqual({"state": state, "effects": effects}, v["expected"], v["id"])
            self.assertTrue(effects)  # no_silent_drop
            prios = [i["prio"] for i in state["queue"]]
            self.assertEqual(prios, sorted(prios, reverse=True), v["id"])
            if v["action"]["kind"] == "setPriority":  # set preserved
                key = lambda s: sorted(i["cid"] for i in s["queue"])
                self.assertEqual(key(state), key(v["initial"]), v["id"])
            if v["action"]["kind"] == "dispatch":  # idempotent
                again, _ = fcq_step(state, v["action"])
                self.assertEqual(again, state, v["id"])

    def test_lean_vectors_are_the_json_vectors(self):
        tl = {"acme/web-app": "webApp", "acme/api-core": "apiCore", "acme/data-pipe": "dataPipe"}
        item = lambda i: "{ cid := %d, prio := %d, target := .%s }" % (i["cid"], i["prio"], tl[i["target"]])
        st = lambda s: "{ queue := [%s], seen := [%s] }" % (
            ", ".join(map(item, s["queue"])), ", ".join(map(str, s["seen"])))

        def act(a):
            if a["kind"] == "dispatch":
                return ".dispatch %d %d .%s" % (a["cid"], a["prio"], tl[a["target"]])
            if a["kind"] == "setPriority":
                return ".setPriority %d %d" % (a["cid"], a["prio"])
            return ".cancel %d" % a["cid"]

        for v in self.obj["vectors"]:
            effs = ", ".join(".%s %d" % (e["kind"], e["cid"]) for e in v["expected"]["effects"])
            lean = ('{ id := "%s", initial := %s,\n    action := (%s),\n    state := %s,\n'
                    '    effects := [%s] }') % (v["id"], st(v["initial"]), act(v["action"]),
                                                st(v["expected"]["state"]), effs)
            self.assertIn(lean, self.text, v["id"])
        self.assertEqual(self.text.count('{ id := "DispatchQueue-'), 30)

    def test_every_rule_covered(self):
        kinds = {e["kind"] for v in self.obj["vectors"] for e in v["expected"]["effects"]}
        self.assertEqual(kinds, {"accepted", "duplicate", "reprioritized", "cancelled", "notFound"})


if __name__ == "__main__":
    unittest.main()
