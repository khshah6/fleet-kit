"""The HTML waterfall of one ask's trace (ask #2, Phase 2). Pure: `render_html(trace, ask_name, scrub)` returns ONE self-contained document as a string.

No file, clock or network. The page holds inline CSS and a few lines of inline JavaScript (a "stalls only" toggle); it names no outside address (no link,
script, font, image or import), so it opens from disk with no network. Every piece of text that came from a span (name, kind, agent, attributes) goes
through `scrub` and then HTML escaping, and the data is laid out as markup by the renderer, never embedded as script, so a name with markup is shown
as text and never runs.
"""
from __future__ import annotations

import html

from . import model, stitch

_STYLE = """
body{font:13px/1.4 system-ui,sans-serif;margin:16px;color:#1b1f24;background:#fff}
h1{font-size:16px;margin:0 0 4px}.meta{color:#57606a;margin-bottom:12px}
.row{display:flex;align-items:center;border-bottom:1px solid #eaeef2;min-height:22px}
.label{flex:0 0 300px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.lane{position:relative;flex:1;height:14px;background:#f6f8fa}
.bar{position:absolute;top:2px;height:10px;min-width:2px;background:#54aeff;border-radius:2px}
.k-ask .bar,.k-orchestrator .bar,.k-worker .bar{background:#8c959f}.k-active .bar{background:#2da44e}
.stall .bar{background:#cf222e}.stall .label{color:#cf222e;font-weight:600}.open .bar{opacity:.6;border-right:3px solid #1b1f24}
.dur{flex:0 0 90px;text-align:right;color:#57606a}.attrs{color:#57606a}
body.only .row:not(.stall){display:none}
""".strip()
_SCRIPT = "document.getElementById('only').addEventListener('change',function(e){document.body.classList.toggle('only',e.target.checked)});"


def _e(text):
    return html.escape(str(text), quote=True)


def _hms(seconds):
    seconds = int(round(max(0, seconds)))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return "%dh%02dm%02ds" % (hours, minutes, secs) if hours else ("%dm%02ds" % (minutes, secs) if minutes else "%ds" % secs)


def _attrs(span, scrub):
    shown = []
    attributes = span.get("attributes") or {}
    for key in sorted(attributes):
        value = attributes[key]
        if key in ("repo", "ask", "agent") or value in (None, ""):
            continue
        if isinstance(value, dict):
            value = ", ".join("%s %s" % (k, v) for k, v in sorted(value.items()))
        shown.append("%s=%s" % (scrub(str(key)), scrub(str(value))))
    return "; ".join(shown)[:200]


def render_html(trace, ask_name="", scrub=str):
    """The document for a stitched trace (`stitch.stitch`). An empty trace is a page that says so."""
    spans = trace.get("spans") or []
    start, end = trace.get("start"), trace.get("end")
    wall = (end - start) if spans and end is not None and start is not None else 0.0
    stalls = [s for s in spans if s.get("kind") in model.STALL_KINDS]
    rows = []
    for depth, span in stitch.depth_first(trace):
        left = 100.0 * (span["start"] - start) / wall if wall > 0 else 0.0
        width = 100.0 * span["seconds"] / wall if wall > 0 else 100.0
        left = min(max(left, 0.0), 100.0)
        width = min(max(width, 0.0), 100.0 - left)
        kind = span.get("kind") or ""
        classes = "row k-%s%s%s" % ("".join(c if c.isalnum() else "-" for c in kind), " stall" if kind in model.STALL_KINDS else "", " open" if span["open"] else "")
        name = scrub(str(span.get("name", "")))
        extra = _attrs(span, scrub)
        title = "%s %s%s%s" % (kind, _hms(span["seconds"]), " (open)" if span["open"] else "", " | " + extra if extra else "")
        rows.append('<div class="%s" title="%s"><div class="label" style="padding-left:%dpx">%s <span class="attrs">%s</span></div>'
                    '<div class="lane"><div class="bar" style="left:%.3f%%;width:%.3f%%"></div></div><div class="dur">%s</div></div>'
                    % (_e(classes), _e(scrub(title)), 8 * depth, _e(name), _e(extra), left, width, _e(_hms(span["seconds"]))))
    if not rows:
        rows.append('<div class="row"><div class="label">no spans</div></div>')
    meta = "%s &middot; wall %s &middot; %d spans (%d open) &middot; %d stalls, %s" % (
        _e(scrub(trace.get("trace_id") or "")), _hms(wall), len(spans), trace.get("open", 0), len(stalls), _hms(sum(s["seconds"] for s in stalls)))
    return ('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>trace %s</title><style>%s</style></head><body>'
            '<h1>trace %s</h1><div class="meta">%s <label><input type="checkbox" id="only"> stalls only</label></div>%s<script>%s</script></body></html>\n'
            % (_e(scrub(ask_name)), _STYLE, _e(scrub(ask_name)), meta, "\n".join(rows), _SCRIPT))
