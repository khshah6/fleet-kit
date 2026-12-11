"""Structural guard of docs/plans/cloud-switchboard.md: each section exists and carries its own contract lines.
It proves the sections say what the plan needs (a moved or removed line fails); it does not prove the design is right."""
import unittest
from pathlib import Path

csd_DOC = Path(__file__).resolve().parents[2] / "docs" / "plans" / "cloud-switchboard.md"


def csd_section(text, heading):
    parts = text.split("\n## ")
    for part in parts:
        if part.lower().startswith(heading.lower()):
            return part
    raise AssertionError("missing section: " + heading)


class csd_TestCloudSwitchboardSpec(unittest.TestCase):
    def setUp(self):
        self.text = csd_DOC.read_text(encoding="utf-8")

    def test_sections(self):
        for want in ("Goals and non-goals", "Current transport and state", "Target architecture", "Security model",
                     "Task breakdown", "Risks and open questions", "Lean FSM"):
            csd_section(self.text, want)

    def test_endpoints_are_in_the_transport_section(self):
        arch = csd_section(self.text, "Target architecture")
        for word in ("POST /v1/call/", "GET /v1/events?since=", "GET /healthz", "never returns state"):
            self.assertIn(word, arch)

    def test_security_section_carries_its_rules(self):
        sec = csd_section(self.text, "Security model")
        for word in ("hashed", "constant time", "No token", "Rate limits", "TLS ends at the ingress"):
            self.assertIn(word, sec)

    def test_lean_section_names_the_machines(self):
        lean = csd_section(self.text, "Lean FSM")
        for machine in ("Connection and session lifecycle", "Offline queue lifecycle", "Migration phases"):
            self.assertIn(machine, lean)
