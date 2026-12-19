#!/usr/bin/env python3
import hashlib
import importlib.util
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "abl_bufswap.py"

spec = importlib.util.spec_from_file_location("abl_bufswap", SCRIPT)
abl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(abl)

EXPECTED_NONPKG_SHA = "e075f2f51cad23d0537186cfcd50f911ea954f9c2e32a437f45327f1b7899bbb"
EXPECTED_PKG_SHA = "1dd72227508ca33b74a35bac40a0b8cf6d27dd25abb1bd53817930d6da85c9c3"


class PayloadTests(unittest.TestCase):
    def test_committed_payload_hashes(self):
        self.assertEqual(
            hashlib.sha256((ROOT / "payloads" / "nonpkg_A.bin").read_bytes()).hexdigest(),
            EXPECTED_NONPKG_SHA,
        )
        self.assertEqual(
            hashlib.sha256((ROOT / "payloads" / "pkg_empty_recipe.bin").read_bytes()).hexdigest(),
            EXPECTED_PKG_SHA,
        )

    def test_build_is_deterministic_and_matches_committed(self):
        payloads = abl.build_payloads()
        abl.validate_payloads(payloads)
        self.assertEqual(hashlib.sha256(payloads["nonpkg_A.bin"]).hexdigest(), EXPECTED_NONPKG_SHA)
        self.assertEqual(hashlib.sha256(payloads["pkg_empty_recipe.bin"]).hexdigest(), EXPECTED_PKG_SHA)
        for name, data in payloads.items():
            self.assertEqual(data, (ROOT / "payloads" / name).read_bytes())

    def test_package_structure(self):
        entries, stop = abl.parse_like_a1fc0(abl.build_payloads()["pkg_empty_recipe.bin"])
        self.assertEqual([e["name"] for e in entries],
                         ["index.xml", "bootloader.pkg.xml", "empty.recipe.xml"])
        self.assertEqual([e["header_off"] for e in entries], [0x100, 0x1200, 0x2300])
        self.assertEqual([e["data_off"] for e in entries], [0x200, 0x1300, 0x2400])
        self.assertEqual([e["size"] for e in entries], [81, 85, 41])
        self.assertEqual(stop, 0x3400)
        for e in entries:
            self.assertTrue(e["data"].endswith(b"\n"))

    def test_xml_parser_emulation(self):
        payloads = abl.build_payloads()
        entries, _ = abl.parse_like_a1fc0(payloads["pkg_empty_recipe.bin"])
        index_nodes = abl.self_closing_xml_nodes(entries[0]["data"])
        pkg_nodes = abl.self_closing_xml_nodes(entries[1]["data"])
        recipe_nodes = abl.self_closing_xml_nodes(entries[2]["data"])
        self.assertEqual(index_nodes, [("package", {"filename": "bootloader.pkg.xml"})])
        self.assertEqual(pkg_nodes, [("recipe", {"filename": "empty.recipe.xml"})])
        self.assertEqual(recipe_nodes, [])

    def test_compatible_attribute_optional(self):
        payloads = abl.build_payloads(compatible="protocol:fastboot cpu.name:SM_DIVAR")
        abl.validate_payloads(payloads)
        entries, _ = abl.parse_like_a1fc0(payloads["pkg_empty_recipe.bin"])
        index_nodes = abl.self_closing_xml_nodes(entries[0]["data"])
        self.assertEqual(
            index_nodes[0][1].get("compatible"),
            "protocol:fastboot cpu.name:SM_DIVAR",
        )

    def test_build_singleimage_requires_trailing_newline(self):
        with self.assertRaises(ValueError):
            abl.build_singleimage([("x.xml", b"<x/>")])

    def test_nonpkg_must_not_be_package(self):
        payloads = abl.build_payloads(nonpkg_size=0x100)
        self.assertFalse(payloads["nonpkg_A.bin"].startswith(abl.MAGIC_TOP))
        with self.assertRaises(ValueError):
            abl.build_payloads(nonpkg_size=0x20)


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

    def test_cli_help(self):
        p = self.run_cli("--help")
        self.assertEqual(p.returncode, 0)
        for cmd in ("build", "check", "exploit", "unlock", "verify"):
            self.assertIn(cmd, p.stdout)

    def test_cli_build_matches_committed(self):
        with tempfile.TemporaryDirectory() as td:
            p = self.run_cli("build", "--outdir", td)
            self.assertEqual(p.returncode, 0, p.stdout)
            for name, expected in (("nonpkg_A.bin", EXPECTED_NONPKG_SHA),
                                   ("pkg_empty_recipe.bin", EXPECTED_PKG_SHA)):
                got = hashlib.sha256((pathlib.Path(td) / name).read_bytes()).hexdigest()
                self.assertEqual(got, expected)

    def test_cli_exploit_dry_run(self):
        p = self.run_cli("exploit", "--dry-run", "--payload-dir", "payloads")
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("nonpkg_A.bin", p.stdout)
        self.assertIn("pkg_empty_recipe.bin", p.stdout)

    def test_cli_unlock_requires_confirmation_flag(self):
        p = self.run_cli("unlock", "--dry-run")
        self.assertEqual(p.returncode, 2, p.stdout)
        self.assertIn("--confirm-data-wipe", p.stdout)
        p2 = self.run_cli("unlock", "--dry-run", "--confirm-data-wipe")
        self.assertEqual(p2.returncode, 0, p2.stdout)
        self.assertIn("UNLOCK THE BOOTLOADER", p2.stdout)


if __name__ == "__main__":
    unittest.main()
