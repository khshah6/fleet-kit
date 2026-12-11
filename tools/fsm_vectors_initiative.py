#!/usr/bin/env python3
"""Write fsm/FleetKitFsm/vectors/InitiativeFsm.json from fleetkit/fsm4/initiative.py (deterministic).

Envelope as the Fleet Command vector files: {"module", "vectors": [{id, name, initial, action, expected}]}.
Parameters are the defaults of initiative.PARAMS (budget 3, strike limit 2).
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from fleetkit.fsm4 import initiative as I  # noqa: E402

OUT = os.path.join(ROOT, "fsm", "FleetKitFsm", "vectors", "InitiativeFsm.json")
OPEN2 = {"k1": "open", "k2": "open"}
SLEEPY = {"k1": "blocked_human", "k2": "done"}
DONE2 = {"k1": "done", "k2": "done"}


def st(phase, role="repo", krs=None, deps=(), strikes=0, used=0, pending=False):
    return {"role": role, "krs": dict(krs if krs is not None else OPEN2), "deps": sorted(deps), "phase": phase,
            "strikes": strikes, "budget_used": used, "pending": pending}


def ev(kind, **kw):
    e = {"kind": kind}
    e.update(kw)
    return e


EVENTS = [ev("KrDone", k="k1"), ev("KrReopened", k="k1"), ev("KrBlocked", k="k1"), ev("KrUnblocked", k="k1"),
          ev("KrAdded", k="k3"), ev("DepAdded", d="d2"), ev("DepResolved", d="d1"), ev("SelfWakeFired"),
          ev("ProgressObserved", progress=True), ev("ProgressObserved", progress=False), ev("WindowRolled"),
          ev("PersonReplied")]


def phase_states(role):
    out = {
        "active": st("Active", role, pending=True),
        "waiting": st("Waiting", role, deps=["d1"]),
        "escalated": st("Escalated", role, deps=["d1"], strikes=2),
        "sleeping": st("Sleeping", role, krs=SLEEPY, deps=["d1"]),
    }
    if role == "lane":
        out["retired"] = st("Retired", role, krs=DONE2)
    return out


def cases():
    out = []
    for role in I.ROLES:
        for pn, s in sorted(phase_states(role).items()):
            for e in EVENTS:
                tag = e["kind"] + ("_" + str(e["progress"]).lower() if "progress" in e else "")
                out.append(("matrix_%s_%s_%s" % (role, pn, tag), s, e))
    two = {"k1": "done", "k2": "open"}
    out += [
        ("budget_exactly_exhausted_last_self_wake", st("Active", used=2, pending=True), ev("SelfWakeFired")),
        ("budget_exhausted_falls_back_to_progress", st("Active", used=3, pending=True), ev("SelfWakeFired")),
        ("budget_window_roll_restores", st("Active", used=3, pending=True), ev("WindowRolled")),
        ("strike_1_no_escalation", st("Active", pending=True), ev("ProgressObserved", progress=False)),
        ("strike_2_escalates", st("Active", strikes=1, pending=True), ev("ProgressObserved", progress=False)),
        ("progress_resets_strikes", st("Active", strikes=1, pending=True), ev("ProgressObserved", progress=True)),
        ("last_dep_resolved_unblocks", st("Waiting", deps=["d1"]), ev("DepResolved", d="d1")),
        ("non_last_dep_resolved_stays_waiting", st("Waiting", deps=["d1", "d2"]), ev("DepResolved", d="d1")),
        ("unknown_dep_resolved_is_noop", st("Waiting", deps=["d1"]), ev("DepResolved", d="zz")),
        ("duplicate_dep_added", st("Waiting", deps=["d1"]), ev("DepAdded", d="d1")),
        ("empty_kr_set_never_sleeps_repo", st("Active", krs={}, pending=True), ev("WindowRolled")),
        ("empty_kr_set_never_retires_lane", st("Active", "lane", krs={}, pending=True), ev("WindowRolled")),
        ("empty_kr_set_kr_done_repo_sleeps", st("Active", krs={}, pending=True), ev("KrDone", k="k1")),
        ("empty_kr_set_kr_done_lane_retires", st("Active", "lane", krs={}, pending=True), ev("KrDone", k="k1")),
        ("same_krs_lane_retires", st("Active", "lane", krs=two, pending=True), ev("KrDone", k="k2")),
        ("same_krs_repo_sleeps", st("Active", "repo", krs=two, pending=True), ev("KrDone", k="k2")),
        ("lane_retires_despite_deps", st("Waiting", "lane", krs=two, deps=["d1"]), ev("KrDone", k="k2")),
        ("lane_retires_when_escalated", st("Escalated", "lane", krs=two, strikes=2), ev("KrDone", k="k2")),
        ("repo_sleeps_when_escalated", st("Escalated", "repo", krs=two, strikes=2), ev("KrDone", k="k2")),
        ("repo_all_blocked_sleeps", st("Active", krs={"k1": "blocked_human", "k2": "open"}, pending=True),
         ev("KrBlocked", k="k2")),
        ("lane_all_blocked_sleeps", st("Active", "lane", krs={"k1": "blocked_human", "k2": "open"}, pending=True),
         ev("KrBlocked", k="k2")),
        ("lane_done_and_blocked_sleeps", st("Active", "lane", krs={"k1": "done", "k2": "open"}, pending=True),
         ev("KrBlocked", k="k2")),
        ("blocked_unknown_kr_ignored", st("Active", pending=True), ev("KrBlocked", k="zz")),
        ("blocked_done_kr_ignored", st("Active", krs=two, pending=True), ev("KrBlocked", k="k1")),
        ("unblocked_open_kr_ignored", st("Active", pending=True), ev("KrUnblocked", k="k1")),
        ("kr_added_existing_unchanged", st("Active", pending=True), ev("KrAdded", k="k1")),
        ("retired_absorbs_kr_reopened", st("Retired", "lane", krs=DONE2), ev("KrReopened", k="k1")),
        ("person_reply_with_deps_waits", st("Escalated", deps=["d1"], strikes=2), ev("PersonReplied")),
        ("escalated_self_wake_silent", st("Escalated", strikes=2), ev("SelfWakeFired")),
        ("escalated_progress_does_not_reescalate", st("Escalated", strikes=2), ev("ProgressObserved", progress=False)),
        ("waiting_self_wake_silent", st("Waiting", deps=["d1"]), ev("SelfWakeFired")),
        ("active_dep_added_waits", st("Active", pending=True), ev("DepAdded", d="d1")),
        ("kr_reopened_unknown_kr_is_ignored", st("Active", pending=True), ev("KrReopened", k="zz")),
        ("active_without_pending_gets_a_wake", st("Active"), ev("WindowRolled")),
        ("sleep_wake_kr_reopened", st("Sleeping", krs=SLEEPY), ev("KrReopened", k="k2")),
        ("sleep_wake_kr_unblocked", st("Sleeping", krs=SLEEPY), ev("KrUnblocked", k="k1")),
        ("sleep_wake_kr_added", st("Sleeping", krs=SLEEPY), ev("KrAdded", k="k3")),
        ("sleep_wake_kr_unblocked_with_deps_waits", st("Sleeping", krs=SLEEPY, deps=["d1"]), ev("KrUnblocked", k="k1")),
        ("sleep_kr_done_still_none_open_stays", st("Sleeping", krs=SLEEPY), ev("KrDone", k="k1")),
        ("sleep_kr_blocked_still_none_open_stays", st("Sleeping", krs=SLEEPY), ev("KrBlocked", k="k1")),
        ("sleep_lane_all_done_retires", st("Sleeping", "lane", krs=SLEEPY), ev("KrDone", k="k1")),
        ("sleep_wake_dep_added", st("Sleeping", krs=SLEEPY), ev("DepAdded", d="d9")),
        ("sleep_wake_dep_resolved_to_active", st("Sleeping", krs=SLEEPY, deps=["d1"]), ev("DepResolved", d="d1")),
        ("sleep_dep_resolved_unknown_stays", st("Sleeping", krs=SLEEPY, deps=["d1"]), ev("DepResolved", d="zz")),
        ("sleep_wake_person_replied", st("Sleeping", krs=SLEEPY), ev("PersonReplied")),
        ("sleep_self_wake_no_timer", st("Sleeping", krs=SLEEPY), ev("SelfWakeFired")),
        ("sleep_progress_no_timer", st("Sleeping", krs=SLEEPY), ev("ProgressObserved", progress=True)),
        ("sleep_window_roll_resets_budget", st("Sleeping", krs=SLEEPY, used=3), ev("WindowRolled")),
    ]
    return out


def build():
    vs = []
    for i, (name, s, e) in enumerate(cases(), 1):
        ns, fx = I.step(s, e, I.PARAMS)
        vs.append({"id": "InitiativeFsm-%03d" % i, "name": name, "initial": s, "action": e,
                   "expected": {"state": ns, "effects": fx}})
    return {"module": "InitiativeFsm", "vectors": vs}


def render():
    return json.dumps(build(), sort_keys=True, indent=2) + "\n"


if __name__ == "__main__":
    with open(OUT, "w") as f:
        f.write(render())
