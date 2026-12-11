"""Independent python cross-check of the Board view (Rust not compiled; python only).

Written from the plan and the CanonicalViewModel semantics (card, blocked_count), not from
board.rs. Goldens are extracted from tests/board_panel.rs; states are rebuilt by hand below.
"""
import random
import re
import unittest
from pathlib import Path

fbp_ROOT = Path(__file__).resolve().parents[2]
fbp_TESTS = fbp_ROOT / "crates" / "fleet-command-views" / "tests" / "board_panel.rs"
fbp_MARK = {"calm": "   ", "info": "i  ", "warn": "!  ", "alert": "!! "}


def fbp_panel(inits, first_id=0):
    """inits: list of lists of stage names. Returns list of (tone, text)."""
    if not inits:
        return [("calm", "nothing here yet")]
    cards = []
    for i, ws in enumerate(inits):
        cards.append((i + first_id, len(ws), ws.count("blocked"), ws.count("done")))
    items = [("info", "initiatives: %d, workers: %d, blocked: %d" % (
        len(inits), sum(c[1] for c in cards), sum(c[2] for c in cards)))]
    for iid, n, b, d in cards:
        if b:
            items.append(("alert" if b >= n else "warn",
                          "initiative %d: %d of %d workers blocked" % (iid, b, n)))
    for name in ("running", "queued", "done"):
        for iid, n, b, d in cards:
            if b:
                continue
            g = "queued" if n == 0 else ("done" if d >= n else "running")
            if g == name:
                what = "no workers yet" if n == 0 else "%d/%d done" % (d, n)
                items.append(("calm", "%s initiative %d: %s" % (name, iid, what)))
    if len(items) > 12:
        more = len(items) - 11
        items = items[:11] + [("info", "+%d more" % more)]
    return items


def fbp_render(items):
    return "== Board ==\n" + "".join(fbp_MARK[t] + s + "\n" for t, s in items)


class fbp_TestFcmdPhase2BoardPyref(unittest.TestCase):
    def test_goldens_match_rust(self):
        text = fbp_TESTS.read_text()
        found = 0
        for m in re.finditer(r'fn (golden_\w+)\(\)', text):
            name = m.group(1)
            body = text[m.end():]
            nxt = re.search(r'#\[test\]', body)
            body = body[:nxt.start()] if nxt else body
            c = re.search(r'concat!\((.*?)\);', body, re.S)
            self.assertIsNotNone(c, name)
            want = "".join(s.replace("\\n", "\n")
                           for s in re.findall(r'"((?:[^"\\]|\\.)*)"', c.group(1)))
            if name == "golden_empty":
                got = fbp_render(fbp_panel([]))
            else:
                self.assertEqual(name, "golden_typical")
                got = fbp_render(fbp_panel(
                    [["running", "done"], ["blocked", "running"], ["blocked"], [], ["done"]], 1))
            self.assertEqual(got, want, name)
            found += 1
        self.assertGreaterEqual(found, 2)

    def test_cut_rule(self):
        items = fbp_panel([["running"]] * 20)
        self.assertEqual(len(items), 12)
        self.assertEqual(items[11], ("info", "+10 more"))
        items = fbp_panel([[]] * 12)
        self.assertEqual(items[11], ("info", "+2 more"))
        self.assertEqual(len(fbp_panel([[]] * 11)), 12)

    def test_properties(self):
        rnd = random.Random(34)
        for _ in range(300):
            inits = [[rnd.choice(["queued", "running", "blocked", "done"])
                      for _ in range(rnd.randint(0, 3))] for _ in range(rnd.randint(0, 20))]
            lines = fbp_render(fbp_panel(inits)).split("\n")[:-1]
            self.assertEqual(lines[0], "== Board ==")
            self.assertLessEqual(len(lines) - 1, 12)
            for ln in lines[1:]:
                self.assertTrue(any(ln.startswith(m) for m in fbp_MARK.values()), ln)
