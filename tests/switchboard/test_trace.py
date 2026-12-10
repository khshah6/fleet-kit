"""Ask-level tracing, Phase 1 (ask #2): the span model, the daemon hook, the private files, retention and `fleet-switchboard trace`.

Names are synthetic (acme/api#42). Nothing here pins an exact set or size: it checks behaviour (ids, links, modes, what a file holds or does not hold).
Test input table (every input and outside call of bin/trace_hook.py and fleetkit/trace):
  - a trace line of a file (missing, corrupt, truncated): TestTraceRead
  - an observation of a pass (name, status, fleet.issue/repo/role/reports_to) and the block kind: TestTraceEmit
  - the state directory (unwritable, a file in the way): TestTraceFailOpen
  - the clock and the age and size of a file: TestTraceRetention
  - a secret in a span's text, at write time and at read time: TestTraceRedaction
  - gh, OpenCode and herdr calls: none are made (TestTraceNoCalls)
  - imports of the new code: TestTraceImports
"""
import ast
import gzip
import importlib.util
import json
import os
import statistics
import stat
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fleetkit.trace import model, reader, store, stitch, summary   # noqa: E402
from support.loader import sb   # noqa: E402

_spec = importlib.util.spec_from_file_location("trace_hook_under_test", str(REPO / "bin" / "trace_hook.py"))
hook = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hook)

REPO_NAME, ASK = "acme/api", 42
FAKE_TOKEN = "ghp_" + "a1b2c3d4e5f6a7b8c9d0" * 2   # a made-up credential shape


def obs(name, status, role="worker", boss="acme-orch", issue=ASK, repo=REPO_NAME):
    return types.SimpleNamespace(name=name, status=status, problem=None, fleet={"name": name, "role": role, "reports_to": boss, "issue": issue, "repo": repo})


def discovery(*observations):
    return types.SimpleNamespace(agents={o.name: o for o in observations})


def new_tracer(state, kind_of=lambda o: "permission", scrub=None):
    return hook.Tracer(state, scrub or sb.trace_scrub, kind_of, lambda o: (o.fleet or {}).get("repo"), lambda d, o: (o.fleet or {}).get("reports_to"))


class StateCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / "state"
        self.state.mkdir()

    def records(self):
        found, _, _ = store.read_records(self.state, REPO_NAME, ASK)
        return found


class TestTraceModel(unittest.TestCase):
    def test_trace_id_is_the_first_32_hex_of_the_ask_digest(self):
        import hashlib
        self.assertEqual(model.trace_id(REPO_NAME, ASK), hashlib.sha256(b"ask:acme/api#42").hexdigest()[:32])
        self.assertNotEqual(model.trace_id(REPO_NAME, ASK), model.trace_id(REPO_NAME, ASK + 1))

    def test_a_record_survives_the_line_codec_and_keeps_room_for_more_attributes(self):
        span = model.make_span(model.trace_id(REPO_NAME, ASK), "k", "n", model.ACTIVE, 100.0, end=105.5, attributes={"turns": 3})
        back = model.decode(model.encode(span))
        self.assertEqual(back["attributes"]["turns"], 3)
        self.assertEqual(back["end_unix_nano"] - back["start_unix_nano"], 5_500_000_000)
        later = dict(span, extra_future_key="x")   # a later version may add a key
        self.assertIsNotNone(model.decode(model.encode(later)))

    def test_a_malformed_line_decodes_to_none(self):
        for line in ("", "not json", "[1,2]", '{"trace_id": "a"}', '{"trace_id":"a","span_id":"b","name":"n","start_unix_nano":"x"}', '{"trace_id":"a","span_id":"b","name":'):
            self.assertIsNone(model.decode(line), line)

    def test_an_unknown_kind_is_refused_when_a_span_is_made(self):
        with self.assertRaises(ValueError):
            model.make_span("t", "k", "n", "nonsense", 1.0)


