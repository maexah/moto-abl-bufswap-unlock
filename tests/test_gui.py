#!/usr/bin/env python3
import importlib.util
import pathlib
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
GUI_SCRIPT = ROOT / "abl_bufswap_gui.py"

spec = importlib.util.spec_from_file_location("abl_bufswap_gui", GUI_SCRIPT)
gui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gui)


class CheckTests(unittest.TestCase):
    def test_phase_a_requires_failure(self):
        self.assertTrue(gui.phase_a_ok(1, "Writing 'debug_token' FAILED (remote: '')"))
        self.assertFalse(gui.phase_a_ok(0, "Writing 'debug_token' OKAY"))
        self.assertFalse(gui.phase_a_ok(1, "fastboot: error"))

    def test_phase_b_requires_okay(self):
        self.assertTrue(gui.phase_b_ok(0, "Writing 'debug_token' OKAY"))
        self.assertFalse(gui.phase_b_ok(1, "FAILED (remote: '')"))
        self.assertFalse(gui.phase_b_ok(0, "some output without the word"))

    def test_unlock_ok(self):
        self.assertTrue(gui.unlock_ok(0, "(bootloader) Bootloader is unlocked!\nOKAY"))
        self.assertFalse(gui.unlock_ok(1, "FAILED"))

    def test_device_verdict(self):
        tested = "MBM-3.0-fogona-8a6797a117f-240930-U1TFS34.100-35-4-1-21139"
        checked = "MBM-3.0-fogona-c4cd6cf87739-260924-U1TFS34.100-35-14-1-23-b60dc8"
        checked_a13 = "MBM-3.0-fogona-b6b9a351004-240725-T3TFS33.66-56-3-2d71a0"
        unknown = "MBM-3.0-fogona-111111111111-270101-U1TFS34.100-35-99-00000"
        self.assertEqual(gui.device_verdict("oem_locked", tested, "fogona"), "tested")
        self.assertEqual(gui.device_verdict("oem_locked", checked, "fogona"), "checked_untested")
        self.assertEqual(gui.device_verdict("oem_locked", checked_a13, "fogona"), "checked_untested")
        self.assertEqual(gui.device_verdict("oem_locked", unknown, "fogona"), "unknown_bootloader")
        self.assertEqual(gui.device_verdict("flashing_unlocked", tested, "fogona"), "unlocked")
        self.assertEqual(gui.device_verdict("green", tested, "fogona"), "bad_state")
        # Different Motorola codename is always blocked, even if the MBM looks right.
        self.assertEqual(gui.device_verdict("oem_locked", tested, "devon"), "wrong_device")
        self.assertEqual(gui.device_verdict("flashing_unlocked", tested, "devon"), "wrong_device")
        self.assertEqual(gui.device_verdict("oem_locked", None, None), "wrong_device")
        self.assertEqual(gui.device_verdict("oem_locked", checked, None), "wrong_device")

    def test_allowlist_covers_all_checked_builds(self):
        self.assertEqual(len(gui.ALLOWED_MBM), 21)
        tested = [m for m, (_b, _a, t) in gui.ALLOWED_MBM.items() if t]
        self.assertEqual(len(tested), 1)
        self.assertIn("U1TFS34.100-35-4-1-21139", tested[0])
        android_versions = {a for _b, a, _t in gui.ALLOWED_MBM.values()}
        self.assertEqual(android_versions, {"13", "14"})


class SimBackendTests(unittest.TestCase):
    def test_sim_never_calls_subprocess(self):
        with mock.patch.object(gui.subprocess, "run", side_effect=AssertionError("subprocess called")):
            b = gui.SimBackend("tested")
            self.assertEqual(b.scan_devices(), ["SIM0001"])
            b.serial = "SIM0001"
            self.assertEqual(b.getvar("securestate"), "oem_locked")
            self.assertIn("35-4-1", b.getvar("version-bootloader"))
            paths = b.prepare_payloads()
            rc_a, out_a = b.flash("debug_token", paths["nonpkg_A.bin"])
            self.assertTrue(gui.phase_a_ok(rc_a, out_a))
            rc_b, out_b = b.flash("debug_token", paths["pkg_empty_recipe.bin"])
            self.assertTrue(gui.phase_b_ok(rc_b, out_b))
            self.assertIn("empty.recipe.xml", out_b)
            rc_u, out_u = b.oem_unlock()
            self.assertTrue(gui.unlock_ok(rc_u, out_u))
            self.assertEqual(b.getvar("securestate"), "flashing_unlocked")
            self.assertEqual(b.getvar("current-slot"), "b")

    def test_sim_untested_reports_new_mbm(self):
        b = gui.SimBackend("untested")
        b.serial = "SIM0002"
        product = b.getvar("product")
        mbm = b.getvar("version-bootloader")
        self.assertEqual(product, "fogona")
        self.assertIn("c4cd6cf87739", mbm)
        self.assertIn("35-14-1-23", mbm)
        self.assertEqual(gui.device_verdict("oem_locked", mbm, product), "checked_untested")

    def test_sim_wrong_device_and_unknown_build(self):
        b = gui.SimBackend("wrong_device")
        b.serial = "SIM0006"
        self.assertEqual(gui.device_verdict("oem_locked",
                                            b.getvar("version-bootloader"),
                                            b.getvar("product")), "wrong_device")
        b2 = gui.SimBackend("unknown_build")
        b2.serial = "SIM0007"
        self.assertEqual(gui.device_verdict("oem_locked",
                                            b2.getvar("version-bootloader"),
                                            b2.getvar("product")), "unknown_bootloader")
        b3 = gui.SimBackend("android13_checked")
        b3.serial = "SIM0008"
        self.assertEqual(gui.device_verdict("oem_locked",
                                            b3.getvar("version-bootloader"),
                                            b3.getvar("product")), "checked_untested")

    def test_sim_phase_a_ok_scenario_trips_safety_stop(self):
        b = gui.SimBackend("phase_a_ok")
        paths = b.prepare_payloads()
        rc, out = b.flash("debug_token", paths["nonpkg_A.bin"])
        self.assertFalse(gui.phase_a_ok(rc, out))

    def test_sim_phase_b_fail_scenario_trips_safety_stop(self):
        b = gui.SimBackend("phase_b_fail")
        paths = b.prepare_payloads()
        rc_a, out_a = b.flash("debug_token", paths["nonpkg_A.bin"])
        self.assertTrue(gui.phase_a_ok(rc_a, out_a))
        rc_b, out_b = b.flash("debug_token", paths["pkg_empty_recipe.bin"])
        self.assertFalse(gui.phase_b_ok(rc_b, out_b))


@unittest.skipUnless(gui.tk is not None, "tkinter not available")
class GuiSmokeTests(unittest.TestCase):
    def test_demo_app_builds_without_touching_device(self):
        try:
            root = gui.tk.Tk()
        except Exception as exc:  # no display in CI
            self.skipTest(f"Tk display unavailable: {exc}")
        with tempfile.TemporaryDirectory() as tmp:
            try:
                with mock.patch.object(gui.subprocess, "run",
                                       side_effect=AssertionError("subprocess called")):
                    app = gui.UnlockApp(root, demo=True, scenario="tested",
                                        log_dir=pathlib.Path(tmp))
                    root.update()
                    self.assertTrue(app.demo)
                    self.assertEqual(app.step, 0)
                    self.assertFalse(app.continue_warn_btn["state"] == "normal")
                    app._on_close()
            finally:
                try:
                    root.destroy()
                except Exception:
                    pass


if __name__ == "__main__":
    unittest.main()
