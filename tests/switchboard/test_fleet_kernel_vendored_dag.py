"""The vendored FeatureDagPlan spec is verbatim (sha256) and inert (no lakefile or root import)."""
import hashlib
import re
import unittest
from pathlib import Path

fkd_ROOT = Path(__file__).resolve().parents[2]
fkd_PATH = fkd_ROOT / "fsm" / "FleetKernel" / "Plan" / "FeatureDagPlan.lean"
fkd_MARK = "-- END THIRD-PARTY NOTICE\n"
fkd_SHA = "0c7df5478feed7049f0eb00a657a85902a8495733d2c98bc652fafbeb9208832"
fkd_HEADER = [
    "-- Third-party material: Apache License 2.0, see third_party/vbm-lung/LICENSE and third_party/vbm-lung/NOTICE.",
    "-- Source: spec/LungSpec/FeatureDagPlan.lean of the lung project (https://github.com/witt3rd/lung) at commit 44ad9ffc0a1b26035d8309656dec3ba08121134c.",
    "-- Changes: none (the original bytes follow the END marker unchanged; sha256 of the original: " + fkd_SHA + ").",
    "-- END THIRD-PARTY NOTICE",
]


def fkd_raw():
    return fkd_PATH.read_bytes()


def fkd_body():
    raw = fkd_raw()
    return raw[raw.index(fkd_MARK.encode()) + len(fkd_MARK):]


class fkd_TestFleetKernelVendoredDag(unittest.TestCase):
    def test_file_exists(self):
        self.assertTrue(fkd_PATH.is_file())

    def test_header_is_exact(self):
        self.assertEqual(fkd_HEADER, fkd_raw().decode("utf-8").split("\n")[:4])

    def test_body_hash_and_size(self):
        self.assertEqual(fkd_SHA, hashlib.sha256(fkd_body()).hexdigest())
        self.assertEqual(50229, len(fkd_body()))

    def test_no_unsound_escape_hatches(self):
        text = fkd_body().decode("utf-8")
        for word in ("sorry", "axiom", "native_decide"):
            self.assertIsNone(re.search(r"\b" + word + r"\b", text), word)

    def test_no_queue_or_cloud_coupling(self):
        text = fkd_raw().decode("utf-8").lower()
        self.assertNotIn("pgmq", text)
        self.assertNotIn("cloudflare", text)

    def test_declares_the_names_the_adapter_calls(self):
        text = fkd_body().decode("utf-8")
        for decl in ("theorem disjointFiles_sound", "theorem waveReady_disjoint",
                     "theorem checkAcyclic_sound", "def checkParallelDisjoint",
                     "def waveReady", "def validateFeatureDagPlan"):
            self.assertIn(decl, text)

    def test_not_wired_into_any_lakefile_or_root_import(self):
        for p in (fkd_ROOT / "fsm").rglob("*"):
            if p.is_file() and (p.name.startswith("lakefile") or p.name == "FleetKernel.lean"):
                self.assertNotIn("FeatureDagPlan", p.read_text(encoding="utf-8"), str(p))


if __name__ == "__main__":
    unittest.main()
