"""ScopedCosThread Rust port (Fleet Command Phase 1): static checks of the Rust files and a python replay of the vectors.

The Lean file is the source. `ft1_step` is a small second reading of it that only checks the vectors.
"""
import json
import re
import unittest
from pathlib import Path

ft1_REPO = Path(__file__).resolve().parents[2]
ft1_CRATE = ft1_REPO / "crates" / "fleet-command-core"
ft1_RS = ft1_CRATE / "src" / "scopedcosthread.rs"
ft1_VEC_RS = ft1_CRATE / "tests" / "scopedcosthread_vectors.rs"
ft1_LEAN = ft1_REPO / "fsm" / "FleetCommandFsm" / "ScopedCosThread.lean"
ft1_JSON = ft1_REPO / "fsm" / "FleetCommandFsm" / "vectors" / "ScopedCosThread.json"

# VECTOR DISAGREEMENTS: none (all vectors agree with the reading below).


def ft1_step(state, act):
    ds = state["drafts"]
    found = next((d for d in ds if d["id"] == act["id"]), None)
    kind = act["kind"]

    def refuse(reason):
        return state, [{"effect": "refused", "reason": reason}]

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


class ft1_TestScopedCosThreadPort(unittest.TestCase):
    def setUp(self):
        self.rs = ft1_RS.read_text(encoding="utf-8")
        self.vectors = json.loads(ft1_JSON.read_text(encoding="utf-8"))["vectors"]

    def test_files_exist_and_machine_shape(self):
        for p in (ft1_RS, ft1_VEC_RS, ft1_LEAN):
            self.assertTrue(p.is_file(), str(p))
        self.assertIn("impl Machine for ScopedCosThreadMachine", self.rs)
        self.assertRegex(self.rs, r'fn module\(&self\) -> &\'static str \{\s*"ScopedCosThread"')

    def test_no_unsafe_or_panics_outside_tests(self):
        code = self.rs.split("#[cfg(test)]")[0]
        for tok in ("unsafe", "todo!", "unimplemented!", "panic!"):
            self.assertNotIn(tok, code, tok)

    def test_every_lean_constructor_is_mentioned(self):
        lean = ft1_LEAN.read_text(encoding="utf-8")
        low = self.rs.lower()
        names = []
        for block in re.findall(r"^inductive \w+ where\n(.*?)\n  deriving", lean, re.M | re.S):
            names += re.findall(r"^  \| (\w+)", block, re.M)
        self.assertTrue(names)
        for n in names:
            self.assertIn(n.lower(), low, n)

    def test_vector_test_asserts_the_count(self):
        text = ft1_VEC_RS.read_text(encoding="utf-8")
        self.assertIn("check_machine(&ScopedCosThreadMachine)", text)
        self.assertIn("assert_eq!(n, %d)" % len(self.vectors), text)

    def test_python_reference_replays_all_vectors(self):
        seen = 0
        for v in self.vectors:
            state, effects = ft1_step(v["initial"], v["action"])
            self.assertEqual(state, v["expected"]["state"], v["id"])
            self.assertEqual(effects, v["expected"]["effects"], v["id"])
            seen += 1
        self.assertEqual(seen, len(self.vectors))


if __name__ == "__main__":
    unittest.main()
