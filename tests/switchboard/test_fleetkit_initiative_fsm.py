"""Vectors, generator parity and bounded property searches for the InitiativeFsm slice."""
import itertools
import json
import os
import re
import sys
import unittest

fif_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if fif_ROOT not in sys.path:
    sys.path.insert(0, fif_ROOT)
from fleetkit.fsm4 import initiative as fif_I  # noqa: E402
import importlib.util  # noqa: E402

fif_LEAN = os.path.join(fif_ROOT, "fsm", "FleetKitFsm", "InitiativeFsm.lean")
fif_JSON = os.path.join(fif_ROOT, "fsm", "FleetKitFsm", "vectors", "InitiativeFsm.json")
fif_DOC = os.path.join(fif_ROOT, "docs", "plans", "initiative-fsm-interpretation.md")
fif_THEOREMS = ["no_silent_idle_when_unblocked", "auto_retire_when_all_krs_done", "bounded_self_wake_budget",
                "escalation_terminates_stall_loop", "dep_event_unblocks_automatically",
                "repo_sleeps_when_all_done_or_blocked", "sleeping_has_no_scheduled_wake"]
fif_SLEEP = {"kind": "sleep", "until": None, "timer_seconds": 0}
fif_FUTURE = ("wake", "schedule_self_wake", "escalate")