class TestTraceEmit(StateCase):
    def run_session(self):
        tracer = new_tracer(self.state, kind_of=lambda o: "ended turn" if o.name == "acme-w2" else "permission")
        now = 1_000.0
        for step, (a, b) in enumerate([("working", "working"), ("blocked", "blocked"), ("blocked", "working"), ("working", "idle")]):
            tracer.tick(discovery(obs("acme-orch", "working", role="orchestrator", boss=None), obs("acme-w1", a), obs("acme-w2", b)), now + step * 60)
        hook.note_judge(self.state, sb.trace_scrub, REPO_NAME, ASK, "acme-w1", now + 10, now + 12, "allow")
        for step in range(hook.GONE_PASSES + 1):
            tracer.tick(discovery(), now + 400 + step)
        return tracer

    def test_s1_spans_carry_the_deterministic_trace_id_and_link_to_their_parents(self):
        self.run_session()
        records = self.records()
        self.assertTrue(records)
        want = model.trace_id(REPO_NAME, ASK)
        self.assertEqual({r["trace_id"] for r in records}, {want})
        kinds = {r["kind"] for r in records}
        for kind in (model.ASK, model.ORCHESTRATOR, model.WORKER, model.ACTIVE, model.BLOCKED_HUMAN, model.BLOCKED_ENDED, model.BLOCKED_JUDGE):
            self.assertIn(kind, kinds)
        latest = {}
        for r in records:
            latest[r["span_id"]] = r
        orch = next(r for r in latest.values() if r["kind"] == model.ORCHESTRATOR)
        worker = next(r for r in latest.values() if r["kind"] == model.WORKER and r["attributes"]["agent"] == "acme-w1")
        root = next(r for r in latest.values() if r["kind"] == model.ASK)
        self.assertIsNone(root["parent_span_id"])
        self.assertEqual(orch["parent_span_id"], root["span_id"])
        self.assertEqual(worker["parent_span_id"], orch["span_id"])
        for r in latest.values():
            if r["kind"] in model.PHASE_KINDS:
                self.assertIn(r["parent_span_id"], latest)
                self.assertIn(latest[r["parent_span_id"]]["kind"], (model.WORKER, model.ORCHESTRATOR))

    def test_every_span_is_closed_once_its_agents_are_gone(self):
        self.run_session()
        latest = {r["span_id"]: r for r in self.records()}
        self.assertTrue(all(r["end_unix_nano"] is not None for r in latest.values()))

    def test_one_bad_look_does_not_end_an_agents_spans(self):
        tracer = new_tracer(self.state)
        tracer.tick(discovery(obs("acme-w1", "working")), 10.0)
        tracer.tick(discovery(), 20.0)   # discovery failed once
        tracer.tick(discovery(obs("acme-w1", "working")), 30.0)
        phases = [r for r in self.records() if r["kind"] == model.ACTIVE]
        self.assertEqual(len({r["span_id"] for r in phases}), 1)

    def test_a_restart_closes_the_spans_it_left_open_and_marks_them(self):
        first = new_tracer(self.state)
        first.tick(discovery(obs("acme-w1", "working")), 10.0)
        second = new_tracer(self.state)   # a new daemon: no memory
        second.tick(discovery(obs("acme-w1", "working")), 500.0)
        old = [r for r in self.records() if r["kind"] == model.ACTIVE and r["start_unix_nano"] == model.nanos(10.0)]
        self.assertTrue(any(r["end_unix_nano"] is not None and r["attributes"].get("interrupted") for r in old))

    def test_an_agent_with_no_ask_makes_no_trace(self):
        new_tracer(self.state).tick(discovery(obs("acme-cos", "working", issue=None)), 10.0)
        self.assertFalse((self.state / "traces").exists())

    def test_an_idle_agent_has_a_worker_span_and_no_phase(self):
        new_tracer(self.state).tick(discovery(obs("acme-w1", "idle")), 10.0)
        kinds = {r["kind"] for r in self.records()}
        self.assertIn(model.WORKER, kinds)
        self.assertFalse(kinds & set(model.PHASE_KINDS))

    def test_wait_spans_are_written_with_their_kind_and_only_those_kinds(self):
        self.assertTrue(hook.note_wait(self.state, sb.trace_scrub, REPO_NAME, ASK, "acme-w1", "wait.ci", 1.0, 31.0))
        self.assertFalse(hook.note_wait(self.state, sb.trace_scrub, REPO_NAME, ASK, "acme-w1", "active", 1.0, 31.0))
        self.assertEqual([r["kind"] for r in self.records()], ["wait.ci"])


