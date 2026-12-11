"""The cloud switchboard token store: hashing, bearer parsing, constant-time lookup, no token in any text."""
import unittest

from fleetkit.switchboard import remote_auth as cba_ra

cba_TOKEN = "tok-secret-abc"
cba_OTHER = "tok-secret-xyz"


def cba_store():
    return cba_ra.TokenStore({"alice": cba_ra.hash_token(cba_TOKEN)})


def cba_hdr(value):
    return {"Authorization": value}


class CbaAuth(unittest.TestCase):
    def test_hash_is_stable_hex(self):
        self.assertEqual(cba_ra.hash_token("a"), cba_ra.hash_token("a"))
        self.assertRegex(cba_ra.hash_token("a"), r"^[0-9a-f]{64}$")
        self.assertNotEqual(cba_ra.hash_token("a"), cba_ra.hash_token("b"))

    def test_valid_token_returns_the_principal(self):
        self.assertEqual(cba_store().authenticate(cba_hdr("Bearer " + cba_TOKEN)), "alice")
        self.assertEqual(cba_store().authenticate({"authorization": "bearer " + cba_TOKEN}), "alice")

    def test_rejections(self):
        s = cba_store()
        for headers in ({}, None, cba_hdr("Basic " + cba_TOKEN), cba_hdr("Bearer " + cba_OTHER),
                        cba_hdr("Bearer "), cba_hdr("Bearer"), cba_hdr(cba_TOKEN), cba_hdr("Bearer x"),
                        cba_hdr("Bearer " + cba_TOKEN + "extra")):
            self.assertIsNone(s.authenticate(headers), headers)

    def test_extra_spaces_are_deterministic(self):
        s = cba_store()
        self.assertEqual(s.authenticate(cba_hdr("  Bearer   " + cba_TOKEN + "  ")), "alice")
        self.assertIsNone(s.authenticate(cba_hdr("Bearer " + cba_TOKEN[:4] + " " + cba_TOKEN[4:])))

    def test_from_env(self):
        a, b = cba_ra.hash_token("one"), cba_ra.hash_token("two")
        env = {cba_ra.ENV_NAME: " alice:%s, ,bob:%s," % (a, b.upper())}
        s = cba_ra.TokenStore.from_env(env)
        self.assertEqual(s.authenticate(cba_hdr("Bearer one")), "alice")
        self.assertEqual(s.authenticate(cba_hdr("Bearer two")), "bob")
        self.assertIsNone(cba_ra.TokenStore.from_env({}).authenticate(cba_hdr("Bearer one")))

    def test_malformed_pairs_are_rejected_without_the_text(self):
        for bad in ("alice", "alice:short", ":" + "a" * 64, "alice:" + "g" * 64):
            with self.assertRaises(ValueError) as ctx:
                cba_ra.TokenStore.from_env({cba_ra.ENV_NAME: bad})
            self.assertNotIn(bad, str(ctx.exception))

    def test_no_token_in_repr_or_str(self):
        s = cba_store()
        for text in (repr(s), str(s), repr(s.authenticate(cba_hdr("Bearer " + cba_TOKEN)))):
            self.assertNotIn(cba_TOKEN, text)
            self.assertNotIn(cba_ra.hash_token(cba_TOKEN), text)

    def test_a_repeated_name_is_rejected_by_name_without_a_digest(self):
        a, b = cba_ra.hash_token("one"), cba_ra.hash_token("two")
        with self.assertRaises(ValueError) as ctx:
            cba_ra.TokenStore.from_env({cba_ra.ENV_NAME: "alice:%s,alice:%s" % (a, b)})
        self.assertIn("alice", str(ctx.exception))
        self.assertNotIn(a, str(ctx.exception))

    def test_a_shared_digest_and_a_malformed_constructor_digest_are_rejected(self):
        d = cba_ra.hash_token("one")
        with self.assertRaises(ValueError) as ctx:
            cba_ra.TokenStore.from_env({cba_ra.ENV_NAME: "alice:%s,bob:%s" % (d, d)})
        self.assertIn("alice", str(ctx.exception))
        self.assertNotIn(d, str(ctx.exception))
        with self.assertRaises(ValueError) as ctx:
            cba_ra.TokenStore({"alice": "short"})
        self.assertNotIn("short", str(ctx.exception))
