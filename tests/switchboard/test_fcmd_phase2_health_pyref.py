"""Model cross-check (not proof of the Rust view) of the health panel.
Mirrors the plan rules in docs/plans/fleet-command-phase2-plan.md and fleetliveness.rs semantics.
Independent python cross-check of the Rust health view (written from the plan rules and the
FleetLiveness semantics). Rust is not compiled; the Rust goldens are read from the test source.

The Rust tests build states with row(...) calls, not JSON literals, so the states are rebuilt
here by hand as python dicts from those struct literals (stated per case below)."""
import random
import re
import unittest
from pathlib import Path

frh_ROOT = Path(__file__).resolve().parents[2]
frh_RUST = frh_ROOT / "crates" / "fleet-command-views" / "tests" / "health_panel.rs"
frh_MARK = {"calm": "   ", "info": "i  ", "warn": "!  ", "alert": "!! ", "done": "ok "}
frh_MAX = 12


def frh_verdict(r):
    beat, act, owner = r["beat"], r["act"], r["owner"]
    if act != "busy" and beat != "fresh":
        return "dead"
    if (act == "busy" and beat != "fresh") or (act == "blocked" and not owner):
        return "silent"
    return "ok"


def frh_panel(l):
    rows = l["rows"]
    if not rows:
        return "Health", [("calm", "nothing here yet")]
    order = {"dead": 0, "silent": 1, "ok": 2}
    vs = sorted(((order[frh_verdict(r)], r["id"], frh_verdict(r)) for r in rows))
    n = len(vs)
    cnt = {k: sum(1 for v in vs if v[2] == k) for k in order}
    items = [("info", "%d %s: %d dead, %d quiet, %d healthy"
              % (n, "worker" if n == 1 else "workers", cnt["dead"], cnt["silent"], cnt["ok"]))]
    for _, i, v in vs:
        if v == "dead":
            items.append(("alert", "worker %d is not responding" % i))
        elif v == "silent":
            items.append(("warn", "worker %d has gone quiet" % i))
    if not cnt["dead"] and not cnt["silent"]:
        items.append(("calm", "all fine"))
    if len(items) > frh_MAX:
        hidden = len(items) - (frh_MAX - 1)
        items = items[:frh_MAX - 1] + [("info", "+%d more" % hidden)]
    return "Health", items


def frh_render(title, lines):
    out = "== %s ==\n" % title
    if not lines:
        return out + "(nothing to show)\n"
    return out + "".join(frh_MARK[t] + s + "\n" for t, s in lines)


def frh_row(i, beat, act, owner=False):
    return {"id": i, "beat": beat, "act": act, "owner": owner}


def frh_goldens():
    text = frh_RUST.read_text()
    out = {}
    for m in re.finditer(r'fn (\w+)\(\) \{(.*?)\n\}\n', text, re.S):
        g = re.search(r'render_text\(\)(?:,)?\s*"((?:[^"\\]|\\.)*)"', m.group(2), re.S)
        if g:
            out[m.group(1)] = g.group(1).replace("\\n", "\n")
    return out


class frh_TestFcmdPhase2HealthPyRef(unittest.TestCase):
    def test_goldens_match(self):
        gold = frh_goldens()
        # hand-built from the struct literals in tests/health_panel.rs (builder code, no JSON)
        states = {
            "empty_state_is_calm": {"rows": []},
            "golden_typical_state": {"rows": [
                frh_row(1, "fresh", "idle"), frh_row(2, "gone", "idle"), frh_row(3, "stale", "busy")]},
            "golden_single_healthy": {"rows": [frh_row(5, "fresh", "busy", True)]},
        }
        self.assertGreaterEqual(len(gold), 2)
        for name, st in states.items():
            if name == "empty_state_is_calm":
                exp = "== Health ==\n   nothing here yet\n"
            else:
                self.assertIn(name, gold)
                exp = gold[name]
            self.assertEqual(frh_render(*frh_panel(st)), exp, name)

    def test_cut_cases(self):
        many = lambda n: {"rows": [frh_row(i, "gone", "idle") for i in range(n)]}
        t, lines = frh_panel(many(13))
        self.assertEqual(len(lines), 12)
        self.assertEqual(lines[11], ("info", "+3 more"))
        t, lines = frh_panel(many(11))
        self.assertEqual(len(lines), 12)
        self.assertEqual(lines[11], ("alert", "worker 10 is not responding"))

    def test_properties(self):
        rng = random.Random(34)
        for _ in range(300):
            n = rng.randint(0, 30)
            rows = [frh_row(i, rng.choice(["fresh", "stale", "gone"]),
                            rng.choice(["busy", "idle", "blocked"]), rng.random() < .5)
                    for i in range(n)]
            title, lines = frh_panel({"rows": rows})
            self.assertLessEqual(len(lines), 12)
            text = frh_render(title, lines)
            self.assertTrue(text.startswith("== Health ==\n"))
            body = text.split("\n")[1:-1]
            for b in body:
                if lines:
                    self.assertIn(b[:3], frh_MARK.values())
            bad = sum(1 for r in rows if frh_verdict(r) != "ok")
            # plan rule: one summary line, one line per dead or quiet worker, "all fine" when none
            expected = 1 if not rows else 1 + (bad if bad else 1)
            shown = min(expected, frh_MAX)
            self.assertEqual(len(lines), shown)
            cut = [s for _, s in lines if s.startswith("+") and s.endswith(" more")]
            if expected > frh_MAX:
                self.assertEqual(cut, ["+%d more" % (expected - (frh_MAX - 1))])
            else:
                self.assertEqual(cut, [])
