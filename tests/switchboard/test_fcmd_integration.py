"""Fleet Command phase 0 integration: root imports, vector file format, counts and status-doc agreement (text checks only; Lean does not run here)."""
import json
import re
import unittest
from pathlib import Path

fci_ROOT = Path(__file__).resolve().parents[2]
fci_FSM = fci_ROOT / "fsm"
fci_DIR = fci_FSM / "FleetCommandFsm"
fci_STATUS = fci_ROOT / "docs" / "plans" / "fleet-command-phase0-status.md"
fci_COUNTS = {"InitiativeLifecycle": 45, "InitiativeProgress": 35, "DispatchQueue": 30, "FleetLiveness": 35,
              "DecisionCustody": 35, "ScopedCosThread": 30, "CompletedLedger": 30, "CanonicalViewModel": 35}


def fci_text(m):
    return (fci_DIR / (m + ".lean")).read_text()


def fci_pending(m):
    return re.findall(r"^-- PENDING PROOF: (\S+)", fci_text(m), re.M)


def fci_theorems(m):
    return len(re.findall(r"^\s*theorem\s", fci_text(m), re.M))


class fci_TestFcmdIntegration(unittest.TestCase):
    def test_root_imports_exactly_the_eight(self):
        got = re.findall(r"^import (\S+)$", (fci_FSM / "FleetCommandFsm.lean").read_text(), re.M)
        self.assertEqual(sorted(got), sorted("FleetCommandFsm." + m for m in fci_COUNTS))

    def test_vectors(self):
        ids, total = [], 0
        for m, n in fci_COUNTS.items():
            raw = (fci_DIR / "vectors" / (m + ".json")).read_text()
            obj = json.loads(raw)
            self.assertEqual(raw, json.dumps(obj, indent=2, sort_keys=True) + "\n", m)
            self.assertEqual(len(obj["vectors"]), n, m)
            total += len(obj["vectors"])
            ids += [(m, v["id"]) for v in obj["vectors"]]
            c = re.search(r"theorem vectors_count : vectors\.length = (\d+)", fci_text(m))
            self.assertEqual(int(c.group(1)), len(obj["vectors"]), m)
        self.assertEqual(total, 275)
        self.assertEqual(len(ids), len({i for _, i in ids}))

    def test_no_forbidden_tokens(self):
        for m in fci_COUNTS:
            code = re.sub(r"/-.*?-/", "", fci_text(m), flags=re.S)
            code = re.sub(r"--.*", "", code)
            self.assertIsNone(re.search(r"\b(sorry|admit|native_decide|axiom|partial|unsafe)\b", code), m)

    def test_pending_and_theorems_match_the_status_doc(self):
        doc = fci_STATUS.read_text()
        allp = sorted(p for m in fci_COUNTS for p in fci_pending(m))
        print("PENDING PROOF:", allp)
        self.assertEqual(sorted(p for p in allp if "`%s`" % p in doc), allp)
        for m in fci_COUNTS:
            row = [l for l in doc.splitlines() if l.startswith("| " + m + " |")]
            self.assertEqual(len(row), 1, m)
            cells = [c.strip() for c in row[0].strip("|").split("|")]
            self.assertEqual(int(cells[2]), fci_theorems(m), m)
            self.assertEqual(sorted(re.findall(r"`([^`]+)`", cells[3])), sorted(fci_pending(m)), m)
            for col, tag in ((4, "DESIGN CHOICE"), (5, "UNIFY")):
                lines = [l.rstrip() for l in fci_text(m).splitlines() if l.startswith("-- %s:" % tag)]
                self.assertEqual(int(cells[col]), len(lines), m)
                for l in lines:
                    self.assertIn(l, doc.splitlines(), m)


if __name__ == "__main__":
    unittest.main()
