"""Caretaker creation and lifecycle laws as pure validators (not wired into any launch path).

Shapes (plain dicts):
Shapes (request, registry, okr) are defined in docs/plans/caretaker-laws.md.
A violation is {"law": str, "reason": str}. No validator raises, does IO or reads a clock.
"""
import re

LAW_ONE_REPO = "LawOneRepoCaretaker"
LAW_LANE = "LawLaneOnlyForDisjointP0"
LAW_LANE_RETIRE = "LawLaneAutoRetires"
LAW_CHARTERED = "LawNoUncharteredCaretaker"

_HEAD = re.compile(r"^\s{0,3}#{1,6}\s*(.*?)\s*#*\s*$")
_ITEM = re.compile(r"^\s*(?:(\d+)[.)]|[-*+])\s+(.*\S)\s*$")
_DONE = re.compile(r"\s*\[([ xX!])\]\s*$")
_OBJ = re.compile(r"^\s*(?:objective|mission)\s*:\s*(\S.*)$", re.I)


def _v(law, reason):
    return {"law": law, "reason": reason}


def _headings(lines):
    return [(i, _HEAD.match(l).group(1).strip().lower()) for i, l in enumerate(lines) if _HEAD.match(l)]


def _section(lines, names):
    hs = _headings(lines)
    for n, (i, h) in enumerate(hs):
        if h in names:
            end = hs[n + 1][0] if n + 1 < len(hs) else len(lines)
            return lines[i + 1:end]
    return None


def parse_okr_block(body):
    """-> {objective, krs:[{id,text,done,status}]} or None. ASSUMED reading, see docs/plans/caretaker-laws.md."""
    if not isinstance(body, str):
        return None
    lines = body.splitlines()
    sec = _section(lines, ("okrs", "okr", "key results"))
    if sec is None:
        return None
    krs = []
    for l in sec:
        m = _ITEM.match(l)
        if not m:
            continue
        text, done, status = m.group(2), False, "open"
        d = _DONE.search(text)
        if d:
            done = d.group(1) in "xX"
            status = "done" if done else ("blocked_human" if d.group(1) == "!" else "open")
            text = text[:d.start()].strip()
        if not text:
            continue
        krs.append({"id": m.group(1) or "KR%d" % (len(krs) + 1), "text": text, "done": done, "status": status})
    if not krs:
        return None
    objective = ""
    ms = _section(lines, ("mission", "objective"))
    if ms:
        objective = next((x.strip() for x in ms if x.strip()), "")
    if not objective:
        for l in lines:
            m = _OBJ.match(l)
            if m:
                objective = m.group(1).strip()
                break
    if not objective:
        return None
    return {"objective": objective, "krs": krs}


def _live(c):
    return isinstance(c, dict) and c.get("status") != "retired"


def _s(x, k):
    e = x.get(k) if isinstance(x, dict) else None
    return e.strip() if isinstance(e, str) and e.strip() else None


def _list(registry, key):
    if isinstance(registry, dict):
        registry = registry.get(key)
    elif key != "caretakers":
        registry = None
    return [c for c in registry if isinstance(c, dict)] if isinstance(registry, list) else []


def _bad_registry(law, registry, key):
    sec = registry.get(key) if isinstance(registry, dict) else (registry if key == "caretakers" else None)
    if sec is None and isinstance(registry, dict) and key not in registry:
        return []
    if not isinstance(sec, list) or not all(isinstance(c, dict) for c in sec):
        return [_v(law, "malformed registry section " + key)]
    return []


def law_one_repo_caretaker(request, registry):
    if not isinstance(request, dict):
        return [_v(LAW_ONE_REPO, "malformed request")]
    if request.get("role") != "repo":
        return []
    bad = _bad_registry(LAW_ONE_REPO, registry, "caretakers")
    if bad:
        return bad
    key, repo, out = _s(request, "key"), _s(request, "repo"), []
    if key is None or "/" not in key or (repo is not None and key != repo):
        out.append(_v(LAW_ONE_REPO, "a repo caretaker is keyed by the repo name (owner/name), not an epic id"))
    target = repo or key
    if target and any(_live(c) and c.get("role") == "repo" and (_s(c, "repo") or _s(c, "key")) == target
                      for c in _list(registry, "caretakers")):
        out.append(_v(LAW_ONE_REPO, "a live repo caretaker already exists for " + target))
    return out


