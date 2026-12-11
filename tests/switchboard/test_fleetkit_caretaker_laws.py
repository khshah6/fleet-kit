import json
import sys
import unittest
from pathlib import Path

fcl_ROOT = Path(__file__).resolve().parents[2]
if str(fcl_ROOT) not in sys.path:
    sys.path.insert(0, str(fcl_ROOT))
from fleetkit.swarm import caretaker_laws as fcl_L  # noqa: E402

fcl_R = "acme-org/widget-service"
fcl_BODY = "## Mission\nKeep widgets healthy.\n\n## OKRs\n1. Error rate below 1% [x]\n2. Docs current [ ]\n3. Needs a person [!]\n4. Plain\n"
fcl_BAD = (None, [], 5, "x", 1.5, {"a": 1})


def fcl_okr(*st):
    return {"objective": "o", "krs": [{"id": str(i), "text": "t", "done": s == "done", "status": s} for i, s in enumerate(st)]}


def fcl_epics(a1=("api",), a2=("ui",), p2="P0"):
    return [{"id": "e1", "repo": fcl_R, "priority": "P0", "areas": list(a1)},
            {"id": "e2", "repo": fcl_R, "priority": p2, "areas": list(a2)}]


def fcl_lane(eid="e1"):
    return {"role": "lane", "key": fcl_R + "#" + eid, "repo": fcl_R, "epic_id": eid, "charter": fcl_BODY}


def fcl_repo(**kw):
    r = {"role": "repo", "key": fcl_R, "repo": fcl_R, "charter": fcl_BODY}
    r.update(kw)
    return r


