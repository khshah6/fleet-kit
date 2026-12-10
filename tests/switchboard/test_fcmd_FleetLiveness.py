"""Static and behavioural checks of fsm/FleetCommandFsm/FleetLiveness.lean and its vectors.

The Lean file is the source; the python reference below only checks the JSON vectors.
"""
import json
import re
import unittest
from pathlib import Path

fcv_ROOT = Path(__file__).resolve().parents[2]
fcv_LEAN = fcv_ROOT / "fsm" / "FleetCommandFsm" / "FleetLiveness.lean"
fcv_JSON = fcv_ROOT / "fsm" / "FleetCommandFsm" / "vectors" / "FleetLiveness.json"
fcv_THEOREMS = ["dead_suppresses_lower_alarms", "busy_never_misclassified_dead",
                "blocked_without_owner_label_flags_silent", "health_pill_reflects_worst_severity"]
fcv_RANK = {"ok": 0, "silent": 1, "dead": 2}


def fcv_verdict(b, a, o):
    if a != "busy" and b != "fresh":
        return "dead"
    if (a == "busy" and b != "fresh") or (a == "blocked" and not o):
        return "silent"
    return "ok"


def fcv_pill(rows):
    return max((fcv_verdict(r["beat"], r["act"], r["owner"]) for r in rows),
               key=lambda v: fcv_RANK[v], default="ok")


def fcv_state(rows):
    return {"pill": fcv_pill(rows), "rows": rows}


def fcv_step(s, a):
    rows, k, i = s["rows"], a["kind"], a.get("id")
    old = [r for r in rows if r["id"] == i]
    if k == "report":
        owner = old[0]["owner"] if old else False
        if old:
            nr = [dict(r, beat=a["beat"], act=a["act"]) if r["id"] == i else r for r in rows]
        else:
            nr = rows + [{"act": a["act"], "beat": a["beat"], "id": i, "owner": False}]
        n = fcv_state(nr)
        return n, [{"id": i, "kind": "verdict", "sev": fcv_verdict(a["beat"], a["act"], owner)},
                   {"kind": "pill", "sev": n["pill"]}]
    if k == "setOwner":
        if not old:
            return s, [{"id": i, "kind": "notFound"}]
        n = fcv_state([dict(r, owner=a["owner"]) if r["id"] == i else r for r in rows])
        return n, [{"id": i, "kind": "verdict",
                    "sev": fcv_verdict(old[0]["beat"], old[0]["act"], a["owner"])},
                   {"kind": "pill", "sev": n["pill"]}]
    if k == "remove":
        if not old:
            return s, [{"id": i, "kind": "notFound"}]
        n = fcv_state([r for r in rows if r["id"] != i])
        return n, [{"id": i, "kind": "removed"}, {"kind": "pill", "sev": n["pill"]}]
    n = fcv_state(rows)
    return n, [{"kind": "pill", "sev": n["pill"]}]


class fcv_TestFcmdFleetLiveness(unittest.TestCase):
    def setUp(self):
        self.text = fcv_LEAN.read_text()
        self.raw = fcv_JSON.read_text()
        self.obj = json.loads(self.raw)

    def test_lean_theorems_and_tokens(self):
        for name in fcv_THEOREMS:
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
        self.assertEqual(self.obj["module"], "FleetLiveness")
        self.assertEqual([v["id"] for v in vs], ["FleetLiveness-%03d" % n for n in range(1, 36)])
        for v in vs:
            self.assertIn("initial", v)
            self.assertIn("action", v)
            self.assertIn("state", v["expected"])
            self.assertIn("effects", v["expected"])
        for name in fcv_THEOREMS:
            self.assertTrue(any(name in v["name"] for v in vs), name)

    def test_vectors_match_reference_and_theorems(self):
        for v in self.obj["vectors"]:
            state, effects = fcv_step(v["initial"], v["action"])
            self.assertEqual({"state": state, "effects": effects}, v["expected"], v["id"])
            self.assertEqual(v["initial"]["pill"], fcv_pill(v["initial"]["rows"]), v["id"])
        for b in ["fresh", "stale", "gone"]:
            for o in [True, False]:
                self.assertNotEqual(fcv_verdict(b, "busy", o), "dead")  # busy_never_misclassified_dead
                if not o:  # blocked_without_owner_label_flags_silent
                    self.assertNotEqual(fcv_verdict(b, "blocked", o), "ok")
            self.assertEqual(fcv_verdict("fresh", "blocked", False), "silent")
        for v in self.obj["vectors"]:  # health_pill_reflects_worst_severity
            rows = v["expected"]["state"]["rows"]
            vs = [fcv_verdict(r["beat"], r["act"], r["owner"]) for r in rows]
            pill = v["expected"]["state"]["pill"]
            self.assertTrue(all(fcv_RANK[x] <= fcv_RANK[pill] for x in vs), v["id"])
            self.assertTrue(pill == "ok" or pill in vs, v["id"])

    def test_lean_vectors_are_the_json_vectors(self):
        row = lambda r: "{ id := %d, beat := .%s, act := .%s, owner := %s }" % (
            r["id"], r["beat"], r["act"], str(r["owner"]).lower())
        st = lambda s: "{ rows := [%s], pill := .%s }" % (", ".join(map(row, s["rows"])), s["pill"])

        def act(a):
            if a["kind"] == "report":
                return ".report %d .%s .%s" % (a["id"], a["beat"], a["act"])
            if a["kind"] == "setOwner":
                return ".setOwner %d %s" % (a["id"], str(a["owner"]).lower())
            if a["kind"] == "remove":
                return ".remove %d" % a["id"]
            return ".rollup"

        def eff(e):
            if e["kind"] == "pill":
                return ".pill .%s" % e["sev"]
            if e["kind"] == "verdict":
                return ".verdict %d .%s" % (e["id"], e["sev"])
            return ".%s %d" % (e["kind"], e["id"])

        for v in self.obj["vectors"]:
            lean = ('{ id := "%s", initial := %s,\n    action := (%s),\n    state := %s,\n'
                    '    effects := [%s] }') % (v["id"], st(v["initial"]), act(v["action"]),
                                                st(v["expected"]["state"]),
                                                ", ".join(map(eff, v["expected"]["effects"])))
            self.assertIn(lean, self.text, v["id"])
        self.assertEqual(self.text.count('{ id := "FleetLiveness-'), 35)

    def test_every_rule_covered(self):
        vs = self.obj["vectors"]
        kinds = {e["kind"] for v in vs for e in v["expected"]["effects"]}
        self.assertEqual(kinds, {"verdict", "removed", "notFound", "pill"})
        self.assertEqual({v["action"]["kind"] for v in vs}, {"report", "setOwner", "remove", "rollup"})
        sevs = {e["sev"] for v in vs for e in v["expected"]["effects"] if e["kind"] == "verdict"}
        self.assertEqual(sevs, {"ok", "silent", "dead"})


if __name__ == "__main__":
    unittest.main()