def _areas(e):
    a = e.get("areas") if isinstance(e, dict) else None
    return set(x for x in a if isinstance(x, str)) if isinstance(a, list) else set()


def law_lane_only_for_disjoint_p0(request, registry):
    if not isinstance(request, dict):
        return [_v(LAW_LANE, "malformed request")]
    if request.get("role") != "lane":
        return []
    bad = _bad_registry(LAW_LANE, registry, "epics") + _bad_registry(LAW_LANE, registry, "caretakers")
    if bad:
        return bad
    repo, eid = _s(request, "repo"), _s(request, "epic_id")
    p0 = [e for e in _list(registry, "epics") if e.get("priority") == "P0" and _s(e, "repo") == repo
          and _s(e, "id") is not None]
    if repo is None or eid is None:
        return [_v(LAW_LANE, "a lane needs a repo and an epic id")]
    if len(p0) < 2:
        return [_v(LAW_LANE, "fewer than two concurrent P0 epics for the repo")]
    mine = [e for e in p0 if _s(e, "id") == eid]
    if not mine:
        return [_v(LAW_LANE, "the lane epic is not one of the concurrent P0 epics")]
    out = []
    sets = [_areas(e) for e in p0]
    if any(not a for a in sets) or any(sets[i] & sets[j] for i in range(len(sets)) for j in range(i + 1, len(sets))):
        out.append(_v(LAW_LANE, "the P0 epics do not have pairwise disjoint areas"))
    if any(_live(c) and c.get("role") == "lane" and _s(c, "repo") == repo and _s(c, "epic_id") == eid
           for c in _list(registry, "caretakers")):
        out.append(_v(LAW_LANE, "the epic is already served by a live lane"))
    return out


def law_no_unchartered_caretaker(request):
    if not isinstance(request, dict):
        return [_v(LAW_CHARTERED, "malformed request")]
    if parse_okr_block(request.get("charter")) is None:
        return [_v(LAW_CHARTERED, "no structured OKR block (objective plus at least one key result)")]
    return []


def _krs(okr):
    krs = okr.get("krs") if isinstance(okr, dict) else None
    return [k for k in krs] if isinstance(krs, list) else []


def _st(k):
    if not isinstance(k, dict):
        return "open"
    if k.get("status") in ("done", "blocked_human"):
        return k["status"]
    return "done" if k.get("done") is True else "open"


def should_retire_lane(okr):
    krs = _krs(okr)
    return bool(krs) and all(_st(k) == "done" for k in krs)


def law_lane_auto_retires(caretaker, epic):
    if not isinstance(caretaker, dict):
        return [_v(LAW_LANE_RETIRE, "malformed caretaker")]
    if caretaker.get("role") == "lane" and should_retire_lane(epic) and _live(caretaker):
        return [_v(LAW_LANE_RETIRE, "all key results are done: the lane must be retired")]
    return []


def decide_repo_sleep(okr_state):
    krs = _krs(okr_state.get("okr") if isinstance(okr_state, dict) and "okr" in okr_state else okr_state)
    if krs and all(_st(k) in ("done", "blocked_human") for k in krs):
        return {"kind": "Sleep", "until": None, "timer_seconds": 0}
    return None


def check_all(request, registry, okr_state):
    """Fixed order: one-repo, lane, chartered, lane auto-retire (okr_state: {"caretaker": dict, "okr": dict})."""
    out = (law_one_repo_caretaker(request, registry) + law_lane_only_for_disjoint_p0(request, registry)
           + law_no_unchartered_caretaker(request))
    if okr_state is not None:
        st = okr_state if isinstance(okr_state, dict) else {}
        out += law_lane_auto_retires(st.get("caretaker"), st.get("okr"))
    return out
