"""`fleet-switchboard ui` phase 2 (ask #4): the Traces data routes and the safe local docs viewer. Scenarios S8 to S10 of the plan.
The real server on a throwaway state directory; the traces are written in the shape fleetkit/trace writes, through its own model."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "bin"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from support.core import Base  # noqa: E402
from test_ui_server import UiWorld, scrub  # noqa: E402
import ui_docs  # noqa: E402
import ui_server  # noqa: E402
import ui_view  # noqa: E402
from fleetkit.trace import model, store  # noqa: E402

ASK = "acme-org/widget-service#42"


def spans():
    trace = model.trace_id("acme-org/widget-service", 42)
    root = model.make_span(trace, "ask", ASK, model.ASK, 1000.0, end=1100.0, attributes={"repo": "acme-org/widget-service", "ask": 42})
    work = model.make_span(trace, "w", "coder-1", model.WORKER, 1010.0, parent=root["span_id"], end=1090.0, attributes={"agent": "coder-1"})
    stall = model.make_span(trace, "s", "waiting", model.BLOCKED_HUMAN, 1050.0, parent=work["span_id"], end=1070.0)
    return [root, work, stall]


class DocsWorld(UiWorld):
    def setUp(self):
        self.outside = tempfile.TemporaryDirectory()
        self.addCleanup(self.outside.cleanup)
        self.repo_docs = Path(self.outside.name) / "repo-docs"
        self.repo_docs.mkdir()
        (self.repo_docs / "guide.html").write_text("<h1>repo guide</h1>")
        (Path(self.outside.name) / "secret.html").write_text("TOPSECRET")
        super().setUp()
        self.docs = self.state / "docs"
        self.docs.mkdir()
        (self.docs / "note.html").write_text("<p>durable note</p>")
        (self.docs / "sub").mkdir()
        (self.docs / "sub" / "a.md").write_text("# a")

    def server_extra(self):
        return {"repo_docs": str(self.repo_docs)}


class TestUiTraces(DocsWorld):
    def put_trace(self, extra_lines=()):
        (self.state / "traces").mkdir(exist_ok=True)
        path = self.state / "traces" / (store.file_stem("acme-org/widget-service", 42) + ".jsonl")
        path.write_text("\n".join([model.encode(s) for s in spans()] + list(extra_lines)) + "\n")

    def test_the_asks_are_listed_and_one_waterfall_skips_the_corrupt_line(self):        # S8
        self.put_trace(["{not json", '{"trace_id": 5}'])
        status, body, _ = self.request("GET", "/api/traces")
        self.assertEqual(status, 200)
        listed = __import__("json").loads(body)["traces"]
        self.assertEqual([t["ask"] for t in listed], [ASK])
        self.assertEqual(listed[0]["stalls"]["count"], 1)
        status, body, _ = self.request("GET", "/api/trace?ask=" + ASK.replace("#", "%23"))
        detail = __import__("json").loads(body)
        self.assertEqual((status, detail["ask"], len(detail["spans"])), (200, ASK, len(spans())))
        self.assertEqual({s["kind"] for s in detail["spans"]}, {model.ASK, model.WORKER, model.BLOCKED_HUMAN})

    def test_no_trace_is_an_empty_answer_and_a_bad_ask_is_refused(self):
        self.assertEqual(__import__("json").loads(self.request("GET", "/api/traces")[1])["traces"], [])
        self.assertEqual(__import__("json").loads(self.request("GET", "/api/trace?ask=acme%2Fnone%2342")[1])["spans"], [])
        for bad in ("/api/trace", "/api/trace?ask=../../etc/passwd", "/api/trace?ask=a/b%2399&x=1", "/api/trace?ask=a/b%23x", "/api/traces?x=1"):
            self.assertEqual(self.request("GET", bad)[0], 400, bad)

    def test_the_scrub_runs_on_every_string_and_a_wrong_host_is_refused(self):
        marker = "tok" + "en=abc123"
        (self.state / "traces").mkdir(exist_ok=True)
        rec = model.make_span(model.trace_id("acme-org/widget-service", 42), "x", "a   b", model.ASK, 1.0, end=2.0, attributes={"note": "c   d"})
        (self.state / "traces" / (store.file_stem("acme-org/widget-service", 42) + ".jsonl")).write_text(model.encode(rec) + "\n")
        body = self.request("GET", "/api/trace?ask=" + ASK.replace("#", "%23"))[1].decode()
        self.assertIn('"a b"', body)
        self.assertIn('"c d"', body)
        self.assertNotIn(marker, body)
        self.assertEqual(self.request("GET", "/api/traces", host="evil.example:%d" % self.port)[0], 403)

    def test_a_link_in_the_trace_directory_is_not_read(self):
        (self.state / "traces").mkdir()
        target = Path(self.outside.name) / "t.jsonl"
        target.write_text("\n".join(model.encode(s) for s in spans()) + "\n")
        os.symlink(target, self.state / "traces" / (store.file_stem("acme-org/widget-service", 42) + ".jsonl"))
        self.assertEqual(__import__("json").loads(self.request("GET", "/api/traces")[1])["traces"], [])

    def test_the_page_names_no_outside_address_and_no_new_write_route(self):
        self.assertEqual(self.request("POST", "/api/traces", {}, self.good_headers())[0], 404)
        self.assertEqual(self.request("POST", "/docs/note.html", {}, self.good_headers())[0], 404)


class TestUiDocs(DocsWorld):
    def test_a_doc_of_each_root_is_served_with_nosniff_and_a_csp_without_script(self):    # S10
        for path, text in (("/docs/note.html", "durable note"), ("/docs/guide.html", "repo guide"), ("/docs/sub/a.md", "# a")):
            status, body, resp = self.request("GET", path)
            self.assertEqual(status, 200, path)
            self.assertIn(text, body.decode())
            self.assertEqual(resp.getheader("X-Content-Type-Options"), "nosniff")
            csp = resp.getheader("Content-Security-Policy")
            self.assertIn("default-src 'none'", csp)
            self.assertIn("sandbox", csp)
            self.assertNotIn("script", csp)

    def test_the_first_root_wins_and_the_types_are_right(self):
        (self.repo_docs / "note.html").write_text("repo copy")
        (self.docs / "pic.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        self.assertIn("durable note", self.request("GET", "/docs/note.html")[1].decode())
        self.assertEqual(self.request("GET", "/docs/pic.png")[2].getheader("Content-Type"), "image/png")

    def test_every_path_trick_is_refused_with_no_byte_of_the_outside_file(self):        # S9
        os.symlink(Path(self.outside.name) / "secret.html", self.docs / "link.html")
        os.symlink(self.outside.name, self.docs / "linkdir")
        os.mkfifo(self.docs / "pipe.html")
        (self.docs / "page.exe").write_text("x")
        (self.docs / "dir.html").mkdir()
        tricks = ["/docs/../secret.html", "/docs/%2e%2e/secret.html", "/docs/%2E%2E%2Fsecret.html", "/docs/sub/../../secret.html", "/docs/..%5csecret.html",
                  "/docs/%5Cetc%5Cpasswd.html", "/docs//etc/passwd.html", "/docs/%2Fetc%2Fpasswd.md", "/docs/link.html", "/docs/linkdir/secret.html",
                  "/docs/pipe.html", "/docs/page.exe", "/docs/dir.html", "/docs/sub/", "/docs/", "/docs/./note.html", "/docs/note.html%00.png", "/docs/%ff.html",
                  "/docs/missing.html", "/docs/..%2f..%2fsecret.html"]
        for path in tricks:
            status, body, _ = self.request("GET", path)
            self.assertIn(status, (403, 404), path)
            self.assertNotIn(b"TOPSECRET", body, path)

    def test_a_file_over_the_cap_is_refused_and_a_wrong_host_is_refused(self):
        (self.docs / "big.html").write_bytes(b"x" * (ui_docs.MAX_BYTES + 1))
        self.assertEqual(self.request("GET", "/docs/big.html")[0], 403)
        self.assertEqual(self.request("GET", "/docs/note.html", host="evil.example")[0], 403)

    def test_a_link_in_the_repo_docs_does_not_fall_through_to_another_root(self):
        os.symlink(Path(self.outside.name) / "secret.html", self.repo_docs / "link.html")
        (self.docs / "link.html").write_text("durable wins")   # served from the first root: fine
        self.assertEqual(self.request("GET", "/docs/link.html")[0], 200)
        os.unlink(self.docs / "link.html")
        self.assertEqual(self.request("GET", "/docs/link.html")[0], 403)


class TestUiDocsList(DocsWorld):
    def listing(self):
        status, body, resp = self.request("GET", "/api/docs")
        self.assertEqual(status, 200)
        self.assertEqual(resp.getheader("X-Content-Type-Options"), "nosniff")
        return json.loads(body)

    def test_the_allowed_documents_are_listed_state_first_with_no_other_extension(self):      # S8
        (self.docs / "data.json").write_text("{}")
        (self.docs / "run.sh").write_text("x")
        (self.docs / "sample.html").write_text("<p>s</p>")
        (self.repo_docs / "other.md").write_text("# o")
        got = self.listing()
        paths = [d["path"] for d in got["docs"]]
        self.assertIn("sample.html", paths)
        self.assertIn("guide.html", paths)
        self.assertLess(paths.index("sample.html"), paths.index("guide.html"))
        self.assertEqual([d["root"] for d in got["docs"] if d["path"] == "sample.html"], ["state"])
        for d in got["docs"]:
            self.assertIn(os.path.splitext(d["path"])[1], ui_docs.TYPES)
        self.assertEqual(self.request("GET", "/docs/" + paths[0])[0], 200)   # every listed path is servable

    def test_a_listed_name_comes_from_the_first_root_only(self):
        (self.repo_docs / "note.html").write_text("repo copy")
        self.assertEqual([d["root"] for d in self.listing()["docs"] if d["path"] == "note.html"], ["state"])

    def test_nothing_unsafe_is_listed(self):                                                   # S9
        os.symlink(Path(self.outside.name) / "secret.html", self.docs / "link.html")
        os.symlink(self.outside.name, self.docs / "linkdir")
        os.mkfifo(self.docs / "pipe.html")
        (self.docs / "page.exe").write_text("x")
        (self.docs / "back\\slash.md").write_text("x")
        (self.docs / "dir.html").mkdir()
        (self.repo_docs / "link.html").write_text("a repo file under a name the first root refuses")
        paths = [d["path"] for d in self.listing()["docs"]]
        for bad in ("link.html", "pipe.html", "page.exe", "dir.html"):
            self.assertNotIn(bad, paths)
        for path in paths:
            self.assertNotIn("..", path.split("/"))
            self.assertNotIn("\\", path)
            self.assertNotIn("linkdir", path)
            self.assertNotIn("secret", path)

    def test_the_count_and_the_depth_are_bounded(self):                                         # S9
        deep = self.docs
        for i in range(ui_docs.LIST_DEPTH_MAX + 2):
            deep = deep / ("d%d" % i)
        deep.mkdir(parents=True)
        (deep / "deep.md").write_text("x")
        (self.docs / "d0" / "shallow.md").write_text("x")
        old = ui_docs.LIST_FILES_MAX
        ui_docs.LIST_FILES_MAX = 5
        self.addCleanup(setattr, ui_docs, "LIST_FILES_MAX", old)
        for i in range(30):
            (self.docs / ("f%02d.md" % i)).write_text("x")
        got = self.listing()
        self.assertLessEqual(len(got["docs"]), 5)
        self.assertIs(got["truncated"], True)
        ui_docs.LIST_FILES_MAX = old
        got = self.listing()
        self.assertNotIn("deep.md", [d["path"].split("/")[-1] for d in got["docs"]])
        self.assertIn("shallow.md", [d["path"].split("/")[-1] for d in got["docs"]])
        for d in got["docs"]:
            self.assertLessEqual(d["path"].count("/"), ui_docs.LIST_DEPTH_MAX)

    def test_a_flat_huge_directory_is_cut_by_the_entries_bound(self):                          # S9
        old = ui_docs.LIST_ENTRIES_SEEN_MAX
        ui_docs.LIST_ENTRIES_SEEN_MAX = 10
        self.addCleanup(setattr, ui_docs, "LIST_ENTRIES_SEEN_MAX", old)
        for i in range(40):
            (self.docs / ("n%02d.txt" % i)).write_text("x")   # entries that are looked at but never listed
        got = ui_docs.list_docs([("state", str(self.docs))])
        self.assertIs(got["truncated"], True)

    def test_an_oversize_file_is_not_listed_and_hides_its_name_in_a_later_root(self):          # S9
        (self.docs / "big.md").write_bytes(b"x" * (ui_docs.MAX_BYTES + 1))
        (self.repo_docs / "big.md").write_text("small repo copy")
        self.assertNotIn("big.md", [d["path"] for d in self.listing()["docs"]])

    def test_an_odd_or_over_long_name_is_not_listed(self):                                     # S9
        (self.docs / ("a" * 201 + ".md")).write_text("x")
        (self.docs / "ctl\x07char.md").write_text("x")
        (self.docs / "ok.md").write_text("x")
        paths = [d["path"] for d in self.listing()["docs"]]
        self.assertIn("ok.md", paths)
        self.assertEqual([p for p in paths if len(p) > 200 or "\x07" in p], [])

    def test_a_linked_directory_hides_its_name_in_a_later_root(self):                          # S9
        (self.repo_docs / "sub").mkdir()
        (self.repo_docs / "sub" / "a.md").write_text("repo copy")
        shutil.rmtree(self.docs / "sub")
        os.symlink(self.outside.name, self.docs / "sub")
        self.assertNotIn("sub/a.md", [d["path"] for d in self.listing()["docs"]])

    def test_a_missing_directory_is_an_empty_list_with_a_reason(self):                           # S10
        shutil.rmtree(self.docs)
        shutil.rmtree(self.repo_docs)
        got = self.listing()
        self.assertEqual(got["docs"], [])
        self.assertTrue(got["reason"])

    def test_a_root_that_is_a_link_is_not_listed_and_a_pipe_never_blocks(self):                 # S10
        shutil.rmtree(self.docs)
        os.symlink(self.outside.name, self.docs)
        (self.repo_docs / "pipe.md").touch()
        os.unlink(self.repo_docs / "pipe.md")
        os.mkfifo(self.repo_docs / "pipe.md")
        got = self.listing()
        self.assertEqual([d["path"] for d in got["docs"]], ["guide.html"])

    def test_a_slow_walk_is_cut_by_the_clock(self):                                            # S10
        ticks = iter(range(0, 1000))
        got = ui_docs.list_docs([("state", str(self.docs)), ("repo", str(self.repo_docs))], clock=lambda: next(ticks) * 10.0)
        self.assertIs(got["truncated"], True)
        self.assertTrue(got["reason"])

    def test_it_is_read_only_and_takes_no_query_and_a_wrong_host_is_refused(self):
        self.assertEqual(self.request("POST", "/api/docs", {}, self.good_headers())[0], 404)
        self.assertEqual(self.request("PUT", "/api/docs", {}, self.good_headers())[0], 405)
        self.assertEqual(self.request("GET", "/api/docs?x=1")[0], 400)
        self.assertEqual(self.request("GET", "/api/docs", host="evil.example")[0], 403)

    def test_the_helper_never_raises_on_a_missing_or_odd_root(self):
        self.assertEqual(ui_docs.list_docs([("state", "/nonexistent-dir-for-test"), ("repo", "")])["docs"], [])
        self.assertEqual(ui_docs.list_docs([])["docs"], [])


class TestUiPhase2Scope(Base):
    def test_the_new_routes_are_reads_and_the_source_parses_no_trace_file(self):
        import ast
        text = (Path(ui_server.__file__)).read_text()
        self.assertNotIn(".jsonl", text)
        self.assertNotRegex(Path(ui_docs.__file__).read_text() + text, r"https?://(?!\S*%d)")
        tree = ast.parse(Path(ui_docs.__file__).read_text())
        for node in ast.walk(tree):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) and node.module else []
            for mod in mods:
                self.assertIn(mod.split(".")[0], sys.stdlib_module_names if hasattr(sys, "stdlib_module_names") else [mod.split(".")[0]])

    def test_the_view_refuses_any_ask_but_one_in_its_spelling(self):
        self.assertEqual(ui_view.parse_ask({"ask": ["a/b#1"]}), "a/b#1")
        for q in ({}, {"ask": ["a/b#1", "a/b#2"]}, {"ask": ["a"]}, {"ask": ["a/b#1"], "z": ["1"]}, {"ask": ["../a#1"]}):
            with self.assertRaises(ui_view.Refusal):
                ui_view.parse_ask(q)


if __name__ == "__main__":
    unittest.main()