def fif_gen():
    spec = importlib.util.spec_from_file_location("fif_gen_mod", os.path.join(fif_ROOT, "tools", "fsm_vectors_initiative.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def fif_start(deps=(), krs=None, role="repo", phase=None):
    return {"role": role, "krs": dict(krs if krs is not None else {"a": "open", "b": "open"}), "deps": sorted(deps),
            "phase": phase or ("Waiting" if deps else "Active"), "strikes": 0, "budget_used": 0, "pending": False}


FIF_ALPHABET = [{"kind": "KrDone", "k": "a"}, {"kind": "KrReopened", "k": "a"}, {"kind": "KrBlocked", "k": "a"},
                {"kind": "KrUnblocked", "k": "a"}, {"kind": "KrAdded", "k": "c"}, {"kind": "DepAdded", "d": "d"},
                {"kind": "DepResolved", "d": "d"}, {"kind": "SelfWakeFired"},
                {"kind": "ProgressObserved", "progress": False}, {"kind": "ProgressObserved", "progress": True},
                {"kind": "WindowRolled"}, {"kind": "PersonReplied"}]
FIF_SMALL = [FIF_ALPHABET[i] for i in (0, 1, 2, 3, 4, 5, 6, 7, 8, 11)]


def fif_runs(start, depth=5):
    """Yield (before, event, after, effects) for every sequence of up to `depth` events."""
    for n in range(1, depth + 1):
        for seq in itertools.product(FIF_SMALL if n > 3 else FIF_ALPHABET, repeat=n):
            s = start
            for e in seq:
                s2, fx = fif_I.step(s, e)
                yield s, e, s2, fx
                s = s2


def fif_all_runs(depth=5):
    for role in ("repo", "lane"):
        for r in fif_runs(fif_start(role=role), depth):
            yield r


class TestFleetkitInitiativeFsm(unittest.TestCase):
    def setUp(self):
        with open(fif_JSON) as f:
            self.doc = json.load(f)
        self.vectors = self.doc["vectors"]

    def test_vector_count(self):
        self.assertGreaterEqual(len(self.vectors), 90)

    def test_envelope_and_shape(self):
        self.assertEqual(self.doc["module"], "InitiativeFsm")
        names = [v["name"] for v in self.vectors]
        self.assertEqual(len(names), len(set(names)))
        for v in self.vectors:
            for key in ("id", "name", "initial", "action", "expected"):
                self.assertIn(key, v)
            self.assertEqual(set(v["expected"]), {"state", "effects"})
            for e in v["expected"]["effects"]:
                self.assertIn("kind", e)

    def test_replay_every_vector(self):
        for v in self.vectors:
            s, fx = fif_I.step(v["initial"], v["action"])
            self.assertEqual(s, v["expected"]["state"], v["name"])
            self.assertEqual(fx, v["expected"]["effects"], v["name"])

    def test_every_event_in_every_phase_covered(self):
        seen = {(v["initial"]["phase"], v["action"]["kind"]) for v in self.vectors}
        for ph in fif_I.PHASES:
            for ev in fif_I.EVENTS:
                self.assertIn((ph, ev), seen)

    def test_both_roles_and_statuses_covered(self):
        self.assertEqual({v["initial"]["role"] for v in self.vectors}, set(fif_I.ROLES))
        used = {x for v in self.vectors for x in v["initial"]["krs"].values()}
        self.assertEqual(used, set(fif_I.STATUSES))

    def test_generator_matches_committed_file(self):
        with open(fif_JSON) as f:
            self.assertEqual(fif_gen().render(), f.read())

    def test_step_does_not_mutate_input(self):
        s = fif_start()
        before = json.dumps(s, sort_keys=True)
        for e in FIF_ALPHABET:
            fif_I.step(s, e)
        self.assertEqual(before, json.dumps(s, sort_keys=True))

    def test_strike_limit_is_two(self):
        self.assertEqual(fif_I.PARAMS["STRIKE_LIMIT"], 2)

    def test_prop_no_silent_idle(self):
        for _, _, s2, fx in fif_all_runs():
            if s2["phase"] == "Active" and not s2["deps"] and "open" in s2["krs"].values():
                self.assertTrue(s2["pending"] or any(e["kind"] in fif_FUTURE for e in fx))

    def test_prop_auto_retire_lane(self):
        for _, _, s2, fx in fif_all_runs():
            if s2["role"] == "lane" and s2["krs"] and all(v == "done" for v in s2["krs"].values()):
                self.assertEqual(s2["phase"], "Retired")
        s, fx = fif_I.step(fif_start(deps=["d"], krs={"a": "done", "b": "open"}, role="lane"),
                           {"kind": "KrDone", "k": "b"})
        self.assertEqual((s["phase"], fx), ("Retired", [{"kind": "retire"}]))

    def test_prop_repo_sleeps_never_retires(self):
        checked = 0
        for s, e, s2, fx in fif_runs(fif_start(role="repo", krs={"a": "open"}), 4):
            self.assertNotEqual(s2["phase"], "Retired")
            if s["phase"] != "Sleeping" and s2["krs"] and "open" not in s2["krs"].values() \
                   :
                self.assertEqual((s2["phase"], fx), ("Sleeping", [fif_SLEEP]))
                checked += 1
        self.assertGreater(checked, 0)
        s, fx = fif_I.step(fif_start(krs={"a": "done", "b": "blocked_human"}), {"kind": "WindowRolled"})
        self.assertEqual((s["phase"], fx), ("Sleeping", [fif_SLEEP]))

    def test_lane_blocked_sleeps_not_retires(self):
        s, fx = fif_I.step(fif_start(krs={"a": "done", "b": "open"}, role="lane"), {"kind": "KrBlocked", "k": "b"})
        self.assertEqual((s["phase"], fx), ("Sleeping", [fif_SLEEP]))

    def test_same_krs_lane_retires_repo_sleeps(self):
        krs = {"a": "done", "b": "open"}
        e = {"kind": "KrDone", "k": "b"}
        self.assertEqual(fif_I.step(fif_start(krs=krs, role="lane"), e)[0]["phase"], "Retired")
        self.assertEqual(fif_I.step(fif_start(krs=krs, role="repo"), e)[0]["phase"], "Sleeping")

    def test_sleep_effect_serialisation(self):
        self.assertEqual(json.dumps(fif_I.SLEEP, sort_keys=True), '{"kind": "sleep", "timer_seconds": 0, "until": null}')

    def test_prop_sleeping_has_no_scheduled_wake(self):
        for s, e, s2, fx in fif_all_runs(5):
            if s2["phase"] == "Sleeping":
                self.assertFalse(s2["pending"])
                self.assertFalse(any(x["kind"] == "schedule_self_wake" or x.get("channel") == "SelfScheduled" for x in fx))
            if s["phase"] == "Sleeping" and e["kind"] in ("SelfWakeFired", "ProgressObserved"):
                self.assertEqual((s2["phase"], fx), ("Sleeping", [{"kind": "noop"}]))

    def test_wake_from_sleep_by_each_event(self):
        base = fif_start(krs={"a": "blocked_human", "b": "done"}, phase="Sleeping")
        for e in ({"kind": "KrReopened", "k": "b"}, {"kind": "KrUnblocked", "k": "a"}, {"kind": "KrAdded", "k": "c"},
                  {"kind": "DepAdded", "d": "d"}, {"kind": "PersonReplied"}):
            s, fx = fif_I.step(base, e)
            self.assertIn(s["phase"], ("Active", "Waiting"), e)
            self.assertIn({"kind": "wake", "channel": "Targeted"}, fx)
        s, fx = fif_I.step(fif_start(deps=["d"], krs=base["krs"], phase="Sleeping"), {"kind": "DepResolved", "d": "d"})
        self.assertEqual(s["phase"], "Active")
        self.assertIn({"kind": "wake", "channel": "Targeted"}, fx)

    def test_prop_bounded_self_wake_budget(self):
        budget = fif_I.PARAMS["SELF_WAKE_BUDGET"]
        for n in range(1, 6):
            for seq in itertools.product(FIF_ALPHABET, repeat=n):
                if any(e["kind"] == "WindowRolled" for e in seq):
                    continue
                s, count = fif_start(), 0
                for e in seq:
                    s, fx = fif_I.step(s, e)
                    count += sum(1 for x in fx if x.get("channel") == "SelfScheduled")
                self.assertLessEqual(count, budget)

    def test_prop_escalation_terminates_stall_loop(self):
        s = fif_start()
        s["pending"] = True
        escalations = 0
        for _ in range(10):
            s, fx = fif_I.step(s, {"kind": "ProgressObserved", "progress": False})
            escalations += sum(1 for x in fx if x["kind"] == "escalate")
        self.assertEqual(escalations, 1)
        for e in ({"kind": "SelfWakeFired"}, {"kind": "ProgressObserved", "progress": False}):
            s2, fx = fif_I.step(s, e)
            self.assertEqual(fx, [{"kind": "noop"}])
        s2, fx = fif_I.step(s, {"kind": "PersonReplied"})
        self.assertEqual(s2["phase"], "Active")

    def test_prop_dep_event_unblocks(self):
        for s, e, s2, fx in fif_runs(fif_start(deps=["d"]), 4):
            if s["phase"] == "Waiting" and s["deps"] == ["d"] and e == {"kind": "DepResolved", "d": "d"} \
                    and "open" in s["krs"].values():
                self.assertEqual(s2["phase"], "Active")
                self.assertIn({"kind": "wake", "channel": "Targeted"}, fx)

    def test_retired_is_absorbing(self):
        s = fif_start(krs={"a": "done"}, role="lane", phase="Retired")
        for e in FIF_ALPHABET:
            s2, fx = fif_I.step(s, e)
            self.assertEqual(s2, s)
            self.assertEqual(fx, [{"kind": "noop"}])

    def test_kr_status_transitions(self):
        s = fif_start()
        s, _ = fif_I.step(s, {"kind": "KrBlocked", "k": "a"})
        self.assertEqual(s["krs"]["a"], "blocked_human")
        s, _ = fif_I.step(s, {"kind": "KrUnblocked", "k": "a"})
        self.assertEqual(s["krs"]["a"], "open")
        s, _ = fif_I.step(s, {"kind": "KrAdded", "k": "z"})
        self.assertEqual(s["krs"]["z"], "open")

    def test_lean_names_check_only_not_a_proof(self):
        with open(fif_LEAN) as f:
            text = f.read()
        for name in fif_THEOREMS:
            self.assertRegex(text, r"theorem " + name + r"\b")
            self.assertIn("-- PENDING PROOF: " + name, text)
        for line in text.splitlines():
            if re.search(r"\bsorry\b", line):
                self.assertIn("-- PENDING PROOF", line)

    def test_doc_lists_assumptions_and_cancels_rust_port(self):
        with open(fif_DOC) as f:
            text = f.read()
        self.assertGreaterEqual(len(re.findall(r"^ASSUMED: .+\(reason: .+\)", text, re.M)), 10)
        self.assertIn("the owner's kernel architecture order", text)
        for name in fif_THEOREMS:
            self.assertIn(name, text)
        self.assertLessEqual(len(text.splitlines()), 100)


if __name__ == "__main__":
    unittest.main()
