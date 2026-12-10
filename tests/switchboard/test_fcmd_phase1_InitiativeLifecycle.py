"""Static checks of the Rust port of InitiativeLifecycle, and a python replay of its vectors."""
import json
import re
import unittest
from pathlib import Path

fl1_ROOT = Path(__file__).resolve().parents[2]
fl1_CRATE = fl1_ROOT / "crates" / "fleet-command-core"
fl1_RS = fl1_CRATE / "src" / "initiativelifecycle.rs"
fl1_VEC = fl1_CRATE / "tests" / "initiativelifecycle_vectors.rs"
fl1_LEAN = fl1_ROOT / "fsm" / "FleetCommandFsm" / "InitiativeLifecycle.lean"
fl1_JSON = fl1_ROOT / "fsm" / "FleetCommandFsm" / "vectors" / "InitiativeLifecycle.json"

# VECTOR DISAGREEMENTS: none found.
fl1_SKIP = set()
fl1_MUT = ("addDraft", "approveDraft", "edit", "enqueue", "dispatchNext", "complete")
fl1_FX = {"startDiscovery": "discoveryStarted", "finishDiscovery": "discoveryFinished",
          "markReady": "readied", "activate": "activated", "pause": "halted", "resume": "resumed",
          "finish": "closed"}
fl1_TO = {"startDiscovery": "discovery", "finishDiscovery": "draft", "markReady": "ready",
          "activate": "active", "pause": "paused", "resume": "active", "finish": "done"}
fl1_NEED = {"addDraft": "draft", "approveDraft": "draft", "startDiscovery": "draft",
            "finishDiscovery": "discovery", "markReady": "draft", "activate": "ready",
            "dispatchNext": "active", "pause": "active", "resume": "paused", "finish": "active"}


def fl1_e(k, n=None):
    return {"kind": k} if n is None else {"kind": k, "n": n}


def fl1_step(s, a):
    k, st, i = a["kind"], s["status"], a.get("id")
    ds = s["drafts"]
    n = dict(s)
    bad = (s, [fl1_e("badStatus")])
    if st in ("done", "cancelled"):
        return bad
    if k == "standingOrder":
        if a["word"] not in ("pause", "resume", "cancel"):
            return s, [fl1_e("notAnOrder")]
        return fl1_step(s, {"kind": a["word"]})
    if st == "discovery" and k in fl1_MUT:
        return s, [fl1_e("readOnly")]
    if k == "cancel":
        n.update(status="cancelled", queue=[], held=[], workers=[])
        return n, [fl1_e("stopped")] + [fl1_e("drained", w) for w in s["workers"]]
    if k == "edit":
        if a["etag"] != s["rev"]:
            return s, [fl1_e("conflict", s["rev"])]
        n.update(note=a["note"], rev=s["rev"] + 1)
        return n, [fl1_e("edited", s["rev"] + 1)]
    if k == "enqueue":
        if not any(d["id"] == i and d["approved"] for d in ds):
            return s, [fl1_e("unapproved", i)]
        if st != "active":
            return bad
        if i in s["queue"] + s["workers"] + s["ledger"]:
            return s, [fl1_e("duplicate", i)]
        n["queue"] = s["queue"] + [i]
        return n, [fl1_e("queued", i)]
    if k == "complete":
        if st not in ("active", "paused"):
            return bad
        if i not in s["workers"]:
            return s, [fl1_e("unknown", i)]
        n.update(workers=[w for w in s["workers"] if w != i], ledger=s["ledger"] + [i])
        return n, [fl1_e("completed", i)]
    if st != fl1_NEED[k]:
        return bad
    if k == "addDraft":
        if any(d["id"] == i for d in ds):
            return s, [fl1_e("duplicate", i)]
        n.update(rev=s["rev"] + 1, drafts=ds + [{"approved": False, "id": i}])
        return n, [fl1_e("draftAdded", i)]
    if k == "approveDraft":
        if not any(d["id"] == i for d in ds):
            return s, [fl1_e("unknown", i)]
        n.update(rev=s["rev"] + 1, drafts=[dict(d, approved=True) if d["id"] == i else d for d in ds])
        return n, [fl1_e("draftApproved", i)]
    if k == "markReady" and not any(d["approved"] for d in ds):
        return s, [fl1_e("notApproved")]
    if k == "dispatchNext":
        if not s["queue"]:
            return s, [fl1_e("emptyQueue")]
        n.update(queue=s["queue"][1:], workers=s["workers"] + s["queue"][:1])
        return n, [fl1_e("dispatched", s["queue"][0])]
    if k == "finish" and (s["queue"] or s["workers"]):
        return s, [fl1_e("notDrained")]
    if k == "pause":
        n.update(held=s["queue"], queue=[])
    if k == "resume":
        n.update(queue=s["held"], held=[])
    n["status"] = fl1_TO[k]
    return n, [fl1_e(fl1_FX[k])]


def fl1_strip_tests(src):
    i = src.find("#[cfg(test)]")
    return src if i < 0 else src[:i]


class fl1_TestFcmdPhase1InitiativeLifecycle(unittest.TestCase):
    def setUp(self):
        self.rs = fl1_RS.read_text()
        self.lean = fl1_LEAN.read_text()
        self.vectors = json.loads(fl1_JSON.read_text())["vectors"]

    def test_files_exist_and_implement_machine(self):
        for p in (fl1_RS, fl1_VEC):
            self.assertTrue(p.is_file(), str(p))
        self.assertIn("impl Machine for InitiativeLifecycleMachine", self.rs)
        self.assertRegex(self.rs, r'fn module\(&self\) -> &\'static str \{\s*"InitiativeLifecycle"')

    def test_no_forbidden_constructs_outside_tests(self):
        body = fl1_strip_tests(self.rs)
        for tok in ("unsafe", "todo!", "unimplemented!", "panic!"):
            self.assertNotIn(tok, body, tok)

    def test_every_lean_constructor_is_mentioned(self):
        body = fl1_strip_tests(self.rs)
        seen = 0
        for blk in re.findall(r"^inductive \w+ where\n((?:  \|.*\n)+)", self.lean, re.M):
            for line in blk.splitlines():
                head = line.strip()[1:].strip()
                names = [w for w in re.split(r"\s+\(.*|\s*$", head)[0].split("|")]
                for nm in names:
                    nm = nm.strip().split(" ")[0]
                    if nm:
                        seen += 1
                        pat = r"\b(?:Action|Effect|Status)::%s\b" % (nm[0].upper() + nm[1:])
                        self.assertRegex(body, pat, nm)
        self.assertGreater(seen, 30)

    def test_vector_test_asserts_the_count(self):
        t = fl1_VEC.read_text()
        self.assertIn("check_machine(&InitiativeLifecycleMachine)", t)
        self.assertIn("assert_eq!(n, %d)" % len(self.vectors), t)

    def test_python_reference_replays_all_vectors(self):
        for v in self.vectors:
            if v["id"] in fl1_SKIP:
                continue
            state, effects = fl1_step(v["initial"], v["action"])
            self.assertEqual({"state": state, "effects": effects}, v["expected"], v["id"])


if __name__ == "__main__":
    unittest.main()
