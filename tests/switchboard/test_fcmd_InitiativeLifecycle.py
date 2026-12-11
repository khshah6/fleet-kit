"""Static and behavioural checks of fsm/FleetCommandFsm/InitiativeLifecycle.lean and its vectors.

The Lean file is the source; the python reference below only checks the vectors.
"""
import json
import re
import unittest
from pathlib import Path

fcl_ROOT = Path(__file__).resolve().parents[2]
fcl_LEAN = fcl_ROOT / "fsm" / "FleetCommandFsm" / "InitiativeLifecycle.lean"
fcl_JSON = fcl_ROOT / "fsm" / "FleetCommandFsm" / "vectors" / "InitiativeLifecycle.json"
fcl_THEOREMS = ["discovery_is_read_only", "pause_stops_new_dispatches", "resume_restores_exact_queue",
                "cancel_is_terminal_and_drains_workers", "cancel_preserves_completed_ledger",
                "unapproved_draft_never_dispatches", "optimistic_etag_prevents_clobber",
                "standing_order_exact_words"]
fcl_MUT = {"addDraft", "approveDraft", "edit", "enqueue", "dispatchNext", "complete"}


def fcl_e(k, n=None):
    return {"kind": k} if n is None else {"kind": k, "n": n}


def fcl_step(s, a):
    k, st, ds, i = a["kind"], s["status"], s["drafts"], a.get("id")
    bad, n = (s, [fcl_e("badStatus")]), dict(s)
    if st in ("done", "cancelled"):
        return bad
    if k == "standingOrder":
        if a["word"] not in ("pause", "resume", "cancel"):
            return s, [fcl_e("notAnOrder")]
        return fcl_step(s, {"kind": a["word"]})
    if st == "discovery" and k in fcl_MUT:
        return s, [fcl_e("readOnly")]
    if k == "cancel":
        n.update(status="cancelled", queue=[], held=[], workers=[])
        return n, [fcl_e("stopped")] + [fcl_e("drained", w) for w in s["workers"]]
    if k == "edit":
        if a["etag"] != s["rev"]:
            return s, [fcl_e("conflict", s["rev"])]
        n.update(note=a["note"], rev=s["rev"] + 1)
        return n, [fcl_e("edited", s["rev"] + 1)]
    if k == "enqueue":
        if not any(d["id"] == i and d["approved"] for d in ds):
            return s, [fcl_e("unapproved", i)]
        if st != "active":
            return bad
        if i in s["queue"] + s["workers"] + s["ledger"]:
            return s, [fcl_e("duplicate", i)]
        n.update(queue=s["queue"] + [i])
        return n, [fcl_e("queued", i)]
    if k == "complete":
        if st not in ("active", "paused"):
            return bad
        if i not in s["workers"]:
            return s, [fcl_e("unknown", i)]
        n.update(workers=[w for w in s["workers"] if w != i], ledger=s["ledger"] + [i])
        return n, [fcl_e("completed", i)]
    need = {"addDraft": "draft", "approveDraft": "draft", "startDiscovery": "draft", "finishDiscovery": "discovery",
            "markReady": "draft", "activate": "ready", "dispatchNext": "active", "pause": "active",
            "resume": "paused", "finish": "active"}
    if st != need[k]:
        return bad
    if k == "addDraft" or k == "approveDraft":
        if (k == "addDraft") == any(d["id"] == i for d in ds):
            return s, [fcl_e("duplicate" if k == "addDraft" else "unknown", i)]
        n["rev"] = s["rev"] + 1
        n["drafts"] = ds + [{"approved": False, "id": i}] if k == "addDraft" else [
            dict(d, approved=True) if d["id"] == i else d for d in ds]
        return n, [fcl_e("draftAdded" if k == "addDraft" else "draftApproved", i)]
    if k == "markReady" and not any(d["approved"] for d in ds):
        return s, [fcl_e("notApproved")]
    if k == "dispatchNext":
        if not s["queue"]:
            return s, [fcl_e("emptyQueue")]
        n.update(queue=s["queue"][1:], workers=s["workers"] + s["queue"][:1])
        return n, [fcl_e("dispatched", s["queue"][0])]
    if k == "finish" and (s["queue"] or s["workers"]):
        return s, [fcl_e("notDrained")]
    if k == "pause":
        n.update(held=s["queue"], queue=[])
    if k == "resume":
        n.update(queue=s["held"], held=[])
    to = {"startDiscovery": "discovery", "finishDiscovery": "draft", "markReady": "ready", "activate": "active",
          "pause": "paused", "resume": "active", "finish": "done"}
    fx = {"startDiscovery": "discoveryStarted", "finishDiscovery": "discoveryFinished", "markReady": "readied",
          "activate": "activated", "pause": "halted", "resume": "resumed", "finish": "closed"}
    n["status"] = to[k]
    return n, [fcl_e(fx[k])]


