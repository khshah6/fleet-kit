"""Client of the native `fleet-kernel` (newline-delimited JSON-RPC 2.0 over stdin/stdout).

An IO helper (subprocess, environment), so it lives in fleetkit/core and never in the pure fsm layers. Stdlib only.
Never falls back silently: every failure raises KernelError. Verified only against a fake kernel, never a real one.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
from pathlib import Path

_ENV = "FLEET_KERNEL_BIN"
_REPO = Path(__file__).resolve().parents[2]


class KernelError(Exception):
    def __init__(self, message, code=None, data=None):
        super().__init__(message)
        self.code = code
        self.data = data


class KernelDivergence(Exception):
    def __init__(self, kernel, reference):
        super().__init__("kernel and reference results differ")
        self.kernel = kernel
        self.reference = reference


def _resolve(binary):
    cand = binary or os.environ.get(_ENV) or str(_REPO / "fsm" / ".lake" / "build" / "bin" / "fleet-kernel")
    return cand if os.path.isfile(cand) and os.access(cand, os.X_OK) else None


class KernelClient:
    def __init__(self, binary=None, timeout=5.0, args=None, command=None):
        self._binary = binary
        self.timeout = timeout
        self._args = list(args or [])
        self._command = list(command) if command else None
        self._proc = None
        self._lines = None
        self._next_id = 0

    @classmethod
    def available(cls, binary=None):
        return _resolve(binary) is not None

    def _argv(self):
        if self._command:
            return self._command + self._args
        path = _resolve(self._binary)
        if path is None:
            raise KernelError("fleet-kernel binary not found")
        return [path] + self._args

    def _start(self):
        argv = self._argv()
        try:
            proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True, bufsize=1)
        except OSError as err:
            raise KernelError("cannot start kernel: %s" % err) from None
        lines = queue.Queue()

        def pump(stream):
            for line in stream:
                lines.put(line)
            lines.put(None)

        threading.Thread(target=pump, args=(proc.stdout,), daemon=True).start()
        self._proc, self._lines = proc, lines

    def _kill(self):
        proc, self._proc = self._proc, None
        if proc is not None:
            for act in (proc.kill, lambda: proc.wait(timeout=2), proc.stdin.close, proc.stdout.close):
                try:
                    act()
                except (OSError, subprocess.TimeoutExpired):
                    pass  # cleanup of a child that is already gone; each step runs on its own

    def _exchange(self, method, params):
        if self._proc is None or self._proc.poll() is not None:
            self._kill()
            self._start()
        self._next_id += 1
        rid = self._next_id
        text = json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        try:
            self._proc.stdin.write(text + "\n")
            self._proc.stdin.flush()
        except (OSError, ValueError):
            self._kill()
            raise _Died() from None
        try:
            line = self._lines.get(timeout=self.timeout)
        except queue.Empty:
            self._kill()
            raise KernelError("kernel timed out after %ss" % self.timeout) from None
        if line is None:
            self._kill()
            raise _Died()
        try:
            resp = json.loads(line)
        except ValueError:
            self._kill()
            raise KernelError("kernel wrote a non-JSON line") from None
        if not isinstance(resp, dict):
            raise KernelError("kernel response is not an object")
        if resp.get("id") != rid:
            self._kill()
            raise KernelError("response id %r does not match request id %r" % (resp.get("id"), rid))
        if "error" in resp:
            err = resp["error"] if isinstance(resp["error"], dict) else {}
            raise KernelError(str(err.get("message", "kernel error")), err.get("code"), err.get("data"))
        if "result" not in resp:
            raise KernelError("response has neither result nor error")
        return resp["result"]

    def call(self, method, params=None):
        params = {} if params is None else params
        try:
            return self._exchange(method, params)
        except _Died:
            pass
        try:  # restarted once for this call
            return self._exchange(method, params)
        except _Died:
            raise KernelError("kernel died twice") from None

    def hello(self):
        return self.call("kernel.hello", {})

    def step(self, machine, state, action):
        res = self.call("kernel.step", {"machine": machine, "state": state, "action": action})
        try:
            return res["state"], res["effects"]
        except (KeyError, TypeError):
            raise KernelError("malformed step result") from None

    def replay(self, machine, vectors):
        return self.call("kernel.replay", {"machine": machine, "vectors": vectors})

    def close(self):
        proc = self._proc
        if proc is None:
            return
        failure = None
        if proc.poll() is None:
            try:
                self._exchange("kernel.shutdown", {})
                proc.wait(timeout=self.timeout)
            except _Died:
                pass  # it exited on its own: that is what shutdown asks for
            except subprocess.TimeoutExpired:
                failure = KernelError("kernel did not exit after shutdown")
            except KernelError as err:
                failure = err
        self._kill()
        if failure is not None:
            raise failure

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        try:
            self.close()
        except KernelError:
            if exc[0] is None:
                raise
        return False


class _Died(Exception):
    pass


def step_checked(client, machine, state, action, reference):
    """Call the kernel and the python reference; raise KernelDivergence when they differ structurally."""
    got = client.step(machine, state, action)
    ref = reference(state, action)
    norm = lambda r: json.loads(json.dumps([r[0], list(r[1])], sort_keys=True))
    if norm(got) != norm(ref):
        raise KernelDivergence(got, ref)
    return got
