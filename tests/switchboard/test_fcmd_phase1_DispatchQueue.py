"""Static checks of the Rust port of DispatchQueue plus a python reference replay of its vectors.

The Lean file is the source; the python step below is only a check.
"""
import json
import os
import re
import unittest

fq3_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
fq3_RS = os.path.join(fq3_ROOT, "crates", "fleet-command-core", "src", "dispatchqueue.rs")
fq3_VT = os.path.join(fq3_ROOT, "crates", "fleet-command-core", "tests", "dispatchqueue_vectors.rs")
fq3_LEAN = os.path.join(fq3_ROOT, "fsm", "FleetCommandFsm", "DispatchQueue.lean")
fq3_JSON = os.path.join(fq3_ROOT, "fsm", "FleetCommandFsm", "vectors", "DispatchQueue.json")

# VECTOR DISAGREEMENTS: none found; every vector agrees with the reading of the Lean step.
fq3_SKIP = set()


def fq3_read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def fq3_ins(x, q):
    for i, y in enumerate(q):
        if y["prio"] < x["prio"]:
            return q[:i] + [x] + q[i:]
    return q + [x]


def fq3_step(state, a):
    q, seen = state["queue"], state["seen"]
    c = a["cid"]
    k = a["kind"]
    if k == "dispatch":
        if c in seen:
            return state, [{"kind": "duplicate", "cid": c}]
        item = {"cid": c, "prio": a["prio"], "target": a["target"]}
        return {"queue": fq3_ins(item, q), "seen": [c] + seen}, [{"kind": "accepted", "cid": c}]
    old = [i for i in q if i["cid"] == c]
    if not old:
        return state, [{"kind": "notFound", "cid": c}]
    rest = [i for i in q if i["cid"] != c]
    if k == "setPriority":
        item = {"cid": c, "prio": a["prio"], "target": old[0]["target"]}
        return {"queue": fq3_ins(item, rest), "seen": seen}, [{"kind": "reprioritized", "cid": c}]
    if k == "cancel":
        return {"queue": rest, "seen": seen}, [{"kind": "cancelled", "cid": c}]
    raise ValueError(k)


class fq3_TestDispatchQueueRustPort(unittest.TestCase):
    def test_files_exist_and_shape(self):
        for p in (fq3_RS, fq3_VT, os.path.join(fq3_ROOT, "tests", "switchboard", "test_fcmd_phase1_DispatchQueue.py")):
            self.assertTrue(os.path.isfile(p), p)
        rs = fq3_read(fq3_RS)
        self.assertIn("impl Machine for DispatchQueueMachine", rs)
        self.assertRegex(rs, r'fn module\(&self\) -> &\'static str \{\s*"DispatchQueue"')

    def test_no_unsafe_or_panics_outside_tests(self):
        prod = fq3_read(fq3_RS).split("#[cfg(test)]")[0]
        for bad in ("unsafe", "todo!", "unimplemented!", "panic!"):
            self.assertNotIn(bad, prod, bad)

    def test_every_lean_constructor_is_mentioned(self):
        lean = fq3_read(fq3_LEAN)
        rs = fq3_read(fq3_RS)
        found = 0
        for block in re.findall(r"inductive \w+ where\n((?:  \| .*\n)+)", lean):
            for name in re.findall(r"  \| (\w+)", block):
                found += 1
                camel = name[0].upper() + name[1:]
                self.assertRegex(rs, r"\b(Action|Effect|Target)::%s\b" % camel, name)
        self.assertGreater(found, 0)

    def test_vector_test_asserts_the_count(self):
        n = len(json.loads(fq3_read(fq3_JSON))["vectors"])
        vt = fq3_read(fq3_VT)
        self.assertIn("DispatchQueueMachine", vt)
        self.assertIn("assert_eq!(n, %d)" % n, vt)

    def test_python_reference_replays_all_vectors(self):
        vs = json.loads(fq3_read(fq3_JSON))["vectors"]
        self.assertGreater(len(vs), 0)
        for v in vs:
            if v["id"] in fq3_SKIP:
                continue
            st, eff = fq3_step(v["initial"], v["action"])
            self.assertEqual(st, v["expected"]["state"], v["id"])
            self.assertEqual(eff, v["expected"]["effects"], v["id"])


if __name__ == "__main__":
    unittest.main()
