"""`fleet-switchboard emit`: the pure module and its exit codes."""
import io
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from fleetkit.switchboard import emit

from support.core import Base
from support.loader import sb


def emt_run(event="build.done", data="", wake=(), ns="bob"):
    log = {"audit": [], "wake": [], "err": []}
    code = emit.execute(event, data, "coder", list(wake), ns, 100, lambda e, s, d: log["audit"].append((e, s, d)),
                        lambda r, t: log["wake"].append((r, t)), lambda t: t.replace("SECRET", "[redacted]"), log["err"].append)
    return code, log


class emt_TestEmitVerb(Base):
    def test_normalize(self):
        self.assertEqual(emit.normalize_event(" Build.Done "), "build.done")
        for bad in ("", "a b", "x" * 65, "a/b", None):
            with self.assertRaises(emit.EmitError):
                emit.normalize_event(bad)

    def test_record_shape_and_redaction(self):
        rec = emit.build_record("e", "SECRET " + "x" * 3000, "coder", ["a"], 5, lambda t: t.replace("SECRET", "[redacted]"))
        self.assertEqual(rec["event"], "e")
        self.assertNotIn("SECRET", rec["data"])
        self.assertLessEqual(len(rec["data"]), emit.DATA_MAX)
        self.assertEqual(rec["wake"], ["a"])

    def test_plan_splits_namespaces(self):
        allowed, refused = emit.plan(["lead", "bob:w", "alice:w"], "bob")
        self.assertEqual(allowed, ["lead", "w"])
        self.assertEqual(len(refused), 1)
        self.assertIsInstance(refused[0][1], emit.CrossNamespaceRefused)

    def test_one_audit_line_and_wakes_only_allowed(self):
        code, log = emt_run(wake=["lead", "worker"])
        self.assertEqual(code, 0)
        self.assertEqual(len(log["audit"]), 1)
        self.assertEqual([r for r, _ in log["wake"]], ["lead", "worker"])

    def test_no_wake_is_ok(self):
        code, log = emt_run()
        self.assertEqual((code, log["wake"]), (0, []))
        self.assertEqual(len(log["audit"]), 1)

    def test_bad_event_exit_two_and_nothing_written(self):
        code, log = emt_run(event="Bad Name", wake=["lead"])
        self.assertEqual(code, 2)
        self.assertEqual((log["audit"], log["wake"]), ([], []))

    def test_cross_namespace_refused_does_not_block_others(self):
        code, log = emt_run(wake=["alice:x", "lead"])
        self.assertEqual(code, 3)
        self.assertEqual([r for r, _ in log["wake"]], ["lead"])
        self.assertTrue(any("CrossNamespaceRefused" in e for e in log["err"]))
        self.assertTrue(any(a[0] == "event.emit.refused" for a in log["audit"]))

    def test_twice_writes_twice(self):
        _, one = emt_run(wake=["lead"])
        _, two = emt_run(wake=["lead"])
        self.assertEqual(len(one["audit"]) + len(two["audit"]), 2)

    def test_failed_wake_does_not_stop_others(self):
        calls = []

        def wake(r, t):
            calls.append(r)
            if r == "a":
                raise RuntimeError("down")
        code = emit.execute("e", "", "s", ["a", "b"], "bob", 1, lambda *a: None, wake, str, lambda t: None)
        self.assertEqual((code, calls), (3, ["a", "b"]))

    def test_data_is_redacted_in_wake_text(self):
        _, log = emt_run(data="tok SECRET", wake=["lead"])
        self.assertNotIn("SECRET", log["wake"][0][1])

    def run_verb(self, event, wake, audit="on"):
        lines, sent = [], []
        eng = SimpleNamespace(herdr=None, v2=None, now=lambda: 7, send=lambda s, to, text: sent.append((s, to, text)),
                              audit=SimpleNamespace(append=lambda *a: lines.append(a)) if audit == "on" else None)
        args = SimpleNamespace(event=event, wake=wake, data="d")
        err = io.StringIO()
        with mock.patch.dict(os.environ, {"CW_USER_NAMESPACE": "bob"}), mock.patch.object(sb, "build_engine", lambda *a, **k: (eng, None, None)), \
                mock.patch.object(sb, "identify_caller", lambda *a: "coder"), mock.patch("sys.stderr", err):
            code = sb.cmd_emit(args, None, 7)
        return code, lines, sent, err.getvalue()

    def test_entry_verb_allowed_and_refused(self):
        code, lines, sent, err = self.run_verb("build.done", ["lead", "alice:x"])
        self.assertEqual(code, 3)
        self.assertEqual([a[1] for a in sent], ["lead"])
        self.assertEqual(lines[0][1], "event.emit")
        self.assertIn("CrossNamespaceRefused", err)

    def test_entry_verb_bad_event_and_no_audit(self):
        self.assertEqual(self.run_verb("Bad Name", [])[0], 2)
        code, lines, sent, err = self.run_verb("ok", ["lead"], audit="off")
        self.assertEqual((code, sent), (1, []))
        self.assertIn("no audit log", err)


if __name__ == "__main__":
    unittest.main()
