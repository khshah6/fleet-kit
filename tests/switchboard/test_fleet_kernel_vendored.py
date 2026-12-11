import hashlib
import os
import re
import unittest

fkv_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
fkv_COMMIT = "44ad9ffc0a1b26035d8309656dec3ba08121134c"
fkv_MARK = "-- END THIRD-PARTY NOTICE\n"
fkv_SHAS = {
    "ScheduleScore": "1792c3fd08df384a19f3cdca1df3f13e5cf8fb99ab973850623d107c151b303e",
    "WaveProgressGate": "3e1c584fa4fd8e6ac030703852e85f3da5b2ffcc559387666045f072c0135f91",
    "FeatureDagPlan": "0c7df5478feed7049f0eb00a657a85902a8495733d2c98bc652fafbeb9208832",
}
fkv_LICENSE_SHA = "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4"


def fkv_path(*parts):
    return os.path.join(fkv_ROOT, *parts)


def fkv_read(path):
    with open(path, "rb") as fh:
        return fh.read()


def fkv_header(name, sha):
    return (
        "-- Third-party material: Apache License 2.0, see third_party/vbm-lung/LICENSE and third_party/vbm-lung/NOTICE.\n"
        "-- Source: spec/LungSpec/%s.lean of the lung project (https://github.com/witt3rd/lung) at commit %s.\n"
        "-- Changes: none (the original bytes follow the END marker unchanged; sha256 of the original: %s).\n"
        "-- END THIRD-PARTY NOTICE\n" % (name, fkv_COMMIT, sha)
    )


class fkv_TestFleetKernelVendored(unittest.TestCase):
    """The tables above are the single owner of the commit and the sha256 values.

    The file headers and NOTICE repeat them only because the Apache-2.0 notice duty
    requires it; these tests fail if any copy disagrees with the tables.
    """

    def fkv_each(self):
        for name, sha in fkv_SHAS.items():
            p = fkv_path("fsm", "FleetKernel", "Plan", name + ".lean")
            self.assertTrue(os.path.exists(p), "missing vendored file " + p)
            yield name, sha, fkv_read(p).decode("utf-8")

    def test_header_exact(self):
        for name, sha, text in self.fkv_each():
            self.assertTrue(text.startswith(fkv_header(name, sha)), name)

    def test_body_sha256(self):
        for name, sha, text in self.fkv_each():
            body = text[text.index(fkv_MARK) + len(fkv_MARK):]
            self.assertEqual(hashlib.sha256(body.encode("utf-8")).hexdigest(), sha, name)

    def test_single_end_marker(self):
        for name, sha, text in self.fkv_each():
            self.assertEqual(text.count(fkv_MARK), 1, name)

    def test_no_sorry_axiom_native_decide(self):
        for name, sha, text in self.fkv_each():
            for word in ("sorry", "axiom", "native_decide"):
                self.assertIsNone(re.search(r"\b%s\b" % word, text), name + " " + word)

    def test_no_pgmq_cloudflare(self):
        for name, sha, text in self.fkv_each():
            low = text.lower()
            self.assertNotIn("pgmq", low, name)
            self.assertNotIn("cloudflare", low, name)

    def test_namespace_kept(self):
        for name, sha, text in self.fkv_each():
            self.assertIn("namespace LungSpec.%s" % name, text)

    def test_license(self):
        data = fkv_read(fkv_path("third_party", "vbm-lung", "LICENSE"))
        self.assertEqual(hashlib.sha256(data).hexdigest(), fkv_LICENSE_SHA)
        self.assertTrue(data.decode("utf-8").lstrip().startswith("Apache License"))

    def test_notice(self):
        text = fkv_read(fkv_path("third_party", "vbm-lung", "NOTICE")).decode("utf-8")
        self.assertIn(fkv_COMMIT, text)
        self.assertIn("Apache License 2.0", text)
        for name in fkv_SHAS:
            self.assertIn("fsm/FleetKernel/Plan/%s.lean" % name, text)

    def test_not_wired_into_build(self):
        for rel in ("fsm/lakefile.toml", "fsm/FleetKernel.lean"):
            p = fkv_path(*rel.split("/"))
            self.assertTrue(os.path.exists(p), "missing build file " + rel)
            self.assertNotIn("FleetKernel.Plan", fkv_read(p).decode("utf-8"), rel)

    def test_toolchain_file_exists(self):
        self.assertTrue(os.path.exists(fkv_path("fsm", "lean-toolchain")))


if __name__ == "__main__":
    unittest.main()
