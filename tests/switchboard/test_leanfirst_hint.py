"""The lean-first plan hint: a warning, never a failure. Tokens and words come from plan_check, never retyped here."""
import importlib.util
import unittest
from pathlib import Path

lfh_REPO = Path(__file__).resolve().parents[2]
_lfh_spec = importlib.util.spec_from_file_location("lfh_plan_check", lfh_REPO / "bin" / "plan_check.py")
lfh_pc = importlib.util.module_from_spec(_lfh_spec)
_lfh_spec.loader.exec_module(lfh_pc)

lfh_STATEFUL = "Design the lease " + "and " + lfh_pc.STATEFUL_STRONG[0] + " of the worker.\n"
lfh_PLAN = """```yaml
scenarios:
  - id: S1
    covers: 1
    text: the widget builds
    proof: test
    pass: the suite is green
    discriminates: a broken build fails the suite
    evaluator: ci
```
"""


class lfh_TestLeanFsmHint(unittest.TestCase):
    def test_stateless_is_none(self):
        self.assertIsNone(lfh_pc.lean_fsm_hint("Rename a variable in the widget.\n"))

    def test_single_weak_word_is_not_flagged(self):
        self.assertIsNone(lfh_pc.lean_fsm_hint("Mention the %s once.\n" % lfh_pc.STATEFUL_WEAK[0]))

    def test_words_inside_other_words_are_not_flagged(self):
        self.assertIsNone(lfh_pc.lean_fsm_hint("Please release the widget.\n"))

    def test_two_weak_words_are_flagged(self):
        self.assertIsNotNone(lfh_pc.lean_fsm_hint("%s and %s\n" % lfh_pc.STATEFUL_WEAK[:2]))

    def test_heading_is_none(self):
        self.assertIsNone(lfh_pc.lean_fsm_hint(lfh_STATEFUL + lfh_pc.LEAN_FSM_HEADING + "\nstates\n"))

    def test_exemption_with_reason_is_none(self):
        self.assertIsNone(lfh_pc.lean_fsm_hint(lfh_STATEFUL + lfh_pc.LEAN_EXEMPTION_PREFIX + " pure wiring\n"))

    def test_empty_exemption_reason_is_hinted(self):
        hint = lfh_pc.lean_fsm_hint(lfh_STATEFUL + lfh_pc.LEAN_EXEMPTION_PREFIX + "   \n")
        self.assertIn(lfh_pc.LEAN_FSM_HEADING, hint)

    def test_neither_is_hinted(self):
        hint = lfh_pc.lean_fsm_hint(lfh_STATEFUL)
        self.assertIn(lfh_pc.LEAN_EXEMPTION_PREFIX, hint)

    def test_validation_output_warns_and_result_is_unchanged(self):
        plain = lfh_pc.check(lfh_PLAN, "the widget builds")
        stateful = lfh_pc.check(lfh_STATEFUL + lfh_PLAN, "the widget builds")
        self.assertEqual(plain["result"], stateful["result"])
        self.assertEqual(plain["defects"], stateful["defects"])
        lines = lfh_pc.render(stateful, "file x")
        self.assertTrue(any(l.startswith("WARN: ") and lfh_pc.LEAN_FSM_HEADING in l for l in lines))
        self.assertFalse(any(lfh_pc.LEAN_FSM_HEADING in l for l in lfh_pc.render(plain, "file x")))

    def test_the_pod_copy_renders_the_same_warning(self):
        spec = importlib.util.spec_from_file_location("lfh_pod_plan_check", lfh_REPO / "cloud" / "worker" / "plan_check.py")
        pod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pod)
        lines = pod.render(pod.check(lfh_STATEFUL + lfh_PLAN, "the widget builds"), "file x")
        self.assertTrue(any(l.startswith("WARN: ") and pod.LEAN_FSM_HEADING in l for l in lines))

    def test_the_pod_copy_cannot_drift_from_the_one_definition(self):
        import ast
        names = {"LEAN_FSM_HEADING", "LEAN_EXEMPTION_PREFIX", "STATEFUL_STRONG", "STATEFUL_WEAK", "lean_fsm_hint"}

        def block(path):
            out = {}
            for node in ast.parse(path.read_text(encoding="utf-8")).body:
                if isinstance(node, ast.FunctionDef) and node.name in names:
                    out[node.name] = ast.dump(node)
                elif isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) in names:
                    out[node.targets[0].id] = ast.dump(node)
            return out
        mine = block(lfh_REPO / "bin" / "plan_check.py")
        self.assertEqual(names, set(mine))
        self.assertEqual(mine, block(lfh_REPO / "cloud" / "worker" / "plan_check.py"))

    def test_docs_contain_the_constants(self):
        text = (lfh_REPO / "docs/plan-template.md").read_text(encoding="utf-8")
        self.assertIn(lfh_pc.LEAN_FSM_HEADING, text)
        self.assertIn(lfh_pc.LEAN_EXEMPTION_PREFIX, text)


if __name__ == "__main__":
    unittest.main()
