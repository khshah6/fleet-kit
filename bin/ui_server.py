"""`fleet-switchboard ui`: a local web app over the files the daemon already writes. A separate process, never part of the daemon.

* It binds 127.0.0.1 only (there is no host option), checks every request's Host, and answers a write only with the right Origin, content type and token.
* It reads $STATE/decisions.json and $STATE/cockpit.json with the shared bounded reader (`cloud_worker.read_record_file`: no link, regular file, size cap),
  once a second, only when the file's size or time changed. An unreadable source keeps its last good view and says "unreadable". It never writes either file.
* Live updates are Server-Sent Events: one snapshot at connect and one per change; at most `STREAMS_MAX` streams.
* ONE write route, `POST /api/answer`: allow or deny of an open permission request of the owner's tier, checked against a fresh read, delivered by the
  existing `decisions answer` command (a human click is the owner's own decision; the command audits it before and after, with `via: ui`). Allow means once.
* Phase 2, all GET and read-only: `/api/traces` and `/api/trace?ask=owner/repo#N` wrap the two shared trace readers (`fleetkit.trace.reader`; this file never parses
  a trace file) with the fleet's scrub, and `/api/docs` lists the allowed documents (bounded, no link followed) and `/docs/<path>` is the safe local docs viewer of `ui_docs.py` (durable docs directory under the state directory, then the repo's `docs/`).
* No outside call, no credential, no external URL: the page is one inline asset drawn with textContent.

Python 3.9 standard library only.
"""
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import cloud_worker  # noqa: E402  (the shared bounded reader of a state file)
import ui_docs  # noqa: E402
import ui_view  # noqa: E402

