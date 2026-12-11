"""fleet_hud_view: the Caretaker/worker split, many rows, empty and junk input, idle Caretakers, and the `hud` command (--json, --write)."""
import contextlib
import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("fleet_hud_view", REPO / "tools" / "fleet_hud_view.py")
fv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fv)

NOW = 1_800_000_000
CONTRACT = {"generated_at", "caretakers", "tiles", "velocity", "need_you", "idle_caretakers", "sessions_source", "fetch_error", "swarm"}
LIVE = [{"name": "ct-widget", "state": "running", "repo": "acme-org/widget-service", "mode": "orchestrator", "updated_at": NOW - 5},
        {"name": "w1", "state": "running", "repo": "acme-org/widget-service", "rounds": 2},
        {"name": "w2", "state": "needs_you", "repo": "acme-org/widget-service", "rounds": 1}]


class TestFleetHudView(unittest.TestCase):
    def test_limit_is_the_floor_status_constant(self):
        self.assertIs(fv.LIMIT, fv._sibling("floor_status", "../bin").FETCH_LIMIT)
        self.assertEqual(fv.LIMIT, 200)

    def test_caretakers_and_workers_are_split(self):
        v = fv.build_view(LIVE, {}, NOW)
        self.assertEqual([c["name"] for c in v["caretakers"]], ["ct-widget"])
        self.assertEqual({t["id"] for t in v["tiles"]}, {"w1", "w2"})
        self.assertEqual(v["need_you"], 1)
        self.assertEqual(v["caretakers"][0]["key"]["shape"], "solid")
        self.assertEqual(set(v), CONTRACT)
        json.dumps(v)

    def test_caretaker_entry_carries_the_issue(self):
        ct = {"name": "ct-widget", "repo": "acme/api", "state": "running", "issue": 2}
        self.assertEqual(fv.build_view([ct], {}, NOW)["caretakers"][0]["issue"], 2)
        for bad in (None, "2", True):
            self.assertIsNone(fv.build_view([dict(ct, issue=bad)], {}, NOW)["caretakers"][0]["issue"])
        self.assertIsNone(fv.build_view([{"name": "ct-w", "state": "running"}], {}, NOW)["caretakers"][0]["issue"])

    def test_controller_rows_read_too(self):
        rows = [{"session_id": "ct-1", "repo": "acme/api", "mode": "orchestrator", "state": "running"},
                {"session_id": "ses_example1", "repo": "acme/api", "mode": "author", "state": "running", "round_num": 3}]
        v = fv.build_view(rows, {}, NOW)
        self.assertEqual(len(v["caretakers"]), 1)
        self.assertEqual(v["tiles"][0]["status"], "revising")

    def test_150_rows(self):
        rows = [{"session_id": "ses_example%03d" % i, "repo": "acme/api", "state": "running", "mode": "author"} for i in range(150)]
        v = fv.build_view(rows, {}, NOW)
        self.assertEqual(len(v["tiles"]), 150)
        self.assertEqual(v["velocity"]["capacity_active"], 150)

    def test_empty_and_junk_never_raise(self):
        for rows in ([], None, "x", 7, [None, 3, "s", [], {}, {"state": {"a": 1}, "round_num": "x", "updated_at": object()}]):
            for now in (NOW, None, "junk"):
                v = fv.build_view(rows, None, now, health=7, budget=object())
                self.assertEqual(set(v), CONTRACT)

    def test_junk_is_skipped_by_the_real_path_not_by_the_catch_all(self):
        rows = [None, 3, "s", {"state": {"a": 1}, "round_num": "x", "updated_at": object()}, LIVE[1]]
        v = fv._build(rows, None, NOW, None, None)   # the unguarded builder: it must not raise
        self.assertIn("w1", {t["id"] for t in v["tiles"]})
        self.assertEqual(fv.build_view(rows, None, NOW)["tiles"], v["tiles"])
        self.assertIsNone(fv.build_view([], {}, None)["generated_at"])

    def test_idle_caretakers(self):
        ct = {"name": "ct-widget", "state": "running", "repo": "acme/api", "mode": "orchestrator", "updated_at": NOW - 7200}
        self.assertEqual(fv.build_view([ct], {}, NOW)["idle_caretakers"], ["ct-widget"])
        busy = {"name": "w1", "state": "running", "repo": "acme/api", "mode": "author"}
        self.assertEqual(fv.build_view([ct, busy], {}, NOW)["idle_caretakers"], [])

    def _fl(self, name, n):
        return {"name": name, "session": "ct-%s-p%s" % (name, n), "mode": "orchestrator", "repo": "acme-org/" + name, "state": "idle", "round_num": 1}

    def _ctl(self, name, n, **kw):
        return dict({"session_id": "ct-%s-p%s" % (name, n), "state": "running", "round_num": 4, "updated_at": NOW - 3}, **kw)

    def test_listed_twice_is_one_with_friendly_name_and_controller_state(self):
        v = fv.build_view([self._fl("widget-api", "3ok"), self._ctl("widget-api", "3ok")], {}, NOW)
        self.assertEqual([(c["name"], c["state"], c["rounds"]) for c in v["caretakers"]], [("widget-api", "running", 4)])

    def test_four_listed_twice_are_four(self):
        names = ["a-api", "b-api", "c-api", "d-api"]
        rows = [self._fl(n, "x1") for n in names] + [self._ctl(n, "x1") for n in names]
        self.assertEqual(sorted(c["name"] for c in fv.build_view(rows, {}, NOW)["caretakers"]), names)

    def test_controller_only_gets_the_derived_name(self):
        v = fv.build_view([self._ctl("widget-api", "3ok")], {}, NOW)
        self.assertEqual([c["name"] for c in v["caretakers"]], ["widget-api"])

    def test_derived_name_merges_with_a_friendly_row_of_another_session(self):
        fl = dict(self._fl("widget-api", "1"), session="ct-other")
        v = fv.build_view([fl, self._ctl("widget-api", "3ok")], {}, NOW)
        self.assertEqual([c["name"] for c in v["caretakers"]], ["widget-api"])

    def test_worker_with_similar_id_is_not_merged(self):
        rows = [self._fl("widget-api", "3ok"), {"session_id": "widget-api-p3ok", "state": "running", "repo": "acme-org/widget-service"}]
        v = fv.build_view(rows, {}, NOW)
        self.assertEqual(len(v["caretakers"]), 1)
        self.assertEqual(len(v["tiles"]), 1)

    def test_junk_rows_never_raise(self):
        v = fv._build([None, 3, "x", {}, {"session": None, "mode": "orchestrator"}, {"session_id": "ct-"}], {}, NOW, None, None)
        self.assertIsInstance(v["caretakers"], list)

    def test_a_name_that_only_looks_like_a_suffix_is_kept(self):
        for sid in ("ct-widget-pool", "ct-api-proxy"):
            v = fv.build_view([{"session_id": sid, "state": "running"}], {}, NOW)
            self.assertEqual([c["name"] for c in v["caretakers"]], [sid[3:]])

    def test_merge_then_build_gives_one_caretaker(self):
        rows = fv.merge([self._fl("widget-api", "3ok")], [self._ctl("widget-api", "3ok")])
        self.assertEqual([c["name"] for c in fv.build_view(rows, {}, NOW)["caretakers"]], ["widget-api"])

    def test_controller_row_with_another_name_joins_by_session_id(self):
        fl = self._fl("widget-api", "3ok")
        v = fv.build_view([self._ctl("other", "9z", session_id="ct-widget-api-p3ok"), fl], {}, NOW)
        self.assertEqual([(c["name"], c["state"]) for c in v["caretakers"]], [("widget-api", "running")])



