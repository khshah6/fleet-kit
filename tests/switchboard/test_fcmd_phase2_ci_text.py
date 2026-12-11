"""Static facts about the Fleet Command CI workflow text."""
import unittest
from pathlib import Path

fcw_ROOT = Path(__file__).resolve().parents[2]
fcw_TXT = fcw_ROOT / "docs" / "plans" / "fleet-command-ci.workflow.yml.txt"
fcw_DOC = fcw_ROOT / "docs" / "plans" / "fleet-command-ci.md"


class fcw_TestFcmdPhase2CiText(unittest.TestCase):
    def test_text_facts(self):
        text = fcw_TXT.read_text()
        self.assertNotIn("continue-on-error", text)
        self.assertIn("permissions:", text)
        for needle in ("rust-workspace:", "lean-fsm:", "gui-check:", "cargo test --workspace", "lake build",
                       "cargo check --manifest-path crates/fleet-command-gui/Cargo.toml"):
            self.assertIn(needle, text)

    def test_parses_as_yaml(self):
        try:
            import yaml
        except ImportError:
            yaml = None
        text = fcw_TXT.read_text()
        if yaml is None:
            for job in ("rust-workspace", "lean-fsm", "gui-check"):
                self.assertRegex(text, r"(?m)^  " + job + r":$")
            return
        data = yaml.safe_load(text)
        for job in ("rust-workspace", "lean-fsm", "gui-check"):
            self.assertIn(job, data["jobs"])

    def test_doc_is_short(self):
        self.assertLess(len(fcw_DOC.read_text().splitlines()), 70)


if __name__ == "__main__":
    unittest.main()
