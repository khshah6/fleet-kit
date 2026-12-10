"""Static checks of the Rust port of CompletedLedger plus a python reference replay of its vectors.

The Lean file is the source; the python step below is only a check.
"""
import json
import os
import re
import unittest

fg1_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
fg1_RS = os.path.join(fg1_ROOT, "crates", "fleet-command-core", "src", "completedledger.rs")
fg1_VT = os.path.join(fg1_ROOT, "crates", "fleet-command-core", "tests", "completedledger_vectors.rs")
fg1_LEAN = os.path.join(fg1_ROOT, "fsm", "FleetCommandFsm", "CompletedLedger.lean")
fg1_JSON = os.path.join(fg1_ROOT, "fsm", "FleetCommandFsm", "vectors", "CompletedLedger.json")

# VECTOR DISAGREEMENTS: none found; every vector agrees with the reading of the Lean step.
fg1_SKIP = set()


def fg1_read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def fg1_step(state, a):
    ledger, live = state["ledger"], state["live"]
    ids = [e["id"] for e in ledger]
    k = a["kind"]
    if k == "land":
        if a["id"] in ids:
            return state, [{"kind": "duplicate", "id": a["id"]}]
        ent = {"at": a["at"], "id": a["id"], "repo": a["repo"]}
        return ({"ledger": ledger + [ent], "live": [i for i in live if i != a["id"]]},
                [{"kind": "appended", "id": a["id"]}])
    if k == "start":
        if a["id"] in live or a["id"] in ids:
            return state, [{"kind": "startRefused", "id": a["id"]}]
        return {"ledger": ledger, "live": live + [a["id"]]}, [{"kind": "started", "id": a["id"]}]
    if k == "cancel":
        if a["id"] not in live:
            return state, [{"kind": "cancelRefused", "id": a["id"]}]
        return ({"ledger": ledger, "live": [i for i in live if i != a["id"]]},
                [{"kind": "cancelled", "id": a["id"]}])
    if k == "cancelAll":
        return {"ledger": ledger, "live": []}, [{"kind": "drained", "ids": list(live)}]
    if k == "strip":
        hit = [e["id"] for e in reversed(ledger) if e["at"] <= a["now"] <= e["at"] + a["window"]]
        return state, [{"kind": "strip", "ids": hit}]
    raise ValueError(k)


class fg1_TestCompletedLedgerRustPort(unittest.TestCase):
    def test_files_exist_and_shape(self):
        for p in (fg1_RS, fg1_VT, os.path.join(fg1_ROOT, "tests", "switchboard", "test_fcmd_phase1_CompletedLedger.py")):
            self.assertTrue(os.path.isfile(p), p)
        rs = fg1_read(fg1_RS)
        self.assertIn("impl Machine for CompletedLedgerMachine", rs)
        self.assertRegex(rs, r'fn module\(&self\) -> &\'static str \{\s*"CompletedLedger"')

    def test_no_unsafe_or_panics_outside_tests(self):
        rs = fg1_read(fg1_RS)
        prod = rs.split("#[cfg(test)]")[0]
        for bad in ("unsafe", "todo!", "unimplemented!", "panic!"):
            self.assertNotIn(bad, prod, bad)

    def test_every_lean_constructor_is_mentioned(self):
        lean = fg1_read(fg1_LEAN)
        rs = fg1_read(fg1_RS)
        found = 0
        for block in re.findall(r"inductive \w+ where\n((?:  \| .*\n)+)", lean):
            for name in re.findall(r"  \| (\w+)", block):
                found += 1
                camel = name[0].upper() + name[1:]
                self.assertRegex(rs, r"\b(Action|Effect|Repo)::%s\b" % camel, name)
        self.assertGreater(found, 0)

    def test_vector_test_asserts_the_count(self):
        n = len(json.loads(fg1_read(fg1_JSON))["vectors"])
        vt = fg1_read(fg1_VT)
        self.assertIn("CompletedLedgerMachine", vt)
        self.assertIn("assert_eq!(n, %d)" % n, vt)

    def test_python_reference_replays_all_vectors(self):
        vs = json.loads(fg1_read(fg1_JSON))["vectors"]
        self.assertGreater(len(vs), 0)
        for v in vs:
            if v["id"] in fg1_SKIP:
                continue
            st, eff = fg1_step(v["initial"], v["action"])
            self.assertEqual(st, v["expected"]["state"], v["id"])
            self.assertEqual(eff, v["expected"]["effects"], v["id"])


if __name__ == "__main__":
    unittest.main()
