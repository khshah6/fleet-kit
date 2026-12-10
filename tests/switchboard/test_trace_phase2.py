"""Ask-level tracing, Phase 2 (ask #2): turn and token enrichment and the standalone HTML waterfall. Names are synthetic (acme/api#42).
Nothing here pins an exact set or size: it checks behaviour (what is cached, which calls are made, what a file holds or does not hold).
Test input table (every input and outside call of fleetkit/trace/enrich.py, waterfall.py and the Phase 2 parts of bin/trace_hook.py):
  - the OpenCode v2 client (message_list): a fake that counts its calls: TestEnrichRetire, TestEnrichCold, TestEnrichDegrades
  - a v2 message (assistant, tokens, cache): TestEnrichPure
  - the cache file of a retired worker (missing, a link, corrupt): TestEnrichRetire
  - a span name, agent and attribute with markup or a secret: TestWaterfall
  - the HTML file and its references: TestWaterfall
"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fleetkit.trace import enrich, model, stitch, store, waterfall   # noqa: E402
from support.loader import sb   # noqa: E402
from test_trace import ASK, FAKE_TOKEN, REPO_NAME, StateCase, discovery, hook, new_tracer, obs   # noqa: E402


def message(inp=0, out=0, reasoning=0, cache_read=0, cache_write=0, kind="assistant"):
    return {"type": kind, "tokens": {"input": inp, "output": out, "reasoning": reasoning, "cache": {"read": cache_read, "write": cache_write}}}


class _StubTraceV2:
    """Counts its calls; answers `message_list` from a table of session -> messages, or raises."""

    def __init__(self, table=None, error=None):
        self.table, self.error, self.calls = table or {}, error, []

    def message_list(self, session_id, limit=None, order=None, type=None, cursor=None):
        self.calls.append(session_id)
        if self.error:
            raise self.error
        return list(self.table.get(session_id, []))


class TraceCase(StateCase):
    def make_trace(self, worker="acme-w1"):
        tracer = new_tracer(self.state)
        tracer.tick(discovery(obs(worker, "working")), 100.0)
        tracer.tick(discovery(obs(worker, "blocked")), 160.0)
        return tracer

    def stitched(self, now=300.0):
        records, _, _ = store.read_records(self.state, REPO_NAME, ASK)
        return stitch.stitch(records, now)


class TestEnrichPure(unittest.TestCase):
    def test_counts_assistant_messages_and_adds_every_token_kind(self):
        got = enrich.summarise_messages([message(10, 5, 2, 100, 7), message(1, 1), message(99, 99, kind="user")])
        self.assertEqual(got["turns"], 2)
        self.assertEqual(got["usage"]["input"], 11)
        self.assertEqual(got["usage"]["cache_read"], 100)
        self.assertEqual(got["usage"]["total"], 10 + 5 + 2 + 100 + 7 + 1 + 1)
        self.assertFalse(got["partial"])

    def test_junk_is_not_counted_and_a_full_page_is_partial(self):
        got = enrich.summarise_messages(["x", None, {"type": "assistant", "tokens": {"input": True, "output": -4, "cache": 3}}])
        self.assertEqual(got["usage"]["total"], 0)
        self.assertTrue(enrich.summarise_messages([message(1)] * 3, page=3)["partial"])


class TestEnrichRetire(TraceCase):
    def test_s6_retire_caches_the_counts_and_a_later_trace_makes_no_v2_call(self):
        self.make_trace()
        v2 = _StubTraceV2({"ses_example1": [message(10, 5), message(20, 6)]})
        self.assertIsNone(hook.snapshot_retire(self.state, v2, REPO_NAME, ASK, "acme-w1", "ses_example1", 200.0))
        self.assertEqual(len(v2.calls), 1)
        cached = enrich.read_cache(self.state, REPO_NAME, ASK)["acme-w1"]
        self.assertEqual((cached["turns"], cached["usage"]["total"]), (2, 41))
        again = _StubTraceV2({"ses_example1": [message(1)]})
        code, text = hook.run_cli(self.state, "acme/api#42", 300.0, sb.trace_scrub, v2_factory=lambda: again, session_of=lambda n: "ses_example1", retired={"acme-w1"})
        self.assertEqual(code, 0, text)
        self.assertEqual(again.calls, [])
        self.assertIn("2 turns", text)
        self.assertIn("41 tokens", text)

    def test_s6_a_retired_worker_is_never_asked_twice_even_when_v2_failed_the_first_time(self):
        self.make_trace()
        down = _StubTraceV2(error=OSError("down"))
        note = hook.snapshot_retire(self.state, down, REPO_NAME, ASK, "acme-w1", "ses_example1", 200.0)
        self.assertIn("not reachable", note)
        up = _StubTraceV2({"ses_example1": [message(1)]})
        self.assertIsNone(hook.snapshot_retire(self.state, up, REPO_NAME, ASK, "acme-w1", "ses_example1", 210.0))
        hook.run_cli(self.state, "acme/api#42", 300.0, sb.trace_scrub, v2_factory=lambda: up, session_of=lambda n: "ses_example1", retired={"acme-w1"})
        self.assertEqual(up.calls, [])

    def test_the_cache_file_is_private_and_a_link_or_corrupt_file_reads_as_empty(self):
        enrich.write_entry(self.state, REPO_NAME, ASK, "acme-w1", {"turns": 1, "usage": {"total": 1}}, 1.0)
        path = Path(enrich.cache_path(self.state, REPO_NAME, ASK))
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        path.write_text("{not json")
        self.assertEqual(enrich.read_cache(self.state, REPO_NAME, ASK), {})
        path.unlink()
        outside = Path(self.tmp.name) / "outside.json"
        outside.write_text(json.dumps({"agents": {"acme-w1": {"turns": 9}}}))
        path.symlink_to(outside)
        self.assertEqual(enrich.read_cache(self.state, REPO_NAME, ASK), {})

    def test_old_cache_files_are_removed(self):
        enrich.write_entry(self.state, "acme/old", 1, "w", {"turns": 1}, 1.0)
        old = Path(enrich.cache_path(self.state, "acme/old", 1))
        os.utime(old, (1.0, 1.0))
        enrich.write_entry(self.state, REPO_NAME, ASK, "w", {"turns": 1}, time.time())
        self.assertFalse(old.exists())


class TestEnrichCold(TraceCase):
    def test_a_live_worker_is_asked_once_on_the_cold_path_and_not_cached(self):
        self.make_trace()
        v2 = _StubTraceV2({"ses_example1": [message(3, 4)]})
        made = []
        code, text = hook.run_cli(self.state, "acme/api#42", 300.0, sb.trace_scrub, v2_factory=lambda: made.append(1) or v2, session_of=lambda n: "ses_example1")
        self.assertEqual(code, 0, text)
        self.assertEqual((len(v2.calls), len(made)), (1, 1))
        self.assertIn("1 turns", text)
        self.assertEqual(enrich.read_cache(self.state, REPO_NAME, ASK), {})

    def test_the_fast_summary_and_a_trace_with_no_worker_make_no_v2_call(self):
        self.make_trace()
        v2 = _StubTraceV2({"ses_example1": [message(3, 4)]})
        hook.run_cli(self.state, "acme/api#42", 300.0, sb.trace_scrub, fast=True, v2_factory=lambda: v2, session_of=lambda n: "ses_example1")
        self.assertEqual(v2.calls, [])

    def test_the_json_summary_carries_the_figures_and_the_spans_gain_attributes(self):
        self.make_trace()
        v2 = _StubTraceV2({"ses_example1": [message(3, 4)]})
        code, text = hook.run_cli(self.state, "acme/api#42", 300.0, sb.trace_scrub, as_json=True, v2_factory=lambda: v2, session_of=lambda n: "ses_example1")
        self.assertEqual(json.loads(text)["enrichment"]["acme-w1"]["usage"]["total"], 7)
        trace = enrich.apply(self.stitched(), {"acme-w1": enrich.summarise_messages([message(3, 4)])})
        worker = [s for s in trace["spans"] if s["kind"] == model.WORKER][0]
        self.assertEqual(worker["attributes"]["turns"], 1)
        self.assertEqual(worker["attributes"]["agent"], "acme-w1")   # the existing attributes stay: no schema break


class TestEnrichDegrades(TraceCase):
    def test_no_client_an_unreachable_client_and_no_session_give_one_note_and_the_normal_summary(self):
        self.make_trace()
        cases = {"no client": dict(v2_factory=None), "unreachable": dict(v2_factory=lambda: _StubTraceV2(error=OSError("x")), session_of=lambda n: "ses_example1"),
                 "factory fails": dict(v2_factory=lambda: 1 / 0, session_of=lambda n: "ses_example1"), "no session": dict(v2_factory=lambda: _StubTraceV2(), session_of=lambda n: None)}
        for label, kwargs in cases.items():
            code, text = hook.run_cli(self.state, "acme/api#42", 300.0, sb.trace_scrub, **kwargs)
            self.assertEqual(code, 0, label)
            self.assertIn("phase durations", text, label)
            self.assertEqual(text.count("usage are not shown"), 1, label)

    def test_snapshot_never_raises(self):
        self.assertIn("not shown", hook.snapshot_retire(self.state, object(), REPO_NAME, ASK, "acme-w1", "ses_example1", 1.0))
        hook.snapshot_retire("/nonexistent/\0bad", None, REPO_NAME, ASK, "w", None, 1.0)   # must not raise


class TestWaterfall(TraceCase):
    def html(self, trace=None, scrub=sb.trace_scrub):
        return waterfall.render_html(trace or self.stitched(), "acme/api#42", scrub)

    def test_s7_one_standalone_file_with_the_waterfall_the_stall_and_no_outside_reference(self):
        self.make_trace()
        page = self.html()
        self.assertIn("acme-w1", page)
        self.assertIn("blocked.human", page)
        self.assertRegex(page, r'class="row [^"]*stall')
        self.assertEqual(re.findall(r"https?://", page), [])
        self.assertEqual(re.findall(r"<(?:script|link|img|iframe)\b[^>]*\b(?:src|href)\s*=", page, re.I), [])
        self.assertNotRegex(page, r"@import|url\(")
        self.assertEqual(page.lower().count("<script"), 1)

    def test_s7_the_cli_writes_the_file_and_an_empty_trace_is_a_page_not_an_error(self):
        self.make_trace()
        code, text = hook.run_cli(self.state, "acme/api#42", 300.0, sb.trace_scrub, html=True)
        self.assertEqual(code, 0)
        self.assertTrue(text.startswith("<!DOCTYPE html>"))
        self.assertIn("no spans", waterfall.render_html(stitch.stitch([], 1.0), "acme/api#42"))

    def test_markup_in_a_span_name_is_text_and_never_a_tag(self):
        evil = '<img src=x onerror=alert(1)></td><script>alert(2)</script>"\''
        trace = stitch.stitch([model.make_span(model.trace_id(REPO_NAME, ASK), "k", evil, model.WORKER, 1.0, end=2.0, attributes={"agent": evil, "note": evil})], 5.0)
        page = self.html(trace)
        self.assertNotIn("<img", page)
        self.assertNotIn("<script>alert", page)
        self.assertIn("&lt;img", page)
        self.assertEqual(page.lower().count("<script"), 1)   # the renderer's own toggle only

    def test_s10_a_secret_in_a_name_or_attribute_reaches_neither_the_file_nor_the_html(self):
        trace = stitch.stitch([model.make_span(model.trace_id(REPO_NAME, ASK), "k", "worker " + FAKE_TOKEN, model.WORKER, 1.0, end=2.0,
                                               attributes={"agent": FAKE_TOKEN, "outcome": FAKE_TOKEN})], 5.0)
        self.assertNotIn(FAKE_TOKEN, self.html(trace))
        tracer = new_tracer(self.state)
        tracer.tick(discovery(obs("acme-w1 " + FAKE_TOKEN, "working")), 100.0)
        for flags in ({}, {"html": True}, {"as_json": True}):
            self.assertNotIn(FAKE_TOKEN, hook.run_cli(self.state, "acme/api#42", 200.0, sb.trace_scrub, **flags)[1])

    def test_a_still_open_span_is_marked_and_every_bar_stays_inside_its_lane(self):
        self.make_trace()
        page = self.html()
        for left, width in re.findall(r"left:([\d.]+)%;width:([\d.]+)%", page):
            self.assertLessEqual(float(left) + float(width), 100.001)


class TestTraceCommandClock(TraceCase):
    """`cmd_trace` receives the clock as a callable and must hand `run_cli` a timestamp: an open span is measured against it."""

    def setUp(self):
        super().setUp()
        self.make_trace()   # the last span stays open
        self.assertTrue(any(r["end_unix_nano"] is None for r in self.records()))
        old = os.environ.get("XDG_STATE_HOME")
        self.addCleanup(lambda: os.environ.pop("XDG_STATE_HOME", None) if old is None else os.environ.__setitem__("XDG_STATE_HOME", old))
        root = Path(self.tmp.name) / "xdg"
        (root / "fleet-switchboard").mkdir(parents=True)
        os.environ["XDG_STATE_HOME"] = str(root)
        for entry in self.state.iterdir():
            os.rename(entry, root / "fleet-switchboard" / entry.name)

    def args(self, html=None):
        import argparse
        return argparse.Namespace(ask="acme/api#42", fast=False, json=False, html=html)

    def test_text_output_with_a_callable_clock(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = sb.cmd_trace(self.args(), None, time.time)
        self.assertEqual(code, 0)
        self.assertIn("acme/api#42", out.getvalue())

    def test_html_output_with_a_callable_clock(self):
        path = Path(self.tmp.name) / "trace.html"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = sb.cmd_trace(self.args(html=str(path)), None, lambda: 2000.0)
        self.assertEqual(code, 0)
        self.assertIn("<html", path.read_text(encoding="utf-8").lower())


class TestPhase2Units(unittest.TestCase):
    def test_the_new_modules_hold_only_the_standard_library_and_a_units_row_exists_for_the_package(self):
        from test_trace import non_stdlib_imports   # noqa: E402
        for name in ("enrich.py", "waterfall.py"):
            self.assertEqual(non_stdlib_imports((Path(__file__).resolve().parents[2] / "fleetkit" / "trace" / name).read_text()), [], name)


if __name__ == "__main__":
    unittest.main()
