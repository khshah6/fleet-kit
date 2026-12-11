#!/usr/bin/env python3
"""Time N kernel.step calls on one persistent process; prints one JSON line; asserts no threshold."""
import argparse
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from fleetkit.core.kernel_client import KernelClient  # noqa: E402


def workload(machine):
    """(machine, state, action): the first golden vector of `machine`, or the toy Counter when none is named."""
    if not machine:
        return "Counter", {"n": 0}, {"kind": "inc"}
    vec = json.loads((REPO / "fsm" / "FleetCommandFsm" / "vectors" / (machine + ".json")).read_text())["vectors"]
    return machine, vec[0]["initial"], vec[0]["action"]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", required=True, help="real kernel binary; without --machine it must serve the toy Counter")
    ap.add_argument("--machine")
    ap.add_argument("--n", type=int, default=2000)
    a = ap.parse_args(argv)
    machine, state, action = workload(a.machine)
    client = KernelClient(binary=a.binary)
    times = []
    with client:
        client.hello()
        for _ in range(a.n):
            t = time.perf_counter()
            client.step(machine, state, action)
            times.append((time.perf_counter() - t) * 1000.0)
    times.sort()
    pick = lambda q: times[min(len(times) - 1, int(q * len(times)))] if times else 0.0
    print(json.dumps({"n": a.n, "p50_ms": pick(0.5), "p95_ms": pick(0.95), "max_ms": times[-1] if times else 0.0}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
