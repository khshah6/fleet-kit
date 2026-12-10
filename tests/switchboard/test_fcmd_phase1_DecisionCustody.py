"""Static checks of the Rust port of DecisionCustody plus a python reference replay of its vectors.

The Lean file is the source; the python step below is only a check.
"""
import json
import os
import re
import unittest

fd3_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
fd3_RS = os.path.join(fd3_ROOT, "crates", "fleet-command-core", "src", "decisioncustody.rs")
fd3_VT = os.path.join(fd3_ROOT, "crates", "fleet-command-core", "tests", "decisioncustody_vectors.rs")
fd3_LEAN = os.path.join(fd3_ROOT, "fsm", "FleetCommandFsm", "DecisionCustody.lean")
fd3_JSON = os.path.join(fd3_ROOT, "fsm", "FleetCommandFsm", "vectors", "DecisionCustody.json")

# VECTOR DISAGREEMENTS: none found; every vector agrees with the reading of the Lean step.
fd3_SKIP = set()


def fd3_read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def fd3_step(state, a):
    t = a["tier"]
    x = state[t]
    orders = state["orders"]
    has = lambda tier, topic: {"tier": tier, "topic": topic} in orders
    slot, new_orders, eff = x, orders, None
    if a["kind"] == "raise":
        if has(t, a["topic"]):
            eff = "suppressed"
        elif x is None:
            slot, eff = {"submitted": False, "topic": a["topic"], "ver": 0}, "raised"
        else:
            eff = "occupied"
    elif x is None:
        eff = "notFound"
    elif a["kind"] == "submit":
        if x["submitted"]:
            eff = "alreadySubmitted"
        elif x["ver"] == a["ver"]:
            slot, eff = {"submitted": True, "topic": x["topic"], "ver": x["ver"] + 1}, "submitted"
        else:
            eff = "stale"
    elif a["kind"] == "preventRepeat":
        if not x["submitted"]:
            eff = "notSubmitted"
        elif has(t, x["topic"]):
            eff = "alreadyCodified"
        else:
            new_orders, eff = [{"tier": t, "topic": x["topic"]}] + orders, "codified"
    else:
        raise ValueError(a["kind"])
    new = dict(state)
    new[t] = slot
    new["orders"] = new_orders
    return new, [{"kind": eff, "tier": t}]


class fd3_TestDecisionCustodyRustPort(unittest.TestCase):
    def test_files_exist_and_shape(self):
        for p in (fd3_RS, fd3_VT, os.path.join(fd3_ROOT, "tests", "switchboard", "test_fcmd_phase1_DecisionCustody.py")):
            self.assertTrue(os.path.isfile(p), p)
        rs = fd3_read(fd3_RS)
        self.assertIn("impl Machine for DecisionCustodyMachine", rs)
        self.assertRegex(rs, r'fn module\(&self\) -> &\'static str \{\s*"DecisionCustody"')

    def test_no_unsafe_or_panics_outside_tests(self):
        rs = fd3_read(fd3_RS)
        prod = rs.split("#[cfg(test)]")[0]
        for bad in ("unsafe", "todo!", "unimplemented!", "panic!"):
            self.assertNotIn(bad, prod, bad)

    def test_every_lean_constructor_is_mentioned(self):
        lean = fd3_read(fd3_LEAN)
        rs = fd3_read(fd3_RS)
        found = 0
        for block in re.findall(r"inductive \w+ where\n((?:  \| .*\n)+)", lean):
            for name in re.findall(r"  \| (\w+)", block):
                found += 1
                camel = name[0].upper() + name[1:]
                self.assertRegex(rs, r"\b(Action|Effect|Tier)::%s\b" % camel, name)
        self.assertGreater(found, 0)

    def test_vector_test_asserts_the_count(self):
        n = len(json.loads(fd3_read(fd3_JSON))["vectors"])
        vt = fd3_read(fd3_VT)
        self.assertIn("DecisionCustodyMachine", vt)
        self.assertIn("assert_eq!(n, %d)" % n, vt)

    def test_python_reference_replays_all_vectors(self):
        vs = json.loads(fd3_read(fd3_JSON))["vectors"]
        self.assertGreater(len(vs), 0)
        for v in vs:
            if v["id"] in fd3_SKIP:
                continue
            st, eff = fd3_step(v["initial"], v["action"])
            self.assertEqual(st, v["expected"]["state"], v["id"])
            self.assertEqual(eff, v["expected"]["effects"], v["id"])


if __name__ == "__main__":
    unittest.main()
