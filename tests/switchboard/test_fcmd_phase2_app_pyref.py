"""Python cross-check of the Fleet Command text app (Rust not compiled; python only).

The demo snapshot in crates/fleet-command-app/src/lib.rs is built with struct literals, not JSON,
so the seven non-board states are rebuilt here by hand as python dicts from demo_snapshot(). Each goes
through the independent python panel of its view; the results are compared with the golden in
tests/app_text.rs (overview) and with structural facts (the others)."""
import importlib
import json
import re
import sys
import unittest
from pathlib import Path

fap_HERE = Path(__file__).resolve().parent
fap_ROOT = fap_HERE.parents[1]
fap_APP = fap_ROOT / "crates" / "fleet-command-app"
fap_MARKS = ("   ", "i  ", "!  ", "!! ", "ok ")
if str(fap_HERE) not in sys.path:
    sys.path.insert(0, str(fap_HERE))


def fap_mod(name):
    return importlib.import_module("test_fcmd_phase2_%s_pyref" % name)


def fap_unescape(lit):
    """Rust string literal body: backslash-newline eats the following whitespace."""
    lit = re.sub(r"\\\n\s*", "", lit)
    return lit.replace("\\n", "\n").replace('\\"', '"')


# Board: stages per initiative (iids 1..3), as in demo_board() in src/lib.rs.
fap_BOARD = [["running", "done"], ["blocked", "running"], []]

# Rebuilt by hand from demo_snapshot() in src/lib.rs.
fap_LIFE = {"status": "active", "rev": 3, "note": 0,
            "drafts": [{"id": 1, "approved": True}], "queue": [101, 102],
            "held": [], "workers": [7], "ledger": [100]}
fap_PROGRESS = {"filled": 2, "verified": 2, "blocked": False}
fap_QUEUE = {"queue": [{"cid": 101, "prio": 1, "target": "WebApp"},
                       {"cid": 102, "prio": 2, "target": "ApiCore"}], "seen": [101, 102]}
fap_DECISIONS = {"cos": {"topic": 5, "ver": 1, "submitted": True},
                 "caretaker": None, "worker": None, "orders": []}
fap_LIVENESS = {"rows": [{"id": 7, "beat": "fresh", "act": "busy", "owner": True},
                         {"id": 8, "beat": "stale", "act": "idle", "owner": False}],
                "pill": "silent"}
fap_THREAD = {"drafts": [{"id": 1, "entity": 10, "rev": 1, "launched": False}]}
fap_LEDGER = {"ledger": [{"id": 90, "repo": "WebApp", "tick": 10},
                         {"id": 91, "repo": "ApiCore", "tick": 12}], "live": []}


def fap_renders():
    ov, di, de, he, th = (fap_mod(n) for n in ("overview", "dispatch", "decisions", "health", "thread"))
    bo = fap_mod("board")
    return [
        ("board", bo.fbp_render(bo.fbp_panel(fap_BOARD, 1))),
        ("overview", ov.fro_render_text(ov.fro_panel(fap_LIFE, fap_PROGRESS))),
        ("dispatch", di.frd_render(di.frd_panel(fap_QUEUE))),
        ("decisions", de.fre_render_text(de.fre_panel(fap_DECISIONS))),
        ("health", he.frh_render(*he.frh_panel(fap_LIVENESS))),
        ("thread", th.frt_render_text(th.frt_panel(fap_THREAD, fap_LEDGER))),
    ]


