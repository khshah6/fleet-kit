#!/usr/bin/env python3
"""Write the Fleet Command snapshot JSON from a Floor sessions JSON (see docs/plans/fleet-command-producer.md)."""
import argparse
import json
import sys
from datetime import datetime, timezone

KEYS = ("life", "progress", "queue", "decisions", "liveness", "thread", "ledger")
# OWNER: target_from_str / repo_from_str in crates/fleet-command-core/src/{dispatchqueue,completedledger}.rs. This is a mirror;
# test_repos_match_the_rust_readers fails when the two sets differ, and this tuple is then updated.
REPOS = ("acme/web-app", "acme/api-core", "acme/data-pipe")   # the targets the Rust readers accept
LIVE_STATES = ("running", "idle")
FINISHED_OK = ("done",)
KNOWN_STATES = LIVE_STATES + FINISHED_OK + ("queued", "failed", "retired")
# The Lean model takes the beat as an input and has no threshold; these two are this producer's choice.
FRESH_SECONDS = 120   # age <= this: fresh
GONE_SECONDS = 600    # age > this: gone; in between: stale
RANK = {"ok": 0, "silent": 1, "dead": 2}


def fcs_epoch(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        try:
            return int(v)
        except (ValueError, OverflowError):   # NaN, Infinity
            return None
    if isinstance(v, str):
        try:
            d = datetime.fromisoformat(v.replace("Z", "+00:00"))
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
            return int(d.timestamp())
        except (ValueError, OverflowError):
            return None
    return None


def row_stamp(row):
    """(epoch or None, malformed): a field that is present but unreadable (a string that is not a date, NaN) is malformed, not absent."""
    for name in ("last_output_at", "started_at"):
        v = row.get(name)
        if v is None:
            continue
        stamp = fcs_epoch(v)
        return stamp, stamp is None
    return None, False


def beat_of(age):
    if age is None or age > GONE_SECONDS:
        return "gone"
    return "fresh" if age <= FRESH_SECONDS else "stale"


def verdict(beat, act, owner):
    """FleetLiveness.lean deadCond / silentCond."""
    if act != "busy" and beat != "fresh":
        return "dead"
    if act == "busy" and beat != "fresh":
        return "silent"
    if act == "blocked" and not owner:   # kept to mirror the Lean model; this producer never emits blocked
        return "silent"
    return "ok"


def empty_states():
    return {
        "life": {"drafts": [], "held": [], "ledger": [], "note": 0, "queue": [], "rev": 0, "status": "draft", "workers": []},
        "progress": {"blocked": False, "filled": 0, "verified": 0},
        "decisions": {"caretaker": None, "cos": None, "orders": [], "worker": None},
        "thread": {"drafts": []},
    }


def sessions_of(payload):
    """A list of (work_id, row) from a dict, a list, or {"sessions": dict|list}."""
    if isinstance(payload, dict) and "sessions" in payload:
        payload = payload["sessions"]
    if isinstance(payload, dict):
        return [(str(k), v) for k, v in payload.items()]
    if isinstance(payload, list):
        out = []
        for n, v in enumerate(payload):
            key = (v.get("work_id") or v.get("session")) if isinstance(v, dict) else None
            out.append((str(key) if key else "#%08d" % n, v))
        return out
    return None


def build_snapshot(floor_payload, now):
    """Pure: (floor sessions payload, epoch) -> snapshot dict. build_snapshot_counted also returns the skipped count. A payload that is not a sessions map or list raises ValueError."""
    snap, _ = build_snapshot_counted(floor_payload, now)
    return snap


def build_snapshot_counted(floor_payload, now):
    snap = empty_states()
    rows = sessions_of(floor_payload)
    skipped = 0
    liveness, queue, ledger, live_ids = [], [], [], []
    if rows is None:
        raise ValueError("the payload is not a sessions map or list")
    rows = sorted(rows, key=lambda kv: kv[0])
    for rank, (key, row) in enumerate(rows, start=1):
        if not isinstance(row, dict) or row.get("state") not in KNOWN_STATES:
            skipped += 1
            continue
        state = row["state"]
        if state in LIVE_STATES:
            stamp, bad = row_stamp(row)
            if bad:
                skipped += 1
                continue
            age = None if stamp is None else max(0, now - stamp)
            act = "busy" if (state == "running" and row.get("busy") is True) else "idle"
            liveness.append({"act": act, "beat": beat_of(age), "id": rank, "owner": False})
            live_ids.append(rank)
        elif state == "queued":
            if row.get("repo") not in REPOS:
                skipped += 1
                continue
            queue.append({"cid": rank, "prio": len(queue) + 1, "target": row["repo"]})
        elif state in FINISHED_OK:
            if row.get("repo") not in REPOS:
                skipped += 1
                continue
            stamp, bad = row_stamp(row)
            if bad:
                skipped += 1
                continue
            ledger.append({"at": max(0, now if stamp is None else stamp), "id": rank, "repo": row["repo"]})
    pill = "ok"
    for r in liveness:
        v = verdict(r["beat"], r["act"], r["owner"])
        if RANK[v] > RANK[pill]:
            pill = v
    snap["queue"] = {"queue": queue, "seen": [q["cid"] for q in queue]}
    snap["liveness"] = {"pill": pill, "rows": liveness}
    snap["ledger"] = {"ledger": ledger, "live": live_ids}
    return {k: snap[k] for k in KEYS}, skipped


def main(argv=None):
    ap = argparse.ArgumentParser(description="Floor sessions JSON -> Fleet Command snapshot JSON")
    ap.add_argument("--floor-json", required=True, help="file path, or - for stdin")
    ap.add_argument("--now", type=int, default=None, help="epoch seconds (default: the clock, read here only)")
    a = ap.parse_args(argv)
    try:
        text = sys.stdin.read() if a.floor_json == "-" else open(a.floor_json, encoding="utf-8").read()
        payload = json.loads(text)
    except (OSError, ValueError) as err:
        print("fleetcmd_snapshot: cannot read the floor JSON: %s" % err, file=sys.stderr)
        return 2
    if a.now is None:
        import time
        a.now = int(time.time())
    try:
        snap, skipped = build_snapshot_counted(payload, a.now)
    except ValueError as err:
        print("fleetcmd_snapshot: %s" % err, file=sys.stderr)
        return 2
    print("skipped: %d" % skipped, file=sys.stderr)
    print(json.dumps(snap, sort_keys=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
