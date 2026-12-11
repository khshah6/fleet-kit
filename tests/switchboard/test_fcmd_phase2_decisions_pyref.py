"""Independent Python cross-check of the Decisions view goldens.

The Rust tests build their states with builder functions (no JSON literal), so the
states below are built by hand as python dicts from those struct literals.
The goldens are extracted from tests/decisions_panel.rs with regular expressions.
"""
import random
import re
import unittest
from pathlib import Path

fre_ROOT = Path(__file__).resolve().parents[2]
fre_TESTS = fre_ROOT / "crates" / "fleet-command-views" / "tests" / "decisions_panel.rs"
fre_MARKERS = {"calm": "   ", "info": "i  ", "warn": "!  ", "alert": "!! ", "done": "ok "}
fre_MAX = 12


def fre_exc(topic, ver=0, submitted=False):
    return {"topic": topic, "ver": ver, "submitted": submitted}


def fre_state(cos=None, caretaker=None, worker=None, orders=()):
    return {"cos": cos, "caretaker": caretaker, "worker": worker, "orders": list(orders)}


# Hand-built from the struct literals in the Rust test file.
fre_STATES = {
    "empty_state": fre_state(),
    "typical_state": fre_state(
        cos=fre_exc(7), caretaker=fre_exc(3, 1, True), orders=[("worker", 2)]),
    "big_state": fre_state(
        cos=fre_exc(1), caretaker=fre_exc(2), worker=fre_exc(3),
        orders=[("caretaker", i) for i in range(12)]),
}

fre_NAMES = {"cos": "owner", "caretaker": "caretaker", "worker": "worker"}


def fre_panel(d):
    items = []
    for tier in ("cos", "caretaker", "worker"):  # nearest the owner first
        x = d[tier]
        if x is None:
            continue
        name = fre_NAMES[tier]
        if tier == "cos":
            if x["submitted"]:
                items.append(("done", "%s: topic %d resolved" % (name, x["topic"])))
            else:
                items.append(("alert", "%s: topic %d waits on you" % (name, x["topic"])))
        elif x["submitted"]:
            items.append(("warn", "%s: topic %d sent up" % (name, x["topic"])))
        else:
            items.append(("calm", "%s: topic %d held here" % (name, x["topic"])))
    for tier, topic in d["orders"]:
        items.append(("done", "%s: topic %d will not be raised again" % (fre_NAMES[tier], topic)))
    if not items:
        return "Decisions", [("calm", "nothing here yet")]
    if len(items) > fre_MAX:
        more = len(items) - (fre_MAX - 1)
        items = items[:fre_MAX - 1] + [("info", "+%d more" % more)]
    return "Decisions", items


def fre_render_text(panel):
    title, lines = panel
    out = "== %s ==\n" % title
    if not lines:
        return out + "(nothing to show)\n"
    for tone, text in lines:
        out += fre_MARKERS[tone] + text + "\n"
    return out


def fre_goldens():
    src = fre_TESTS.read_text()
    found = []
    pat = re.compile(
        r'assert_eq!\(\s*panel\(&(\w+)\(\)\)\.render_text\(\),\s*"((?:[^"\\]|\\.)*)"\s*,?\s*\)',
        re.S)
    for m in pat.finditer(src):
        found.append((m.group(1), m.group(2).replace("\\n", "\n")))
    return found


class fre_TestFcmdPhase2DecisionsPyref(unittest.TestCase):
    def test_goldens_match_python_render(self):
        goldens = fre_goldens()
        self.assertGreaterEqual(len(goldens), 2)
        for name, golden in goldens:
            self.assertIn(name, fre_STATES, name)
            got = fre_render_text(fre_panel(fre_STATES[name]))
            self.assertEqual(got, golden, "pair %s" % name)

    def test_cut_golden_facts(self):
        _, lines = fre_panel(fre_STATES["big_state"])
        self.assertEqual(len(lines), 12)
        self.assertEqual(lines[-1], ("info", "+4 more"))

    def test_properties_on_generated_states(self):
        rnd = random.Random(34)
        for n in range(300):
            def slot():
                return fre_exc(rnd.randint(0, 9), rnd.randint(0, 2), rnd.random() < 0.5) \
                    if rnd.random() < 0.6 else None
            orders = [(rnd.choice(list(fre_NAMES)), rnd.randint(0, 9))
                      for _ in range(rnd.randint(0, 20))]
            d = fre_state(slot(), slot(), slot(), orders)
            count = sum(1 for t in ("cos", "caretaker", "worker") if d[t]) + len(orders)
            title, lines = fre_panel(d)
            text = fre_render_text((title, lines))
            rows = text.splitlines()
            self.assertEqual(rows[0], "== %s ==" % title)
            self.assertLessEqual(len(lines), fre_MAX)
            for row in rows[1:]:
                self.assertTrue(any(row.startswith(m) for m in fre_MARKERS.values()), row)
            cut = [t for t, _ in lines if t == "info"]
            self.assertEqual(len(cut) == 1, count > fre_MAX, n)
            if count > fre_MAX:
                self.assertEqual(lines[-1][1], "+%d more" % (count - 11))


if __name__ == "__main__":
    unittest.main()
