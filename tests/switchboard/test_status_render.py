"""status_render: the four concise sections, omission of empty parts, the last-5 cap, alignment, and --verbose printing the legacy report."""
import contextlib
import importlib.machinery
import importlib.util
import io
import tempfile
import types
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("status_render", REPO / "tools" / "status_render.py")
sr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sr)


def caretaker(name, repo="acme-org/widget-service", status="idle", rounds=3):
    return {"name": name, "status": status, "fleet": {"role": "caretaker", "repo": repo, "rounds": rounds}}


def done(i, state="completed", rc=0):
    return {"name": "widget-%d" % i, "repo": "acme-org/widget-api", "state": state, "busy": False, "rc": rc, "landed_sha": "abc%04d" % i, "started_at": i}


class TestStatusRender(unittest.TestCase):
    def test_caretakers_columns_align(self):
        lines = sr.caretakers_section([caretaker("a"), caretaker("a-very-long-caretaker-name", status="working")])
        self.assertEqual(lines[0], "Caretakers")
        header, first, second = lines[1:]
        for word in ("REPO", "STATE", "ROUNDS"):
            col = header.index(word)
            self.assertEqual(first[col - 1], " ")
            self.assertEqual(second[col - 1], " ")
        self.assertEqual(first.index("acme-org"), header.index("REPO"))
        self.assertEqual(second.index("acme-org"), header.index("REPO"))

    def test_caretakers_empty_and_non_caretakers_left_out(self):
        self.assertEqual(sr.caretakers_section([{"name": "x", "fleet": {"role": "builder"}}]), ["Caretakers", "  none"])

    def test_workers_active_then_recent_capped_at_five(self):
        rows = [done(i) for i in range(1, 9)] + [{"name": "run-1", "state": "running", "busy": True}, {"name": "q-1", "state": "queued", "busy": True}]
        lines = sr.workers_section(rows)[2:]
        self.assertEqual(len(lines), 7)
        self.assertIn("run-1", lines[0])
        self.assertIn("q-1", lines[1])
        text = "\n".join(lines)
        for i in (4, 5, 6, 7, 8):
            self.assertIn("widget-%d " % i, text + " ")
        self.assertNotIn("widget-3", text)
        self.assertIn("rc=0", lines[2])
        self.assertIn("sha=abc0004", lines[2])

    def test_workers_failed_shows_rc_and_untracked_rows(self):
        lines = sr.workers_section([done(1, "failed", 2), {"name": "untracked-1", "state": "completed", "rc": 0, "landed_sha": None}])
        text = "\n".join(lines)
        self.assertIn("rc=2", text)
        self.assertIn("untracked-1", text)

    def test_workers_title_counts_and_never_drops_active(self):
        act = [{"name": "act-%d" % i, "state": "running"} for i in range(40)]
        act += [{"name": "q-%d" % i, "state": "queued"} for i in range(3)]
        fin = [dict(done(i), name="fin-%d" % i) for i in range(30)]
        lines = sr.workers_section(act + fin)
        self.assertEqual(lines[0], "Active Cloud Workers (40 running, 3 queued)")
        text = "\n".join(lines)
        for r in act:
            self.assertIn(r["name"] + " ", text + " ")
        self.assertEqual(sum(1 for r in fin if r["name"] + " " in text), sr.RECENT_CAP)

    def test_workers_title_labels_pending_separately(self):
        rows = [{"name": "a", "state": "running"}, {"name": "b", "state": "queued"}, {"name": "c", "state": "pending"}]
        self.assertEqual(sr.workers_section(rows)[0], "Active Cloud Workers (1 running, 1 queued, 1 starting)")

    def test_workers_sync_max_note(self):
        rows = lambda n: [{"name": "w-%d" % i, "state": "running"} for i in range(n)]
        note = "(the Floor sync holds its maximum of 200 sessions"
        self.assertIn(note, "\n".join(sr.workers_section(rows(200))))
        self.assertNotIn(note, "\n".join(sr.workers_section(rows(199))))

    def test_workers_empty(self):
        self.assertEqual(sr.workers_section([]), ["Active Cloud Workers", "  none"])

    def test_health_lines_and_local_operators_only_when_positive(self):
        lines = sr.health_section(1000, {"relay": 990, "floor-live": 400})
        self.assertEqual(len(lines), 3)
        self.assertIn("fresh", lines[1])
        self.assertIn("stale", lines[2])
        self.assertNotIn("local operators", "\n".join(lines))
        with_ops = sr.health_section(1000, {"relay": 990, "floor-live": 990}, 2)
        self.assertEqual(len(with_ops), 4)
        self.assertIn("local operators", with_ops[3])
        self.assertEqual(with_ops[1].index("fresh"), with_ops[3].index("2"))

    def test_caretaker_rows_split_from_workers(self):
        ct = {"session": "ct-abc-p3ok", "mode": "orchestrator", "agent": "caretaker", "repo": "acme-org/widget-service", "state": "running"}
        author = {"name": "widget-1", "repo": "acme-org/widget-api", "state": "running", "agent": "author"}
        self.assertTrue(sr.is_caretaker(ct))
        self.assertFalse(sr.is_caretaker(author))
        self.assertTrue(sr.is_caretaker({"session": "ct-x"}))
        self.assertTrue(sr.is_caretaker({"agent": "orchestrator"}))
        text = "\n".join(sr.render_status({"floor_rows": [ct, author], "now": 1, "mtimes": {}}).splitlines())
        caretakers, workers = text.split("Active Cloud Workers")
        self.assertIn("ct-abc-p3ok", caretakers)
        self.assertNotIn("ct-abc-p3ok", workers)
        self.assertIn("widget-1", workers)
        self.assertNotIn("widget-1", caretakers)
        self.assertNotIn("none", caretakers)

    def test_caretakers_none_only_without_any(self):
        self.assertEqual(sr.caretakers_section([], [{"name": "widget-1", "agent": "author"}]), ["Caretakers", "  none"])

    def test_relay_ok_from_probe_sources(self):
        for source in ("floor-live", "pane-relay healthz"):
            text = "\n".join(sr.health_section(1000, {"floor-live": 995}, 0, {"ok": True, "source": source, "age_s": 5}))
            self.assertIn("ok via %s" % source, text)
            self.assertNotIn("missing", text.splitlines()[1])

    def test_relay_missing_when_probe_fails(self):
        self.assertIn("missing", sr.health_section(1000, {"floor-live": 995}, 0, {"ok": False, "source": "", "age_s": None})[1])

    def test_relay_stale_file_is_not_ok(self):
        line = sr.health_section(1000, {"floor-live": 995}, 0, {"ok": True, "source": "switchboard-relay.json", "age_s": 36000})[1]
        self.assertIn("stale", line)
        self.assertNotIn("ok", line)

    def test_probe_relay_sources(self):
        loader = importlib.machinery.SourceFileLoader("fsw_probe", str(REPO / "bin" / "fleet-switchboard"))
        mod = types.ModuleType("fsw_probe")
        mod.__file__ = str(REPO / "bin" / "fleet-switchboard")
        loader.exec_module(mod)
        no, yes = (lambda: False), (lambda: True)
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(mod.probe_relay(d, {"floor-live": 990}, 1000, no)["source"], "floor-live")
            self.assertEqual(mod.probe_relay(d, {}, 1000, yes)["source"], "pane-relay healthz")
            self.assertFalse(mod.probe_relay(d, {"floor-live": 0}, 1000, no)["ok"])
            (Path(d) / "switchboard-relay.json").write_text("{}")
            self.assertEqual(mod.probe_relay(d, {}, 1000, no)["source"], "switchboard-relay.json")

    def test_caretaker_in_both_sources_listed_once(self):
        ct = {"session": "ct-abc", "mode": "orchestrator"}
        lines = sr.caretakers_section([caretaker("ct-abc")], [ct])
        self.assertEqual(sum("ct-abc" in l for l in lines), 1)

    def test_health_missing(self):
        self.assertIn("missing", "\n".join(sr.health_section(1000, {})))

    def test_decisions_omits_zero_parts(self):
        self.assertEqual(sr.decisions_section({"by_tier": {"human": 2}, "count": 2, "errors": 0})[1], "  2 waiting on you")
        self.assertEqual(sr.decisions_section({"by_tier": {}, "count": 0, "errors": 0})[1], "  nothing waiting")
        line = sr.decisions_section({"by_tier": {"human": 0, "cos": 3}, "errors": 1})[1]
        self.assertIn("3 with the Chief of Staff", line)
        self.assertNotIn("0 waiting", line)

    def test_render_has_four_sections(self):
        text = sr.render_status({"agents": [caretaker("a")], "floor_rows": [done(1)], "now": 100, "mtimes": {"relay": 99, "floor-live": 99}, "decisions": {"by_tier": {"human": 1}}})
        titles = [l for l in text.splitlines() if l and not l.startswith(" ")]
        self.assertEqual(titles, ["Caretakers", "Active Cloud Workers (0 running, 0 queued)", "Relay & Local Health", "Decisions / Waiting"])

    def test_collect_files_reads_state_dir(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "floor-live.json").write_text(json.dumps({"sessions": [{"name": "w", "busy": False}]}))
            rows, mtimes = sr.collect_files(d)
        self.assertEqual(len(rows), 1)
        self.assertIn("floor-live", mtimes)
        self.assertNotIn("relay", mtimes)


