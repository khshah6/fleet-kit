"""Static and behavioural checks for fsm/FleetCommandFsm/CompletedLedger.lean and its golden vectors.

The Lean file is the source of the machine; the python reference below only checks the vectors
(it is a second copy of `step`, kept small).
"""
import json
import os
import re
import unittest

fcg_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
fcg_LEAN = os.path.join(fcg_ROOT, "fsm", "FleetCommandFsm", "CompletedLedger.lean")
fcg_JSON = os.path.join(fcg_ROOT, "fsm", "FleetCommandFsm", "vectors", "CompletedLedger.json")
fcg_THEOREMS = ["completed_ledger_monotonic", "just_landed_recency_exact", "cancel_never_erases_landed_work"]


def fcg_step(state, action):
    """Reference of Lean `step`: returns (state, effects)."""
    ledger, live = list(state["ledger"]), list(state["live"])
    k = action["kind"]
    ids = [e["id"] for e in ledger]
    if k == "land":
        if action["id"] in ids:
            return state, [{"kind": "duplicate", "id": action["id"]}]
        entry = {"at": action["at"], "id": action["id"], "repo": action["repo"]}
        live = [i for i in live if i != action["id"]]
        return {"ledger": ledger + [entry], "live": live}, [{"kind": "appended", "id": action["id"]}]
    if k == "start":
        if action["id"] in live or action["id"] in ids:
            return state, [{"kind": "startRefused", "id": action["id"]}]
        return {"ledger": ledger, "live": live + [action["id"]]}, [{"kind": "started", "id": action["id"]}]
    if k == "cancel":
        if action["id"] not in live:
            return state, [{"kind": "cancelRefused", "id": action["id"]}]
        return {"ledger": ledger, "live": [i for i in live if i != action["id"]]}, [
            {"kind": "cancelled", "id": action["id"]}]
    if k == "cancelAll":
        return {"ledger": ledger, "live": []}, [{"ids": live, "kind": "drained"}]
    if k == "strip":
        hit = [e["id"] for e in ledger if e["at"] <= action["now"] <= e["at"] + action["window"]]
        return state, [{"ids": hit[::-1], "kind": "strip"}]
    raise ValueError(k)

fcg_REPO = {"webApp": "acme/web-app", "apiCore": "acme/api-core", "dataPipe": "acme/data-pipe"}


def fcg_lean_state(text):
    ents = [{"at": int(c), "id": int(a), "repo": fcg_REPO[b]} for a, b, c in
            re.findall(r"\{ id := (\d+), repo := \.(\w+), tick := (\d+) \}", text)]
    live = [int(x) for x in re.search(r"live := \[([\d, ]*)\]", text).group(1).split(",") if x.strip()]
    return {"ledger": ents, "live": live}


def fcg_lean_action(text):
    m = re.match(r"\.(\w+)((?: \w+| \.\w+)*)$", text.strip())
    k, args = m.group(1), m.group(2).split()
    names = {"land": ["id", "repo", "at"], "start": ["id"], "cancel": ["id"], "cancelAll": [], "strip": ["now", "window"]}[k]
    out = {"kind": k}
    for n, a in zip(names, args):
        out[n] = fcg_REPO[a[1:]] if a.startswith(".") else int(a)
    return out


def fcg_lean_effect(text):
    m = re.match(r"\.(\w+) (\[[\d, ]*\]|\d+)$", text.strip())
    k, v = m.group(1), m.group(2)
    if v.startswith("["):
        return {"ids": [int(x) for x in v[1:-1].split(",") if x.strip()], "kind": k}
    return {"id": int(v), "kind": k}


def fcg_lean_vectors(text):
    body = text[text.index("def vectors"):text.index("theorem vectors_count")]
    out = []
    for blk in re.findall(r'\{ id := "([^"]+)", initial := (.*?),\n\s+action := (.*?),\n\s+state := (.*?),\n\s+effects := \[(.*?)\] \}', body, re.S):
        vid, ini, act, st, eff = blk
        effs = [fcg_lean_effect(e) for e in re.findall(r"\.\w+ (?:\[[\d, ]*\]|\d+)", eff)]
        out.append({"id": vid, "initial": fcg_lean_state(ini), "action": fcg_lean_action(act),
                    "expected": {"state": fcg_lean_state(st), "effects": effs}})
    return out


class fcg_TestCompletedLedger(unittest.TestCase):
    def fcg_lean(self):
        with open(fcg_LEAN, encoding="ascii") as f:
            return f.read()

    def test_lean_file_tokens_and_theorems(self):
        text = self.fcg_lean()
        for t in fcg_THEOREMS:
            self.assertTrue(re.search(r"theorem %s\b" % t, text), t)
        for bad in ("sorry", "admit", "native_decide", "axiom", "partial", "unsafe"):
            self.assertIsNone(re.search(r"\b%s\b" % bad, text), bad)
        self.assertIn("theorem vectors_count : vectors.length = 30", text)
        self.assertIn("theorem vectors_hold", text)

    def fcg_doc(self):
        with open(fcg_JSON, encoding="ascii") as f:
            raw = f.read()
        obj = json.loads(raw)
        return raw, obj

    def test_json_deterministic_and_shaped(self):
        raw, obj = self.fcg_doc()
        self.assertEqual(raw, json.dumps(obj, indent=2, sort_keys=True) + "\n")
        self.assertEqual(obj["module"], "CompletedLedger")
        vs = obj["vectors"]
        self.assertEqual(len(vs), 30)
        self.assertEqual([v["id"] for v in vs], ["CompletedLedger-%03d" % i for i in range(1, 31)])
        for v in vs:
            self.assertIn("initial", v)
            self.assertIn("action", v)
            self.assertIn("state", v["expected"])
            self.assertIn("effects", v["expected"])
        names = " ".join(v["name"] for v in vs)
        for t in fcg_THEOREMS:
            self.assertIn(t, names)

    def test_vectors_match_reference(self):
        _, obj = self.fcg_doc()
        for v in obj["vectors"]:
            st, eff = fcg_step(v["initial"], v["action"])
            self.assertEqual(st, v["expected"]["state"], v["id"])
            self.assertEqual(eff, v["expected"]["effects"], v["id"])

    def test_lean_vectors_equal_json_vectors(self):
        _, obj = self.fcg_doc()
        lean = fcg_lean_vectors(self.fcg_lean())
        self.assertEqual(len(lean), 30)
        for a, b in zip(lean, obj["vectors"]):
            self.assertEqual(a, {k: b[k] for k in ("id", "initial", "action", "expected")}, b["id"])

    def test_reference_behaviour(self):
        s0 = {"ledger": [], "live": []}
        s1, _ = fcg_step(s0, {"kind": "start", "id": 1})
        s2, _ = fcg_step(s1, {"kind": "land", "id": 1, "repo": "acme/web-app", "at": 10})
        self.assertEqual(s2["live"], [])
        s3, e = fcg_step(s2, {"kind": "land", "id": 1, "repo": "acme/web-app", "at": 11})
        self.assertEqual(s3, s2)
        self.assertEqual(e[0]["kind"], "duplicate")
        s4, _ = fcg_step(s2, {"kind": "cancelAll"})
        self.assertEqual(s4["ledger"], s2["ledger"])
        _, e = fcg_step(s2, {"kind": "strip", "now": 15, "window": 5})
        self.assertEqual(e[0]["ids"], [1])
        _, e = fcg_step(s2, {"kind": "strip", "now": 16, "window": 5})
        self.assertEqual(e[0]["ids"], [])


if __name__ == "__main__":
    unittest.main()
