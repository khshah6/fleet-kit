"""Static checks of the Rust port of InitiativeProgress plus a python reference replay of its vectors.

The Lean file is the source; the python step below is only a check.
"""
import json
import os
import re
import unittest

fp3_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
fp3_RS = os.path.join(fp3_ROOT, "crates", "fleet-command-core", "src", "initiativeprogress.rs")
fp3_VT = os.path.join(fp3_ROOT, "crates", "fleet-command-core", "tests", "initiativeprogress_vectors.rs")
fp3_LEAN = os.path.join(fp3_ROOT, "fsm", "FleetCommandFsm", "InitiativeProgress.lean")
fp3_JSON = os.path.join(fp3_ROOT, "fsm", "FleetCommandFsm", "vectors", "InitiativeProgress.json")

# VECTOR DISAGREEMENTS: none found; every vector is replayed, nothing is skipped.


def fp3_read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def fp3_step(s, a):
    f, v, b = s["filled"], s["verified"], s["blocked"]
    k = a["kind"]
    if k == "verify":
        if v < 4:
            return {"filled": f, "verified": v + 1, "blocked": b}, [{"kind": "factVerified"}]
        return s, [{"kind": "factCapped"}]
    if k == "advance":
        if f < v:
            return {"filled": f + 1, "verified": v, "blocked": b}, [{"kind": "advanced"}]
        return s, [{"kind": "refusedUnverified"}]
    if k == "retract":
        if 0 < v:
            return {"filled": min(f, v - 1), "verified": v - 1, "blocked": b}, [{"kind": "retracted"}]
        return s, [{"kind": "refusedNoFact"}]
    if k == "block":
        return {"filled": f, "verified": v, "blocked": True}, [{"kind": "blockedShown"}]
    if k == "unblock":
        if b:
            return {"filled": f, "verified": v, "blocked": False}, [{"kind": "unblocked"}]
        return s, [{"kind": "refusedNotBlocked"}]
    raise ValueError(k)


class fp3_TestInitiativeProgressRustPort(unittest.TestCase):
    def test_files_exist_and_shape(self):
        for p in (fp3_RS, fp3_VT, os.path.join(fp3_ROOT, "tests", "switchboard", "test_fcmd_phase1_InitiativeProgress.py")):
            self.assertTrue(os.path.isfile(p), p)
        rs = fp3_read(fp3_RS)
        self.assertIn("impl Machine for InitiativeProgressMachine", rs)
        self.assertRegex(rs, r'fn module\(&self\) -> &\'static str \{\s*"InitiativeProgress"')

    def test_no_unsafe_or_panics_outside_tests(self):
        prod = fp3_read(fp3_RS).split("#[cfg(test)]")[0]
        for bad in ("unsafe", "todo!", "unimplemented!", "panic!"):
            self.assertNotIn(bad, prod, bad)

    def test_every_lean_constructor_is_mentioned(self):
        lean = fp3_read(fp3_LEAN)
        rs = fp3_read(fp3_RS)
        found = 0
        for block, kind in re.findall(r"inductive (\w+) where\n((?:  \| .*\n)+)", lean) and \
                [(m[1], m[0]) for m in re.findall(r"inductive (\w+) where\n((?:  \| .*\n)+)", lean)]:
            for name in re.findall(r"\| (\w+)", block):
                found += 1
                camel = name[0].upper() + name[1:]
                self.assertRegex(rs, r"\b%s::%s\b" % (kind, camel), name)
        self.assertGreater(found, 0)

    def test_vector_test_asserts_the_count(self):
        n = len(json.loads(fp3_read(fp3_JSON))["vectors"])
        vt = fp3_read(fp3_VT)
        self.assertIn("InitiativeProgressMachine", vt)
        self.assertIn("assert_eq!(n, %d)" % n, vt)

    def test_python_reference_replays_all_vectors(self):
        vs = json.loads(fp3_read(fp3_JSON))["vectors"]
        self.assertEqual(len(vs), 35)
        for v in vs:
            st, eff = fp3_step(v["initial"], v["action"])
            self.assertEqual(st, v["expected"]["state"], v["id"])
            self.assertEqual(eff, v["expected"]["effects"], v["id"])


if __name__ == "__main__":
    unittest.main()
