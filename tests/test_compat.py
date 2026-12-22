#!/usr/bin/env python3
import argparse
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("abl_bufswap", ROOT / "abl_bufswap.py")
abl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(abl)


class GateTests(unittest.TestCase):
    def args(self, **kw):
        ns = argparse.Namespace(force=False, allow_untested_build=False)
        for k, v in kw.items():
            setattr(ns, k, v)
        return ns

    def vals(self, product, state, mbm):
        return {
            "product": product, "securestate": state,
            "version-bootloader": mbm, "current-slot": "b",
            "iswarrantyvoid": "yes",
        }

    def test_wrong_device_blocked(self):
        vals = self.vals("devon", "oem_locked",
                         "MBM-3.0-fogona-8a6797a117f-240930-U1TFS34.100-35-4-1-21139")
        rc, verdict = abl.check_device_gate(vals, self.args(), abl.Logger(None))
        self.assertEqual(rc, 1)
        self.assertEqual(verdict, "wrong_device")

    def test_unknown_bootloader_blocked(self):
        vals = self.vals("fogona", "oem_locked", "MBM-3.0-fogona-deadbeef-270101-XYZ")
        rc, verdict = abl.check_device_gate(vals, self.args(), abl.Logger(None))
        self.assertEqual(rc, 1)
        self.assertEqual(verdict, "unknown_bootloader")

    def test_checked_untested_requires_flag(self):
        vals = self.vals("fogona", "oem_locked",
                         "MBM-3.0-fogona-c4cd6cf87739-260924-U1TFS34.100-35-14-1-23-b60dc8")
        rc, verdict = abl.check_device_gate(vals, self.args(), abl.Logger(None))
        self.assertEqual(rc, 2)
        self.assertEqual(verdict, "checked_untested")
        rc2, verdict2 = abl.check_device_gate(
            vals, self.args(allow_untested_build=True), abl.Logger(None))
        self.assertIsNone(rc2)
        self.assertEqual(verdict2, "checked_untested")

    def test_tested_build_allowed(self):
        vals = self.vals("fogona", "oem_locked",
                         "MBM-3.0-fogona-8a6797a117f-240930-U1TFS34.100-35-4-1-21139")
        rc, verdict = abl.check_device_gate(vals, self.args(), abl.Logger(None))
        self.assertIsNone(rc)
        self.assertEqual(verdict, "tested")

    def test_already_unlocked_stops_cleanly(self):
        vals = self.vals("fogona", "flashing_unlocked",
                         "MBM-3.0-fogona-8a6797a117f-240930-U1TFS34.100-35-4-1-21139")
        rc, verdict = abl.check_device_gate(vals, self.args(), abl.Logger(None))
        self.assertEqual(rc, 0)
        self.assertEqual(verdict, "unlocked")


if __name__ == "__main__":
    unittest.main()