def fcl_lean_state(s):
    ds = ", ".join("{ id := %d, approved := %s }" % (d["id"], "true" if d["approved"] else "false")
                   for d in s["drafts"])
    ls = lambda xs: "[%s]" % ", ".join(map(str, xs))
    return ("{ status := .%s, rev := %d, note := %d, drafts := [%s], queue := %s, held := %s, workers := %s, "
            "ledger := %s }") % (s["status"], s["rev"], s["note"], ds, ls(s["queue"]), ls(s["held"]),
                                   ls(s["workers"]), ls(s["ledger"]))


def fcl_lean_action(a):
    k = a["kind"]
    if k == "standingOrder":
        return '.standingOrder "%s"' % a["word"]
    if k == "edit":
        return ".edit %d %d" % (a["etag"], a["note"])
    return ".%s %d" % (k, a["id"]) if "id" in a else ".%s" % k


def fcl_lean_vector(v):
    effs = ", ".join(".%s %d" % (e["kind"], e["n"]) if "n" in e else ".%s" % e["kind"]
                     for e in v["expected"]["effects"])
    return ('  { id := "%s", initial := %s,\n    action := (%s),\n    state := %s,\n    effects := [%s] }'
            % (v["id"], fcl_lean_state(v["initial"]), fcl_lean_action(v["action"]),
               fcl_lean_state(v["expected"]["state"]), effs))


class fcl_TestFcmdInitiativeLifecycle(unittest.TestCase):
    def setUp(self):
        self.text = fcl_LEAN.read_text()
        self.raw = fcl_JSON.read_text()
        self.obj = json.loads(self.raw)

    def test_lean_theorems_and_tokens(self):
        # Names only: the proofs are compiled by the CI job fsm-proofs, not here.
        self.assertNotIn("PENDING PROOF", self.text)
        for name in fcl_THEOREMS:
            self.assertRegex(self.text, r"theorem %s\b" % name)
        for tok in ["sorry", "admit", "native_decide", "axiom", "partial", "unsafe"]:
            self.assertIsNone(re.search(r"\b%s\b" % tok, self.text), tok)
        self.assertTrue(self.text.isascii())
        self.assertIn("theorem vectors_count : vectors.length = 45", self.text)

    def test_json_shape_and_determinism(self):
        self.assertEqual(self.raw, json.dumps(self.obj, indent=2, sort_keys=True) + "\n")
        self.assertTrue(self.raw.isascii())
        vs = self.obj["vectors"]
        self.assertEqual(self.obj["module"], "InitiativeLifecycle")
        self.assertEqual([v["id"] for v in vs], ["InitiativeLifecycle-%03d" % n for n in range(1, 46)])
        for v in vs:
            self.assertIn("initial", v)
            self.assertIn("action", v)
            self.assertIn("state", v["expected"])
            self.assertIn("effects", v["expected"])
        for name in fcl_THEOREMS:
            self.assertTrue(any(name in v["name"] for v in vs), name)

    def test_vectors_match_reference_and_invariants(self):
        for v in self.obj["vectors"]:
            state, effects = fcl_step(v["initial"], v["action"])
            self.assertEqual({"state": state, "effects": effects}, v["expected"], v["id"])
            self.assertTrue(effects, v["id"])
            if v["initial"]["status"] == "discovery" and v["action"]["kind"] in fcl_MUT:
                self.assertEqual(state, v["initial"], v["id"])  # discovery_is_read_only
            if v["action"]["kind"] == "cancel":
                self.assertEqual(state["status"], "cancelled")
                self.assertEqual((state["workers"], state["queue"]), ([], []))
                self.assertEqual(state["ledger"], v["initial"]["ledger"])
                for a in ({"kind": "addDraft", "id": 7}, {"kind": "activate"}, {"kind": "resume"}):
                    self.assertEqual(fcl_step(state, a)[0], state)  # terminal
            if v["action"]["kind"] == "pause" and effects[0]["kind"] == "halted":
                back, _ = fcl_step(state, {"kind": "resume"})
                self.assertEqual(back["queue"], v["initial"]["queue"])  # exact queue
                self.assertEqual(fcl_step(state, {"kind": "dispatchNext"})[0], state)

    def test_lean_vectors_are_the_json_vectors(self):
        for v in self.obj["vectors"]:
            self.assertIn(fcl_lean_vector(v), self.text, v["id"])
        self.assertEqual(self.text.count('{ id := "InitiativeLifecycle-'), 45)

    def test_every_rule_covered(self):
        kinds = {e["kind"] for v in self.obj["vectors"] for e in v["expected"]["effects"]}
        want = {"draftAdded", "draftApproved", "edited", "conflict", "discoveryStarted", "discoveryFinished",
                "readied", "activated", "queued", "dispatched", "completed", "halted", "resumed", "closed",
                "stopped", "drained", "readOnly", "badStatus", "duplicate", "unknown", "notApproved",
                "unapproved", "emptyQueue", "notDrained", "notAnOrder"}
        self.assertEqual(kinds, want)
        words = {v["action"]["word"] for v in self.obj["vectors"] if v["action"]["kind"] == "standingOrder"}
        self.assertTrue({"pause", "resume", "cancel"} <= words and len(words) > 3)


if __name__ == "__main__":
    unittest.main()