BIND = "127.0.0.1"
DEFAULT_PORT = 8765
STATE_FILES = {"decisions": "decisions.json", "cockpit": "cockpit.json"}
FILE_MAX_BYTES = 4 * 1024 * 1024
TICK_SECONDS = 1.0
STREAMS_MAX = 5
KEEPALIVE_SECONDS = 15
ANSWER_TIMEOUT = 30
ANSWER_LOCK_WAIT = 35
VIA_ENV = "FLEET_ANSWER_VIA"     # read by `decisions answer`: the audit line says `via: ui`
HEADERS = {
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store", "X-Frame-Options": "DENY",
}

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Fleet</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<style nonce="@@NONCE@@">
:root{color-scheme:light dark;--bg:#f4f5f7;--card:#fff;--fg:#1c2128;--dim:#586069;--line:#d0d7de;--accent:#0b5fd4;--accent-fg:#fff;--bad:#b3261e;--bad-bg:#fdecea;--ok:#1a7f37;--ok-bg:#e6f4ea;--info:#0b5fd4;--info-bg:#e7f0fd;--warn:#9a5b00;--warn-bg:#fff4e0;--mute-bg:#eceff2;--pre:#f0f2f5;--bar:#4a7fc1;--bar-open:#c9892b;--bar-stall:#c0392b}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#0d1117;--card:#161b22;--fg:#e6edf3;--dim:#9aa4af;--line:#30363d;--accent:#4c8dff;--accent-fg:#06101f;--bad:#ff8b82;--bad-bg:#3a1618;--ok:#56d364;--ok-bg:#12291a;--info:#79b0ff;--info-bg:#12233d;--warn:#e3b341;--warn-bg:#33270b;--mute-bg:#21262d;--pre:#0d1117;--bar:#4c8dff;--bar-open:#d9a441;--bar-stall:#f0605a}}
:root[data-theme="dark"]{color-scheme:dark;--bg:#0d1117;--card:#161b22;--fg:#e6edf3;--dim:#9aa4af;--line:#30363d;--accent:#4c8dff;--accent-fg:#06101f;--bad:#ff8b82;--bad-bg:#3a1618;--ok:#56d364;--ok-bg:#12291a;--info:#79b0ff;--info-bg:#12233d;--warn:#e3b341;--warn-bg:#33270b;--mute-bg:#21262d;--pre:#0d1117;--bar:#4c8dff;--bar-open:#d9a441;--bar-stall:#f0605a}
:root[data-theme="light"]{color-scheme:light}
*{box-sizing:border-box}
body{font:14px/1.45 system-ui,sans-serif;margin:0;background:var(--bg);color:var(--fg)}
main{max-width:78rem;margin:0 auto;padding:1rem 1.25rem 3rem}
header{display:flex;flex-wrap:wrap;align-items:center;gap:.6rem;margin-bottom:1rem}
header h1{margin:0;font-size:1.4rem;flex:1}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:.9rem 1.1rem;margin:0 0 1rem}
.card h2{margin:0 0 .6rem;font-size:1.1rem}.card h3{margin:.9rem 0 .4rem;font-size:.95rem;color:var(--dim)}
.waiting{border-color:var(--warn);border-width:2px;background:var(--warn-bg)}
.pill,.badge{display:inline-block;border-radius:999px;padding:.05rem .6rem;font-size:.8rem;font-weight:600;border:1px solid var(--line);background:var(--mute-bg);color:var(--dim)}
.pill.live,.badge.b-working,.badge.b-active{color:var(--ok);background:var(--ok-bg);border-color:var(--ok)}
.badge.b-active{color:var(--info);background:var(--info-bg);border-color:var(--info)}
.pill.down,.badge.b-blocked{color:var(--bad);background:var(--bad-bg);border-color:var(--bad)}
.row{border:1px solid var(--line);border-radius:8px;padding:.5rem .75rem;margin:.4rem 0;display:flex;flex-wrap:wrap;gap:.6rem;align-items:center;background:var(--card)}
.row.sel{outline:2px solid var(--accent);background:var(--info-bg)}
.row .t{flex:1;min-width:10rem;overflow-wrap:anywhere}
.prompt{display:block;background:var(--card);border-color:var(--warn)}
.prompt .head{font-weight:600;overflow-wrap:anywhere}.prompt .meta{display:flex;flex-wrap:wrap;gap:.3rem 1rem;color:var(--dim);margin:.2rem 0 .5rem}
pre.cmd{font:12.5px/1.45 ui-monospace,Menlo,Consolas,monospace;background:var(--pre);border:1px solid var(--line);border-radius:6px;padding:.5rem .7rem;margin:.3rem 0;white-space:pre-wrap;overflow-wrap:anywhere;overflow:auto}
pre.cmd.clamped{max-height:7.5rem;overflow:hidden}
.actions{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin-top:.5rem}
button{font:inherit;padding:.3rem .9rem;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--fg);cursor:pointer}
button:focus-visible,a:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
button:disabled{opacity:.55;cursor:not-allowed}
button.primary{background:var(--accent);color:var(--accent-fg);border-color:var(--accent);font-weight:600}
button.danger{background:transparent;color:var(--bad);border-color:var(--bad)}
button.link{border:0;background:none;color:var(--accent);padding:.1rem .3rem}
.bad{color:var(--bad)}.dim{color:var(--dim)}.ok{color:var(--ok)}a{color:var(--accent)}
.legend,.axis{display:flex;flex-wrap:wrap;gap:.3rem 1rem;color:var(--dim);font-size:.85rem;margin:.3rem 0}
.sw{display:inline-block;width:.8rem;height:.8rem;border-radius:2px;margin-right:.3rem;vertical-align:-1px;background:var(--bar)}.sw.open{background:var(--bar-open)}.sw.stall{background:var(--bar-stall)}
.axis{justify-content:space-between;margin-left:calc(min(16rem,35%) + .5rem);margin-right:5rem}
.bar{background:var(--bar);height:.9rem;min-width:2px;border-radius:2px}.bar.open{background:var(--bar-open)}.bar.stall{background:var(--bar-stall)}
.wfrow{display:flex;align-items:center;gap:.5rem;margin:.1rem 0;width:100%;text-align:left;border:0;background:none;padding:.15rem .25rem;border-radius:4px}
.wfrow.sel,.wfrow:hover{background:var(--info-bg)}
.wfname{flex:0 0 min(16rem,35%);overflow:hidden;white-space:nowrap;text-overflow:ellipsis}.wftrack{flex:1;position:relative;height:.9rem;min-width:0;background:var(--mute-bg);border-radius:2px}.wftrack .bar{position:absolute}
.wfdur{flex:0 0 6.2rem;text-align:right;color:var(--dim);white-space:nowrap}
dl.detail{display:grid;grid-template-columns:max-content 1fr;gap:.2rem 1rem;margin:.5rem 0 0}dl.detail dt{color:var(--dim)}dl.detail dd{margin:0;overflow-wrap:anywhere}
.panel{border:1px solid var(--line);border-radius:8px;padding:.6rem .9rem;margin-top:.6rem;background:var(--card)}
.wfhead{display:flex;align-items:center;gap:.6rem}.wfhead h3{flex:1;margin:0;overflow-wrap:anywhere}
.msg{color:var(--dim);margin:.2rem 0}
ul.docs{margin:.3rem 0;padding-left:1.2rem;max-height:14rem;overflow:auto}
</style>
<script nonce="@@NONCE@@">
(function () { try { var t = localStorage.getItem("fleet-theme"); if (t === "dark" || t === "light") document.documentElement.setAttribute("data-theme", t); } catch (e) {} })();
</script></head><body><main>
<header><h1>Fleet</h1><span id="conn" class="pill" role="status">connecting</span><button id="theme" type="button" aria-label="Switch between light and dark theme" aria-pressed="false">Theme</button></header>
<div id="sources" class="dim msg">connecting...</div>
<section class="card" id="waiting"><h2>Waiting on you</h2><div id="prompts"></div></section>
<section class="card"><h2>Live fleet status</h2><div id="cards"></div></section>
<section class="card"><h2>Traces</h2><div id="traces" class="dim">loading...</div><div id="wf"></div></section>
<section class="card"><h2>Docs</h2><div id="docs" class="dim">loading...</div></section>
<script nonce="@@NONCE@@">
const TOKEN = "@@TOKEN@@";
const $ = (id) => document.getElementById(id);
function el(tag, text, cls) { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; }
const DOT = " \u00b7 ";
function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }
function dur(sec) {
  if (typeof sec !== "number" || !isFinite(sec) || sec < 0) return "?";
  if (sec < 10) return sec.toFixed(1) + "s";
  const t = Math.round(sec), h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60;
  return h ? h + "h " + m + "m " + s + "s" : m ? m + "m " + s + "s" : s + "s";
}
function age(since, now) {
  const t = Date.parse(since); if (!since || isNaN(t)) return "";
  const d = Math.max(0, Math.round((now * 1000 - t) / 1000));
  return d < 60 ? "just now" : dur(Math.floor(d / 60) * 60).replace(/ 0s$/, "") + " ago";
}
/* theme: the button flips light and dark and remembers the choice; with no storage it still works for this page view */
function currentTheme() { return document.documentElement.getAttribute("data-theme") || (window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"); }
function showTheme() { const t = currentTheme(); $("theme").setAttribute("aria-pressed", String(t === "dark")); $("theme").textContent = t === "dark" ? "Light theme" : "Dark theme"; }
$("theme").onclick = () => {
  const next = currentTheme() === "dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", next);
  try { localStorage.setItem("fleet-theme", next); } catch (e) {}
  showTheme();
};
showTheme();
function conn(text, cls) { const c = $("conn"); c.textContent = text; c.className = "pill " + (cls || ""); }
const prompts = {};   // per prompt id: what the person did, kept across redraws (expanded, busy, note)
let last = null;
async function answer(id, value) {
  const st = prompts[id] = Object.assign(prompts[id] || {}, {busy: true, note: "Sending " + (value === "allow" ? "Allow once" : "Deny") + "...", noteCls: "dim"});
  redraw();
  try {
    const r = await fetch("/api/answer", {method: "POST", headers: {"Content-Type": "application/json", "X-Fleet-Token": TOKEN},
                                          body: JSON.stringify({id: id, value: value})});
    const j = await r.json();
    st.note = r.ok ? "Answered: " + (value === "allow" ? "Allow once" : "Deny") : (j.message || String(r.status)); st.noteCls = r.ok ? "ok" : "bad";
    st.busy = r.ok || r.status === 409; if (st.busy) st.doneAt = Date.now();
  } catch (e) { st.note = "Request failed: nothing was confirmed. You can try again."; st.noteCls = "bad"; st.busy = false; }
  redraw();
}
function promptCard(x, now) {
  const st = prompts[x.id] || {};
  st.x = x; prompts[x.id] = st;
  const card = el("div", undefined, "row prompt");
  const first = (x.title || x.id).split("\n")[0], showCmd = x.command && (x.command !== x.title || x.command.length > 80 || x.command.indexOf("\n") >= 0);
  card.append(el("div", showCmd && x.command.indexOf(first) === 0 ? "Permission request" : first, "head"));
  const meta = el("div", undefined, "meta");
  meta.append(el("span", "Agent: " + (x.agent || "unknown")), el("span", "Waiting: " + (age(x.since, now) || x.since || "unknown")), el("span", "Id: " + x.id));
  card.append(meta);
  if (showCmd) {
    const long = x.command.length > 200 || x.command.split("\n").length > 4;
    const pre = el("pre", x.command, "cmd" + (long && !st.open ? " clamped" : ""));
    card.append(pre);
    if (x.truncated) card.append(el("div", "Shortened: only the first " + x.command.length + " characters are shown.", "msg bad"));
    if (long) {
      const t = el("button", st.open ? "Collapse command" : "Show full command", "link");
      t.type = "button"; t.setAttribute("aria-expanded", String(!!st.open));
      t.onclick = () => { st.open = !st.open; prompts[x.id] = st; redraw(); };
      card.append(t);
    }
  }
  const acts = el("div", undefined, "actions");
  const a = el("button", "Allow once", "primary"), d = el("button", "Deny", "danger");
  a.type = d.type = "button";
  a.disabled = d.disabled = !!st.busy;
  a.onclick = () => answer(x.id, "allow"); d.onclick = () => answer(x.id, "deny");
  const note = el("span", st.note || "", "note " + (st.noteCls || "dim")); note.setAttribute("role", "status");
  acts.append(a, d, note); card.append(acts);
  return card;
}
const ORDER = ["blocked", "working", "active", "idle"];
function stateClass(v) { const k = String(v || "").toLowerCase(); return ORDER.indexOf(k) >= 0 ? "b-" + k : "b-other"; }
function laneRow(it) {
  const row = el("div", undefined, "row");
  if (it.state !== undefined && it.state !== "") row.append(el("span", String(it.state), "badge " + stateClass(it.state)));
  const rest = Object.entries(it).filter(([k, v]) => k !== "state" && v !== "").map(([, v]) => String(v));
  row.append(el("span", rest.join(DOT), "t"));
  return row;
}
function draw(s) {
  last = s;
  const src = Object.entries(s.sources).map(([k, v]) => k + ": " + v).join("  ");
  $("sources").textContent = src + (s.produced_at ? "  (feed " + s.produced_at + ")" : "");
  const p = $("prompts"); p.replaceChildren();
  const listed = new Set(s.prompts.map((x) => x.id));
  const kept = Object.keys(prompts).filter((id) => !listed.has(id) && prompts[id].doneAt && Date.now() - prompts[id].doneAt < 120000).map((id) => prompts[id].x);
  $("waiting").className = "card" + (s.prompts.length || kept.length ? " waiting" : "");
  if (!s.prompts.length && !kept.length) p.append(el("div", "Nothing is waiting on you. A permission request from an agent shows up here with its full command, and Allow once or Deny.", "msg"));
  for (const x of s.prompts.concat(kept)) p.append(promptCard(x, s.now));
  const c = $("cards"); c.replaceChildren();
  const names = Object.keys(s.cards), total = names.reduce((n, k) => n + s.cards[k].length, 0);
  if (!total) c.append(el("div", "No lanes are reported yet. Lanes (one per working agent) appear here once the daemon publishes the cockpit feed.", "msg"));
  for (const name of total ? names : []) {
    const items = s.cards[name].slice().sort((a, b) => ORDER.indexOf(String(a.state)) - ORDER.indexOf(String(b.state)));
    c.append(el("h3", name + " (" + items.length + ")"));
    if (!items.length) c.append(el("div", "Nothing in " + name + " right now.", "msg"));
    for (const it of items) c.append(laneRow(it));
  }
}
function redraw() { if (last) draw(last); }
setInterval(redraw, 30000);
async function getJson(url) { const r = await fetch(url); if (!r.ok) throw new Error(String(r.status)); return r.json(); }
const LEGEND = [["", "Normal"], ["open", "Still open"], ["stall", "Blocked or waiting"]];
function spanClass(s) { return "bar" + (s.open ? " open" : "") + (s.kind.indexOf("blocked") === 0 || s.kind.indexOf("wait") === 0 ? " stall" : ""); }
function field(dl, k, v) { dl.append(el("dt", k), el("dd", v)); }
function showSpan(box, s, row) {
  box.replaceChildren(); box.className = "panel";
  document.querySelectorAll(".wfrow.sel").forEach((e) => e.classList.remove("sel")); row.classList.add("sel");
  const dl = el("dl", undefined, "detail");
  field(dl, "Name", s.name || s.kind); field(dl, "Kind", s.kind); field(dl, "Status", s.status || (s.open ? "open" : "closed")); field(dl, "Duration", dur(s.seconds));
  const attrs = Object.entries(s.attributes || {});
  field(dl, "Attributes", attrs.length ? attrs.map(([k, v]) => k + " = " + (typeof v === "string" ? v : JSON.stringify(v))).join(DOT) : "none");
  box.append(el("h4", "Span detail"), dl);
}
function closeWaterfall() { $("wf").replaceChildren(); document.querySelectorAll("#traces .row.sel").forEach((e) => { e.classList.remove("sel"); const b = e.querySelector("button"); if (b) b.setAttribute("aria-pressed", "false"); }); }
function drawWaterfall(ask, spans) {
  const w = $("wf"); w.replaceChildren();
  const head = el("div", undefined, "wfhead"), close = el("button", "Close"); close.type = "button"; close.onclick = closeWaterfall;
  head.append(el("h3", ask), close); w.append(head);
  if (!spans.length) { w.append(el("div", "This trace has no readable spans yet.", "msg")); return; }
  const lg = el("div", undefined, "legend");
  for (const [cls, label] of LEGEND) { const i = el("span"); i.append(el("span", "", "sw " + cls), document.createTextNode(label)); lg.append(i); }
  w.append(lg);
  const t0 = Math.min(...spans.map((s) => s.start)), t1 = Math.max(...spans.map((s) => s.end)), total = Math.max(t1 - t0, 0.001);
  const axis = el("div", undefined, "axis");
  [0, 25, 50, 75, 100].forEach((pc) => axis.append(el("span", pc === 100 ? "100% (" + dur(total) + ")" : pc + "%")));
  w.append(axis);
  const detail = el("div", "Select a span to see its details.", "msg");
  for (const s of spans) {
    const row = el("button", undefined, "wfrow"), track = el("div", undefined, "wftrack"); row.type = "button";
    const bar = el("div", undefined, spanClass(s));
    bar.style.left = ((s.start - t0) / total * 100) + "%"; bar.style.width = (s.seconds / total * 100) + "%";
    track.append(bar);
    row.append(el("span", s.name || s.kind, "wfname"), track, el("span", dur(s.seconds), "wfdur"));
    row.onclick = () => showSpan(detail, s, row);
    w.append(row);
  }
  w.append(detail);
  w.scrollIntoView({block: "nearest"});
}
async function loadTraces() {
  const box = $("traces");
  try {
    const j = await getJson("/api/traces"); box.replaceChildren(); box.className = "";
    if (!j.traces.length) box.append(el("div", "No traces yet. A trace of each ask (who worked, waited or was blocked, and for how long) appears here once work is traced.", "msg"));
    for (const t of j.traces) {
      const row = el("div", undefined, "row"), b = el("button", "Waterfall"); b.type = "button"; b.setAttribute("aria-pressed", "false");
      b.onclick = async () => {
        try { const d = await getJson("/api/trace?ask=" + encodeURIComponent(t.ask)); box.querySelectorAll(".row.sel").forEach((e) => e.classList.remove("sel"));
              row.classList.add("sel"); b.setAttribute("aria-pressed", "true"); drawWaterfall(d.ask, d.spans); }
        catch (e) { $("wf").replaceChildren(el("div", "This trace could not be read.", "bad")); }
      };
      row.append(el("span", t.ask, "t"), el("span", dur(t.duration) + ", " + plural(t.stalls.count, "stall", "stalls") + " (" + dur(t.stalls.seconds) + ")", "dim"), b);
      box.append(row);
    }
  } catch (e) { box.textContent = "Traces are unreadable right now."; box.className = "bad"; }
}
async function loadDocs() {
  const box = $("docs");
  try {
    const j = await getJson("/api/docs"); box.replaceChildren(); box.className = "";
    if (!j.docs.some((d) => d.root === "state")) box.append(el("div", j.docs.length ? "No local documents in the state docs directory yet. The repo's own documents are listed below." : (j.reason ? j.reason + ". " : "") + "Documents (.html, .md, .png, .css, .svg) placed in the state docs directory or the repo docs directory are listed here.", "msg"));
    const ul = el("ul", undefined, "docs");
    for (const d of j.docs) {
      const li = el("li"), a = el("a", d.path);
      a.href = "/docs/" + d.path.split("/").map(encodeURIComponent).join("/"); a.target = "_blank"; a.rel = "noopener noreferrer";
      li.append(a, el("span", "  " + d.root, "dim")); ul.append(li);
    }
    if (j.docs.length) box.append(ul);
    if (j.truncated) box.append(el("div", "The list is cut at its bound.", "msg"));
  } catch (e) { if (!box.querySelector("ul")) { box.textContent = "The docs list is unreadable right now."; box.className = "bad"; } }
}
loadTraces(); loadDocs(); setInterval(loadDocs, 60000);
const es = new EventSource("/events");
es.onopen = () => conn("live", "live");
es.onmessage = (m) => { conn("live", "live"); draw(JSON.parse(m.data)); };
es.onerror = () => { conn(es.readyState === 2 ? "disconnected" : "reconnecting", "down"); if (es.readyState === 2) $("sources").textContent = "disconnected: reload to retry"; };
</script></main></body></html>
"""


def deep_scrub(scrub):
    """A scrub of a string or a mapping (what the trace readers hand to their `scrub`) from the Cockpit's string scrub `scrub(text, limit)`."""
    def one(value):
        if isinstance(value, str):
            return scrub(value, ui_view.TEXT_MAX)
        if isinstance(value, dict):
            return {str(k): one(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [one(v) for v in value]
        return value
    return one


def load_trace_reader():
    """`fleetkit.trace.reader`, the ONE reader of the trace files; ImportError (with the cause) when fleetkit/ is not next to bin/."""
    top = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    if not os.path.isdir(os.path.join(top, "fleetkit")):
        raise ImportError("fleetkit/ is missing next to bin/ (looked in %s): the traces need it" % top)
    if top not in sys.path:
        sys.path.append(top)
    from fleetkit.trace import reader
    return reader


class Sources:
    """The two state files: re-read only when their (size, mtime) changed, each keeping its last good document. `version` rises with every change."""

    def __init__(self, state_dir, scrub, clock=time.time):
        self.dir, self.scrub, self.clock = state_dir, scrub, clock
        self.good, self.status, self.seen = {}, {}, {}
        self.settled = set()
        self.version, self.snapshot = 0, None
        self.cond = threading.Condition()

    def _signature(self, name):
        try:
            st = os.lstat(os.path.join(self.dir, STATE_FILES[name]))
            return (st.st_size, st.st_mtime_ns)
        except OSError:
            return None

    def read_now(self, name):
        doc, problem = cloud_worker.read_record_file(os.path.join(self.dir, STATE_FILES[name]), FILE_MAX_BYTES)
        if problem is None:
            self.good[name], self.status[name] = doc, "ok"
        else:
            self.status[name] = "unreadable"
        return doc

    def refresh(self, force=False):
        """Re-read what changed and, if anything did, publish a new snapshot. Returns True when it published."""
        changed = force
        for name in STATE_FILES:
            sig = self._signature(name)
            if force or sig != self.seen.get(name) or name not in self.status:
                self.seen[name] = sig
                self.read_now(name)
                changed = True
        if not changed:
            return False
        self.publish()
        return True

    def publish(self):
        snap = ui_view.shape_snapshot(self.good.get("decisions"), self.status.get("decisions", "unreadable"), self.good.get("cockpit"),
                                      self.status.get("cockpit", "unreadable"), self.scrub, self.settled, int(self.clock()))
        with self.cond:
            if snap != self.snapshot:
                self.snapshot, self.version = snap, self.version + 1
                self.cond.notify_all()

    def fresh_decisions(self):
        """A fresh read for the write route (not the cached view): the list, or Refusal when the file cannot be read."""
        doc = self.read_now("decisions")
        decisions = doc.get("decisions") if isinstance(doc, dict) else None
        if not isinstance(decisions, list):
            raise ui_view.Refusal(503, "decisions.json is unreadable: nothing was sent")
        return decisions


def run_answer_command(entry, ident, value, env=None):
    """(ok, one line) of `decisions answer <id> <allow|deny>` run as the owner's plain shell with the audit marker `via: ui`. Bounded in time."""
    env = dict(os.environ if env is None else env)
    env[VIA_ENV] = "ui"
    try:
        done = subprocess.run([sys.executable, entry, "decisions", "answer", ident, value], capture_output=True, text=True,
                              timeout=ANSWER_TIMEOUT, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as err:
        return False, "the answer command did not finish (%s)" % type(err).__name__
    text = " ".join(((done.stdout if done.returncode == 0 else done.stderr) or "").split())
    return done.returncode == 0, text[:200] or ("exit %d" % done.returncode)


class Server:
    """The listening server and what the handlers share: the token, the sources, the answer lock and the stream count."""

    def __init__(self, state_dir, scrub, answer, port=DEFAULT_PORT, tick=TICK_SECONDS, clock=time.time, trace_scrub=None, repo_docs=None, trace_reader=None):
        self.traces_dir = os.path.join(state_dir, "traces")
        self.docs_roots = [r for r in (os.path.join(state_dir, "docs"), repo_docs) if r]
        self.docs_labelled = [(label, r) for label, r in (("state", os.path.join(state_dir, "docs")), ("repo", repo_docs)) if r]
        self.trace_scrub = trace_scrub or deep_scrub(scrub)
        self.trace_reader = trace_reader
        self.sources = Sources(state_dir, scrub, clock)
        self.answer, self.tick = answer, tick
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.streams = threading.BoundedSemaphore(STREAMS_MAX)
        self.stop = threading.Event()
        self.httpd = ThreadingHTTPServer((BIND, port), make_handler(self))   # an address in use raises OSError: the caller says it in one line
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.sources.refresh(force=True)

    def traces(self, ask=None):
        """(status, document) of the Traces data: the list, or the waterfall data of one ask. The readers never raise; a missing reader is 503."""
        try:
            reader = self.trace_reader or load_trace_reader()
        except ImportError as err:
            return 503, {"message": "traces are unavailable: %s" % err}
        if ask is None:
            return 200, {"traces": ui_view.shape_traces(reader.list_traces(self.traces_dir, self.trace_scrub), self.trace_scrub_text)}
        return 200, {"ask": ask, "spans": ui_view.shape_spans(reader.load_trace(self.traces_dir, ask, self.trace_scrub), self.trace_scrub_text)}

    def trace_scrub_text(self, value, limit):
        text = self.trace_scrub(value)
        return text[:limit] if isinstance(text, str) else ""

    def poll_loop(self):
        while not self.stop.wait(self.tick):
            try:
                self.sources.refresh()
            except Exception:   # a bad read never stops the view
                pass

    def handle_answer(self, ident, value):
        """(status, message) of one answer: a fresh read, the scope check, one delivery at a time, a repeat is 'already settled'."""
        if not self.lock.acquire(timeout=ANSWER_LOCK_WAIT):
            return 409, "another answer is in flight"
        try:
            try:
                decisions = self.sources.fresh_decisions()
                ui_view.answerable(decisions, ident, self.sources.settled)
            except ui_view.Refusal as refusal:
                return refusal.status, refusal.reason
            ok, line = self.answer(ident, value)
            if not ok:
                return 502, "not delivered, the prompt stays open: %s" % line
            self.sources.settled.add(ident)
            self.sources.publish()
            return 200, line or "answered"
        finally:
            self.lock.release()

    def serve(self):
        threading.Thread(target=self.poll_loop, daemon=True).start()
        try:
            self.httpd.serve_forever(poll_interval=0.2)
        finally:
            self.close()

    def close(self):
        self.stop.set()
        with self.sources.cond:
            self.sources.cond.notify_all()
        self.httpd.server_close()


def make_handler(server):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "fleet-ui"

        def log_message(self, *args):   # never logs a request line: no token in a log
            pass

        def _send(self, status, body, ctype="application/json", extra=None):
            raw = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", ctype if "charset" in ctype or not ctype.startswith(("text/", "application/json")) else ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            for k, v in dict(HEADERS, **(extra or {})).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def _json(self, status, message):
            self._send(status, json.dumps({"message": message}))

        def _host_ok(self):
            if not ui_view.host_ok(self.headers.get("Host"), server.port):
                self._json(403, "wrong Host")
                return False
            return True

        def do_GET(self):
            if not self._host_ok():
                return
            url = urllib.parse.urlsplit(self.path)
            path = url.path
            if path == "/":
                nonce = secrets.token_urlsafe(16)
                page = PAGE.replace("@@NONCE@@", nonce).replace("@@TOKEN@@", server.token)
                csp = "default-src 'none'; script-src 'nonce-%s'; style-src 'nonce-%s'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" % (nonce, nonce)
                self._send(200, page, "text/html", {"Content-Security-Policy": csp})
            elif path == "/api/snapshot":
                self._send(200, json.dumps(server.sources.snapshot))
            elif path == "/events":
                self._events()
            elif path in ("/api/traces", "/api/trace"):
                self._traces(path, url.query)
            elif path == "/api/docs":
                if url.query:
                    self._json(400, "no query here")
                else:
                    self._send(200, json.dumps(ui_docs.list_docs(server.docs_labelled)))
            elif path.startswith("/docs/"):
                self._doc(path[len("/docs/"):])
            else:
                self._json(404, "not found")

        def _traces(self, path, query):
            try:
                ask = ui_view.parse_ask(urllib.parse.parse_qs(query, keep_blank_values=True)) if path == "/api/trace" else None
                if path == "/api/traces" and query:
                    raise ui_view.Refusal(400, "no query here")
            except ui_view.Refusal as refusal:
                self._json(refusal.status, refusal.reason)
                return
            status, doc = server.traces(ask)
            self._send(status, json.dumps(doc))

        def _doc(self, raw):
            try:
                ctype, data = ui_docs.read_doc(server.docs_roots, raw)
            except ui_docs.NotServed as refused:
                self._json(refused.status, refused.reason)
                return
            self._send(200, data, ctype, {"Content-Security-Policy": ui_docs.CSP})

        def _events(self):
            if not server.streams.acquire(blocking=False):
                self._json(503, "too many streams")
                return
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                for k, v in HEADERS.items():
                    self.send_header(k, v)
                self.end_headers()
                self.close_connection = True
                seen, last = -1, time.monotonic()
                cond = server.sources.cond
                while not server.stop.is_set():
                    with cond:
                        if server.sources.version == seen:
                            cond.wait(timeout=1.0)
                        version, snap = server.sources.version, server.sources.snapshot
                    if version != seen:
                        self.wfile.write(("data: %s\n\n" % json.dumps(snap)).encode("utf-8"))
                        seen, last = version, time.monotonic()
                    elif time.monotonic() - last > KEEPALIVE_SECONDS:
                        self.wfile.write(b": keepalive\n\n")
                        last = time.monotonic()
                    self.wfile.flush()
            except (OSError, ValueError):
                pass   # the client went away
            finally:
                server.streams.release()

        def do_POST(self):
            if self.path.split("?", 1)[0] != "/api/answer":
                self._json(404, "not found")
                return
            try:
                ui_view.check_write_headers(self.headers, server.port, server.token)
                try:
                    length = int(self.headers.get("Content-Length") or "")
                except ValueError:
                    raise ui_view.Refusal(400, "Content-Length is required") from None
                if length < 0 or length > ui_view.BODY_MAX:
                    raise ui_view.Refusal(400, "the body is too large")
                ident, value = ui_view.parse_answer(self.rfile.read(length))
            except ui_view.Refusal as refusal:
                self.close_connection = True
                self._json(refusal.status, refusal.reason)
                return
            status, message = server.handle_answer(ident, value)
            self._json(status, message)

        def do_PUT(self):
            self._json(405, "method not allowed")

        do_DELETE = do_PATCH = do_PUT

    return Handler


def serve(state_dir, scrub, entry, port=DEFAULT_PORT, open_browser=False, out=sys.stdout, err=sys.stderr, trace_scrub=None, repo_docs=None):
    """Run until SIGINT or SIGTERM. Exit code: 0 a clean stop, 1 when the port cannot be bound (one line, no fallback to another port or address)."""
    import signal
    try:
        server = Server(state_dir, scrub, lambda ident, value: run_answer_command(entry, ident, value), port,
                        trace_scrub=trace_scrub, repo_docs=repo_docs)
    except OSError as exc:
        err.write("fleet-switchboard: ui: cannot listen on %s:%d (%s): is another ui running? Use --port\n" % (BIND, port, exc.strerror or exc))
        return 1
    url = "http://%s:%d/" % (BIND, server.port)
    out.write("fleet-switchboard ui: %s (this machine only; Ctrl-C stops it)\n" % url)
    out.flush()
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.httpd.shutdown, daemon=True).start())
    if open_browser:
        import webbrowser
        webbrowser.open(url)
    try:
        server.serve()
    except KeyboardInterrupt:
        server.close()
    return 0
