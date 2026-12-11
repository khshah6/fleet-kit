"""Independent python cross-check of the Thread view goldens in tests/thread_panel.rs.

Rust not compiled; python cross-check only. The Rust tests build states with struct
literals (no JSON), so the states below are python dicts written by hand from those literals.
"""
import random
import re
import unittest
from pathlib import Path

frt_ROOT = Path(__file__).resolve().parents[2]
frt_TESTS = frt_ROOT / "crates" / "fleet-command-views" / "tests" / "thread_panel.rs"
frt_MARKERS = {"calm": "   ", "info": "i  ", "warn": "!  ", "alert": "!! ", "done": "ok "}
frt_REPOS = {"WebApp": "acme/web-app", "ApiCore": "acme/api-core", "DataPipe": "acme/data-pipe"}


def frt_panel(t, ledger):
    """Plan rules: drafts first (in order), then completed work newest first; max 12 lines."""
    items = []
    for d in t["drafts"]:
        if d["launched"]:
            items.append(("calm", "draft %d sent (item %d)" % (d["id"], d["entity"])))
        else:
            items.append(("info", "draft %d in progress (item %d, edit %d)"
                          % (d["id"], d["entity"], d["rev"])))
    for e in sorted(ledger["ledger"], key=lambda e: (e["tick"], e["id"]), reverse=True):
        items.append(("done", "%s finished item %d" % (frt_REPOS[e["repo"]], e["id"])))
    if not items:
        return ("Thread", [("calm", "nothing here yet")])
    if len(items) > 12:
        hidden = len(items) - 11
        items = items[:11] + [("info", "+%d more" % hidden)]
    return ("Thread", items)


def frt_render_text(panel):
    title, lines = panel
    return "== %s ==\n" % title + "".join(frt_MARKERS[k] + x + "\n" for k, x in lines)


def frt_rust_unescape(lit):
    """Rust string literal body: backslash-newline eats the following whitespace."""
    lit = re.sub(r"\\\n\s*", "", lit)
    lit = re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), lit)
    return lit.replace("\\n", "\n").replace('\\"', '"')


def frt_d(i, entity, rev, launched):
    return {"id": i, "entity": entity, "rev": rev, "launched": launched}


def frt_e(i, repo, tick):
    return {"id": i, "repo": repo, "tick": tick}


frt_EMPTY = ({"drafts": []}, {"ledger": [], "live": []})
frt_TYPICAL = (
    {"drafts": [frt_d(1, 7, 2, False), frt_d(2, 8, 1, True)]},
    {"ledger": [frt_e(5, "WebApp", 10), frt_e(6, "ApiCore", 20)], "live": []},
)


class frt_TestFcmdPhase2ThreadPyref(unittest.TestCase):
    def _goldens(self):
        src = frt_TESTS.read_text()
        out = {}
        for name, body in re.findall(r"fn (golden_\w+)\(\) \{(.*?)\n\}", src, re.S):
            m = re.search(r'render_text\(\), ("(?:[^"\\]|\\.)*")\)', body, re.S)
            if m is None:
                m = re.search(r'let expected = ("(?:[^"\\]|\\.)*");', body, re.S)
            self.assertIsNotNone(m, name)
            out[name] = frt_rust_unescape(m.group(1)[1:-1])
        return out

    def test_goldens_match(self):
        states = {"golden_empty": frt_EMPTY, "golden_typical": frt_TYPICAL}
        goldens = self._goldens()
        self.assertGreaterEqual(len(goldens), 2)
        for name, expected in goldens.items():
            self.assertIn(name, states)
            got = frt_render_text(frt_panel(*states[name]))
            self.assertEqual(got, expected, name)

    def test_cut_cases(self):
        es = [frt_e(i, "WebApp", i) for i in range(15)]
        title, lines = frt_panel(frt_EMPTY[0], {"ledger": es, "live": []})
        self.assertEqual(len(lines), 12)
        self.assertEqual(lines[11], ("info", "+4 more"))
        self.assertEqual(lines[0][1], "acme/web-app finished item 14")
        es = [frt_e(i, "ApiCore", i) for i in range(12)]
        title, lines = frt_panel(frt_EMPTY[0], {"ledger": es, "live": []})
        self.assertEqual((len(lines), lines[11][0]), (12, "done"))

    def test_properties(self):
        for seed in range(40):
            rnd = random.Random(seed)
            ds = [frt_d(i, rnd.randint(0, 9), rnd.randint(0, 5), rnd.random() < 0.5)
                  for i in range(rnd.randint(0, 20))]
            es = [frt_e(i, rnd.choice(sorted(frt_REPOS)), rnd.randint(0, 9))
                  for i in range(rnd.randint(0, 20))]
            n = len(ds) + len(es)
            panel = frt_panel({"drafts": ds}, {"ledger": es, "live": []})
            text = frt_render_text(panel)
            lines = text.splitlines()
            self.assertEqual(lines[0], "== Thread ==")
            body = lines[1:]
            self.assertLessEqual(len(body), 12, seed)
            for ln in body:
                self.assertTrue(any(ln.startswith(m) for m in frt_MARKERS.values()), seed)
            self.assertEqual(any(re.fullmatch(r"i  \+\d+ more", ln) for ln in body), n > 12, seed)
            if n > 12:
                self.assertEqual(body[-1], "i  +%d more" % (n - 11))


if __name__ == "__main__":
    unittest.main()
