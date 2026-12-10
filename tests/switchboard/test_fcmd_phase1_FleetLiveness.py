"""Static facts about the Rust port of FleetLiveness and a python reference replay of its vectors."""
import json
import re
import unittest
from pathlib import Path

fv1_ROOT = Path(__file__).resolve().parents[2]
fv1_LEAN = fv1_ROOT / "fsm" / "FleetCommandFsm" / "FleetLiveness.lean"
fv1_JSON = fv1_ROOT / "fsm" / "FleetCommandFsm" / "vectors" / "FleetLiveness.json"
fv1_CRATE = fv1_ROOT / "crates" / "fleet-command-core"
fv1_RS = fv1_CRATE / "src" / "fleetliveness.rs"
fv1_VEC = fv1_CRATE / "tests" / "fleetliveness_vectors.rs"
# VECTOR DISAGREEMENTS: none found; the reference agrees with all vectors.
fv1_RANK = {"ok": 0, "silent": 1, "dead": 2}


def fv1_verdict(b, a, o):
    if a != "busy" and b != "fresh":
        return "dead"
    if (a == "busy" and b != "fresh") or (a == "blocked" and not o):
        return "silent"
    return "ok"


def fv1_state(rows):
    worst = "ok"
    for r in rows:
        v = fv1_verdict(r["beat"], r["act"], r["owner"])
        if fv1_RANK[v] > fv1_RANK[worst]:
            worst = v
    return {"pill": worst, "rows": rows}


def fv1_step(s, a):
    rows, k, i = s["rows"], a["kind"], a.get("id")
    old = [r for r in rows if r["id"] == i]
    if k == "rollup":
        n = fv1_state(rows)
        return n, [{"kind": "pill", "sev": n["pill"]}]
    if k == "report":
        owner = old[0]["owner"] if old else False
        if old:
            nr = [dict(r, beat=a["beat"], act=a["act"]) if r["id"] == i else r for r in rows]
        else:
            nr = rows + [{"act": a["act"], "beat": a["beat"], "id": i, "owner": False}]
        n = fv1_state(nr)
        return n, [{"id": i, "kind": "verdict", "sev": fv1_verdict(a["beat"], a["act"], owner)},
                   {"kind": "pill", "sev": n["pill"]}]
    if not old:
        return s, [{"id": i, "kind": "notFound"}]
    if k == "setOwner":
        n = fv1_state([dict(r, owner=a["owner"]) if r["id"] == i else r for r in rows])
        return n, [{"id": i, "kind": "verdict",
                    "sev": fv1_verdict(old[0]["beat"], old[0]["act"], a["owner"])},
                   {"kind": "pill", "sev": n["pill"]}]
    n = fv1_state([r for r in rows if r["id"] != i])
    return n, [{"id": i, "kind": "removed"}, {"kind": "pill", "sev": n["pill"]}]


def fv1_cutcfg(text):
    return text.split("#[cfg(test)]")[0]


class fv1_TestFcmdPhase1FleetLiveness(unittest.TestCase):
    def test_files_exist_and_machine(self):
        for p in (fv1_RS, fv1_VEC, Path(__file__)):
            self.assertTrue(p.is_file(), str(p))
        src = fv1_RS.read_text()
        self.assertIn("impl Machine for FleetLivenessMachine", src)
        self.assertRegex(src, r'fn module\(&self\) -> &\'static str \{\s*"FleetLiveness"')

    def test_no_unsafe_or_panics_outside_tests(self):
        body = fv1_cutcfg(fv1_RS.read_text())
        for tok in ("unsafe", "todo!", "unimplemented!", "panic!", ".unwrap()"):
            self.assertNotIn(tok, body, tok)

    def test_every_lean_constructor_is_mentioned(self):
        lean = fv1_LEAN.read_text()
        src = fv1_RS.read_text().lower()
        names = []
        for blk in re.findall(r"inductive \w+ where\n(.*?)\n  deriving", lean, re.S):
            for line in blk.splitlines():
                names += re.findall(r"\|\s*(\w+)", line)
        self.assertTrue(names)
        for n in names:
            self.assertIn(n.lower(), src, n)

    def test_vector_test_asserts_the_count(self):
        n = len(json.loads(fv1_JSON.read_text())["vectors"])
        self.assertIn("Ok(%d)" % n, fv1_VEC.read_text())
        self.assertIn("check_machine(&FleetLivenessMachine)", fv1_VEC.read_text())

    def test_python_reference_replays_all_vectors(self):
        for v in json.loads(fv1_JSON.read_text())["vectors"]:
            state, effects = fv1_step(v["initial"], v["action"])
            self.assertEqual({"state": state, "effects": effects}, v["expected"], v["id"])
