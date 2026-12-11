"""fleetkit.core.kernel_client against tests/fixtures/fake_fleet_kernel.py (no real kernel was ever run)."""
import contextlib
import importlib.util
import io
import json
import sys
import unittest
from pathlib import Path

fkc_REPO = Path(__file__).resolve().parents[2]
fkc_FAKE = fkc_REPO / "tests" / "fixtures" / "fake_fleet_kernel.py"
fkc_spec = importlib.util.spec_from_file_location("fkc_kernel_client", fkc_REPO / "fleetkit" / "core" / "kernel_client.py")
fkc_mod = importlib.util.module_from_spec(fkc_spec)
sys.modules["fkc_kernel_client"] = fkc_mod
fkc_spec.loader.exec_module(fkc_mod)


def fkc_client(*flags, timeout=5.0):
    return fkc_mod.KernelClient(timeout=timeout, args=list(flags), command=[sys.executable, str(fkc_FAKE)])


def fkc_ref(state, action):
    d = 1 if action["kind"] == "inc" else -1
    return {"n": state["n"] + d}, [{"effect": "changed", "by": d}]


class TestFleetkitKernelClient(unittest.TestCase):
    def test_hello(self):
        with fkc_client() as c:
            h = c.hello()
        self.assertEqual(h["kernel"], "fleet-kernel")
        self.assertIn("Counter", h["machines"])

    def test_step(self):
        with fkc_client() as c:
            s, e = c.step("Counter", {"n": 1}, {"kind": "inc"})
        self.assertEqual(s, {"n": 2})
        self.assertEqual(e, [{"effect": "changed", "by": 1}])

    def test_replay(self):
        v = {"id": "a", "name": "a", "initial": {"n": 0}, "action": {"kind": "dec"},
             "expected": {"state": {"n": -1}, "effects": [{"effect": "changed", "by": -1}]}}
        bad = dict(v, id="b", expected={"state": {"n": 5}, "effects": []})
        with fkc_client() as c:
            r = c.replay("Counter", [v, bad])
        self.assertEqual((r["total"], r["passed"]), (2, 1))
        self.assertEqual(r["failures"][0]["id"], "b")

    def test_one_process_reused(self):
        with fkc_client() as c:
            p1 = c.hello()["pid"]
            c.step("Counter", {"n": 0}, {"kind": "inc"})
            self.assertEqual(c.hello()["pid"], p1)

    def test_unknown_machine(self):
        with fkc_client() as c:
            with self.assertRaises(fkc_mod.KernelError) as cm:
                c.step("Nope", {"n": 0}, {"kind": "inc"})
        self.assertEqual(cm.exception.code, -32602)

    def test_bad_state_is_invalid_params(self):
        with fkc_client() as c:
            with self.assertRaises(fkc_mod.KernelError) as cm:
                c.step("Counter", {"x": 0}, {"kind": "inc"})
        self.assertEqual(cm.exception.code, -32602)
        self.assertTrue(cm.exception.data)

    def test_unknown_method(self):
        with fkc_client() as c:
            with self.assertRaises(fkc_mod.KernelError) as cm:
                c.call("kernel.nope")
        self.assertEqual(cm.exception.code, -32601)

    def test_garbage_line_gives_parse_error_and_process_serves_on(self):
        c = fkc_client()
        try:
            c.hello()
            c._proc.stdin.write("{{{ garbage\n")
            c._proc.stdin.flush()
            resp = json.loads(c._lines.get(timeout=5))
            self.assertEqual(resp["error"]["code"], -32700)
            self.assertIsNone(resp["id"])
            self.assertEqual(c.hello()["kernel"], "fleet-kernel")
        finally:
            c.close()

    def test_wrong_envelope(self):
        c = fkc_client()
        try:
            c.hello()
            c._proc.stdin.write(json.dumps({"id": 5, "method": "kernel.hello"}) + "\n")
            c._proc.stdin.flush()
            resp = json.loads(c._lines.get(timeout=5))
            self.assertEqual(resp["error"]["code"], -32600)
        finally:
            c.close()

    def test_timeout_kills_hung_kernel(self):
        c = fkc_client("--hang", timeout=0.5)
        with self.assertRaises(fkc_mod.KernelError):
            c.hello()
        self.assertIsNone(c._proc)

    def test_restart_once_after_death(self):
        with fkc_client("--die-after", "1") as c:
            p1 = c.hello()["pid"]
            p2 = c.hello()["pid"]
        self.assertNotEqual(p1, p2)

    def test_always_dying_raises(self):
        c = fkc_client("--die-after", "0")
        with self.assertRaises(fkc_mod.KernelError):
            c.hello()
        c.close()

    def test_wrong_response_id(self):
        with fkc_client("--bad-id") as c:
            with self.assertRaises(fkc_mod.KernelError):
                c.hello()

    def test_non_json_stdout(self):
        with fkc_client("--garbage") as c:
            with self.assertRaises(fkc_mod.KernelError):
                c.hello()

    def test_step_checked_ok(self):
        with fkc_client() as c:
            s, _ = fkc_mod.step_checked(c, "Counter", {"n": 3}, {"kind": "inc"}, fkc_ref)
        self.assertEqual(s, {"n": 4})

    def test_step_checked_divergence(self):
        with fkc_client() as c:
            with self.assertRaises(fkc_mod.KernelDivergence) as cm:
                fkc_mod.step_checked(c, "Counter", {"n": 3}, {"kind": "inc"}, lambda s, a: ({"n": 0}, []))
        self.assertEqual(cm.exception.kernel[0], {"n": 4})
        self.assertEqual(cm.exception.reference[0], {"n": 0})

    def test_available(self):
        self.assertFalse(fkc_mod.KernelClient.available(str(fkc_REPO / "no" / "such" / "kernel")))
        self.assertTrue(fkc_mod.KernelClient.available(str(fkc_FAKE)))

    def test_close_idempotent(self):
        c = fkc_client()
        c.hello()
        c.close()
        c.close()
        self.assertIsNone(c._proc)

    def test_never_prints(self):
        buf, ebuf = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(ebuf):
            with fkc_client() as c:
                c.hello()
                c.step("Counter", {"n": 0}, {"kind": "inc"})
        self.assertEqual(buf.getvalue() + ebuf.getvalue(), "")

    def test_missing_binary_raises(self):
        with self.assertRaises(fkc_mod.KernelError):
            fkc_mod.KernelClient(binary=str(fkc_REPO / "no" / "such")).hello()

    def test_bench_runs_against_the_fake_and_reads_a_real_vector_file(self):
        spec = importlib.util.spec_from_file_location("fkc_bench", fkc_REPO / "tools" / "kernel_bench.py")
        bench = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bench)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(bench.main(["--binary", str(fkc_FAKE), "--n", "5"]), 0)
        self.assertEqual(sorted(json.loads(buf.getvalue())), ["max_ms", "n", "p50_ms", "p95_ms"])
        m, state, action = bench.workload("ScopedCosThread")
        self.assertEqual(m, "ScopedCosThread")
        self.assertIn("kind", action)
        self.assertIsInstance(state, dict)


if __name__ == "__main__":
    unittest.main()