class TestTraceNoCalls(StateCase):
    """S3 and U1: the hook reads the pass's own observations and nothing else."""

    class Recorder:
        def __init__(self, calls, name):
            self.calls, self.name = calls, name

        def __getattr__(self, attr):
            def call(*a, **k):
                self.calls.append((self.name, attr))
            return call

    def engine(self, calls, state=None):
        notes = []
        engine = types.SimpleNamespace(state_dir=state or self.state, config={"intent_repo": REPO_NAME}, sources=[], notes=notes, closed_issues={},
                                       herdr=self.Recorder(calls, "herdr"), v2=self.Recorder(calls, "v2"), gh=self.Recorder(calls, "gh"),
                                       now=lambda: time.time(), _note=lambda event, subject, detail: notes.append(event))
        return engine

    def agents(self):
        return discovery(obs("acme-orch", "working", role="orchestrator", boss=None), *[obs("acme-w%d" % i, "working" if i % 2 else "blocked") for i in range(20)])

    def test_s3_a_traced_pass_makes_no_gh_or_v2_call_and_costs_little(self):
        calls, engine, found = [], None, self.agents()
        engine = self.engine(calls)
        sb.trace_tick(engine, found)   # the first pass loads the module and opens the spans
        times = []
        for i in range(60):
            for o in list(found.agents.values())[1 + i % 15:4 + i % 15]:   # a few agents change state each pass, as in a live fleet
                o.status = "blocked" if o.status == "working" else "working"
            start = time.perf_counter()
            sb.trace_tick(engine, found)
            times.append(time.perf_counter() - start)
        self.assertEqual(calls, [])
        self.assertLess(statistics.median(times), 0.005)
        self.assertEqual(engine.notes, [])

    def test_u1_tracing_off_changes_nothing_and_writes_nothing(self):
        calls, engine = [], None
        engine = self.engine(calls)
        old = os.environ.get("FLEET_TRACE")
        os.environ["FLEET_TRACE"] = "off"
        try:
            self.assertIsNone(sb.trace_tick(engine, self.agents()))
        finally:
            os.environ.pop("FLEET_TRACE") if old is None else os.environ.__setitem__("FLEET_TRACE", old)
        self.assertEqual(calls, [])
        self.assertFalse((self.state / "traces").exists())
        self.assertFalse(hasattr(engine, "_tracer"))

    def test_u1_a_failing_emitter_never_reaches_the_pass_and_is_noted_once(self):
        calls = []
        engine = self.engine(calls)
        engine._tracer = types.SimpleNamespace(tick=lambda *a: 1 / 0, maintain=lambda *a: None)
        for _ in range(3):
            self.assertIsNone(sb.trace_tick(engine, self.agents()))
        self.assertEqual(calls, [])
        self.assertEqual(engine.notes, ["trace.error"])


class TestTraceFailOpen(StateCase):
    def test_s4_an_unwritable_state_directory_does_not_raise(self):
        blocker = Path(self.tmp.name) / "afile"
        blocker.write_text("x")
        tracer = new_tracer(blocker)   # state_dir is a file: traces/ cannot be made
        self.assertEqual(tracer.tick(discovery(obs("acme-w1", "working")), 1.0), 0)
        self.assertFalse(hook.note_judge(blocker, sb.trace_scrub, REPO_NAME, ASK, "acme-w1", 1.0, 2.0))

    def test_s4_a_read_only_traces_directory_does_not_raise(self):
        (self.state / "traces").mkdir()
        (self.state / "traces").chmod(0o500)
        self.addCleanup((self.state / "traces").chmod, 0o700)
        if os.access(str(self.state / "traces"), os.W_OK):
            self.skipTest("running with rights that ignore directory modes")
        self.assertEqual(new_tracer(self.state).tick(discovery(obs("acme-w1", "working")), 1.0), 0)

    def test_s4_the_cli_says_no_trace_for_a_missing_file(self):
        code, text = hook.run_cli(self.state, "acme/api#42", time.time(), sb.trace_scrub)
        self.assertEqual(code, 1)
        self.assertIn("no trace", text)

    def test_s4_a_corrupt_and_truncated_file_still_summarises_its_good_lines(self):
        tracer = new_tracer(self.state)
        tracer.tick(discovery(obs("acme-w1", "working")), 100.0)
        path = Path(store.trace_path(self.state, REPO_NAME, ASK))
        with open(path, "ab") as handle:
            handle.write(b"garbage not json\n{\"trace_id\": \"abc\", \"span_id\": \"de")   # a bad line, then a line cut off
        code, text = hook.run_cli(self.state, "acme/api#42", 200.0, sb.trace_scrub)
        self.assertEqual(code, 0, text)
        self.assertIn("skipped", text)
        self.assertIn("active", text)

    def test_s4_a_file_of_only_garbage_is_no_trace(self):
        path = Path(store.trace_path(self.state, REPO_NAME, ASK))
        path.parent.mkdir(parents=True)
        path.write_bytes(b"\x00\x01 nothing\n")
        code, text = hook.run_cli(self.state, "acme/api#42", 1.0, sb.trace_scrub)
        self.assertEqual((code, "no trace" in text), (1, True))

    def test_a_bad_ask_name_is_a_usage_error_and_never_a_path(self):
        for bad in ("acme/api", "../x#1", "acme/api#0", "#4", "acme/api#x"):
            self.assertEqual(hook.run_cli(self.state, bad, 1.0, sb.trace_scrub)[0], 2, bad)


