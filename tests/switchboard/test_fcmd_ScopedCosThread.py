"""ScopedCosThread (Fleet Command Phase 0): static checks of the Lean file and a python replay of the golden vectors.

The Lean file is the source of the machine; `fct_step` below is a second copy that only checks the vectors.
"""
import json
import re
import unittest
from pathlib import Path

fct_ROOT = Path(__file__).resolve().parents[2] / "fsm" / "FleetCommandFsm"
fct_LEAN = fct_ROOT / "ScopedCosThread.lean"
fct_JSON = fct_ROOT / "vectors" / "ScopedCosThread.json"
fct_THEOREMS = ["thread_bound_to_single_entity", "draft_edit_never_launches_without_owner_approve", "multiple_drafts_isolated"]


def fct_step(state, act):
    ds = state["drafts"]
    found = next((d for d in ds if d["id"] == act["id"]), None)

    def refuse(reason):
        return state, [{"effect": "refused", "reason": reason}]

    kind = act["kind"]
    if kind == "openDraft":
        if found:
            return refuse("duplicateDraft")
        new = {"entity": act["entity"], "id": act["id"], "launched": False, "rev": 0}
        return {"drafts": ds + [new]}, [{"effect": "opened", "entity": act["entity"], "id": act["id"]}]
    if found is None:
        return refuse("unknownDraft")
    if kind == "retarget":
        return refuse("threadBound")
    if found["launched"]:
        return refuse("alreadyLaunched")
    if kind == "editDraft":
        out = [dict(d, rev=d["rev"] + 1) if d["id"] == act["id"] else d for d in ds]
        return {"drafts": out}, [{"effect": "edited", "id": act["id"]}]
    out = [dict(d, launched=True) if d["id"] == act["id"] else d for d in ds]
    return {"drafts": out}, [{"effect": "launched", "id": act["id"]}]


def fct_lean_state(s):
    return {"drafts": [{"id": int(a), "entity": int(b), "rev": int(c), "launched": d == "true"}
                       for a, b, c, d in re.findall(r"Draft\.mk (\d+) (\d+) (\d+) (true|false)", s)]}


def fct_lean_action(s):
    kind, *nums = s.lstrip(".").split()
    out = {"kind": kind, "id": int(nums[0])}
    if len(nums) > 1:
        out["entity"] = int(nums[1])
    return out


def fct_lean_effects(s):
    out = []
    for m in re.findall(r"\.(opened \d+ \d+|edited \d+|launched \d+|refused \.\w+)", s):
        kind, *a = m.split()
        if kind == "refused":
            out.append({"effect": kind, "reason": a[0].lstrip(".")})
        elif kind == "opened":
            out.append({"effect": kind, "id": int(a[0]), "entity": int(a[1])})
        else:
            out.append({"effect": kind, "id": int(a[0])})
    return out


class fct_TestScopedCosThread(unittest.TestCase):
    def setUp(self):
        self.text = fct_LEAN.read_text(encoding="utf-8")
        self.raw = fct_JSON.read_text(encoding="utf-8")
        self.obj = json.loads(self.raw)

    def test_lean_hygiene_and_theorems(self):
        self.assertTrue(self.text.isascii())
        code = re.sub(r"/-!.*?-/", "", self.text, flags=re.S)
        for tok in ("sorry", "admit", "native_decide", "axiom", "partial", "unsafe"):
            self.assertIsNone(re.search(r"\b%s\b" % tok, code), tok)
        pending = re.findall(r"^-- PENDING PROOF: (\w+)$", self.text, re.M)
        print("PENDING PROOF:", pending)
        for name in fct_THEOREMS:
            self.assertTrue(("theorem %s" % name) in self.text or name in pending, name)
        self.assertIn("theorem vectors_count : vectors.length = 30", self.text)
        self.assertIn("theorem vectors_hold", self.text)
        for name in fct_THEOREMS:
            if name not in pending:
                self.assertTrue(any(name in v["name"] for v in self.obj["vectors"]), name)

    def test_json_shape(self):
        self.assertEqual(self.raw, json.dumps(self.obj, indent=2, sort_keys=True) + "\n")
        self.assertTrue(self.raw.isascii())
        vs = self.obj["vectors"]
        self.assertEqual(self.obj["module"], "ScopedCosThread")
        self.assertEqual(len(vs), 30)
        self.assertEqual([v["id"] for v in vs], ["ScopedCosThread-%03d" % i for i in range(1, 31)])
        for v in vs:
            self.assertIn("initial", v)
            self.assertIn("action", v)
            self.assertIn("state", v["expected"])
            self.assertIn("effects", v["expected"])
        for name in fct_THEOREMS:  # every theorem is exercised by a vector, pending or not
            self.assertTrue(any(name in v["name"] for v in vs), name)

    def test_vectors_replay_against_reference(self):
        for v in self.obj["vectors"]:
            state, effects = fct_step(v["initial"], v["action"])
            self.assertEqual(state, v["expected"]["state"], v["id"])
            self.assertEqual(effects, v["expected"]["effects"], v["id"])

    def test_lean_vectors_match_json(self):
        blocks = re.findall(r"\{ id := \"(ScopedCosThread-\d+)\", name := \"([^\"]*)\", initial := (.*?),\n"
                            r"    action := (.*?),\n    state := (.*?),\n    effects := (.*?) \}(?:,\n|\n\])", self.text)
        self.assertEqual(len(blocks), 30)
        for (vid, name, ini, act, st, eff), v in zip(blocks, self.obj["vectors"]):
            self.assertEqual((vid, name), (v["id"], v["name"]))
            self.assertEqual(fct_lean_state(ini), v["initial"], vid)
            self.assertEqual(fct_lean_action(act), v["action"], vid)
            self.assertEqual(fct_lean_state(st), v["expected"]["state"], vid)
            self.assertEqual(fct_lean_effects(eff), v["expected"]["effects"], vid)

    def test_behaviour_properties(self):
        s = {"drafts": []}
        s, _ = fct_step(s, {"kind": "openDraft", "id": 1, "entity": 10})
        s, _ = fct_step(s, {"kind": "openDraft", "id": 2, "entity": 20})
        s2, eff = fct_step(s, {"kind": "retarget", "id": 1, "entity": 20})
        self.assertEqual(s2, s)
        s3, eff = fct_step(s, {"kind": "editDraft", "id": 1})
        self.assertEqual(s3["drafts"][1], s["drafts"][1])
        self.assertFalse(any(e["effect"] == "launched" for e in eff))
        s4, eff = fct_step(s3, {"kind": "ownerApprove", "id": 1})
        self.assertEqual(eff, [{"effect": "launched", "id": 1}])
        self.assertFalse(s4["drafts"][1]["launched"])


if __name__ == "__main__":
    unittest.main()
