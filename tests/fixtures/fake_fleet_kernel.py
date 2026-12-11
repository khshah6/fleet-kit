#!/usr/bin/env python3
"""Fake fleet-kernel speaking the JSON-RPC contract for a toy `Counter` machine. Flags: --hang, --die-after N, --bad-id, --garbage."""
import json
import os
import sys
import time

args = sys.argv[1:]
die_after = int(args[args.index("--die-after") + 1]) if "--die-after" in args else None
served = 0


def out(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def err(rid, code, msg, data=None):
    e = {"code": code, "message": msg}
    if data is not None:
        e["data"] = data
    out({"jsonrpc": "2.0", "id": rid, "error": e})


def step(state, action):
    if not isinstance(state, dict) or not isinstance(state.get("n"), int):
        raise ValueError("bad state")
    if not isinstance(action, dict) or action.get("kind") not in ("inc", "dec"):
        raise ValueError("bad action")
    d = 1 if action["kind"] == "inc" else -1
    return {"n": state["n"] + d}, [{"effect": "changed", "by": d}]


if "--version" in args:
    out({"kernel": "fleet-kernel", "version": "0.0.0"})
    sys.exit(0)
if die_after == 0:
    sys.exit(0)
for line in sys.stdin:
    if "--hang" in args:
        time.sleep(60)
    try:
        req = json.loads(line)
    except ValueError:
        err(None, -32700, "parse error")
        continue
    if "--garbage" in args:
        sys.stdout.write("not json\n")
        sys.stdout.flush()
        continue
    if not isinstance(req, dict) or req.get("jsonrpc") != "2.0" or not isinstance(req.get("method"), str):
        err(req.get("id") if isinstance(req, dict) else None, -32600, "invalid request")
        continue
    rid = req.get("id")
    if "--bad-id" in args:
        rid = 9999
    m, p = req["method"], req.get("params") or {}
    if m == "kernel.hello":
        out({"jsonrpc": "2.0", "id": rid, "result": {"kernel": "fleet-kernel", "version": "0.0.0",
                                                    "lean": "fake", "machines": ["Counter"], "pid": os.getpid()}})
    elif m in ("kernel.step", "kernel.replay"):
        if p.get("machine") != "Counter":
            err(rid, -32602, "invalid params", "unknown machine")
        elif m == "kernel.step":
            try:
                s, e = step(p.get("state"), p.get("action"))
                out({"jsonrpc": "2.0", "id": rid, "result": {"state": s, "effects": e}})
            except ValueError as ex:
                err(rid, -32602, "invalid params", str(ex))
        else:
            fails, vs = [], p.get("vectors") or []
            for v in vs:
                s, e = step(v["initial"], v["action"])
                if {"state": s, "effects": e} != v["expected"]:
                    fails.append({"id": v.get("id"), "got": {"state": s, "effects": e}})
            out({"jsonrpc": "2.0", "id": rid, "result": {"total": len(vs), "passed": len(vs) - len(fails), "failures": fails}})
    elif m == "kernel.shutdown":
        out({"jsonrpc": "2.0", "id": rid, "result": None})
        sys.exit(0)
    else:
        err(rid, -32601, "unknown method")
    served += 1
    if die_after is not None and served >= die_after:
        sys.exit(0)
