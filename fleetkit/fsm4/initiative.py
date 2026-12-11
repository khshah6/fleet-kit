"""Pure zero-LLM wake decision for one initiative (see docs/plans/initiative-fsm-interpretation.md).

THIS MODULE IS THE EXECUTABLE ORACLE for the differential gate against the Lean model compiled into the native
fleet-kernel. It is NOT a policy to keep growing: under the owner's Lean-first rule Python must not be the decider
once the kernel gates pass; change the Lean model first, then regenerate the vectors.

step(state, event, params) -> (state, effects). Plain dicts, no clock, no IO, no randomness.
State: {"role": "repo"|"lane", "krs": {name: "open"|"done"|"blocked_human"}, "deps": [sorted names],
        "phase": Active|Waiting|Escalated|Sleeping|Retired, "strikes": int, "budget_used": int,
        "pending": bool (a future wake is already pending)}
Event: {"kind": ..., optional "k", "d", "progress"}.
Effect: {"kind": wake|schedule_self_wake|escalate|retire|sleep|noop, optional "channel", "reason",
         sleep: "until": None, "timer_seconds": 0}.
"""
import copy

PARAMS = {"SELF_WAKE_BUDGET": 3, "STRIKE_LIMIT": 2}
ROLES = ("repo", "lane")
STATUSES = ("open", "done", "blocked_human")
PHASES = ("Active", "Waiting", "Escalated", "Sleeping", "Retired")
EVENTS = ("KrDone", "KrReopened", "KrBlocked", "KrUnblocked", "KrAdded", "DepAdded", "DepResolved",
          "SelfWakeFired", "ProgressObserved", "WindowRolled", "PersonReplied")
KR_EVENTS = ("KrDone", "KrReopened", "KrBlocked", "KrUnblocked", "KrAdded")
SLEEP = {"kind": "sleep", "until": None, "timer_seconds": 0}
NOOP = {"kind": "noop"}


def _no_open(s):
    return len(s["krs"]) > 0 and all(v != "open" for v in s["krs"].values())


def _all_done(s):
    return len(s["krs"]) > 0 and all(v == "done" for v in s["krs"].values())


def _wake(ch):
    return {"kind": "wake", "channel": ch}


def _after_wait(s):
    return "Waiting" if s["deps"] else "Active"


def _kr_event(s, k, name):
    cur = s["krs"].get(name)
    if k == "KrDone":
        s["krs"][name] = "done"
    elif k == "KrReopened" and cur is not None:
        s["krs"][name] = "open"
    elif k == "KrBlocked" and cur == "open":
        s["krs"][name] = "blocked_human"
    elif k == "KrUnblocked" and cur == "blocked_human":
        s["krs"][name] = "open"
    elif k == "KrAdded" and cur is None:
        s["krs"][name] = "open"
    return [_wake("Targeted")]


def _sleeping(s, event, k):
    """Event while Sleeping. Returns (effects, inert, skip_requiesce)."""
    if k in KR_EVENTS:
        fx = _kr_event(s, k, event["k"])
        return fx, False, False
    if k == "DepAdded" and event["d"] not in s["deps"]:
        s["deps"] = sorted(s["deps"] + [event["d"]])
        s["phase"] = "Waiting"
        return [_wake("Targeted")], False, True
    if k == "DepResolved" and event["d"] in s["deps"]:
        s["deps"] = [d for d in s["deps"] if d != event["d"]]
        s["phase"] = _after_wait(s)
        return [_wake("Targeted")], False, True
    if k == "PersonReplied":
        s["strikes"] = 0
        s["phase"] = _after_wait(s)
        return [_wake("Targeted")], False, True
    if k == "WindowRolled":
        s["budget_used"] = 0
    return [NOOP], True, False


def step(state, event, params=None):
    p = dict(PARAMS)
    p.update(params or {})
    s = copy.deepcopy(state)
    k = event["kind"]
    if k not in EVENTS:
        raise ValueError("unknown event " + str(k))
    if s["phase"] == "Retired":
        # ASSUMED: Retired is absorbing (state unchanged)
        return s, [NOOP]
    fx = []
    skip = False
    if s["phase"] == "Sleeping":
        fx, inert, skip = _sleeping(s, event, k)
        if inert:
            return s, fx
        if s["phase"] == "Sleeping":
            s["phase"] = _after_wait(s)
    elif k in KR_EVENTS:
        fx = _kr_event(s, k, event["k"])
    elif k == "DepAdded":
        if event["d"] not in s["deps"]:
            s["deps"] = sorted(s["deps"] + [event["d"]])
        if s["phase"] == "Active":
            s["phase"] = "Waiting"
        fx.append(NOOP)
    elif k == "DepResolved":
        if event["d"] in s["deps"]:
            s["deps"] = [d for d in s["deps"] if d != event["d"]]
            fx.append(_wake("Targeted"))
            if s["phase"] == "Waiting" and not s["deps"]:
                s["phase"] = "Active"
            elif s["phase"] == "Escalated":
                s["phase"] = _after_wait(s)
                s["strikes"] = 0
        else:
            fx.append(NOOP)
    elif k == "SelfWakeFired":
        if s["phase"] == "Active" and s["budget_used"] < p["SELF_WAKE_BUDGET"]:
            s["budget_used"] += 1
            fx += [_wake("SelfScheduled"), {"kind": "schedule_self_wake"}]
            s["pending"] = True
        elif s["phase"] == "Active":
            fx.append(_wake("Progress"))   # budget spent: fall back to the progress channel
            s["pending"] = True
        else:
            fx.append(NOOP)
    elif k == "ProgressObserved":
        if s["phase"] == "Active":
            if event["progress"]:
                s["strikes"] = 0
                fx.append({"kind": "schedule_self_wake"})
                s["pending"] = True
            else:
                s["strikes"] += 1
                if s["strikes"] >= p["STRIKE_LIMIT"]:
                    s["phase"] = "Escalated"
                    s["pending"] = False
                    fx.append({"kind": "escalate", "reason": "stalled"})
                else:
                    fx.append(_wake("Progress"))
                    s["pending"] = True
        else:
            fx.append(NOOP)
    elif k == "WindowRolled":
        s["budget_used"] = 0
        fx.append(NOOP)
    elif k == "PersonReplied":
        if s["phase"] == "Escalated":
            s["strikes"] = 0
            s["phase"] = _after_wait(s)
            fx.append(_wake("Targeted"))
        else:
            fx.append(NOOP)
    if s["phase"] in ("Active", "Waiting") and not skip:
        s["phase"] = _after_wait(s)
    if s["role"] == "lane" and _all_done(s):
        s["phase"] = "Retired"
        s["pending"] = False
        return s, [{"kind": "retire"}]
    if _no_open(s) and not skip:
        s["phase"] = "Sleeping"
        s["pending"] = False
        s["strikes"] = 0
        return s, [dict(SLEEP)]
    # an Active initiative with work left always has a future wake
    if s["phase"] == "Active" and not s["pending"] and not any(
            e["kind"] in ("wake", "schedule_self_wake", "escalate") for e in fx):
        fx.append({"kind": "schedule_self_wake"})
        s["pending"] = True
    if s["phase"] in ("Waiting", "Escalated"):
        s["pending"] = False
    return s, fx
