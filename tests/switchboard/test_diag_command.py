"""`fleet-switchboard diag <name>`: read-only diagnosis of a stalled agent."""
import io
import json
import os
import tempfile
import time
from types import SimpleNamespace
from unittest import mock

from support.core import Base
from support.loader import captured, sb


def diag_snapshot(root):
    out = {}
    for base, _dirs, files in os.walk(root):
        for f in files:
            p = os.path.join(base, f)
            st = os.stat(p)
            out[p] = (st.st_size, st.st_mtime_ns)
        out[base] = tuple(sorted(os.listdir(base)))
    return out


class diag_TestDiagCommand(Base):
    def setUp(self):
        super().setUp()
        self.state = tempfile.mkdtemp()
        self.scratch = os.path.join(self.state, "scratch", "coder")
        os.makedirs(self.scratch)
        env = mock.patch.dict(os.environ, {"CW_USER_NAMESPACE": "bob"})
        env.start()
        self.addCleanup(env.stop)
        path = mock.patch.object(sb, "state_dir_path", lambda guard=True: self.state)
        path.start()
        self.addCleanup(path.stop)
        self.job = None
        look = mock.patch.object(sb, "_diag_job", lambda name: self.job)
        look.start()
        self.addCleanup(look.stop)

    def run_diag(self, name="coder", **kw):
        args = SimpleNamespace(name=name, json=kw.get("json", False), lines=kw.get("lines", 20))
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            code = sb.cmd_diag(args)
        return code, out.getvalue(), err.getvalue()

    def write(self, name, data, mode="w"):
        with open(os.path.join(self.scratch, name), mode) as h:
            h.write(data)

    def test_all_sections_present(self):
        self.write("report.md", "one\ntwo\n")
        self.write("run.log", "log line\n")
        self.job = ("alive", 123)
        with open(os.path.join(self.state, "audit.jsonl"), "w") as h:
            h.write(json.dumps({"ts": "2026-01-01T00:00:00Z", "actor": "daemon", "event": "message.delivered", "subject": "coder"}) + "\n")
        code, out, _ = self.run_diag()
        self.assertEqual(code, 0)
        for header in ("LIVENESS", "SCRATCH", "REPORT TAIL", "LOG TAIL", "LAST AUDIT"):
            self.assertIn(header, out)
        self.assertIn("alive", out)
        self.assertIn("report.md", out)
        self.assertIn("log line", out)
        self.assertIn("message.delivered", out)

    def test_sections_absent(self):
        os.rmdir(self.scratch)
        with open(os.path.join(self.state, "audit.jsonl"), "w") as h:
            h.write(json.dumps({"ts": "2026-01-01T00:00:00Z", "actor": "coder", "event": "x"}) + "\n")
        code, out, _ = self.run_diag()
        self.assertEqual(code, 0)
        self.assertIn("scratch: none", out)
        self.assertIn("REPORT TAIL\n  none", out)
        self.assertIn("liveness: unknown", out)

    def test_dead_pid_exit_zero(self):
        self.job = ("dead", 4194999)
        code, out, _ = self.run_diag()
        self.assertEqual(code, 0)
        self.assertIn("liveness: dead", out)

    def test_undecodable_log(self):
        self.write("bad.log", b"ok\n\xff\xfe\x80 tail\n", "wb")
        code, out, _ = self.run_diag()
        self.assertEqual(code, 0)
        self.assertIn("tail", out)

    def test_unreadable_log_is_shown(self):
        os.mkdir(os.path.join(self.scratch, "dir.log"))   # a directory named *.log cannot be read as a file
        code, out, _ = self.run_diag()
        self.assertEqual(code, 0)
        self.assertIn("dir.log: unavailable: not readable", out)
        _, js, _ = self.run_diag(json=True)
        self.assertIn("unavailable", json.loads(js)["log_tail"]["dir.log"])

    def test_bounds(self):
        self.write("report.md", "".join("line%d\n" % i for i in range(100)))
        _, out, _ = self.run_diag(lines=3)
        self.assertIn("line99", out)
        self.assertNotIn("line96", out)
        self.write("big.log", "x" * 100000)
        _, js, _ = self.run_diag(json=True)
        self.assertLessEqual(len(json.loads(js)["log_tail"]["big.log"]["text"]), 8192)

    def test_secret_not_printed(self):
        self.write("run.log", "start token=abc123 end\n")
        _, out, _ = self.run_diag()
        self.assertNotIn("abc123", out)

    def test_secret_cut_by_the_window_is_not_printed(self):
        self.write("big.log", "api_key=" + "s3cretvalue" * 800 + "\nfine\n")
        _, out, _ = self.run_diag()
        self.assertNotIn("s3cretvalue", out)

    def test_unknown_and_bad_names_exit_2(self):
        code, _, err = self.run_diag("ghost")
        self.assertEqual(code, 2)
        self.assertIn("UnknownName", err)
        code, _, err = self.run_diag("bad name!")
        self.assertEqual(code, 2)

    def test_cross_namespace_refused(self):
        code, out, err = self.run_diag("alice:coder")
        self.assertEqual(code, 2)
        self.assertIn("CrossNamespaceRefused", err)
        self.assertEqual(out, "")

    def test_json_keys(self):
        _, js, _ = self.run_diag(json=True)
        self.assertTrue({"liveness", "scratch", "report_tail", "log_tail", "last_audit"} <= set(json.loads(js)))

    def test_writes_nothing(self):
        self.write("report.md", "x\n")
        before = diag_snapshot(self.state)
        self.run_diag()
        self.run_diag(json=True)
        self.assertEqual(before, diag_snapshot(self.state))