class TestStatusVerbose(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        loader = importlib.machinery.SourceFileLoader("sb_status_render", str(REPO / "bin" / "fleet-switchboard"))
        spec = importlib.util.spec_from_loader("sb_status_render", loader)
        cls.sb = importlib.util.module_from_spec(spec)
        loader.exec_module(cls.sb)

    def run_status(self, verbose, broken=False):
        sb = self.sb
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        saved_state = sb.state_dir_path
        sb.state_dir_path = lambda: Path(tmp.name)   # no host state is read
        self.addCleanup(setattr, sb, "state_dir_path", saved_state)
        if broken:
            def refuse():
                raise OSError("state refused")
            sb.state_dir_path = refuse
        report = {"ok": True, "agents": {"ok": True, "list": []}, "decisions": {"by_tier": {}, "count": 0, "errors": 0}}
        sb_collect, sb_format, sb_cloud = sb.collect_status, sb.format_status, sb.load_module
        sb.collect_status = lambda runner, now: report
        sb.format_status = lambda r: "LEGACY-REPORT"
        sb.load_module = lambda name: (_ for _ in ()).throw(RuntimeError("off")) if name in ("cloud_worker", "pass_timing") else sb_cloud(name)
        buf, err = io.StringIO(), io.StringIO()
        self.stderr = err
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
                code = sb.cmd_status(types.SimpleNamespace(json=False, verbose=verbose), None, lambda: 1000.0)
        finally:
            sb.collect_status, sb.format_status, sb.load_module = sb_collect, sb_format, sb_cloud
        return code, buf.getvalue()

    def test_verbose_prints_legacy_report(self):
        code, out = self.run_status(True)
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("LEGACY-REPORT\n"))

    def test_a_failing_renderer_falls_back_and_says_why(self):
        code, out = self.run_status(False, broken=True)
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("LEGACY-REPORT\n"))
        self.assertIn("state refused", self.stderr.getvalue())
        self.assertIn("concise output failed", self.stderr.getvalue())

    def test_default_prints_sections_not_legacy(self):
        code, out = self.run_status(False)
        self.assertEqual(code, 0)
        self.assertNotIn("LEGACY-REPORT", out)
        self.assertIn("Decisions / Waiting", out)


if __name__ == "__main__":
    unittest.main()