def _get(rows=None, exc=None):
    def get(path):
        assert path == "/v1/floor/sessions?limit=200", path
        if exc:
            raise exc
        return {"sessions": rows}
    return get


class TestFleetHudLiveData(unittest.TestCase):
    def state(self, d, live):
        Path(d, "floor-live.json").write_text(json.dumps({"sessions": [dict(r, busy=True) for r in live]}))

    def view(self, live, get):
        with tempfile.TemporaryDirectory() as d:
            self.state(d, live)
            rows, source, error = fv.collect(d, get)
            return fv.build_view(rows, {}, NOW, source=source, error=error), source, error

    def test_merge_dedupes_by_id_and_floor_live_wins_names(self):
        live = [{"name": "s1", "agent": "a-live", "state": "running", "repo": "acme/api"}]
        ctl = [{"session_id": "s1", "name": "other", "agent": "a-ctl", "state": "landed", "round_num": 2, "landed_sha": "abc", "updated_at": NOW - 60, "repo": "acme/api"}]
        rows = fv.merge(live, ctl)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["name"], rows[0]["agent"], rows[0]["state"], rows[0]["round_num"]), ("s1", "a-live", "landed", 2))

    def test_60_sessions_60_tiles_with_the_right_borders(self):
        ct = {"name": "ct-widget", "state": "running", "repo": "acme/api", "mode": "orchestrator", "updated_at": NOW - 5}
        ctl = [{"session_id": "s%02d" % i, "state": "running", "round_num": 1, "repo": "acme/api" if i % 2 else "acme/other",
                "branch": "ct-widget/x" if i % 2 == 0 else None} for i in range(60)]
        ctl.append({"session_id": "lone", "state": "queued", "repo": "acme/none"})
        view, source, error = self.view([ct], _get(ctl))
        self.assertEqual((len(view["tiles"]), source, error), (61, fv.BOTH, None))
        accent = fv._tiles.accent_for("ct-widget")
        by_id = {t["id"]: t for t in view["tiles"]}
        self.assertTrue(all(by_id["s%02d" % i]["border"] == accent for i in range(60)))
        self.assertEqual(by_id["lone"]["border"], fv._tiles.MUTED)

    def test_landings_count_and_sparkline(self):
        ctl = [{"session_id": "a", "state": "landed", "landed_sha": "x", "updated_at": NOW - 100, "round_num": 3},
               {"session_id": "b", "state": "landed", "landed_sha": "y", "updated_at": NOW - 7200, "round_num": 1},
               {"session_id": "c", "state": "landed", "landed_sha": "z", "updated_at": NOW - 200000, "round_num": 1}]
        vel = self.view([], _get(ctl))[0]["velocity"]
        self.assertEqual((vel["landings_24h"], vel["sparkline"][23], len(vel["sparkline"])), (2, 1, 24))
        self.assertEqual(vel["repair_rate"], 1 / 3)

    def test_failed_session_is_a_stuck_tile(self):
        view = self.view([], _get([{"session_id": "f", "state": "failed", "repo": "r"}]))[0]
        self.assertEqual(view["tiles"][0]["status"], "stuck")

    def test_fetch_failure_is_named_and_live_rows_render(self):
        err = RuntimeError("boom https://sw.example/v1/x?token=SECRET Authorization=Bearer-ZZZ {\"body\": \"LEAKED\"}")
        err_out = io.StringIO()
        with contextlib.redirect_stderr(err_out):
            view, source, error = self.view(LIVE, _get(exc=err))
        self.assertEqual(source, "floor-live")
        self.assertEqual(view["sessions_source"], "floor-live")
        self.assertLessEqual(len(view["fetch_error"]), 120)
        self.assertNotIn("SECRET", view["fetch_error"])
        self.assertNotIn("http", view["fetch_error"])
        for leak in ("ZZZ", "LEAKED", "Authorization"):
            self.assertNotIn(leak, view["fetch_error"])
        self.assertIn("hud: floor sessions not fetched (", err_out.getvalue())
        self.assertIn("showing floor-live only", err_out.getvalue())
        self.assertEqual(len(view["tiles"]), 2)

    def test_success_names_the_merged_source(self):
        view = self.view(LIVE, _get([]))[0]
        self.assertEqual((view["sessions_source"], view["fetch_error"]), ("floor-controller+floor-live", None))

    def test_run_write_carries_the_fields(self):
        with tempfile.TemporaryDirectory() as d:
            self.state(d, LIVE)
            with contextlib.redirect_stderr(io.StringIO()):
                fv.run(d, NOW, False, True, lambda path, text: Path(path).write_text(text), _get(exc=OSError("down")))
            written = json.loads(Path(d, "hud.json").read_text())
        self.assertEqual((written["sessions_source"], "down" in written["fetch_error"]), ("floor-live", True))

    def test_caretaker_key_shapes_and_colour(self):
        accent = fv._tiles.accent_for("ct-widget")
        ct = {"name": "ct-widget", "state": "running", "repo": "acme/api", "mode": "orchestrator", "updated_at": NOW - 5}

        def key(*sessions):
            return fv.build_view([ct] + [dict(s, repo="acme/api") for s in sessions], {}, NOW)["caretakers"][0]["key"]
        self.assertEqual((key({"name": "w", "state": "running"})["shape"], key({"name": "q", "state": "queued"})["shape"]), ("solid", "solid"))
        self.assertTrue(key({"name": "w", "state": "running"})["pulse"])
        quiet = key({"name": "d", "state": "landed", "landed_sha": "x"})
        self.assertEqual((quiet["shape"], quiet["border"]), ("hollow", accent))
        stuck = key({"name": "w", "state": "running"}, {"name": "f", "state": "failed"})
        self.assertEqual((stuck["shape"], stuck["ring_colour"]), ("ring", fv._tiles.CRIMSON))
        for k in (key({"name": "w", "state": "running"}), quiet, stuck):
            self.assertEqual(k["colour"], accent)

    def test_an_aged_caretaker_follows_its_work_not_its_clock(self):
        ct = {"name": "ct-widget", "state": "running", "repo": "acme/api", "mode": "orchestrator", "updated_at": NOW - 40000}

        def shape(*sessions):
            return fv.build_view([ct] + [dict(s, repo="acme/api") for s in sessions], {}, NOW)["caretakers"][0]["key"]["shape"]
        self.assertEqual(shape({"name": "w", "state": "running"}), "solid")
        self.assertEqual(shape({"name": "d", "state": "landed", "landed_sha": "x"}), "hollow")
        self.assertEqual(shape(), "hollow")

    def test_junk_rows_never_raise(self):
        junk = [None, 5, "x", {"session_id": 7, "state": 3, "repo": []}, {}]
        view = self.view([{"name": None}], _get(junk))[0]
        self.assertIsInstance(view["tiles"], list)


