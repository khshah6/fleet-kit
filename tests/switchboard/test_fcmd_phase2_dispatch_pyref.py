"""DELIBERATE INDEPENDENT ORACLE: frd_panel is written from the plan rules and core semantics, not
transcribed from src/dispatch.rs; the only Rust source it reads is tests/dispatch_panel.rs (goldens).
It never runs Rust. frd_MARK lists all five plan tones so the render format is complete.

Independent Python cross-check of the Rust Dispatch view (Rust not compiled; python only).

The Rust tests build states with builder code (no JSON literal), so the states below are
python dicts built by hand from the Rust test struct literals; goldens are extracted by regex.
"""
import random
import re
import unittest
from pathlib import Path

frd_ROOT = Path(__file__).resolve().parents[2]
frd_TESTS = frd_ROOT / "crates" / "fleet-command-views" / "tests" / "dispatch_panel.rs"
frd_MARK = {"calm": "   ", "info": "i  ", "warn": "!  ", "alert": "!! ", "done": "ok "}
frd_TARGET = {"WebApp": "acme/web-app", "ApiCore": "acme/api-core", "DataPipe": "acme/data-pipe"}
frd_MAX = 12


def frd_panel(q):
    items = q["queue"]
    lines = []
    if not items:
        return ("Dispatch", [("calm", "nothing here yet")])
    cut = len(items) > frd_MAX
    shown = items[:frd_MAX - 1] if cut else items
    seen = set()
    for i, it in enumerate(shown):
        text = "#%d priority %d for %s" % (it["cid"], it["prio"], frd_TARGET[it["target"]])
        if it["cid"] in seen:
            lines.append(("warn", "blocked: " + text))
        elif i == 0:
            lines.append(("calm", "running: " + text))
        else:
            lines.append(("info", "queued: " + text))
        seen.add(it["cid"])
    if cut:
        lines.append(("info", "+%d more" % (len(items) - len(shown))))
    return ("Dispatch", lines)


def frd_render(panel):
    title, lines = panel
    out = "== %s ==\n" % title
    if not lines:
        return out + "(nothing to show)\n"
    for tone, text in lines:
        out += frd_MARK[tone] + text + "\n"
    return out


def frd_it(cid, prio, target):
    return {"cid": cid, "prio": prio, "target": target}


# (rust test name, hand-built state)
frd_STATES = {
    "golden_empty": {"queue": []},
    "golden_typical": {"queue": [frd_it(1, 5, "WebApp"), frd_it(2, 3, "ApiCore"),
                                 frd_it(2, 1, "DataPipe")]},
}


def frd_goldens():
    src = frd_TESTS.read_text()
    out = {}
    for m in re.finditer(r'fn (golden_\w+)\(\)\s*\{(.*?)\n\}', src, re.S):
        body = m.group(2)
        w = re.search(r'let want = "((?:[^"\\]|\\.)*)";', body)
        if not w:
            w = re.search(r'render_text\(\),\s*"((?:[^"\\]|\\.)*)"', body)
        out[m.group(1)] = w.group(1).replace("\\n", "\n")
    return out


class frd_TestFcmdPhase2DispatchPyref(unittest.TestCase):
    def test_goldens_match(self):
        gold = frd_goldens()
        self.assertGreaterEqual(len(gold), 2)
        for name, want in gold.items():
            self.assertIn(name, frd_STATES, name)
            self.assertEqual(frd_render(frd_panel(frd_STATES[name])), want, name)

    def test_cut_cases_from_rust_tests(self):
        p = frd_panel({"queue": [frd_it(n, 100 - n, "WebApp") for n in range(13)]})
        self.assertEqual(len(p[1]), 12)
        self.assertEqual(p[1][11], ("info", "+2 more"))
        p = frd_panel({"queue": [frd_it(n, 100 - n, "WebApp") for n in range(12)]})
        self.assertEqual(p[1][11], ("info", "queued: #11 priority 89 for acme/web-app"))

    def test_properties(self):
        rng = random.Random(34)
        for _ in range(200):
            n = rng.randint(0, 30)
            q = {"queue": [frd_it(rng.randint(0, 8), rng.randint(0, 9), rng.choice(list(frd_TARGET)))
                           for _ in range(n)]}
            text = frd_render(frd_panel(q))
            lines = text.splitlines()
            self.assertEqual(lines[0], "== Dispatch ==")
            body = lines[1:]
            self.assertLessEqual(len(body), 12)
            for ln in body:
                self.assertTrue(any(ln.startswith(m) for m in frd_MARK.values()), ln)
            self.assertEqual(bool(re.fullmatch(r"i  \+\d+ more", body[-1])), n > 12)
            if n > 12:
                self.assertEqual(body[-1], "i  +%d more" % (n - 11))
