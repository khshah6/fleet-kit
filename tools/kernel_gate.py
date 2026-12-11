#!/usr/bin/env python3
"""0-diff gate: may a duplicated Rust machine module be deleted? Stdlib only. Never deletes anything.
Usage: kernel_gate.py check --kernel BIN [--machine M ...] [--cargo-results F] [--record DIR]
       kernel_gate.py check --self-check
       kernel_gate.py delete-plan --record DIR"""
import argparse
import hashlib
import json
import select
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VECTORS = ROOT / "fsm" / "FleetCommandFsm" / "vectors"
FIX = ROOT / "tests" / "fixtures" / "kernel_gate"
READ_TIMEOUT = 120
CORE = "crates/fleet-command-core"


class Usage(Exception):
    pass


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rpc(cmd, calls):
    """Spawn the kernel once, send one request per line, return the result of each."""
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, text=True)
    except OSError as e:
        raise Usage("cannot start kernel: %s" % e)
    results = []
    try:
        for i, (method, params) in enumerate(calls):
            req = {"jsonrpc": "2.0", "id": i + 1, "method": method, "params": params}
            p.stdin.write(json.dumps(req) + "\n")
            p.stdin.flush()
            if not select.select([p.stdout], [], [], READ_TIMEOUT)[0]:
                p.kill()
                raise Usage("kernel did not answer %s within %s s" % (method, READ_TIMEOUT))
            line = p.stdout.readline()
            if not line:
                raise Usage("kernel closed its output")
            resp = json.loads(line)
            if "error" in resp:
                results.append({"error": resp["error"]})
            else:
                results.append({"result": resp.get("result")})
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 0, "method": "kernel.shutdown", "params": {}}) + "\n")
        p.stdin.flush()
    except (BrokenPipeError, ValueError) as e:
        raise Usage("kernel protocol failure: %s" % e)
    finally:
        try:
            p.stdin.close()
            p.stdout.close()
        except OSError:
            pass
        try:
            p.wait(timeout=30)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
    return results


def machine_of(path):
    return Path(path).stem


def check(cmd, vector_files, cargo):
    names = [machine_of(f) for f in vector_files]
    docs = {n: json.loads(Path(f).read_text()) for n, f in zip(names, vector_files)}
    calls = [("kernel.hello", {})]
    for n in names:
        calls.append(("kernel.replay", {"machine": n, "vectors": docs[n]["vectors"]}))
    res = rpc(cmd, calls)
    hello = res[0].get("result") or {}
    machines = {}
    for n, f, r in zip(names, vector_files, res[1:]):
        count = len(docs[n]["vectors"])
        rep = r.get("result")
        failures = rep["failures"] if rep else None
        kernel_ok = bool(rep) and not rep["failures"] and rep["total"] == count
        sha = sha256(f)
        c = cargo.get(n) if isinstance(cargo, dict) else None
        rust_ok = c.get("ok") if isinstance(c, dict) and isinstance(c.get("ok"), bool) else None
        rust_match = (isinstance(c, dict) and c.get("vectors") == count
                      and c.get("sha256") == sha)
        passed = bool(kernel_ok and rust_ok is True and rust_match)
        m = {"kernel_ok": kernel_ok, "rust_ok": rust_ok, "vectors": count, "sha256": sha, "passed": passed}
        if failures:
            m["failed_ids"] = [x.get("id") for x in failures]
        if r.get("error"):
            m["error"] = r["error"]
        machines[n] = m
    return {"kernel": hello, "machines": machines,
            "passed_machines": [n for n in names if machines[n]["passed"]]}


def load_cargo(path):
    if not path:
        return {}
    if not Path(path).is_file():
        raise Usage("cargo results file not found: %s" % path)
    try:
        d = json.loads(Path(path).read_text())
    except ValueError:
        raise Usage("cargo results file is not valid JSON: %s" % path)
    if not isinstance(d, dict):
        raise Usage("cargo results file is not a JSON object: %s" % path)
    return d


def cmd_check(a):
    if a.self_check:
        kernel = [sys.executable, str(FIX / "fake_kernel.py")]
        tv = FIX / "Toy.json"
        sha = sha256(tv)
        cargo = {"Toy": {"ok": True, "vectors": len(json.loads(tv.read_text())["vectors"]), "sha256": sha}}
        rep = check(kernel, [tv], cargo)
        print(json.dumps(rep, sort_keys=True))
        return 0 if rep["passed_machines"] == ["Toy"] else 1
    if not a.kernel:
        raise Usage("--kernel is required")
    if a.machine:
        files = [VECTORS / (m + ".json") for m in a.machine]
    else:
        files = sorted(VECTORS.glob("*.json"))
    for f in files:
        if not f.is_file():
            raise Usage("no vector file for machine %s" % f.stem)
    if not files:
        raise Usage("no vector files")
    cargo = load_cargo(a.cargo_results)
    # the CI cargo results carry a sha; the contract allows the sha key in each entry
    rep = check([a.kernel], files, cargo)
    if a.record:
        out = Path(a.record)
        out.mkdir(parents=True, exist_ok=True)
        for n in rep["passed_machines"]:
            m = rep["machines"][n]
            ev = {"machine": n, "kernel_version": rep["kernel"].get("version"),
                  "sha256": m["sha256"], "vectors": m["vectors"],
                  "kernel_ok": m["kernel_ok"], "rust_ok": m["rust_ok"]}
            (out / (n + ".gate.json")).write_text(json.dumps(ev, indent=1) + "\n")
    print(json.dumps(rep, sort_keys=True))
    return 0 if len(rep["passed_machines"]) == len(rep["machines"]) else 1


def plan_for(machine):
    mod = machine.lower()
    return ["%s/src/%s.rs" % (CORE, mod), "%s/tests/%s_vectors.rs" % (CORE, mod),
            "%s/src/lib.rs: the line `pub mod %s;`" % (CORE, mod),
            "%s/src/registry.rs: the %s entry" % (CORE, machine)]


def cmd_delete_plan(a):
    d = Path(a.record)
    if not d.is_dir():
        raise Usage("record directory missing: %s" % d)
    for f in sorted(d.glob("*.gate.json")):
        ev = json.loads(f.read_text())
        vf = VECTORS / (ev["machine"] + ".json")
        if not vf.is_file() or sha256(vf) != ev["sha256"]:
            raise Usage("stale record %s: its sha256 differs from the current vector file" % f.name)
        print("%s (kernel %s, sha256 %s) would make deletable:" % (ev["machine"], ev.get("kernel_version"), ev["sha256"]))
        for line in plan_for(ev["machine"]):
            print("  " + line)
    print("NOT DELETING: the deletion slice needs the owner's approval")
    return 0


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Usage(message)


def main(argv):
    ap = Parser(prog="kernel_gate.py")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check")
    c.add_argument("--kernel")
    c.add_argument("--machine", action="append")
    c.add_argument("--cargo-results")
    c.add_argument("--record")
    c.add_argument("--self-check", action="store_true")
    d = sub.add_parser("delete-plan")
    d.add_argument("--record", required=True)
    try:
        a = ap.parse_args(argv)
        if a.cmd == "check":
            return cmd_check(a)
        if a.cmd == "delete-plan":
            return cmd_delete_plan(a)
        raise Usage("a command is required: check or delete-plan")
    except Usage as e:
        print("usage error: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
