"""Static checks for the CompletedLedger Lean JSON adapter (Lean is not compiled in this sandbox)."""
import json
import re
import unittest
from pathlib import Path

fka_completedledger_ROOT = Path(__file__).resolve().parents[2]
fka_completedledger_ADAPTER = "fsm/FleetKernel/Json/CompletedLedger.lean"
fka_completedledger_VEC = "fsm/FleetCommandFsm/vectors/CompletedLedger.json"


def fka_completedledger_read(p):
    return (fka_completedledger_ROOT / p).read_text()


def fka_completedledger_vectors():
    return json.loads(fka_completedledger_read(fka_completedledger_VEC))["vectors"]


fka_completedledger_REPOS = frozenset(["acme/web-app", "acme/api-core", "acme/data-pipe"])


def fka_completedledger_dec_nat(x):
    if isinstance(x, bool) or not isinstance(x, int) or x < 0:
        raise ValueError("not a nat")
    return x


def fka_completedledger_dec_entry(e):
    if set(e) != {"at", "id", "repo"}:
        raise ValueError("entry keys")
    if e["repo"] not in fka_completedledger_REPOS:
        raise ValueError("repo")
    return (fka_completedledger_dec_nat(e["id"]), e["repo"], fka_completedledger_dec_nat(e["at"]))


def fka_completedledger_dec_state(s):
    if set(s) != {"ledger", "live"}:
        raise ValueError("state keys")
    return ([fka_completedledger_dec_entry(e) for e in s["ledger"]],
            [fka_completedledger_dec_nat(i) for i in s["live"]])


def fka_completedledger_enc_state(st):
    return {"ledger": [{"at": t, "id": i, "repo": r} for (i, r, t) in st[0]], "live": list(st[1])}


def fka_completedledger_dec_action(a):
    shapes = {"land": {"kind", "id", "repo", "at"}, "start": {"kind", "id"}, "cancel": {"kind", "id"},
              "cancelAll": {"kind"}, "strip": {"kind", "now", "window"}}
    k = a["kind"]
    if k not in shapes or set(a) != shapes[k]:
        raise ValueError("action shape")
    for f, v in a.items():
        if f == "repo":
            fka_completedledger_dec_entry({"at": 0, "id": 0, "repo": v})
        elif f != "kind":
            fka_completedledger_dec_nat(v)
    return a


class fka_completedledger_TestFleetKernelAdapterCompletedLedger(unittest.TestCase):
    def setUp(self):
        self.src = fka_completedledger_read(fka_completedledger_ADAPTER)

    def test_declares_entry_points(self):
        for n in ("def machine", "def decodeState", "def decodeAction", "def encodeState", "def encodeEffect"):
            self.assertIn(n, self.src)

    def test_module_name_matches_machine(self):
        self.assertIn("namespace FleetKernel.Json.CompletedLedger", self.src)
        self.assertIn("import FleetCommandFsm.CompletedLedger", self.src)
        self.assertIn('name := "CompletedLedger"', self.src)
        self.assertTrue((fka_completedledger_ROOT / "fsm/FleetCommandFsm/CompletedLedger.lean").exists())

    def test_every_vector_kind_and_key_is_mentioned(self):
        """Smoke check only: each vector word appears as a string literal in the adapter source."""
        kinds, keys = set(), set()
        for v in fka_completedledger_vectors():
            kinds.add(v["action"]["kind"])
            keys.update(v["action"])
            for e in v["expected"]["effects"]:
                kinds.add(e["kind"])
                keys.update(e)
            for st in (v["initial"], v["expected"]["state"]):
                keys.update(st)
                for en in st["ledger"]:
                    keys.update(en)
        self.assertTrue(kinds and keys)
        for w in kinds | keys:
            self.assertIn('"%s"' % w, self.src, w)

    def test_every_enum_string_is_mentioned(self):
        repos = set()
        for v in fka_completedledger_vectors():
            for en in v["initial"]["ledger"] + v["expected"]["state"]["ledger"]:
                repos.add(en["repo"])
            if "repo" in v["action"]:
                repos.add(v["action"]["repo"])
        self.assertTrue(repos)
        self.assertTrue(repos <= fka_completedledger_REPOS)
        for r in fka_completedledger_REPOS:
            self.assertIn('"%s"' % r, self.src)

    def test_no_sorry_unsafe_or_uncommented_partial(self):
        self.assertIsNone(re.search(r"\bsorry\b|\bunsafe\b", self.src))
        lines = self.src.splitlines()
        for i, ln in enumerate(lines):
            if "partial def" in ln:
                self.assertTrue(i > 0 and ("--" in lines[i - 1]))

    def test_imports_only_machine_and_core_json(self):
        imps = re.findall(r"^import (\S+)", self.src, re.M)
        self.assertEqual(sorted(imps), sorted(["Lean.Data.Json", "FleetCommandFsm.CompletedLedger",
                                               "FleetKernel.Machine"]))

    def test_shadow_decoder_round_trips_vectors(self):
        """Vector-shape self-consistency only (a Python oracle); it does not prove the Lean adapter."""
        vs = fka_completedledger_vectors()
        self.assertTrue(vs)
        for v in vs:
            fka_completedledger_dec_state(v["initial"])
            fka_completedledger_dec_action(v["action"])
            st = v["expected"]["state"]
            self.assertEqual(fka_completedledger_enc_state(fka_completedledger_dec_state(st)), st)

    def test_repo_mapping_pairs_agree(self):
        dec = dict(re.findall(r'"(acme/[a-z-]+)" then \.ok \.(\w+)', self.src))
        enc = {c: r for c, r in re.findall(r'\| \.(\w+) => "(acme/[a-z-]+)"', self.src)}
        self.assertEqual(set(dec), fka_completedledger_REPOS)
        for r, c in dec.items():
            self.assertEqual(enc[c], r)
            self.assertEqual(c.lower(), re.sub(r"[^a-z]", "", r.split("/")[1]))

    def test_registered(self):
        self.assertIn("CompletedLedger", fka_completedledger_read("fsm/FleetKernel/Registry.lean"))
