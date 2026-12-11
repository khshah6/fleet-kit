#!/usr/bin/env python3
"""Toy kernel speaking the fleet-kernel contract for machine Toy (state {"n":int}, action {"add":int}).
Env FAKE_KERNEL_WRONG=<id> makes that vector id answer wrongly."""
import json
import os
import sys


def step(state, action):
    n = state["n"] + action["add"]
    return {"state": {"n": n}, "effects": []}


def handle(req):
    m, p = req.get("method"), req.get("params") or {}
    if m == "kernel.hello":
        return {"kernel": "fleet-kernel", "version": "0.0.0-toy", "lean": "toy", "machines": ["Toy"]}
    if m == "kernel.shutdown":
        return None
    if m == "kernel.replay":
        if p.get("machine") != "Toy":
            raise ValueError("unknown machine")
        bad, fails, vs = os.environ.get("FAKE_KERNEL_WRONG"), [], p.get("vectors", [])
        for v in vs:
            got = step(v["initial"], v["action"])
            if str(v["id"]) == bad:
                got["state"]["n"] += 1
            if got != v["expected"]:
                fails.append({"id": v["id"], "got": got})
        return {"total": len(vs), "passed": len(vs) - len(fails), "failures": fails}
    raise KeyError(m)


def main():
    if "--version" in sys.argv:
        print(json.dumps(handle({"method": "kernel.hello"})))
        return
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except ValueError:
            out = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            try:
                out = {"jsonrpc": "2.0", "id": req.get("id"), "result": handle(req)}
            except KeyError:
                out = {"jsonrpc": "2.0", "id": req.get("id"), "error": {"code": -32601, "message": "unknown method"}}
            except ValueError as e:
                out = {"jsonrpc": "2.0", "id": req.get("id"), "error": {"code": -32602, "message": "invalid params", "data": str(e)}}
        print(json.dumps(out), flush=True)
        if req.get("method") == "kernel.shutdown":
            return


main()