class TestTraceRetention(StateCase):
    def put(self, name, size=100, age_days=0, now=None):
        path = Path(store.traces_dir(self.state)) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        line = model.encode(model.make_span("t" * 32, "k", "n", model.ACTIVE, 1.0, end=2.0)) + "\n"
        path.write_text(line * max(1, size // len(line)))
        stamp = (now or time.time()) - age_days * 86400
        os.utime(path, (stamp, stamp))
        return path

    def test_s5_old_files_go_oversized_files_are_cut_and_closed_asks_are_gzipped(self):
        now = time.time()
        old = self.put("acme_api_1.jsonl", age_days=31)
        big = self.put("acme_api_2.jsonl", size=store.ASK_CAP_BYTES + 2_000_000)
        closed = self.put("acme_api_3.jsonl")
        fresh = self.put("acme_api_4.jsonl")
        done = store.run_retention(self.state, now, closed_stems={"acme_api_3"})
        self.assertFalse(old.exists())
        self.assertLessEqual(big.stat().st_size, store.ASK_CAP_BYTES)
        self.assertTrue(big.read_text().endswith("\n"))
        self.assertFalse(closed.exists())
        self.assertTrue(Path(str(closed) + ".gz").exists())
        self.assertTrue(fresh.exists())
        self.assertTrue(done)

    def test_a_gzipped_ask_is_still_read_and_a_resumed_ask_keeps_its_old_lines(self):
        self.put("acme_api_42.jsonl")
        store.run_retention(self.state, time.time(), closed_stems={"acme_api_42"})
        before = len(self.records_any())
        new_tracer(self.state).tick(discovery(obs("acme-w1", "working")), 5.0)
        self.assertGreater(len(self.records_any()), before)
        store.run_retention(self.state, time.time(), closed_stems={"acme_api_42"})
        self.assertGreaterEqual(len(self.records_any()), before)

    def records_any(self):
        return store.read_records(self.state, REPO_NAME, ASK)[0]

    def test_an_ask_nobody_wrote_to_for_a_day_counts_as_closed(self):
        quiet = self.put("acme_api_5.jsonl", age_days=2)
        store.run_retention(self.state, time.time())
        self.assertFalse(quiet.exists())
        self.assertTrue(Path(str(quiet) + ".gz").exists())

    def test_a_cap_stops_a_file_growing(self):
        path = Path(store.trace_path(self.state, REPO_NAME, ASK))
        self.assertTrue(store.append_lines(path, ["x" * 50], cap=100)[0])
        self.assertFalse(store.append_lines(path, ["y" * 80], cap=100)[0])
        self.assertLessEqual(path.stat().st_size, 100)

    def test_maintain_runs_at_most_once_an_hour(self):
        tracer = new_tracer(self.state)
        self.put("acme_api_9.jsonl", age_days=40)
        self.assertTrue(tracer.maintain(time.time()))
        self.put("acme_api_9.jsonl", age_days=40)
        self.assertEqual(tracer.maintain(time.time() + 60), [])


class TestTraceRedaction(StateCase):
    def emit_secret(self):
        tracer = new_tracer(self.state)
        o = obs("acme-w1", "blocked")
        o.fleet["note"] = "x"
        tracer.kind_of = lambda observation: "permission " + FAKE_TOKEN   # text from outside reaches an attribute
        tracer.tick(discovery(o), 10.0)

    def test_s2_the_file_holds_the_redacted_form_and_has_mode_0600(self):
        self.emit_secret()
        path = Path(store.trace_path(self.state, REPO_NAME, ASK))
        self.assertNotIn(FAKE_TOKEN, path.read_text())
        self.assertIn("[redacted]", path.read_text())
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_a_file_that_already_had_another_mode_is_set_to_0600(self):
        path = Path(store.trace_path(self.state, REPO_NAME, ASK))
        path.parent.mkdir(parents=True)
        path.write_text("")
        path.chmod(0o644)
        store.append_lines(str(path), ["{}"])
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_a_trace_file_is_not_followed_through_a_link(self):
        target = Path(self.tmp.name) / "elsewhere"
        target.write_text("keep")
        path = Path(store.trace_path(self.state, REPO_NAME, ASK))
        path.parent.mkdir(parents=True)
        path.symlink_to(target)
        self.assertFalse(store.append_lines(str(path), ["{}"])[0])
        self.assertEqual(target.read_text(), "keep")

    def test_s10_a_secret_that_reached_the_file_by_another_route_is_not_printed(self):
        span = model.make_span(model.trace_id(REPO_NAME, ASK), "k", "worker " + FAKE_TOKEN, model.WORKER, 1.0, end=9.0, attributes={"agent": "agent " + FAKE_TOKEN})
        stall = model.make_span(model.trace_id(REPO_NAME, ASK), "s", "blocked.human", model.BLOCKED_HUMAN, 2.0, parent=span["span_id"], end=8.0, attributes={"agent": "agent " + FAKE_TOKEN})
        path = Path(store.trace_path(self.state, REPO_NAME, ASK))
        path.parent.mkdir(parents=True)
        path.write_text("\n".join(model.encode(s) for s in (span, stall)) + "\n")   # written raw, as an older or foreign writer might
        for kwargs in ({}, {"fast": True}, {"as_json": True}):
            code, text = hook.run_cli(self.state, "acme/api#42", 20.0, sb.trace_scrub, **kwargs)
            self.assertEqual(code, 0)
            self.assertNotIn(FAKE_TOKEN, text)


class TestTraceSummary(StateCase):
    def build(self):
        trace = model.trace_id(REPO_NAME, ASK)
        root = model.make_span(trace, "ask", "acme/api#42", model.ASK, 0.0, end=1000.0)
        worker = model.make_span(trace, "agent:w", "acme-w1", model.WORKER, 0.0, parent=root["span_id"], end=1000.0, attributes={"agent": "acme-w1"})
        spans = [root, worker,
                 model.make_span(trace, "a", "active", model.ACTIVE, 0.0, parent=worker["span_id"], end=400.0, attributes={"agent": "acme-w1"}),
                 model.make_span(trace, "b", "blocked.human", model.BLOCKED_HUMAN, 400.0, parent=worker["span_id"], end=900.0, attributes={"agent": "acme-w1"}),
                 model.make_span(trace, "c", "blocked.human", model.BLOCKED_HUMAN, 900.0, parent=worker["span_id"], attributes={"agent": "acme-w1"})]
        path = Path(store.trace_path(self.state, REPO_NAME, ASK))
        path.parent.mkdir(parents=True)
        path.write_text("\n".join(model.encode(s) for s in spans) + "\n")

    def test_the_summary_names_the_biggest_stall_first_and_totals_the_phases(self):
        self.build()
        code, text = hook.run_cli(self.state, "acme/api#42", 1000.0, sb.trace_scrub, as_json=True)
        data = json.loads(text)
        self.assertEqual(code, 0)
        self.assertEqual(data["trace_id"], model.trace_id(REPO_NAME, ASK))
        self.assertAlmostEqual(data["wall_seconds"], 1000.0, places=1)
        self.assertAlmostEqual(data["phases"]["active"]["seconds"], 400.0, places=1)
        self.assertEqual(data["stalls"][0]["kind"], "blocked.human")
        self.assertGreaterEqual(data["stalls"][0]["seconds"], data["stalls"][-1]["seconds"])
        self.assertTrue(any(row["open"] for row in data["stalls"]))

    def test_fast_leaves_out_the_timeline_and_the_default_has_it(self):
        self.build()
        fast = hook.run_cli(self.state, "acme/api#42", 1000.0, sb.trace_scrub, fast=True)[1]
        full = hook.run_cli(self.state, "acme/api#42", 1000.0, sb.trace_scrub)[1]
        self.assertNotIn("timeline", fast)
        self.assertIn("timeline", full)
        self.assertIn("stalls", fast)

    def test_a_span_cycle_in_corrupt_data_ends(self):
        trace = model.trace_id(REPO_NAME, ASK)
        a = model.make_span(trace, "a", "a", model.WORKER, 0.0, end=1.0)
        b = model.make_span(trace, "b", "b", model.WORKER, 0.0, end=1.0, parent=a["span_id"])
        a = dict(a, parent_span_id=b["span_id"])
        rows = stitch.depth_first(stitch.stitch([a, b], 2.0))
        self.assertLessEqual(len(rows), 2)


class TestTraceReader(StateCase):
    def test_list_and_load_return_the_ask_and_its_spans(self):
        new_tracer(self.state).tick(discovery(obs("acme-w1", "blocked")), 100.0)
        directory = store.traces_dir(self.state)
        listed = reader.list_traces(directory, now=160.0)
        self.assertEqual([row["ask"] for row in listed], ["acme/api#42"])
        self.assertEqual(listed[0]["trace_id"], model.trace_id(REPO_NAME, ASK))
        self.assertGreaterEqual(listed[0]["stalls"]["count"], 1)
        spans = reader.load_trace(directory, "acme/api#42", now=160.0)
        self.assertTrue(any(s["kind"] == model.BLOCKED_HUMAN for s in spans))

    def test_the_readers_skip_links_corrupt_lines_and_hide_secrets(self):
        directory = Path(store.traces_dir(self.state))
        directory.mkdir(parents=True)
        outside = Path(self.tmp.name) / "outside.jsonl"
        outside.write_text("{}")
        (directory / "acme_api_7.jsonl").symlink_to(outside)
        span = model.make_span(model.trace_id(REPO_NAME, ASK), "k", "worker " + FAKE_TOKEN, model.WORKER, 1.0, end=2.0, attributes={"agent": FAKE_TOKEN})
        (directory / "acme_api_42.jsonl").write_text("junk\n" + model.encode(span) + "\n")
        listed = reader.list_traces(str(directory), sb.trace_scrub)
        self.assertEqual(len(listed), 1)
        text = json.dumps([listed, reader.load_trace(str(directory), "acme/api#42", sb.trace_scrub), reader.load_trace(str(directory), "acme/api#7", sb.trace_scrub)])
        self.assertNotIn(FAKE_TOKEN, text)

    def test_missing_directory_and_bad_ask_give_empty_answers(self):
        self.assertEqual(reader.list_traces(os.path.join(self.tmp.name, "nope")), [])
        self.assertEqual(reader.load_trace(self.tmp.name, "not an ask"), [])


def non_stdlib_imports(source, package_dirs=("fleetkit",)):
    """Every module name a source imports that is not the standard library, read from the syntax tree: `import x`, `from x import y`, and a constant-named
    `__import__` or `import_module` call. Relative imports are within the package and not listed. Known limit: a non-constant import name is reported as `<dynamic>`."""
    stdlib = set(sys.stdlib_module_names) | {"__future__"}
    found = []
    for node in ast.walk(ast.parse(source)):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names = [node.module or ""]
        elif isinstance(node, ast.Call):
            fn = node.func
            called = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
            if called in ("__import__", "import_module"):
                arg = node.args[0] if node.args else None
                names = [arg.value] if isinstance(arg, ast.Constant) and isinstance(arg.value, str) else ["<dynamic>"]
        for name in names:
            top = name.split(".")[0]
            if top not in stdlib and top not in package_dirs:
                found.append(name)
    return found


class TestTraceImports(unittest.TestCase):
    def files(self):
        return sorted((REPO / "fleetkit" / "trace").glob("*.py")) + [REPO / "bin" / "trace_hook.py"]

    def test_s9_only_the_standard_library_is_imported(self):
        for path in self.files():
            allowed = non_stdlib_imports(path.read_text())
            # trace_hook imports the package through the one guarded, constant-named-prefix import (a non-constant name: it is the listed dynamic import)
            self.assertEqual([n for n in allowed if n != "<dynamic>"], [], str(path))

    def test_the_scan_catches_a_differently_spelled_third_party_import(self):
        for source in ("import requests", "import requests as r", "from requests import get", "from opentelemetry.sdk import trace", "__import__('requests')",
                       "import importlib\nimportlib.import_module('requests')"):
            self.assertEqual(len(non_stdlib_imports(source)), 1, source)
        self.assertEqual(non_stdlib_imports("import os, json\nfrom fleetkit.trace import model\nfrom . import x"), [])

    def test_nothing_opens_a_network_address_or_runs_a_process(self):
        for path in self.files():
            tree = ast.parse(path.read_text())
            modules = {n.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for n in node.names}
            modules |= {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module and not node.level}
            self.assertFalse(modules & {"socket", "http", "urllib", "subprocess", "ssl", "ftplib", "smtplib"}, str(path))

    def test_s11_the_new_unit_has_its_row(self):
        row = (REPO / "docs" / "architecture" / "units" / "trace_hook.py.row").read_text()
        self.assertTrue(row.startswith("| `trace_hook.py` |"))


if __name__ == "__main__":
    unittest.main()
