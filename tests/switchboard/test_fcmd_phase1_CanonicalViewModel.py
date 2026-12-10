"""Static and reference checks of the Rust port crates/fleet-command-core/src/canonicalviewmodel.rs.

The Lean file is the source; the python step below is only a check of the golden vectors.
Rust not compiled in this sandbox (no cargo).

# VECTOR DISAGREEMENTS: none found.
"""
import json
import re
import unittest
from pathlib import Path

fw1_ROOT = Path(__file__).resolve().parents[2]
fw1_CRATE = fw1_ROOT / "crates" / "fleet-command-core"
fw1_RS = fw1_CRATE / "src" / "canonicalviewmodel.rs"
fw1_VEC_RS = fw1_CRATE / "tests" / "canonicalviewmodel_vectors.rs"
fw1_LEAN = fw1_ROOT / "fsm" / "FleetCommandFsm" / "CanonicalViewModel.lean"
fw1_JSON = fw1_ROOT / "fsm" / "FleetCommandFsm" / "vectors" / "CanonicalViewModel.json"
fw1_SKIP = set()


def fw1_non_test_source():
    text = fw1_RS.read_text()
    i = text.find("#[cfg(test)]")
    return text if i < 0 else text[:i]


def fw1_card(x):
    ws = x["workers"]
    n = sum(1 for w in ws if w["stage"] == "blocked")
    return {"iid": x["iid"], "workers": len(ws), "blocked": n,
            "done": sum(1 for w in ws if w["stage"] == "done"),
            "attention": "calm" if n == 0 else "needsYou"}


def fw1_edges(x):
    out = [{"kind": "initCaretaker", "iid": x["iid"], "cid": x["cid"]}]
    for w in x["workers"]:
        out.append({"kind": "caretakerWorker", "cid": x["cid"], "wid": w["wid"], "stage": w["stage"]})
        out.append({"kind": "workerRepo", "wid": w["wid"], "repo": w["repo"]})
    return out


def fw1_step(s, a):
    home = {"focus": None, "view": "home"}
    cards = lambda m: [{"kind": "homeView", "cards": [fw1_card(x) for x in m["initiatives"]]}]
    if a["kind"] == "showHome":
        return {"model": s["model"], "ui": home}, cards(s["model"])
    if a["kind"] == "load":
        return {"model": a["model"], "ui": home}, cards(a["model"])
    found = [x for x in s["model"]["initiatives"] if x["iid"] == a["iid"]]
    if not found:
        return s, [{"kind": "notFound", "iid": a["iid"]}]
    return ({"model": s["model"], "ui": {"focus": a["iid"], "view": "graph"}},
            [{"kind": "graphView", "edges": fw1_edges(found[0])}])


class fw1_TestFcmdPhase1CanonicalViewModel(unittest.TestCase):
    def test_files_exist(self):
        for p in (fw1_RS, fw1_VEC_RS, Path(__file__)):
            self.assertTrue(p.is_file(), p)

    def test_machine_impl_and_module_name(self):
        src = fw1_RS.read_text()
        self.assertIn("impl Machine for CanonicalViewModelMachine", src)
        self.assertRegex(src, r'fn module\(&self\) -> &\'static str \{\s*"CanonicalViewModel"')

    def test_no_unsafe_or_panics_outside_tests(self):
        src = fw1_non_test_source()
        for word in ("unsafe", "todo!", "unimplemented!", "panic!"):
            self.assertNotIn(word, src)

    def test_every_lean_constructor_is_mentioned(self):
        lean = fw1_LEAN.read_text()
        rust = fw1_RS.read_text().lower()
        names = []
        for block in re.findall(r"^inductive \w+ where\n((?:  \|.*\n)+)", lean, re.M):
            for line in block.splitlines():
                m = re.match(r"\s*\|\s*(.*?)\s*(?:--.*)?$", line)
                head = m.group(1)
                if "(" in head:
                    names.append(head.split("(")[0].strip())
                else:
                    names += head.split()
        self.assertGreaterEqual(len(names), 10)
        for n in names:
            self.assertIn(n.lower(), rust, n)

    def test_vector_test_file_asserts_the_count(self):
        n = len(json.loads(fw1_JSON.read_text())["vectors"])
        src = fw1_VEC_RS.read_text()
        self.assertIn("CanonicalViewModelMachine", src)
        self.assertIn("assert_eq!(n, %d)" % n, src)

    def test_python_reference_replays_every_vector(self):
        vectors = json.loads(fw1_JSON.read_text())["vectors"]
        self.assertGreater(len(vectors), 0)
        for v in vectors:
            if v["id"] in fw1_SKIP:
                continue
            state, effects = fw1_step(v["initial"], v["action"])
            self.assertEqual(state, v["expected"]["state"], v["id"])
            self.assertEqual(effects, v["expected"]["effects"], v["id"])


if __name__ == "__main__":
    unittest.main()
