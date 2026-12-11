"""Static tests for tools/kernel_gate.py using a toy fake kernel (no real kernel, no cargo here)."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

fkg_ROOT = Path(__file__).resolve().parents[2]
fkg_TOOL = fkg_ROOT / "tools" / "kernel_gate.py"
fkg_FIX = fkg_ROOT / "tests" / "fixtures" / "kernel_gate"
fkg_KERNEL = str(fkg_FIX / "fake_kernel.py")


def fkg_run(*args, env=None):
    e = dict(os.environ)
    e.pop("FAKE_KERNEL_WRONG", None)
    e.update(env or {})
    return subprocess.run([sys.executable, str(fkg_TOOL)] + list(args), capture_output=True, text=True, env=e, cwd=str(fkg_ROOT))


def fkg_kernel_script(tmp):
    """The kernel must be one executable path: write a wrapper."""
    p = Path(tmp) / "k.sh"
    p.write_text("#!/bin/sh\nexec %s %s \"$@\"\n" % (sys.executable, fkg_KERNEL))
    p.chmod(0o755)
    return str(p)


def fkg_load_tool():
    """Import the tool as a module."""
    sys.path.insert(0, str(fkg_ROOT / "tools"))
    import kernel_gate
    return kernel_gate


class fkg_TestFleetKernelGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.kg = fkg_load_tool()
        self.toy = fkg_FIX / "Toy.json"
        self.count = len(json.loads(self.toy.read_text())["vectors"])
        self.sha = self.kg.sha256(self.toy)
        self.cmd = [sys.executable, fkg_KERNEL]

    def cargo(self, **over):
        c = {"Toy": {"ok": True, "vectors": self.count, "sha256": self.sha}}
        c["Toy"].update(over)
        return c

    def test_toy_kernel_passes(self):
        rep = self.kg.check(self.cmd, [self.toy], self.cargo())
        self.assertEqual(rep["passed_machines"], ["Toy"])
        self.assertTrue(rep["machines"]["Toy"]["kernel_ok"])
        self.assertEqual(rep["kernel"]["kernel"], "fleet-kernel")

    def test_wrong_result_fails_and_names_id(self):
        old = os.environ.get("FAKE_KERNEL_WRONG")
        os.environ["FAKE_KERNEL_WRONG"] = "2"
        try:
            rep = self.kg.check(self.cmd, [self.toy], self.cargo())
        finally:
            if old is None:
                del os.environ["FAKE_KERNEL_WRONG"]
        m = rep["machines"]["Toy"]
        self.assertFalse(m["passed"])
        self.assertEqual(m["failed_ids"], [2])

    def test_vector_count_mismatch_in_cargo_fails(self):
        rep = self.kg.check(self.cmd, [self.toy], self.cargo(vectors=self.count - 1))
        self.assertFalse(rep["machines"]["Toy"]["passed"])

    def test_missing_cargo_results_not_passed(self):
        rep = self.kg.check(self.cmd, [self.toy], {})
        m = rep["machines"]["Toy"]
        self.assertTrue(m["kernel_ok"])
        self.assertIsNone(m["rust_ok"])
        self.assertFalse(m["passed"])

    def test_rust_not_ok_fails(self):
        rep = self.kg.check(self.cmd, [self.toy], self.cargo(ok=False))
        self.assertFalse(rep["machines"]["Toy"]["passed"])

    def test_sha_mismatch_fails(self):
        rep = self.kg.check(self.cmd, [self.toy], self.cargo(sha256="0" * 64))
        self.assertFalse(rep["machines"]["Toy"]["passed"])

    def test_missing_sha_fails(self):
        c = self.cargo()
        del c["Toy"]["sha256"]
        self.assertFalse(self.kg.check(self.cmd, [self.toy], c)["machines"]["Toy"]["passed"])

    def test_self_check_exit_zero(self):
        r = fkg_run("check", "--self-check")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["passed_machines"], ["Toy"])

    def test_exit_one_when_not_passed(self):
        k = fkg_kernel_script(self.tmp.name)
        r = fkg_run("check", "--kernel", k, "--machine", "DispatchQueue")
        self.assertEqual(r.returncode, 1)  # unknown machine to the toy kernel, no cargo results
        self.assertEqual(json.loads(r.stdout)["passed_machines"], [])

    def test_corrupt_cargo_results_exit_two(self):
        bad = Path(self.tmp.name) / "bad.json"
        bad.write_text("{not json")
        r = fkg_run("check", "--kernel", fkg_KERNEL, "--machine", "DispatchQueue", "--cargo-results", str(bad))
        self.assertEqual(r.returncode, 2)

    def test_missing_cargo_results_file_exit_two(self):
        r = fkg_run("check", "--kernel", fkg_KERNEL, "--machine", "DispatchQueue", "--cargo-results", "/nonexistent/c.json")
        self.assertEqual(r.returncode, 2)

    def test_usage_errors_exit_two(self):
        self.assertEqual(fkg_run().returncode, 2)
        self.assertEqual(fkg_run("check").returncode, 2)
        self.assertEqual(fkg_run("bogus").returncode, 2)
        self.assertEqual(fkg_run("delete-plan").returncode, 2)
        self.assertEqual(fkg_run("check", "--kernel", "/nonexistent/kernel").returncode, 2)
        self.assertEqual(fkg_run("check", "--kernel", fkg_KERNEL, "--machine", "NoSuchMachine").returncode, 2)

    def test_record_only_for_passed(self):
        rec = Path(self.tmp.name) / "rec"
        old = self.kg.VECTORS
        self.kg.VECTORS = fkg_FIX
        try:
            class A:
                self_check = False
                kernel = fkg_KERNEL
                machine = ["Toy"]
                cargo_results = None
                record = str(rec)
            A.kernel = fkg_kernel_script(self.tmp.name)
            with open(os.devnull, "w") as dn:
                saved, sys.stdout = sys.stdout, dn
                try:
                    self.assertEqual(self.kg.cmd_check(A), 1)
                    self.assertEqual(list(rec.glob("*.gate.json")), [])
                    cr = Path(self.tmp.name) / "c.json"
                    cr.write_text(json.dumps(self.cargo()))
                    A.cargo_results = str(cr)
                    self.assertEqual(self.kg.cmd_check(A), 0)
                finally:
                    sys.stdout = saved
        finally:
            self.kg.VECTORS = old
        ev = json.loads((rec / "Toy.gate.json").read_text())
        self.assertEqual(ev["sha256"], self.sha)
        self.assertEqual(ev["vectors"], self.count)
        self.assertEqual(ev["kernel_version"], "0.0.0-toy")

    def test_delete_plan_lists_files_and_leaves_tree(self):
        rec = Path(self.tmp.name) / "rec"
        rec.mkdir()
        (rec / "DispatchQueue.gate.json").write_text(json.dumps({"machine": "DispatchQueue", "sha256": self.kg.sha256(fkg_ROOT / "fsm/FleetCommandFsm/vectors/DispatchQueue.json"), "kernel_version": "1"}))
        before = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, cwd=str(fkg_ROOT)).stdout
        r = fkg_run("delete-plan", "--record", str(rec))
        after = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, cwd=str(fkg_ROOT)).stdout
        self.assertEqual(r.returncode, 0)
        self.assertIn("crates/fleet-command-core/src/dispatchqueue.rs", r.stdout)
        self.assertIn("crates/fleet-command-core/tests/dispatchqueue_vectors.rs", r.stdout)
        self.assertIn("pub mod dispatchqueue;", r.stdout)
        self.assertNotIn("completedledger", r.stdout)
        self.assertIn("NOT DELETING", r.stdout)
        self.assertEqual(before, after)

    def test_delete_plan_refuses_stale_record(self):
        rec = Path(self.tmp.name) / "stale"
        rec.mkdir()
        (rec / "DispatchQueue.gate.json").write_text(json.dumps({"machine": "DispatchQueue", "sha256": "ab"}))
        r = fkg_run("delete-plan", "--record", str(rec))
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("crates/", r.stdout)

    def test_delete_plan_empty_record_lists_nothing(self):
        rec = Path(self.tmp.name) / "empty"
        rec.mkdir()
        r = fkg_run("delete-plan", "--record", str(rec))
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("crates/", r.stdout)
        self.assertIn("NOT DELETING", r.stdout)

    def test_real_vector_machines_map_to_real_rust_files(self):
        files = sorted((fkg_ROOT / "fsm" / "FleetCommandFsm" / "vectors").glob("*.json"))
        self.assertTrue(files)
        lib = (fkg_ROOT / "crates/fleet-command-core/src/lib.rs").read_text()
        reg = (fkg_ROOT / "crates/fleet-command-core/src/registry.rs").read_text()
        for f in files:
            name = f.stem
            for rel in self.kg.plan_for(name)[:2]:
                self.assertTrue((fkg_ROOT / rel).is_file(), rel)
            self.assertIn("pub mod %s;" % name.lower(), lib)
            self.assertIn('"%s"' % name, reg)

    def test_real_vectors_have_sha_and_shape(self):
        for f in (fkg_ROOT / "fsm" / "FleetCommandFsm" / "vectors").glob("*.json"):
            d = json.loads(f.read_text())
            self.assertTrue(re.fullmatch(r"[0-9a-f]{64}", self.kg.sha256(f)))
            self.assertTrue(d["vectors"])

    def test_short_total_from_stubbed_rpc_is_kernel_failure(self):
        # rpc is stubbed: a kernel reporting fewer vectors than the file holds is not ok
        orig = self.kg.rpc
        self.kg.rpc = lambda cmd, calls: [{"result": {"version": "x"}}, {"result": {"total": 1, "passed": 1, "failures": []}}]
        try:
            rep = self.kg.check(["x"], [self.toy], self.cargo())
        finally:
            self.kg.rpc = orig
        self.assertFalse(rep["machines"]["Toy"]["kernel_ok"])


if __name__ == "__main__":
    unittest.main()