class fcl_TestFleetkitCaretakerLaws(unittest.TestCase):
    def test_charter_cases(self):
        cases = json.loads((fcl_ROOT / "tests/switchboard/fixtures/charter_cases.json").read_text())
        for c in cases:
            got = fcl_L.parse_okr_block(c["body"])
            if "## OKRs" in c["body"]:
                self.assertEqual([k["text"] for k in got["krs"]], c["expected"]["success"], c["name"])
                self.assertEqual(got["objective"], c["expected"]["purpose"])
            else:
                self.assertIsNone(got, c["name"])

    def test_parse_statuses(self):
        p = fcl_L.parse_okr_block(fcl_BODY)
        self.assertEqual([k["status"] for k in p["krs"]], ["done", "open", "blocked_human", "open"])

    def test_parse_keeps_done_boolean(self):
        p = fcl_L.parse_okr_block(fcl_BODY)
        self.assertEqual([k["done"] for k in p["krs"]], [True, False, False, False])

    def test_parse_text_and_id(self):
        k = fcl_L.parse_okr_block(fcl_BODY)["krs"][2]
        self.assertEqual((k["id"], k["text"]), ("3", "Needs a person"))

    def test_parse_bullets_and_objective_line(self):
        p = fcl_L.parse_okr_block("Objective: grow\n## OKRs\n- one\n- two [x]\n")
        self.assertEqual(p["objective"], "grow")
        self.assertEqual(p["krs"][0]["id"], "KR1")

    def test_parse_none_cases(self):
        self.assertIsNone(fcl_L.parse_okr_block("## OKRs\n- a\n"))
        self.assertIsNone(fcl_L.parse_okr_block("Objective: x\n"))

    def test_repo_keyed_ok(self):
        self.assertEqual(fcl_L.law_one_repo_caretaker(fcl_repo(), {"caretakers": []}), [])

    def test_second_live_repo_rejected(self):
        reg = {"caretakers": [{"role": "repo", "repo": fcl_R, "status": "live"}]}
        self.assertEqual(len(fcl_L.law_one_repo_caretaker(fcl_repo(), reg)), 1)

    def test_retired_repo_does_not_block(self):
        reg = {"caretakers": [{"role": "repo", "repo": fcl_R, "status": "retired"}]}
        self.assertEqual(fcl_L.law_one_repo_caretaker(fcl_repo(), reg), [])

    def test_other_repo_does_not_block(self):
        reg = [{"role": "repo", "repo": "acme-org/widget-api", "status": "live"}]
        self.assertEqual(fcl_L.law_one_repo_caretaker(fcl_repo(), reg), [])

    def test_epic_keyed_repo_role_rejected(self):
        got = fcl_L.law_one_repo_caretaker(fcl_repo(key="epic-1"), {})
        self.assertEqual(got[0]["law"], fcl_L.LAW_ONE_REPO)

    def test_key_mismatch_rejected(self):
        self.assertTrue(fcl_L.law_one_repo_caretaker(fcl_repo(key="acme-org/other"), {}))

    def test_lane_two_disjoint_p0_ok(self):
        self.assertEqual(fcl_L.law_lane_only_for_disjoint_p0(fcl_lane(), {"epics": fcl_epics()}), [])

    def test_lane_one_p0_rejected(self):
        self.assertTrue(fcl_L.law_lane_only_for_disjoint_p0(fcl_lane(), {"epics": fcl_epics()[:1]}))

    def test_lane_overlap_rejected(self):
        self.assertTrue(fcl_L.law_lane_only_for_disjoint_p0(fcl_lane(), {"epics": fcl_epics(("api", "ui"), ("ui",))}))

    def test_lane_p1_does_not_count(self):
        self.assertTrue(fcl_L.law_lane_only_for_disjoint_p0(fcl_lane(), {"epics": fcl_epics(p2="P1")}))

    def test_lane_epic_not_among_p0_rejected(self):
        self.assertTrue(fcl_L.law_lane_only_for_disjoint_p0(fcl_lane("e9"), {"epics": fcl_epics()}))

    def test_lane_already_served_rejected(self):
        reg = {"epics": fcl_epics(), "caretakers": [{"role": "lane", "repo": fcl_R, "epic_id": "e1", "status": "live"}]}
        self.assertTrue(fcl_L.law_lane_only_for_disjoint_p0(fcl_lane(), reg))

    def test_lane_retired_lane_does_not_block(self):
        reg = {"epics": fcl_epics(), "caretakers": [{"role": "lane", "repo": fcl_R, "epic_id": "e1", "status": "retired"}]}
        self.assertEqual(fcl_L.law_lane_only_for_disjoint_p0(fcl_lane(), reg), [])

    def test_repo_role_not_a_lane_violation(self):
        self.assertEqual(fcl_L.law_lane_only_for_disjoint_p0(fcl_repo(), {}), [])

    def test_chartered(self):
        self.assertEqual(fcl_L.law_no_unchartered_caretaker(fcl_repo()), [])
        self.assertTrue(fcl_L.law_no_unchartered_caretaker(fcl_repo(charter="nothing")))

    def test_lane_retire_all_done(self):
        c = {"role": "lane", "status": "live"}
        self.assertEqual(len(fcl_L.law_lane_auto_retires(c, fcl_okr("done", "done"))), 1)
        self.assertTrue(fcl_L.should_retire_lane(fcl_okr("done")))

    def test_lane_retire_not_when_open_or_blocked(self):
        c = {"role": "lane", "status": "live"}
        self.assertEqual(fcl_L.law_lane_auto_retires(c, fcl_okr("done", "open")), [])
        self.assertEqual(fcl_L.law_lane_auto_retires(c, fcl_okr("done", "blocked_human")), [])

    def test_lane_retire_never_when_empty(self):
        self.assertFalse(fcl_L.should_retire_lane(fcl_okr()))
        self.assertEqual(fcl_L.law_lane_auto_retires({"role": "lane"}, fcl_okr()), [])

    def test_lane_already_retired_ok(self):
        self.assertEqual(fcl_L.law_lane_auto_retires({"role": "lane", "status": "retired"}, fcl_okr("done")), [])

    def test_repo_caretaker_is_not_retired(self):
        self.assertEqual(fcl_L.law_lane_auto_retires({"role": "repo", "status": "live"}, fcl_okr("done")), [])

    def test_sleep_all_done_and_all_blocked_and_mixed(self):
        want = {"kind": "Sleep", "until": None, "timer_seconds": 0}
        for st in (("done", "done"), ("blocked_human", "blocked_human"), ("done", "blocked_human")):
            self.assertEqual(fcl_L.decide_repo_sleep(fcl_okr(*st)), want)

    def test_sleep_none_with_open_or_empty(self):
        self.assertIsNone(fcl_L.decide_repo_sleep(fcl_okr("done", "open")))
        self.assertIsNone(fcl_L.decide_repo_sleep(fcl_okr("blocked_human", "open")))
        self.assertIsNone(fcl_L.decide_repo_sleep(fcl_okr()))

    def test_sleep_accepts_okr_state(self):
        self.assertIsNotNone(fcl_L.decide_repo_sleep({"okr": fcl_okr("done")}))

    def test_check_all_clean_and_order(self):
        self.assertEqual(fcl_L.check_all(fcl_repo(), {}, None), [])
        got = fcl_L.check_all(fcl_repo(key="e", charter="x"), {}, None)
        self.assertEqual([v["law"] for v in got], [fcl_L.LAW_ONE_REPO, fcl_L.LAW_CHARTERED])

    def test_check_all_lane_retire(self):
        st = {"caretaker": {"role": "lane", "status": "live"}, "okr": fcl_okr("done")}
        got = fcl_L.check_all(fcl_lane(), {"epics": fcl_epics()}, st)
        self.assertEqual([v["law"] for v in got], [fcl_L.LAW_LANE_RETIRE])

    def test_old_law_removed(self):
        self.assertFalse(hasattr(fcl_L, "law_caretaker_is_per_epic"))

    def test_malformed_never_raises(self):
        for b in fcl_BAD:
            fcl_L.parse_okr_block(b)
            fcl_L.law_one_repo_caretaker(b, b)
            fcl_L.law_lane_only_for_disjoint_p0(b, b)
            fcl_L.law_no_unchartered_caretaker(b)
            fcl_L.law_lane_auto_retires(b, b)
            fcl_L.should_retire_lane(b)
            fcl_L.decide_repo_sleep(b)
            fcl_L.check_all(b, b, b)
        fcl_L.law_lane_only_for_disjoint_p0(fcl_lane(), {"epics": [1, {"priority": "P0", "areas": 3}], "caretakers": [None]})
        fcl_L.decide_repo_sleep({"krs": [1, None]})

    def test_malformed_values_reported(self):
        for b in [x for x in fcl_BAD if not isinstance(x, dict)]:
            for got in (fcl_L.law_one_repo_caretaker(b, {}), fcl_L.law_lane_only_for_disjoint_p0(b, {}),
                        fcl_L.law_no_unchartered_caretaker(b), fcl_L.law_lane_auto_retires(b, b)):
                self.assertEqual([v["reason"][:9] for v in got], ["malformed"])
            self.assertIsNone(fcl_L.parse_okr_block(b))
            self.assertFalse(fcl_L.should_retire_lane(b))

    def test_malformed_registry_entry_reported(self):
        got = fcl_L.law_one_repo_caretaker(fcl_repo(), {"caretakers": [fcl_R]})
        self.assertEqual(len(got), 1)
        self.assertTrue(fcl_L.law_one_repo_caretaker(fcl_repo(), {"caretakers": "x"}))
        self.assertTrue(fcl_L.law_lane_only_for_disjoint_p0(fcl_lane(), {"epics": ["e1"]}))

    def test_null_status_is_live(self):
        self.assertEqual(len(fcl_L.law_lane_auto_retires({"role": "lane", "status": None}, fcl_okr("done"))), 1)

    def test_deterministic(self):
        a = fcl_L.check_all(fcl_lane(), {"epics": fcl_epics()[:1]}, None)
        self.assertEqual(a, fcl_L.check_all(fcl_lane(), {"epics": fcl_epics()[:1]}, None))


if __name__ == "__main__":
    unittest.main()