class fap_TestFcmdPhase2AppPyref(unittest.TestCase):
    def test_overview_matches_golden(self):
        src = (fap_APP / "tests" / "app_text.rs").read_text()
        m = re.search(r'fn golden_overview\(\).*?let want = "((?:[^"\\]|\\.|\\\n)*)";', src, re.S)
        self.assertIsNotNone(m)
        want = fap_unescape(m.group(1))
        self.assertIn("   initiative is active\n", want)  # leading spaces kept
        self.assertEqual(dict(fap_renders())["overview"], want)

    def test_every_panel_is_calm_sized_and_marked(self):
        titles = {"board": "Board", "overview": "Overview", "dispatch": "Dispatch", "decisions": "Decisions",
                  "health": "Health", "thread": "Thread"}
        for pid, text in fap_renders():
            lines = text.splitlines()
            self.assertEqual(lines[0], "== %s ==" % titles[pid])
            self.assertLessEqual(len(lines) - 1, 12, pid)
            self.assertGreaterEqual(len(lines), 2, pid)
            for ln in lines[1:]:
                self.assertTrue(ln.startswith(fap_MARKS), (pid, ln))
            self.assertTrue(text.endswith("\n"))

    def test_render_all_joins_with_one_blank_line(self):
        texts = [t for _, t in fap_renders()]
        joined = "\n".join(texts)
        self.assertEqual(joined.count("\n\n"), 5)
        self.assertEqual(joined.split("\n\n")[0] + "\n", texts[0])
        src = (fap_APP / "src" / "lib.rs").read_text()
        self.assertIn('texts.join("\\n")', src)

    def test_hand_built_states_cover_the_rust_demo_snapshot(self):
        """Drift guard: the numbers, flags and variants in demo_snapshot() equal those in the dicts."""
        src = (fap_APP / "src" / "lib.rs").read_text()
        body = src[src.index("pub fn demo_snapshot"):src.index("/// The six panels")]
        want = sorted(re.findall(r"\b\d+\b", body) + re.findall(r"\b(?:true|false)\b", body)
                      + [v.lower() for v in re.findall(r"::([A-Z]\w*)\b(?!\s*\{|::)", body)])
        got = []

        def walk(x):
            if isinstance(x, bool):
                got.append(str(x).lower())
            elif isinstance(x, int):
                got.append(str(x))
            elif isinstance(x, str):
                got.append(x.lower())
            elif isinstance(x, dict):
                for k, v in x.items():
                    walk(v)
            elif isinstance(x, (list, tuple)):
                for v in x:
                    walk(v)
        for d in (fap_LIFE, fap_PROGRESS, fap_QUEUE, fap_DECISIONS, fap_LIVENESS, fap_THREAD, fap_LEDGER):
            walk(d)
        self.assertEqual(sorted(got), want)

    def test_board_is_first_and_matches_the_rust_demo_json(self):
        ids = [p for p, _ in fap_renders()]
        self.assertEqual(ids[0], "board")
        self.assertEqual(len(ids), 6)
        src = (fap_APP / "src" / "lib.rs").read_text()
        body = src[src.index("pub fn demo_board"):src.index("pub fn render_all")]
        stages = [[s.lower() for s in re.findall(r"Stage::(\w+),", chunk)]
                  for chunk in re.findall(r"Initiative \{(.*?)(?=Initiative \{|\Z)", body, re.S)]
        self.assertEqual(stages, fap_BOARD)
        self.assertEqual([int(x) for x in re.findall(r"iid: (\d+)", body)], [1, 2, 3])
        text = dict(fap_renders())["board"]
        self.assertIn("!  initiative 2: 1 of 2 workers blocked\n", text)
        self.assertIn("panels(s: &Snapshot)", src)
        self.assertLess(src.index("board::panel(&s.board)"), src.index("overview::panel("))

    def test_list_equals_panel_ids_in_order(self):
        ids = [p for p, _ in fap_renders()]
        views = (fap_ROOT / "crates" / "fleet-command-views" / "src" / "lib.rs").read_text()
        m = re.search(r"PANEL_IDS[^=]*=\s*\[(.*?)\];", views, re.S)
        mods = re.findall(r"(\w+)::PANEL_ID", m.group(1))
        for mod in mods:
            src = (fap_ROOT / "crates" / "fleet-command-views" / "src" / (mod + ".rs")).read_text()
            self.assertIn('PANEL_ID: &str = "%s"' % mod, src)
        self.assertEqual(mods, ids)
        golden = re.search(r'assert_eq!\(out, "([^"]*)"\);', (fap_APP / "tests" / "app_text.rs").read_text())
        self.assertEqual(fap_unescape(golden.group(1)), "".join(i + "\n" for i in ids))


if __name__ == "__main__":
    unittest.main()