class TestFleetHudViewCli(unittest.TestCase):
    def run_cli(self, home, *args):
        return subprocess.run([sys.executable, str(REPO / "bin" / "fleet-switchboard"), "hud"] + list(args),
                              capture_output=True, text=True, timeout=120, env={"PATH": "/usr/bin:/bin", "HOME": home})

    def state(self, home):
        d = Path(home) / ".local" / "state" / "fleet-switchboard"
        d.mkdir(parents=True)
        (d / "floor-live.json").write_text(json.dumps({"sessions": LIVE}))
        return d

    def test_json_has_the_contract_keys(self):
        with tempfile.TemporaryDirectory() as home:
            self.state(home)
            out = self.run_cli(home, "--json")
            self.assertEqual(out.returncode, 0, out.stderr)
            data = json.loads(out.stdout)
            self.assertEqual(set(data), CONTRACT)
            for tile in data["tiles"]:
                self.assertIsInstance(tile["attempt"], int)
                self.assertIsInstance(tile["prior_attempts"], list)

    def test_write_is_private_and_silent(self):
        with tempfile.TemporaryDirectory() as home:
            d = self.state(home)
            out = self.run_cli(home, "--write")
            self.assertEqual((out.returncode, out.stdout), (0, ""), out.stderr)
            self.assertEqual(stat.S_IMODE(os.stat(d / "hud.json").st_mode), 0o600)
            self.assertEqual(set(json.loads((d / "hud.json").read_text())), CONTRACT)
            self.assertEqual([p.name for p in d.iterdir() if p.name.startswith(".hud")], [])

    def test_an_unwritable_state_directory_exits_1_with_one_line(self):
        with tempfile.TemporaryDirectory() as home:
            d = self.state(home)
            (d / "hud.json").mkdir()   # a directory where the file goes: the atomic replace fails
            out = self.run_cli(home, "--write")
            self.assertEqual((out.returncode, out.stdout), (1, ""))
            self.assertIn("hud:", out.stderr)

    def test_plain_prints_the_preview(self):
        with tempfile.TemporaryDirectory() as home:
            out = self.run_cli(home)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("VELOCITY", out.stdout)
            self.assertIn("tiles: 0", out.stdout)


