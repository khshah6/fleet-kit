"""The summary of one ask's trace: phase durations, the stall breakdown and (unless fast) the timeline. Pure.

`summarise(trace, scrub, ask_name, skipped)` returns a JSON-able dict; `render_text(summary, fast)` is its text. Every string that came from a
span (names, attributes shown) goes through `scrub` here, so a secret that reached a file by another route still never reaches the output.
"""
from __future__ import annotations

from . import model, stitch

TOP_STALLS = 10


def _hms(seconds):
    seconds = int(round(max(0, seconds)))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return "%dh%02dm%02ds" % (hours, minutes, secs) if hours else ("%dm%02ds" % (minutes, secs) if minutes else "%ds" % secs)


def _agent(span):
    value = (span.get("attributes") or {}).get("agent")
    return value if isinstance(value, str) else span.get("name", "")


def summarise(trace, scrub=str, ask_name="", skipped=0):
    spans = trace["spans"]
    wall = (trace["end"] - trace["start"]) if spans else 0.0
    phases = {}
    for span in stitch.phase_spans(trace):
        slot = phases.setdefault(span["kind"], {"seconds": 0.0, "count": 0})
        slot["seconds"] += span["seconds"]
        slot["count"] += 1
    stalls = sorted((s for s in spans if s.get("kind") in model.STALL_KINDS), key=lambda s: (-s["seconds"], s["span_id"]))
    stall_rows = [{"agent": scrub(_agent(s)), "kind": s["kind"], "seconds": round(s["seconds"], 3), "start": s["start"], "open": s["open"],
                   "share_of_wall": round(s["seconds"] / wall, 4) if wall > 0 else 0.0} for s in stalls[:TOP_STALLS]]
    stall_total = sum(s["seconds"] for s in stalls)
    return {"ask": scrub(ask_name), "trace_id": trace["trace_id"], "start": trace["start"], "end": trace["end"], "wall_seconds": round(wall, 3),
            "open_spans": trace["open"], "span_count": len(spans), "skipped_lines": skipped,
            "phases": {k: {"seconds": round(v["seconds"], 3), "count": v["count"]} for k, v in sorted(phases.items())},
            "stall_seconds": round(stall_total, 3), "stalls": stall_rows,
            "timeline": [{"depth": d, "name": scrub(s["name"]), "kind": s.get("kind", ""), "agent": scrub(_agent(s)), "offset": round(s["start"] - trace["start"], 3),
                          "seconds": round(s["seconds"], 3), "open": s["open"], "status": s["status"]} for d, s in stitch.depth_first(trace)]}


def render_text(summary, fast=False):
    lines = ["trace %s  %s" % (summary["ask"], summary["trace_id"]),
             "wall %s, %d spans (%d still open)%s" % (_hms(summary["wall_seconds"]), summary["span_count"], summary["open_spans"],
                                                     ", %d unreadable line(s) skipped" % summary["skipped_lines"] if summary["skipped_lines"] else ""),
             "", "phase durations (agent-time; agents run side by side, so the sum can pass the wall)"]
    for kind in model.PHASE_KINDS:
        if kind in summary["phases"]:
            slot = summary["phases"][kind]
            lines.append("  %-20s %10s  x%d" % (kind, _hms(slot["seconds"]), slot["count"]))
    lines += ["", "stalls: %s in total" % _hms(summary["stall_seconds"])]
    if not summary["stalls"]:
        lines.append("  none")
    for row in summary["stalls"]:
        lines.append("  %-20s %10s  %5.1f%% of wall  %s%s" % (row["kind"], _hms(row["seconds"]), 100 * row["share_of_wall"], row["agent"], "  (open)" if row["open"] else ""))
    if not fast:
        lines += ["", "timeline"]
        for row in summary["timeline"]:
            lines.append("  +%-9s %s%-20s %9s  %s%s" % (_hms(row["offset"]), "  " * row["depth"], row["kind"], _hms(row["seconds"]), row["name"], "  (open)" if row["open"] else ""))
    return "\n".join(lines)
