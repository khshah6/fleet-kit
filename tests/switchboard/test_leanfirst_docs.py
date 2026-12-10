"""The Lean-first rule is stated in the planning documents."""
import unittest
from pathlib import Path

lfd_REPO = Path(__file__).resolve().parents[2]
lfd_DOCS = ["docs/plan-template.md", "AGENTS.md", "skills/fleet-planning/SKILL.md",
            "skills/fleet-charter/SKILL.md", "skills/fleet-coordination/SKILL.md"]


class lfd_TestLeanFirstDocs(unittest.TestCase):
    def test_each_doc_states_the_tokens(self):
        for rel in lfd_DOCS:
            text = (lfd_REPO / rel).read_text(encoding="utf-8")
            for token in ("## Lean FSM", "Lean exemption:", "zero `sorry`"):
                self.assertIn(token, text, rel)

    def test_template_has_gate_and_parity(self):
        text = (lfd_REPO / "docs/plan-template.md").read_text(encoding="utf-8")
        self.assertIn("Phase 0 exit gate", text)
        self.assertIn("vector-parity test", text)


if __name__ == "__main__":
    unittest.main()
