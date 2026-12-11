"""Static checks for the four kernel service methods (Lean is not compiled in this sandbox)."""
import json
import re
import unittest
from pathlib import Path

fkm_ROOT = Path(__file__).resolve().parents[2]


def fkm_read(p):
    return (fkm_ROOT / p).read_text()


def fkm_struct_fields(path, name):
    m = re.search(r"structure %s where\n(.*?)\n  deriving" % name, fkm_read(path), re.S)
    assert m, name
    return set(re.findall(r"^  ([a-zA-Z]+) :", m.group(1), re.M))


def fkm_blocks():
    return [json.loads(b) for b in re.findall(r"```json\n(.*?)```", fkm_read("docs/plans/fleet-kernel-methods.md"), re.S)]


def fkm_decoder_keys(fn):
    """Field names decoded between `def <fn>` and the next top-level def."""
    src = fkm_read("fsm/FleetKernel/Services.lean")
    m = re.search(r"def %s\b.*?(?=\n(?:def|\/-!|end) )" % fn, src, re.S)
    assert m, fn
    return set(re.findall(r"(?:str|nat|bool|strList|arr)?[Ff]ield \w+ \"(\w+)\"", m.group(0)))


FKM_PLAN = "fsm/FleetKernel/Plan/FeatureDagPlan.lean"


class fkm_TestMethods(unittest.TestCase):
    def setUp(self):
        self.svc = fkm_read("fsm/FleetKernel/Services.lean")
        self.rpc = fkm_read("fsm/FleetKernel/Rpc.lean")
        self.doc = fkm_read("docs/plans/fleet-kernel-methods.md")

    def test_dispatches_four_new_names(self):
        for n in ("wake_decision", "plan_wave", "schedule_next", "check_disjointness"):
            self.assertIn('method == "%s"' % n, self.rpc)

    def test_still_dispatches_old_methods_and_codes(self):
        for n in ("kernel.hello", "kernel.step", "kernel.replay", "kernel.shutdown"):
            self.assertIn('method == "%s"' % n, self.rpc)
        for c in ("-32700", "-32600", "-32601", "-32602"):
            self.assertIn(c, self.rpc)

    def test_rpc_imports_services(self):
        self.assertIn("import FleetKernel.Services", self.rpc)

    def test_calls_spec_functions(self):
        for f in ("findOverlappingParallel", "checkParallelDisjoint", "waveReady", "validateFeatureDagPlan",
                  "checkAcyclic", "decideNextWaveProgress", "effectivePriority", "itemLt",
                  "FleetKernel.Json.InitiativeFsm.machine.step"):
            self.assertIn(f, self.svc)

    def test_no_own_sort(self):
        self.assertNotIn("qsort", self.svc)
        self.assertNotIn("mergeSort", self.svc)
        self.assertNotIn("insertionSort", self.svc)

    def test_no_unsafe_or_sorry(self):
        self.assertIsNone(re.search(r"\b(sorry|unsafe|partial|admit|axiom)\b", self.svc.split("namespace")[1]))

    def test_imports_limited(self):
        imps = re.findall(r"^import (\S+)", self.svc, re.M)
        self.assertNotIn("FleetKernel.Registry", imps)
        plans = [i for i in imps if i.startswith("FleetKernel.Plan.")]
        self.assertEqual(set(plans), {"FleetKernel.Plan.FeatureDagPlan", "FleetKernel.Plan.WaveProgressGate",
                                      "FleetKernel.Plan.ScheduleScore"})
        self.assertIn("FleetKernel.Json.InitiativeFsm", imps)

    def test_small(self):
        self.assertLess(len(self.svc.splitlines()), 250)

    def test_planitem_fields_exist(self):
        real = fkm_struct_fields(FKM_PLAN, "PlanItem")
        self.assertEqual(fkm_decoder_keys("decodePlanItem"), real)

    def test_deliverable_fields_exist(self):
        real = fkm_struct_fields(FKM_PLAN, "Deliverable")
        got = fkm_decoder_keys("decodeDeliverable")
        self.assertEqual(got | {"externallyBlocked"}, real)

    def test_progress_fields_exist(self):
        real = fkm_struct_fields("fsm/FleetKernel/Plan/WaveProgressGate.lean", "WaveProgress")
        self.assertEqual(fkm_decoder_keys("decodeProgress"), real)

    def test_scheditem_fields_exist(self):
        real = fkm_struct_fields("fsm/FleetKernel/Plan/ScheduleScore.lean", "SchedItem")
        self.assertEqual(fkm_decoder_keys("decodeSchedItem"), real)

    def test_doc_blocks_are_json(self):
        self.assertEqual(len(fkm_blocks()), 4)

    def test_doc_keys_match_decoders(self):
        b = fkm_blocks()
        item = fkm_decoder_keys("decodePlanItem")
        self.assertEqual(set(b[0]["items"][0]), item)
        self.assertEqual(set(b[1]["items"][0]), item)
        self.assertEqual(set(b[1]["history"][0]), fkm_decoder_keys("decodeProgress"))
        self.assertEqual(set(b[2]["items"][0]), fkm_decoder_keys("decodeSchedItem"))
        self.assertEqual(set(b[3]), {"state", "event"})
        self.assertIn("landed", fkm_decoder_keys("planWave"))
        self.assertIn("items", fkm_decoder_keys("decodePlanItems"))
        self.assertIn("items", fkm_decoder_keys("scheduleNext"))
        self.assertEqual(set(b[1]) - {"items"}, {"landed", "review_after", "history"})
        self.assertEqual(set(b[3]), {"state", "event"})
        self.assertEqual(fkm_decoder_keys("wakeDecision"), {"state", "event"})
        self.assertEqual(set(b[2]) - {"items"}, {"open_in_initiative"})
        self.assertEqual(fkm_decoder_keys("decodeOpenCounts"), {"open_in_initiative"})
        self.assertTrue({"landed", "history", "review_after"} <= fkm_decoder_keys("planWave"))

    def test_doc_says_not_verified(self):
        self.assertIn("NOT verified", self.doc)
        self.assertLess(len(self.doc.splitlines()), 100)
        self.assertIn("-32602", self.doc)

    def test_registered_in_one_line_each(self):
        sw = fkm_read("bin/test-switchboard")
        self.assertIn("fkm_TestMethods", sw)


if __name__ == "__main__":
    unittest.main()
