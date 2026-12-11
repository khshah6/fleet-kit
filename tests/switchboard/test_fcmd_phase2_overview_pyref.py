"""Independent python cross-check of the Overview view (Rust not compiled; python only).

The second copy of the rules below is deliberate: this is a cross-check written from the plan
and core semantics, not from overview.rs. The Rust goldens stay the single source of expected
text (they are extracted, never copied); a new golden fails here until its state is added.
Retire this module once the Rust tests run in CI where cargo is available.

The Rust test builds states with helper functions, not JSON literals, so the golden strings
are extracted by regex and each state is rebuilt by hand below as a python dict, from the
struct literals in tests/overview_panel.rs.
"""
import random
import re
import unittest
from pathlib import Path

fro_ROOT = Path(__file__).resolve().parents[2]
fro_TESTS = fro_ROOT / "crates" / "fleet-command-views" / "tests" / "overview_panel.rs"
fro_MARK = {"calm": "   ", "info": "i  ", "warn": "!  ", "alert": "!! ", "done": "ok "}
fro_STATUS = {
    "draft": ("calm", "initiative is a draft"),
    "discovery": ("calm", "initiative is in discovery"),
    "ready": ("calm", "initiative is ready"),
    "active": ("calm", "initiative is active"),
    "paused": ("warn", "initiative is paused"),
    "done": ("done", "initiative is done"),
    "cancelled": ("alert", "initiative was cancelled"),
}


def fro_panel(life, progress):
    """Return (title, [(tone, text)]) from the plan rules and core semantics."""
    filled = progress["filled"]
    lit = [i < filled for i in range(4)]
    n = sum(lit)
    quiet = not (life["drafts"] or life["queue"] or life["held"]
                 or life["workers"] or life["ledger"])
    if life["status"] == "draft" and quiet and n == 0 and not progress["blocked"]:
        return "Overview", [("calm", "nothing here yet")]
    items = [fro_STATUS[life["status"]]]
    items.append(("info", "%d/4 [%s]" % (n, "".join("#" if b else "-" for b in lit))))
    if progress["blocked"]:
        items.append(("alert", "blocked: needs a person"))
    items.append(("calm", "queued %d, held %d, working %d, finished %d" % (
        len(life["queue"]), len(life["held"]), len(life["workers"]), len(life["ledger"]))))
    for d in life["drafts"]:
        items.append(("calm", "draft %d: %s" % (d["id"], "approved" if d["approved"] else "waiting")))
    if len(items) > 12:
        more = len(items) - 11
        items = items[:11] + [("info", "+%d more" % more)]
    return "Overview", items


def fro_render_text(panel):
    title, items = panel
    out = "== %s ==\n" % title
    if not items:
        return out + "(nothing to show)\n"
    for tone, text in items:
        out += fro_MARK[tone] + text + "\n"
    return out


def fro_life(status, drafts=(), queue=(), held=(), workers=(), ledger=()):
    return {"status": status, "drafts": list(drafts), "queue": list(queue),
            "held": list(held), "workers": list(workers), "ledger": list(ledger)}


def fro_many(n):
    return [{"id": i, "approved": False} for i in range(n)]


# Hand-built states mirroring the two golden tests in overview_panel.rs.
fro_PAIRS = {
    "golden_typical": (
        fro_life("active", [{"id": 1, "approved": True}], queue=[5, 6], workers=[7], ledger=[8]),
        {"filled": 2, "blocked": False}),
    "golden_cancelled_blocked": (
        fro_life("cancelled"), {"filled": 1, "blocked": True}),
}


class fro_TestFcmdPhase2OverviewPyref(unittest.TestCase):
    def test_goldens_match_rust(self):
        text = fro_TESTS.read_text()
        found = 0
        for m in re.finditer(r'fn (golden_\w+)\(\)', text):
            name = m.group(1)
            body = text[m.end():]
            nxt = re.search(r'#\[test\]', body)
            body = body[:nxt.start()] if nxt else body
            w = re.search(r'let want = "((?:[^"\\]|\\.)*)";', body)
            self.assertIsNotNone(w, name)
            want = w.group(1).replace("\\n", "\n")
            self.assertIn(name, fro_PAIRS, name)
            life, prog = fro_PAIRS[name]
            got = fro_render_text(fro_panel(life, prog))
            self.assertEqual(got, want, name)
            found += 1
        self.assertGreaterEqual(found, 2)

    def test_cut_rule_cases(self):
        _, items = fro_panel(fro_life("active", fro_many(20)), {"filled": 1, "blocked": False})
        self.assertEqual(len(items), 12)
        self.assertEqual(items[11], ("info", "+12 more"))
        _, items = fro_panel(fro_life("active", fro_many(9)), {"filled": 1, "blocked": False})
        self.assertEqual(len(items), 12)
        self.assertNotIn("more", items[11][1])
        _, items = fro_panel(fro_life("draft"), {"filled": 0, "blocked": False})
        self.assertEqual(items, [("calm", "nothing here yet")])
        _, items = fro_panel(fro_life("done"), {"filled": 10 ** 18, "blocked": False})
        self.assertEqual(items[1][1], "4/4 [####]")

    def test_properties(self):
        rnd = random.Random(34)
        for _ in range(300):
            nd = rnd.randint(0, 25)
            life = fro_life(rnd.choice(sorted(fro_STATUS)),
                            [{"id": i, "approved": rnd.random() < .5} for i in range(nd)],
                            queue=range(rnd.randint(0, 3)), held=range(rnd.randint(0, 3)),
                            workers=range(rnd.randint(0, 3)), ledger=range(rnd.randint(0, 3)))
            prog = {"filled": rnd.randint(-3, 6), "blocked": rnd.random() < .3}
            text = fro_render_text(fro_panel(life, prog))
            lines = text.split("\n")[:-1]
            self.assertEqual(lines[0], "== Overview ==")
            body = lines[1:]
            self.assertLessEqual(len(body), 12)
            for ln in body:
                self.assertTrue(any(ln.startswith(m) for m in fro_MARK.values()), ln)
            _, items = fro_panel(life, prog)
            total = 2 + (1 if prog["blocked"] else 0) + 1 + nd
            cut = body[-1].endswith("more") and body[-1].startswith("i  +")
            self.assertEqual(cut, total > 12 and len(body) == 12)
            if total > 12:
                self.assertEqual(body[-1], "i  +%d more" % (total - 11))
