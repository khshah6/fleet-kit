"""fleetkit.core.mailbox_ns: pure per-user mailbox namespace helpers."""
import importlib.util
import sys
import unittest
from pathlib import Path

mbxns_REPO = Path(__file__).resolve().parents[2]
mbxns_spec = importlib.util.spec_from_file_location("mbxns_mod", mbxns_REPO / "fleetkit" / "core" / "mailbox_ns.py")
mbxns_m = importlib.util.module_from_spec(mbxns_spec)
sys.modules["mbxns_mod"] = mbxns_m
mbxns_spec.loader.exec_module(mbxns_m)
mbxns_E = mbxns_m.NamespaceError


def mbxns_boom():
    raise AssertionError("whoami must not be called")


class TestMailboxNamespace(unittest.TestCase):
    def test_normalize_lowercases_and_strips(self):
        self.assertEqual(mbxns_m.normalize("  Alice "), "alice")

    def test_normalize_allows_punctuation(self):
        self.assertEqual(mbxns_m.normalize("a_b.c-d"), "a_b.c-d")

    def test_normalize_digit_first(self):
        self.assertEqual(mbxns_m.normalize("1bob"), "1bob")

    def test_normalize_max_length(self):
        self.assertEqual(mbxns_m.normalize("a" * 32), "a" * 32)

    def test_normalize_too_long(self):
        with self.assertRaises(mbxns_E):
            mbxns_m.normalize("a" * 33)

    def test_normalize_empty(self):
        for v in ("", "   "):
            with self.assertRaises(mbxns_E):
                mbxns_m.normalize(v)

    def test_normalize_colon(self):
        with self.assertRaises(mbxns_E):
            mbxns_m.normalize("al:ice")

    def test_normalize_bad_first_char(self):
        for v in ("-a", ".a", "_a"):
            with self.assertRaises(mbxns_E):
                mbxns_m.normalize(v)

    def test_normalize_space_and_slash(self):
        for v in ("a b", "a/b"):
            with self.assertRaises(mbxns_E):
                mbxns_m.normalize(v)

    def test_normalize_non_string(self):
        with self.assertRaises(mbxns_E):
            mbxns_m.normalize(None)

    def test_error_is_value_error(self):
        self.assertTrue(issubclass(mbxns_E, ValueError))

    def test_current_env_wins(self):
        self.assertEqual(mbxns_m.current({"CW_USER_NAMESPACE": "Alice"}, mbxns_boom), "alice")

    def test_current_empty_env_is_unset(self):
        self.assertEqual(mbxns_m.current({"CW_USER_NAMESPACE": "  "}, lambda: "Bob"), "bob")

    def test_current_missing_env_uses_whoami(self):
        self.assertEqual(mbxns_m.current({}, lambda: "bob"), "bob")

    def test_current_default_getpass(self):
        orig = mbxns_m.getpass.getuser
        mbxns_m.getpass.getuser = lambda: "Alice"
        try:
            self.assertEqual(mbxns_m.current({}), "alice")
        finally:
            mbxns_m.getpass.getuser = orig

    def test_current_invalid_env_raises_no_fallback(self):
        with self.assertRaises(mbxns_E):
            mbxns_m.current({"CW_USER_NAMESPACE": "a:b"}, lambda: "bob")

    def test_current_invalid_whoami_raises(self):
        with self.assertRaises(mbxns_E):
            mbxns_m.current({}, lambda: "bad user")

    def test_scope_basic(self):
        self.assertEqual(mbxns_m.scope("cos", "Alice"), "alice:cos")

    def test_scope_agent(self):
        self.assertEqual(mbxns_m.scope("widget-api", "bob"), "bob:widget-api")

    def test_scope_already_scoped_unchanged(self):
        self.assertEqual(mbxns_m.scope("bob:cos", "alice"), "bob:cos")

    def test_scope_already_scoped_prefix_normalised(self):
        self.assertEqual(mbxns_m.scope(" Bob :cos", "alice"), "bob:cos")

    def test_scope_bad_prefix_raises(self):
        with self.assertRaises(mbxns_E):
            mbxns_m.scope("B@d:cos", "alice")

    def test_scope_empty_name_raises(self):
        for v in ("", "  ", "alice:"):
            with self.assertRaises(mbxns_E):
                mbxns_m.scope(v, "alice")

    def test_scope_bad_ns_raises(self):
        with self.assertRaises(mbxns_E):
            mbxns_m.scope("cos", "")

    def test_split_scoped(self):
        self.assertEqual(mbxns_m.split("alice:cos"), ("alice", "cos"))

    def test_split_legacy(self):
        self.assertEqual(mbxns_m.split("cos"), (None, "cos"))

    def test_split_round_trip(self):
        ns, name = mbxns_m.split(mbxns_m.scope("cos", "alice"))
        self.assertEqual((ns, name), ("alice", "cos"))

    def test_belongs_own(self):
        self.assertTrue(mbxns_m.belongs("alice:cos", "Alice"))

    def test_alice_and_bob_cos_do_not_cross(self):
        self.assertFalse(mbxns_m.belongs("alice:cos", "bob"))
        self.assertFalse(mbxns_m.belongs("bob:cos", "alice"))

    def test_legacy_belongs_to_nobody(self):
        self.assertFalse(mbxns_m.belongs("cos", "alice"))

    def test_same_namespace(self):
        self.assertTrue(mbxns_m.same_namespace("alice:cos", "Alice:agent"))
        self.assertFalse(mbxns_m.same_namespace("alice:cos", "bob:cos"))

    def test_same_namespace_legacy_never(self):
        self.assertFalse(mbxns_m.same_namespace("cos", "cos"))
        self.assertFalse(mbxns_m.same_namespace("cos", "alice:cos"))