class TestSwarmKey(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def swarm(self, n=2):
        return {"project": "widget-api", "fetched_at": NOW - 30, "seats": [{"id": "seat-1", "role": "scout", "task": None}],
                "board": [{"kind": "obs", "text": "x" * 200, "author": "seat-1"} for _ in range(n)],
                "counts": {"obs": n, "ruled_out": 0, "claim": 0, "done": 0}}

    def view(self):
        swarm = fv.load_swarm(self.d)
        return fv.swarm_view(swarm, NOW, fv._cost(self.d) if swarm else None)

    def test_none_without_a_file(self):
        self.assertIsNone(self.view())

    def test_populated_from_a_file(self):
        (self.d / "swarm.json").write_text(json.dumps(self.swarm()))
        v = self.view()
        self.assertEqual((v["project"], v["age_s"], v["seats"][0]["id"]), ("widget-api", 30, "seat-1"))
        self.assertEqual(len(v["board"][0]["text"]), 80)
        self.assertIsNone(v["cost"])

    def test_board_is_capped_at_eight(self):
        (self.d / "swarm.json").write_text(json.dumps(self.swarm(20)))
        self.assertEqual(len(self.view()["board"]), 8)

    def test_cost_from_a_description(self):
        (self.d / "swarm.json").write_text(json.dumps(self.swarm()))
        desc = {"seats": [{"id": "s1", "name": "seat-1", "nano_aiu": 1, "cost": 1, "execution_cost": 3, "coordination_cost": 1,
                           "cached_tokens": 50, "prompt_tokens": 100}], "tasks": []}
        (self.d / "swarm-description.json").write_text(json.dumps(desc))
        cost = self.view()["cost"]
        self.assertEqual(set(cost), set(fv.COST_KEYS))
        self.assertEqual((cost["coordination_share"], cost["cache_hit_ratio"]), (0.25, 0.5))

    def test_corrupt_or_wrong_typed_file_is_no_swarm(self):
        for text in ("{not json", "[]", '{"project": 3, "seats": [], "board": [], "counts": {}}'):
            (self.d / "swarm.json").write_text(text)
            self.assertIsNone(self.view())

    def test_junk_entries_never_raise(self):
        s = self.swarm()
        s["seats"] = [None, 3, {"id": None}, {"id": "seat-2", "role": 5}]
        s["board"] = [None, "x", {"kind": None, "text": None}, {"text": 7}]
        s["counts"] = {"obs": "a"}
        (self.d / "swarm.json").write_text(json.dumps(s))
        v = self.view()
        self.assertEqual([x["id"] for x in v["seats"]], ["seat-2"])
        self.assertEqual(v["counts"]["obs"], 0)


if __name__ == "__main__":
    unittest.main()
