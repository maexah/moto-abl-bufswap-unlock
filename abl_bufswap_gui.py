#!/usr/bin/env python3
"""Guided GUI front-end for the fogona ABL CmdFlash bootloader unlock.

This wraps the same payloads and fastboot commands as abl_bufswap.py in a
step-by-step window with explicit confirmations. The CLI remains the
reference implementation.

Test build / simulation mode (never calls fastboot or touches a phone):
    python3 abl_bufswap_gui.py --demo

LIVE mode (talks to the connected fastboot device):
    python3 abl_bufswap_gui.py
"""
from __future__ import annotations

import argparse
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

try:
    import tkinter as tk
    import tkinter.font as tkfont
except Exception:  # pragma: no cover - allows backend/unit tests without Tk
    tk = None
    tkfont = None

import abl_bufswap as abl
from abl_compat import ACCEPTED_PRODUCTS, ALLOWED_MBM, TESTED_BUILD, device_verdict

EXPECTED_NONPKG_SHA = "e075f2f51cad23d0537186cfcd50f911ea954f9c2e32a437f45327f1b7899bbb"
EXPECTED_PKG_SHA = "1dd72227508ca33b74a35bac40a0b8cf6d27dd25abb1bd53817930d6da85c9c3"

# ---------------------------------------------------------------------------
# Pure checks (shared by GUI and tests)
# ---------------------------------------------------------------------------

def phase_a_ok(rc: int, out: str) -> bool:
    """Phase A must fail: non-package blob + FAILED in fastboot output."""
    return rc != 0 and "FAILED" in out.upper()


def phase_b_ok(rc: int, out: str) -> bool:
    """Phase B must return OKAY from the empty-recipe package."""
    return rc == 0 and "OKAY" in out.upper()


def unlock_ok(rc: int, out: str) -> bool:
    up = out.upper()
    return rc == 0 and ("OKAY" in up or "BOOTLOADER IS UNLOCKED" in up)


# ---------------------------------------------------------------------------
# Backends
# ---------------------------------------------------------------------------

class RunLog:
    """Append-only local log file for a GUI session."""

    def __init__(self, log_dir: Path, mode: str):
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = log_dir / f"gui-{stamp}.log"
        n = 1
        while path.exists():
            path = log_dir / f"gui-{stamp}-{n}.log"
            n += 1
        self.path = path
        self._fh = open(path, "x", encoding="utf-8")
        self._fh.write(f"# fogona unlock GUI - {mode} - {datetime.now(timezone.utc).isoformat()}\n")

    def write(self, text: str) -> None:
        self._fh.write(text + "\n")
        self._fh.flush()

    def close(self) -> None:
        try:
            self._fh.close()
        except Exception:
            pass


class RealBackend:
    simulated = False

    def __init__(self, fastboot: Optional[str] = None,
                 on_line: Optional[Callable[[str], None]] = None):
        self.fastboot = self._find_fastboot(fastboot)
        self.on_line = on_line
        self.serial: Optional[str] = None
        self.payload_dir: Optional[Path] = None

    @staticmethod
    def _find_fastboot(explicit: Optional[str]) -> Optional[str]:
        if explicit:
            if Path(explicit).exists():
                return str(Path(explicit).resolve())
            return shutil.which(explicit)
        candidates: List[Path] = []
        if getattr(sys, "frozen", False):
            here = Path(sys.executable).resolve().parent
            candidates += [here / "fastboot.exe", here / "fastboot"]
        on_path = shutil.which("fastboot")
        if on_path:
            candidates.insert(0, Path(on_path))
        for c in candidates:
            if c.exists():
                return str(c)
        return None

    @property
    def available(self) -> bool:
        return bool(self.fastboot)

    def emit(self, text: str = "") -> None:
        if self.on_line:
            self.on_line(text)

    def _run(self, args: List[str], timeout: Optional[float] = None,
             log_command: bool = True) -> Tuple[int, str]:
        if not self.fastboot:
            self.emit("ERROR: fastboot was not found.")
            return 127, ""
        cmd = [self.fastboot]
        if self.serial and args[0] not in ("devices",):
            cmd += ["-s", self.serial]
        cmd += args
        if log_command:
            self.emit("$ " + " ".join(cmd))
        try:
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, errors="replace", timeout=timeout)
        except FileNotFoundError:
            self.emit(f"ERROR: executable not found: {cmd[0]}")
            return 127, ""
        except subprocess.TimeoutExpired as exc:
            out = exc.stdout or ""
            if isinstance(out, bytes):
                out = out.decode("utf-8", "replace")
            if log_command and out:
                for line in out.splitlines():
                    self.emit(line)
            self.emit("[timeout]")
            return 124, out
        out = proc.stdout or ""
        if log_command and out:
            for line in out.splitlines():
                self.emit(line)
        if log_command:
            self.emit(f"[exit {proc.returncode}]")
        return proc.returncode, out

    def scan_devices(self) -> List[str]:
        if not self.fastboot:
            return []
        _, out = self._run(["devices"], timeout=15)
        serials: List[str] = []
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "fastboot":
                serials.append(parts[0])
        return serials

    def getvar(self, key: str) -> Optional[str]:
        _, out = self._run(["getvar", key], timeout=20)
        return abl.parse_getvar(out, key)

    def prepare_payloads(self) -> Dict[str, Path]:
        if self.payload_dir and all((self.payload_dir / n).exists()
                                    for n in ("nonpkg_A.bin", "pkg_empty_recipe.bin")):
            return {
                "nonpkg_A.bin": self.payload_dir / "nonpkg_A.bin",
                "pkg_empty_recipe.bin": self.payload_dir / "pkg_empty_recipe.bin",
            }
        payloads = abl.build_payloads()
        abl.validate_payloads(payloads)
        d = Path(tempfile.mkdtemp(prefix="fogona-unlock-"))
        paths: Dict[str, Path] = {}
        for name, data in payloads.items():
            p = d / name
            p.write_bytes(data)
            paths[name] = p
        self.payload_dir = d
        self.emit(f"# payloads written to {d}")
        self.emit(f"# nonpkg_A.bin sha256 {abl.sha256_hex(payloads['nonpkg_A.bin'])}")
        self.emit(f"# pkg_empty_recipe.bin sha256 {abl.sha256_hex(payloads['pkg_empty_recipe.bin'])}")
        return paths

    def flash(self, partition: str, path: Path) -> Tuple[int, str]:
        return self._run(["flash", partition, str(path)])

    def oem_unlock(self) -> Tuple[int, str]:
        # Blocking: waits for the user to confirm on the phone screen.
        return self._run(["oem", "unlock"], timeout=None)

    def reboot_bootloader(self) -> Tuple[int, str]:
        return self._run(["reboot", "bootloader"], timeout=20)

    def reboot_system(self) -> Tuple[int, str]:
        return self._run(["reboot"], timeout=20)

    def wait_for_device(self, serial: str, timeout: float = 25.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.fastboot:
                try:
                    p = subprocess.run([self.fastboot, "devices"], stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, text=True,
                                       errors="replace", timeout=10)
                    for line in (p.stdout or "").splitlines():
                        parts = line.split()
                        if len(parts) >= 2 and parts[0] == serial and parts[1] == "fastboot":
                            self.emit(f"$ {self.fastboot} devices")
                            self.emit(f"{serial}\t fastboot")
                            return True
                except Exception:
                    pass
            time.sleep(1.0)
        return False


# Demo scenarios for the test build. Labels are shown in the scenario menu.
SCENARIOS: Dict[str, Dict[str, str]] = {
    "tested": {
        "label": "1. Tested 35-4-1 - full unlock",
        "serial": "SIM0001",
        "product": "fogona",
        "mbm": "MBM-3.0-fogona-8a6797a117f-240930-U1TFS34.100-35-4-1-21139",
        "securestate": "oem_locked",
    },
    "untested": {
        "label": "2. Checked 35-14-1-23 (untested) - full unlock",
        "serial": "SIM0002",
        "product": "fogona",
        "mbm": "MBM-3.0-fogona-c4cd6cf87739-260924-U1TFS34.100-35-14-1-23-b60dc8",
        "securestate": "oem_locked",
    },
    "already_unlocked": {
        "label": "4. Already unlocked",
        "serial": "SIM0003",
        "product": "fogona",
        "mbm": "MBM-3.0-fogona-8a6797a117f-240930-U1TFS34.100-35-4-1-21139",
        "securestate": "flashing_unlocked",
    },
    "phase_a_ok": {
        "label": "5. Phase A returns OKAY (safety stop)",
        "serial": "SIM0004",
        "product": "fogona",
        "mbm": "MBM-3.0-fogona-8a6797a117f-240930-U1TFS34.100-35-4-1-21139",
        "securestate": "oem_locked",
    },
    "phase_b_fail": {
        "label": "6. Phase B fails (safety stop)",
        "serial": "SIM0005",
        "product": "fogona",
        "mbm": "MBM-3.0-fogona-8a6797a117f-240930-U1TFS34.100-35-4-1-21139",
        "securestate": "oem_locked",
    },
    "wrong_device": {
        "label": "7. Different Motorola phone (hard stop)",
        "serial": "SIM0006",
        "product": "devon",
        "mbm": "MBM-3.0-devon-7d4f1e6a2c18-250314-U1TFS34.100-35-4-1-21139",
        "securestate": "oem_locked",
    },
    "unknown_build": {
        "label": "8. Unchecked fogona bootloader (hard stop)",
        "serial": "SIM0007",
        "product": "fogona",
        "mbm": "MBM-3.0-fogona-111111111111-270101-U1TFS34.100-35-99-00000",
        "securestate": "oem_locked",
    },
    "android13_checked": {
        "label": "3. Checked Android 13 build (untested)",
        "serial": "SIM0008",
        "product": "fogona",
        "mbm": "MBM-3.0-fogona-b6b9a351004-240725-T3TFS33.66-56-3-2d71a0",
        "securestate": "oem_locked",
    },
}


class SimBackend:
    """Non-functional fake fastboot for the UI test build. Never touches USB."""
    simulated = True
    available = True

    def __init__(self, scenario: str = "tested",
                 on_line: Optional[Callable[[str], None]] = None):
        if scenario not in SCENARIOS:
            raise ValueError(f"unknown scenario: {scenario}")
        self.scenario = scenario
        self.meta = dict(SCENARIOS[scenario])
        self.on_line = on_line
        self.serial: Optional[str] = None
        self.unlocked = False
        self.payload_dir = None

    def emit(self, text: str = "") -> None:
        if self.on_line:
            self.on_line(text)

    def scan_devices(self) -> List[str]:
        s = self.meta["serial"]
        self.emit("$ fastboot devices")
        self.emit(f"{s}\t fastboot")
        return [s]

    def getvar(self, key: str) -> Optional[str]:
        s = self.serial or self.meta["serial"]
        self.emit(f"$ fastboot -s {s} getvar {key}")
        if key == "product":
            val = self.meta["product"]
            self.emit(f"product: {val}")
        elif key == "securestate":
            val = "flashing_unlocked" if self.unlocked else self.meta["securestate"]
            self.emit(f"securestate: {val}")
        elif key == "version-bootloader":
            val = self.meta["mbm"]
            self.emit(f"(bootloader) version-bootloader: {val}")
        elif key == "current-slot":
            val = "b"
            self.emit(f"current-slot: {val}")
        elif key == "iswarrantyvoid":
            val = "yes"
            self.emit(f"iswarrantyvoid: {val}")
        else:
            val = None
        self.emit("Finished. Total time: 0.000s")
        return val

    def prepare_payloads(self) -> Dict[str, Path]:
        payloads = abl.build_payloads()
        abl.validate_payloads(payloads)
        d = Path(tempfile.mkdtemp(prefix="fogona-unlock-sim-"))
        paths: Dict[str, Path] = {}
        for name, data in payloads.items():
            p = d / name
            p.write_bytes(data)
            paths[name] = p
        self.payload_dir = d
        self.emit(f"# simulated payloads in {d}")
        return paths

    def flash(self, partition: str, path: Path) -> Tuple[int, str]:
        s = self.serial or self.meta["serial"]
        name = Path(path).name
        self.emit(f"$ fastboot -s {s} flash {partition} {path}")
        if name == "nonpkg_A.bin":
            if self.scenario == "phase_a_ok":
                lines = [
                    "Sending 'debug_token' (0 KB)                       OKAY [  0.001s]",
                    "Writing 'debug_token'                              OKAY [  0.002s]",
                    "Finished. Total time: 0.004s",
                ]
                rc = 0
            else:
                lines = [
                    "Warning: skip copying debug_token image avb footer (debug_token partition size: 0, debug_token image size: 256).",
                    "Sending 'debug_token' (0 KB)                       OKAY [  0.001s]",
                    "Writing 'debug_token'                              FAILED (remote: '')",
                    "fastboot: error: Command failed",
                ]
                rc = 1
        else:
            if self.scenario == "phase_b_fail":
                lines = [
                    "Warning: skip copying debug_token image avb footer (debug_token partition size: 0, debug_token image size: 13568).",
                    "Sending 'debug_token' (13 KB)                      OKAY [  0.001s]",
                    "Writing 'debug_token'                              FAILED (remote: '')",
                    "fastboot: error: Command failed",
                ]
                rc = 1
            else:
                lines = [
                    "Warning: skip copying debug_token image avb footer (debug_token partition size: 0, debug_token image size: 13568).",
                    "Sending 'debug_token' (13 KB)                      OKAY [  0.001s]",
                    "Writing 'debug_token'                              (bootloader) Validating 'empty.recipe.xml'",
                    "                                                   (bootloader) Committing 'empty.recipe.xml'",
                    "OKAY [  0.009s]",
                    "Finished. Total time: 0.012s",
                ]
                rc = 0
        for line in lines:
            self.emit(line)
        self.emit(f"[exit {rc}]")
        return rc, "\n".join(lines)

    def oem_unlock(self) -> Tuple[int, str]:
        s = self.serial or self.meta["serial"]
        self.emit(f"$ fastboot -s {s} oem unlock")
        time.sleep(0.8)
        lines = [
            "(bootloader) Bootloader is unlocked!",
            "OKAY [  3.000s]",
            "Finished. Total time: 3.000s",
        ]
        for line in lines:
            self.emit(line)
        self.emit("[exit 0]")
        self.unlocked = True
        return 0, "\n".join(lines)

    def reboot_bootloader(self) -> Tuple[int, str]:
        s = self.serial or self.meta["serial"]
        self.emit(f"$ fastboot -s {s} reboot bootloader")
        lines = [
            "Rebooting into bootloader                          OKAY [  0.000s]",
            "Finished. Total time: 0.200s",
        ]
        for line in lines:
            self.emit(line)
        self.emit("[exit 0]")
        return 0, "\n".join(lines)

    def reboot_system(self) -> Tuple[int, str]:
        s = self.serial or self.meta["serial"]
        self.emit(f"$ fastboot -s {s} reboot")
        lines = [
            "Rebooting                                          OKAY [  0.000s]",
            "Finished. Total time: 0.200s",
        ]
        for line in lines:
            self.emit(line)
        self.emit("[exit 0]")
        return 0, "\n".join(lines)

    def wait_for_device(self, serial: str, timeout: float = 25.0) -> bool:
        time.sleep(0.2)
        self.emit("$ fastboot devices")
        self.emit(f"{serial}\t fastboot")
        return True


# ---------------------------------------------------------------------------
# Look and feel: old-school utility, flat gray panels, monospace console.
# ---------------------------------------------------------------------------

BG = "#c0c0c0"
PANEL_BG = "#ffffff"
TEXT = "#000000"
DIM = "#555555"
NAVY = "#000080"
RED = "#9b0000"
RED_BG = "#ffe4e4"
AMBER = "#7a4b00"
AMBER_BG = "#fff2bf"
GREEN = "#1f5d1f"
GREEN_BG = "#e4f2e4"
LOG_BG = "#000000"
LOG_FG = "#d0d0d0"
DISABLED = "#777777"


def _pick_family(preferred: List[str], fallback: str) -> str:
    if tkfont is None:
        return fallback
    try:
        fams = set(tkfont.families())
    except Exception:
        return fallback
    for name in preferred:
        if name in fams:
            return name
    return fallback


class UnlockApp:
    STEPS = ["READ FIRST", "CONNECT", "PHASE A/B", "UNLOCK", "VERIFY"]

    def __init__(self, root, demo: bool = False, scenario: str = "tested",
                 fastboot: Optional[str] = None,
                 log_dir: Optional[Path] = None):
        if tk is None:
            raise RuntimeError("tkinter is not available in this Python build")
        self.root = root
        self.demo = demo
        self.scenario = scenario if scenario in SCENARIOS else "tested"
        self.fastboot_arg = fastboot
        self.log_dir = log_dir or self._default_log_dir()
        self.ui_queue: "queue.Queue[Tuple[str, object]]" = queue.Queue()
        self.busy = False
        self.step = 0

        self.ui_family = _pick_family(
            ["Tahoma", "MS Sans Serif", "DejaVu Sans", "Liberation Sans"], "TkDefaultFont")
        self.mono_family = _pick_family(
            ["Consolas", "Courier New", "DejaVu Sans Mono", "Liberation Mono"], "TkFixedFont")
        self.f_ui = (self.ui_family, 9)
        self.f_ui_bold = (self.ui_family, 9, "bold")
        self.f_head = (self.ui_family, 13, "bold")
        self.f_sub = (self.ui_family, 10, "bold")
        self.f_mono = (self.mono_family, 9)
        self.f_log = (self.mono_family, 8)

        self.log: Optional[RunLog] = None
        self.backend = None
        self.serial: Optional[str] = None
        self.device_info: Dict[str, Optional[str]] = {}
        self.verdict: Optional[str] = None
        self.untested_ack_var = None
        self.phase_state = "idle"
        self.unlock_succeeded = False
        self.verified = False
        self._closed = False

        self._build_shell()
        self.reset_flow()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_id = self.root.after(50, self._poll_queue)

    @staticmethod
    def _default_log_dir() -> Path:
        if getattr(sys, "frozen", False):
            return Path.home() / "MotoFogonaUnlock-logs"
        return Path(__file__).resolve().parent / "logs"

    # -- construction ------------------------------------------------------

    def _build_shell(self) -> None:
        self.root.title("Moto G Play 2024 (fogona) Bootloader Unlock" +
                        (" - TEST BUILD" if self.demo else ""))
        self.root.configure(bg=BG)
        self.root.geometry("900x780")
        self.root.minsize(820, 680)

        banner = tk.Frame(self.root, bg=NAVY)
        banner.pack(fill="x")
        tk.Label(banner, text="MOTO G PLAY 2024 (FOGONA) BOOTLOADER UNLOCK",
                 bg=NAVY, fg="#ffffff", font=self.f_sub, anchor="w",
                 padx=10, pady=6).pack(side="left")
        mode_text = "TEST BUILD - SIMULATION" if self.demo else "LIVE - USB"
        mode_fg = "#ffff66" if self.demo else "#ffb0b0"
        tk.Label(banner, text=mode_text, bg=NAVY, fg=mode_fg,
                 font=self.f_ui_bold, anchor="e", padx=10).pack(side="right")

        if self.demo:
            strip = tk.Frame(self.root, bg="#ffffb0", highlightbackground="#7a4b00",
                             highlightthickness=1)
            strip.pack(fill="x")
            labels = [SCENARIOS[k]["label"] for k in
                      ("tested", "untested", "android13_checked", "already_unlocked",
                       "phase_a_ok", "phase_b_fail", "wrong_device", "unknown_build")]
            self._scenario_labels = {SCENARIOS[k]["label"]: k for k in SCENARIOS}
            current = SCENARIOS[self.scenario]["label"]
            self.scenario_var = tk.StringVar(value=current)
            tk.Button(strip, text="RESET", command=self.reset_flow,
                      font=self.f_ui, bg=BG, relief="raised", bd=2,
                      padx=6, pady=1).pack(side="right", padx=(4, 6), pady=2)
            menu = tk.OptionMenu(strip, self.scenario_var, *labels,
                                 command=self._on_scenario_change)
            menu.configure(font=self.f_ui, bg=BG, activebackground=BG,
                           highlightthickness=0, relief="raised", bd=2)
            menu["menu"].configure(font=self.f_ui, bg=BG)
            menu.pack(side="right", pady=2)
            tk.Label(strip, text="Scenario:", bg="#ffffb0", fg="#5a3000",
                     font=self.f_ui).pack(side="right", padx=(8, 2))
            tk.Label(strip, text="SIMULATION - no phone contacted, no fastboot commands sent.",
                     bg="#ffffb0", fg="#5a3000", font=self.f_ui_bold,
                     anchor="w", padx=8, pady=3).pack(side="left", fill="x", expand=True)

        middle = tk.Frame(self.root, bg=BG)
        middle.pack(fill="both", expand=True, padx=6, pady=(6, 3))

        self.sidebar = tk.Frame(middle, bg=BG, width=150)
        self.sidebar.pack(side="left", fill="y", padx=(0, 6))
        self.sidebar.pack_propagate(False)
        tk.Label(self.sidebar, text="STEPS", bg=BG, fg=TEXT,
                 font=self.f_ui_bold, anchor="w").pack(fill="x", pady=(0, 4))
        self.step_labels: List[tk.Label] = []
        for i, name in enumerate(self.STEPS, 1):
            lab = tk.Label(self.sidebar, text=f"  {i}. {name}", bg=BG, fg=DIM,
                           font=self.f_ui, anchor="w", padx=4, pady=4,
                           justify="left")
            lab.pack(fill="x", pady=1)
            self.step_labels.append(lab)

        right = tk.Frame(middle, bg=BG)
        right.pack(side="left", fill="both", expand=True)

        self.heading = tk.Label(right, text="", bg=BG, fg=TEXT,
                                font=self.f_head, anchor="w")
        self.heading.pack(fill="x", pady=(0, 4))

        self.content = tk.Frame(right, bg=BG)
        self.content.pack(fill="both", expand=True)

        log_frame = tk.Frame(self.root, bg=BG)
        log_frame.pack(fill="x", padx=6, pady=(3, 2))
        tk.Label(log_frame, text="FASTBOOT OUTPUT", bg=BG, fg=TEXT,
                 font=self.f_ui_bold, anchor="w").pack(fill="x")
        text_wrap = tk.Frame(log_frame, bg=BG)
        text_wrap.pack(fill="x")
        self.log_text = tk.Text(text_wrap, height=8, bg=LOG_BG, fg=LOG_FG,
                                insertbackground=LOG_FG, font=self.f_log,
                                relief="sunken", bd=2, wrap="word",
                                state="disabled")
        self.log_text.pack(side="left", fill="both", expand=True)
        scroll = tk.Scrollbar(text_wrap, command=self.log_text.yview)
        scroll.pack(side="right", fill="y")
        self.log_text.configure(yscrollcommand=scroll.set)

        self.status_var = tk.StringVar(value="Ready.")
        status = tk.Label(self.root, textvariable=self.status_var, bg=BG, fg=TEXT,
                          font=self.f_ui, anchor="w", relief="sunken", bd=1,
                          padx=6, pady=2)
        status.pack(fill="x", side="bottom")

    # -- helpers -----------------------------------------------------------

    def _clear_content(self) -> None:
        for child in self.content.winfo_children():
            child.destroy()
        self.heading.configure(text="")

    def _new_log(self, mode_text: str) -> None:
        if self.log:
            self.log.close()
        try:
            self.log = RunLog(self.log_dir, mode_text)
        except Exception as exc:
            self.log = None
            self.append_log(f"# could not open log file: {exc}")
        else:
            self.append_log(f"# log: {self.log.path}")

    def append_log(self, text: str) -> None:
        if self.log:
            try:
                self.log.write(text)
            except Exception:
                pass
        self.log_text.configure(state="normal")
        self.log_text.insert("end", text + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def clear_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def set_status(self, text: str) -> None:
        self.status_var.set(text)

    def filter_backend_lines(self, text: str) -> None:
        # Never log the serial to shared logs? Keep it: this is the user's own
        # local run log. (Remember to redact the serial before posting logs.)
        self.append_log(text)

    def _make_panel(self, parent, bg: str = PANEL_BG,
                    border: str = "#404040", thickness: int = 1) -> tk.Frame:
        frame = tk.Frame(parent, bg=bg, highlightbackground=border,
                         highlightthickness=thickness, bd=0)
        return frame

    def _label(self, parent, text: str, **kw) -> tk.Label:
        opts = dict(bg=kw.pop("bg", PANEL_BG), fg=kw.pop("fg", TEXT),
                    font=kw.pop("font", self.f_ui), anchor=kw.pop("anchor", "w"),
                    justify=kw.pop("justify", "left"),
                    wraplength=kw.pop("wraplength", 630))
        opts.update(kw)
        return tk.Label(parent, text=text, **opts)

    def _button(self, parent, text: str, command, danger: bool = False,
                enabled: bool = True) -> tk.Button:
        btn = tk.Button(parent, text=text, command=command, font=self.f_ui_bold,
                        relief="raised", bd=2, padx=10, pady=4,
                        highlightthickness=0, cursor="hand2")
        self._style_button(btn, enabled, danger)
        btn._danger = danger  # type: ignore[attr-defined]
        return btn

    def _style_button(self, btn: tk.Button, enabled: bool, danger: bool = False) -> None:
        if enabled:
            if danger:
                btn.configure(state="normal", bg="#a00000", fg="#ffffff",
                              activebackground="#7a0000", activeforeground="#ffffff")
            else:
                btn.configure(state="normal", bg=BG, fg=TEXT,
                              activebackground="#d8d8d8", activeforeground=TEXT)
        else:
            btn.configure(state="disabled", bg=BG, fg=DISABLED,
                          disabledforeground=DISABLED)

    def _enable(self, btn: tk.Button, enabled: bool) -> None:
        self._style_button(btn, enabled and not self.busy, bool(getattr(btn, "_danger", False)))

    def _checkbox(self, parent, text: str, variable: tk.BooleanVar,
                  bg: str = PANEL_BG, command=None) -> tk.Checkbutton:
        cb = tk.Checkbutton(parent, text=text, variable=variable,
                            bg=bg, fg=TEXT, activebackground=bg,
                            activeforeground=TEXT, selectcolor="#ffffff",
                            font=self.f_ui, anchor="w", justify="left",
                            wraplength=600, highlightthickness=0,
                            padx=0, pady=2)
        if command:
            cb.configure(command=command)
        return cb

    def _button_row(self, parent, bg: str = BG) -> tk.Frame:
        row = tk.Frame(parent, bg=bg)
        return row

    # -- threading ---------------------------------------------------------

    def _run_worker(self, fn: Callable[[], object], on_done: Callable[[object, Optional[Exception]], None]) -> None:
        if self.busy:
            return
        self.busy = True
        self.set_status("Working...")

        def target() -> None:
            try:
                result = fn()
                self.ui_queue.put(("done", (on_done, result, None)))
            except Exception as exc:  # pragma: no cover - defensive
                self.ui_queue.put(("done", (on_done, None, exc)))

        threading.Thread(target=target, daemon=True).start()

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "log":
                    self.append_log(str(payload))
                elif kind == "done":
                    on_done, result, exc = payload  # type: ignore[misc]
                    self.busy = False
                    on_done(result, exc)
        except queue.Empty:
            pass
        if not self._closed:
            try:
                self._poll_id = self.root.after(50, self._poll_queue)
            except Exception:
                pass

    def on_line(self, text: str) -> None:
        self.ui_queue.put(("log", text))

    # -- flow --------------------------------------------------------------

    def reset_flow(self) -> None:
        self.busy = False
        self.step = 0
        self.serial = None
        self.device_info = {}
        self.verdict = None
        self.phase_state = "idle"
        self.unlock_succeeded = False
        self.verified = False
        # Drain pending queue items from an old run.
        while True:
            try:
                self.ui_queue.get_nowait()
            except queue.Empty:
                break
        self.clear_log()
        if self.log:
            self.log.close()
            self.log = None
        mode_text = f"SIMULATION / scenario={self.scenario}" if self.demo else "LIVE"
        self._new_log(mode_text)
        if self.demo:
            self.backend = SimBackend(self.scenario, on_line=self.on_line)
            self.append_log(f"# test build scenario: {SCENARIOS[self.scenario]['label']}")
            self.append_log("# no phone is contacted in simulation mode")
        else:
            self.backend = RealBackend(self.fastboot_arg, on_line=self.on_line)
            if not self.backend.available:
                self.append_log("# fastboot was not found on PATH or next to this tool")
        self.show_step(0)

    def _on_scenario_change(self, label: str) -> None:
        key = self._scenario_labels.get(label, "tested")
        if key == self.scenario and self.step == 0:
            return
        self.scenario = key
        self.reset_flow()

    def show_step(self, index: int) -> None:
        self.step = index
        for i, lab in enumerate(self.step_labels):
            if i == index:
                lab.configure(text=f"> {i+1}. {self.STEPS[i]}", bg=NAVY, fg="#ffffff",
                              font=self.f_ui_bold)
            elif i < index:
                lab.configure(text=f"  {i+1}. {self.STEPS[i]}", bg=BG, fg=GREEN,
                              font=self.f_ui)
            else:
                lab.configure(text=f"  {i+1}. {self.STEPS[i]}", bg=BG, fg=DIM,
                              font=self.f_ui)
        self._clear_content()
        builders = [
            self.build_warning_step,
            self.build_connect_step,
            self.build_phase_step,
            self.build_unlock_step,
            self.build_verify_step,
        ]
        builders[index]()
        if self.demo and not self.busy:
            self.set_status(f"Simulation mode - scenario: {SCENARIOS[self.scenario]['label']}")
        elif not self.busy:
            self.set_status("Live mode - fastboot commands are sent to the connected phone.")

    # -- step 1 ------------------------------------------------------------

    def build_warning_step(self) -> None:
        self.heading.configure(text="READ THIS FIRST")
        panel = self._make_panel(self.content, bg="#fff4f4", border=RED, thickness=3)
        panel.pack(fill="x", anchor="n")
        tk.Label(panel, text="! STOP - READ BEFORE YOU DO ANYTHING !",
                 bg="#fff4f4", fg=RED, font=self.f_sub, anchor="w",
                 padx=10, pady=6).pack(fill="x")

        body = (
            "This is not an official Motorola or Lenovo unlock. It abuses a bug\n"
            "in ABL's CmdFlash fastboot handler to unlock a Moto G Play 2024\n"
            "(fogona / XT2413-1) without an unlock code.\n"
            "\n"
            "  - UNLOCKING ERASES userdata and metadata. Photos, apps,\n"
            "    accounts and internal storage are gone. Back up first.\n"
            "  - THE UNLOCK IS PERMANENT. There is no undo. The warranty\n"
            "    fuse may be blown (iswarrantyvoid: yes).\n"
            "  - THIS CAN BRICK THE PHONE. A wrong build, bad cable, power\n"
            "    loss or failed write can kill it. Use a phone you can\n"
            "    afford to lose.\n"
            "\n"
            "Tested on hardware ONLY on fogona build U1TFS34.100-35-4-1\n"
            "(MBM-3.0-fogona-8a6797a117f-240930).\n"
            "20 other Android 13 and Android 14 fogona builds were checked\n"
            "statically only. They are UNTESTED on hardware: the tool lets you\n"
            "try them after an extra acknowledgement, at your own risk.\n"
            "Every other Motorola phone and every unchecked bootloader build\n"
            "is blocked.\n"
            "\n"
            "The tool will not press the phone buttons for you and will not\n"
            "skip the Phase A/B output checks. No Motorola firmware is included.\n"
            "\n"
            "Your phone. Your risk."
        )
        self._label(panel, body, bg="#fff4f4", padx=10, pady=4,
                    font=self.f_mono, wraplength=640).pack(fill="x")

        checks = self._make_panel(self.content, bg=PANEL_BG, border="#404040", thickness=1)
        checks.pack(fill="x", pady=(8, 0))
        self.warn_vars = [
            tk.BooleanVar(value=False) for _ in range(3)
        ]
        texts = [
            "I have backed up this phone. I know unlocking erases userdata and metadata.",
            "I understand the unlock is permanent and can brick the phone.",
            "I own this phone and I accept the risk.",
        ]
        self.continue_warn_btn = None
        for var, text in zip(self.warn_vars, texts):
            cb = self._checkbox(checks, text, var, command=self._update_warning_button)
            cb.pack(fill="x", padx=8, pady=3)

        row = self._button_row(self.content)
        row.pack(fill="x", pady=(8, 0))
        tk.Button(row, text="QUIT", command=self._on_close, font=self.f_ui,
                  bg=BG, relief="raised", bd=2, padx=10, pady=4).pack(side="left")
        self.continue_warn_btn = self._button(
            row, "I UNDERSTAND - CONTINUE TO DEVICE CHECK >",
            lambda: self.show_step(1), enabled=False)
        self.continue_warn_btn.pack(side="right")
        self._update_warning_button()

    def _update_warning_button(self) -> None:
        if self.continue_warn_btn:
            ok = all(v.get() for v in self.warn_vars)
            self._enable(self.continue_warn_btn, ok)

    # -- step 2 ------------------------------------------------------------

    def build_connect_step(self) -> None:
        self.heading.configure(text="PUT THE PHONE IN FASTBOOT MODE")
        panel = self._make_panel(self.content, bg=PANEL_BG, border="#404040", thickness=1)
        panel.pack(fill="x", anchor="n")
        text = (
            "Power the phone off. Hold Volume Down + Power until the fastboot\n"
            "screen appears.\n"
            "\n"
            "If Android is running with USB debugging enabled, you can use:\n"
            "    adb reboot bootloader\n"
            "\n"
            "Plug in the USB cable. On Windows, install the Motorola USB driver\n"
            "if fastboot cannot see the phone. Close other fastboot tools.\n"
            "\n"
            "Click SCAN FOR PHONE. If more than one fastboot device is listed,\n"
            "unplug the extras and scan again."
        )
        self._label(panel, text, bg=PANEL_BG, padx=10, pady=8,
                    font=self.f_mono).pack(fill="x")

        self.device_box = self._make_panel(self.content, bg="#f7f7f7",
                                           border="#808080", thickness=1)
        self.device_box.pack(fill="x", pady=(8, 0))
        self.device_inner = tk.Frame(self.device_box, bg="#f7f7f7")
        self.device_inner.pack(fill="x", padx=10, pady=6)
        self._render_device_box(None, "Not scanned yet.")

        self.verdict_frame = tk.Frame(self.content, bg=BG)
        self.verdict_frame.pack(fill="x", pady=(8, 0))

        self.untested_ack_var = tk.BooleanVar(value=False)
        self.untested_cb = None

        row = self._button_row(self.content)
        row.pack(fill="x", pady=(10, 0))
        self.scan_btn = self._button(row, "SCAN FOR PHONE", self.on_scan)
        self.scan_btn.pack(side="left")
        self.continue_connect_btn = self._button(
            row, "CONTINUE TO PHASE A/B >",
            lambda: self.show_step(2), enabled=False)
        self.continue_connect_btn.pack(side="right")

    def _render_device_box(self, info: Optional[Dict[str, Optional[str]]],
                           plain_message: Optional[str] = None) -> None:
        for child in self.device_inner.winfo_children():
            child.destroy()
        if plain_message is not None or info is None:
            tk.Label(self.device_inner, text=plain_message or "",
                     bg="#f7f7f7", fg=TEXT, font=self.f_mono,
                     anchor="w", justify="left", wraplength=620).pack(fill="x")
            return
        rows = [
            ("serial:", info.get("serial") or "<not reported>"),
            ("product:", info.get("product") or "<not reported>"),
            ("securestate:", info.get("securestate") or "<not reported>"),
            ("version-bootloader:", info.get("version-bootloader") or "<not reported>"),
            ("current-slot:", info.get("current-slot") or "<not reported>"),
            ("iswarrantyvoid:", info.get("iswarrantyvoid") or "<not reported>"),
        ]
        for r, (key, val) in enumerate(rows):
            tk.Label(self.device_inner, text=key, bg="#f7f7f7", fg=TEXT,
                     font=self.f_mono, anchor="nw", justify="left").grid(
                         row=r, column=0, sticky="nw", padx=(0, 10), pady=1)
            tk.Label(self.device_inner, text=val, bg="#f7f7f7", fg=TEXT,
                     font=self.f_mono, anchor="nw", justify="left",
                     wraplength=545).grid(row=r, column=1, sticky="nw", pady=1)

    def on_scan(self) -> None:
        if self.busy:
            return
        self._enable(self.scan_btn, False)
        self._enable(self.continue_connect_btn, False)
        if self.untested_cb is not None:
            try:
                self.untested_cb.destroy()
            except Exception:
                pass
            self.untested_cb = None
        for child in self.verdict_frame.winfo_children():
            child.destroy()
        self._render_device_box(None, "Scanning...")
        self.set_status("Scanning for fastboot device...")

        def work():
            if not self.backend.available:
                return {"error": "no_fastboot"}
            serials = self.backend.scan_devices()
            if len(serials) != 1:
                return {"serials": serials}
            serial = serials[0]
            self.backend.serial = serial
            info = {
                "serial": serial,
                "product": self.backend.getvar("product"),
                "securestate": self.backend.getvar("securestate"),
                "version-bootloader": self.backend.getvar("version-bootloader"),
                "current-slot": self.backend.getvar("current-slot"),
                "iswarrantyvoid": self.backend.getvar("iswarrantyvoid"),
            }
            return {"serial": serial, "info": info}

        self._run_worker(work, self.on_scan_done)

    def on_scan_done(self, result, exc: Optional[Exception]) -> None:
        self._enable(self.scan_btn, True)
        if exc:
            self._render_device_box(None, f"Scan failed: {exc}")
            self.set_status("Scan failed.")
            return
        if not isinstance(result, dict):
            self._render_device_box(None, "Scan failed.")
            return
        if result.get("error") == "no_fastboot":
            self._render_device_box(None, "fastboot not found.")
            self._show_verdict(
                "bad", "FASTBOOT NOT FOUND",
                "Install Android platform-tools and put fastboot on PATH (or\n"
                "place fastboot.exe next to this tool), then scan again.")
            self.set_status("fastboot not found.")
            return
        serials = result.get("serials")
        if serials is not None:
            if not serials:
                self._render_device_box(None, "No fastboot device found.")
                self._show_verdict(
                    "bad", "NO DEVICE FOUND",
                    "No fastboot device is listed.\n\n"
                    "Check the USB cable and port. Make sure the phone is on the\n"
                    "fastboot screen, not Android. On Windows, install the\n"
                    "Motorola USB driver. Then click SCAN FOR PHONE again.")
                self.set_status("No fastboot device found.")
            else:
                self._render_device_box(
                    None, "More than one fastboot device listed:\n  " + ", ".join(serials))
                self._show_verdict(
                    "bad", "MORE THAN ONE DEVICE",
                    "Unplug every phone except the one you want to unlock,\n"
                    "then click SCAN FOR PHONE again.")
                self.set_status("Multiple fastboot devices found.")
            return

        info = result.get("info") or {}
        self.serial = info.get("serial")
        self.device_info = info
        self._render_device_box(info)
        self.verdict = device_verdict(info.get("securestate"),
                                      info.get("version-bootloader"),
                                      info.get("product"))
        self._render_verdict(info)
        self.set_status("Device scanned.")

    def _show_verdict(self, kind: str, title: str, body: str,
                      extra_checkbox: bool = False) -> None:
        for child in self.verdict_frame.winfo_children():
            child.destroy()
        if kind == "tested":
            bg, fg, border = GREEN_BG, GREEN, "#2f6f2f"
        elif kind == "untested":
            bg, fg, border = AMBER_BG, AMBER, "#8a5a00"
        elif kind == "unlocked":
            bg, fg, border = GREEN_BG, GREEN, "#2f6f2f"
        else:
            bg, fg, border = RED_BG, RED, RED
        panel = self._make_panel(self.verdict_frame, bg=bg, border=border, thickness=2)
        panel.pack(fill="x")
        tk.Label(panel, text=title, bg=bg, fg=fg, font=self.f_sub,
                 anchor="w", padx=10, pady=4).pack(fill="x")
        self._label(panel, body, bg=bg, fg=fg, padx=10, pady=4,
                    wraplength=620).pack(fill="x")
        if extra_checkbox:
            self.untested_cb = self._checkbox(
                panel, "I know this bootloader is untested and I still want to continue.",
                self.untested_ack_var, bg=bg, command=self._update_connect_button)
            self.untested_cb.configure(fg=fg, activebackground=bg)
            self.untested_cb.pack(fill="x", padx=10, pady=(0, 6))

    def _render_verdict(self, info: Dict[str, Optional[str]]) -> None:
        securestate = info.get("securestate")
        mbm = info.get("version-bootloader")
        product = info.get("product")
        self.untested_ack_var = tk.BooleanVar(value=False)
        self.untested_cb = None
        if self.verdict == "wrong_device":
            self._show_verdict(
                "bad", "WRONG PHONE - STOP",
                "This tool only works on the Moto G Play 2024 (fogona / XT2413-1).\n"
                f"fastboot reports product: {product or '<not reported>'}.\n\n"
                "Nothing has been written. Do not run Phase A/B or unlock on\n"
                "this phone. A different Motorola model has different ABL code\n"
                "and this exploit does not apply to it.")
            self._enable(self.continue_connect_btn, False)
        elif self.verdict == "unlocked":
            self._show_verdict(
                "unlocked", "ALREADY UNLOCKED",
                "securestate is flashing_unlocked. The bootloader is already unlocked.\n"
                "This tool has nothing to do on this phone. Close it and reboot the phone.")
            self._enable(self.continue_connect_btn, False)
        elif self.verdict == "bad_state":
            self._show_verdict(
                "bad", f"STOP - UNEXPECTED securestate: {securestate}",
                "Expected securestate to be oem_locked. Do not continue.\n\n"
                "Reboot the phone and check what it reports. If it says something\n"
                "other than oem_locked or flashing_unlocked, stop and ask in the\n"
                "thread before running anything else.")
            self._enable(self.continue_connect_btn, False)
        elif self.verdict == "tested":
            self._show_verdict(
                "tested", "TESTED BOOTLOADER MATCH",
                "This phone matches the tested fogona build\n"
                f"{TESTED_BUILD} (MBM-3.0-fogona-8a6797a117f-240930).\n"
                "Baseline securestate is oem_locked. Phase A/B is next.")
            self._enable(self.continue_connect_btn, True)
        elif self.verdict == "checked_untested":
            build_id, android_ver, _ = ALLOWED_MBM.get(mbm or "", ("unknown", "?", False))
            extra = ""
            if android_ver == "13":
                extra = (
                    "\nThis is an Android 13 era bootloader. The ABL chain, the XBL\n"
                    "storage transaction path and prov64.mbn match the tested build;\n"
                    "TZ/keymaster are the matching older files and are not hardware-\n"
                    "tested with this unlock.\n")
            detail = (
                f"Build: {build_id} (Android {android_ver})\n"
                f"MBM:   {mbm}\n\n"
                "This ABL image was checked statically: it has the same CmdFlash\n"
                "buffer swap, debug_token state2 setter and unlock state2 check as\n"
                "the tested build. It has NOT been run on a real phone.\n"
                "It may fail, wipe the phone, or leave it locked/unrecoverable.\n"
                f"{extra}\n"
                "Phase A/B does not write any partitions, so try that first. If\n"
                "Phase A does not return FAILED or Phase B does not return OKAY,\n"
                "stop and do not run unlock.")
            self._show_verdict("untested", "UNTESTED BOOTLOADER (STATIC CHECK ONLY)",
                               detail, extra_checkbox=True)
            self._update_connect_button()
        else:
            self._show_verdict(
                "bad", "UNSUPPORTED BOOTLOADER - STOP",
                "This is a fogona phone, but fastboot reports a bootloader build\n"
                f"that is not in the checked list: {mbm or '<not reported>'}.\n\n"
                "The tool accepts only the 21 fogona MBM builds from the\n"
                "available factory firmware (one hardware-tested, 20 statically\n"
                "checked only). This build has not been checked and is blocked.\n\n"
                "Nothing has been written. Do not run Phase A/B or unlock on this\n"
                "build. Post the version-bootloader string in the thread if you\n"
                "want it looked at.")
            self._enable(self.continue_connect_btn, False)

    def _update_connect_button(self) -> None:
        if self.verdict == "tested":
            self._enable(self.continue_connect_btn, True)
        elif self.verdict == "checked_untested" and self.untested_ack_var is not None:
            self._enable(self.continue_connect_btn, bool(self.untested_ack_var.get()))
        else:
            self._enable(self.continue_connect_btn, False)

    # -- step 3 ------------------------------------------------------------

    def build_phase_step(self) -> None:
        self.heading.configure(text="PHASE A/B - RAM-ONLY SETUP")
        panel = self._make_panel(self.content, bg=PANEL_BG, border="#404040", thickness=1)
        panel.pack(fill="x", anchor="n")
        text = (
            "This step sends two small files to the bootloader as debug_token.\n"
            "No partitions are written. It only sets a flag in fastboot RAM for\n"
            "this boot; rebooting clears it.\n"
            "\n"
            "  PHASE A   flash nonpkg_A.bin to debug_token\n"
            "            EXPECTED: FAILED. That failure is what swaps buffers.\n"
            "\n"
            "  PHASE B   flash pkg_empty_recipe.bin to debug_token\n"
            "            EXPECTED: OKAY, with:\n"
            "              Validating 'empty.recipe.xml'\n"
            "              Committing 'empty.recipe.xml'\n"
            "\n"
            "Do not unplug or reboot the phone between Phase A and Phase B."
        )
        self._label(panel, text, bg=PANEL_BG, padx=10, pady=8,
                    font=self.f_mono).pack(fill="x")

        status_panel = self._make_panel(self.content, bg="#f7f7f7",
                                        border="#808080", thickness=1)
        status_panel.pack(fill="x", pady=(8, 0))
        self.phase_label_a = self._label(status_panel, "Phase A: not run",
                                         bg="#f7f7f7", font=self.f_mono,
                                         padx=10, pady=4)
        self.phase_label_a.pack(fill="x")
        self.phase_label_b = self._label(status_panel, "Phase B: not run",
                                         bg="#f7f7f7", font=self.f_mono,
                                         padx=10, pady=4)
        self.phase_label_b.pack(fill="x")

        row = self._button_row(self.content)
        row.pack(fill="x", pady=(10, 0))
        self.run_phase_btn = self._button(row, "RUN PHASE A + PHASE B", self.on_run_phase)
        self.run_phase_btn.pack(side="left")
        self.continue_phase_btn = self._button(
            row, "CONTINUE TO UNLOCK >", lambda: self.show_step(3), enabled=False)
        self.continue_phase_btn.pack(side="right")

        self.phase_result_frame = tk.Frame(self.content, bg=BG)
        self.phase_result_frame.pack(fill="x", pady=(8, 0))
        if self.phase_state == "passed":
            self._apply_phase_result({"status": "passed"}, None)

    def on_run_phase(self) -> None:
        if self.busy:
            return
        self._enable(self.run_phase_btn, False)
        self._enable(self.continue_phase_btn, False)
        for child in self.phase_result_frame.winfo_children():
            child.destroy()
        self.phase_label_a.configure(text="Phase A: running...")
        self.phase_label_b.configure(text="Phase B: waiting")
        self.set_status("Running Phase A/B - do not unplug the phone...")

        def work():
            paths = self.backend.prepare_payloads()
            rc_a, out_a = self.backend.flash("debug_token", paths["nonpkg_A.bin"])
            a_ok = phase_a_ok(rc_a, out_a)
            if not a_ok:
                return {"status": "phase_a_fail", "rc_a": rc_a, "out_a": out_a}
            rc_b, out_b = self.backend.flash("debug_token", paths["pkg_empty_recipe.bin"])
            b_ok = phase_b_ok(rc_b, out_b)
            return {
                "status": "passed" if b_ok else "phase_b_fail",
                "rc_a": rc_a, "out_a": out_a, "rc_b": rc_b, "out_b": out_b,
            }

        self._run_worker(work, self._apply_phase_result)

    def _apply_phase_result(self, result, exc: Optional[Exception]) -> None:
        self._enable(self.run_phase_btn, True)
        if exc:
            self.phase_state = "failed"
            self.phase_label_a.configure(text="Phase A: ERROR")
            self.phase_label_b.configure(text="Phase B: not run")
            self._show_phase_message(
                "bad", "STOP - ERROR WHILE RUNNING PHASE A/B",
                f"Something went wrong before the checks finished:\n{exc}\n\n"
                "No persistent change was written. You can unplug and reboot safely.")
            self.set_status("Phase A/B error.")
            return
        status = result.get("status") if isinstance(result, dict) else "failed"
        if status == "passed":
            self.phase_state = "passed"
            self.phase_label_a.configure(text="Phase A: PASS - FAILED as expected")
            self.phase_label_b.configure(text="Phase B: PASS - OKAY")
            self._show_phase_message(
                "ok", "PASS - RAM FLAG IS SET",
                "Phase A returned FAILED and Phase B returned OKAY.\n"
                "state2 (0x3579) should now be set in RAM.\n\n"
                "DO NOT REBOOT OR UNPLUG THE PHONE.\n"
                "The next step erases userdata + metadata and permanently\n"
                "unlocks the bootloader.")
            self._enable(self.continue_phase_btn, True)
            self._enable(self.run_phase_btn, False)
            self.set_status("Phase A/B passed. RAM flag is set.")
        elif status == "phase_a_fail":
            self.phase_state = "failed"
            self.phase_label_a.configure(text="Phase A: STOP - did not fail as expected")
            self.phase_label_b.configure(text="Phase B: not run")
            self._show_phase_message(
                "bad", "STOP - PHASE A DID NOT FAIL",
                "Phase A returned OKAY or did not print FAILED. That is not how\n"
                "the tested ABL behaves. Do not run unlock.\n\n"
                "No persistent write was made. Reboot the phone and post the log\n"
                "if you want help looking at it. Click RUN PHASE A + B to retry\n"
                "after a reboot if you are sure the phone is still locked.")
            self.set_status("Phase A did not fail - stopped.")
        else:
            self.phase_state = "failed"
            self.phase_label_a.configure(text="Phase A: PASS - FAILED as expected")
            self.phase_label_b.configure(text="Phase B: STOP - did not return OKAY")
            self._show_phase_message(
                "bad", "STOP - PHASE B FAILED",
                "Phase B did not return OKAY. The RAM flag was not set and\n"
                "nothing was unlocked.\n\n"
                "No persistent write was made. You can unplug and reboot safely.\n"
                "Click RUN PHASE A + B to retry, or post the log if you want help.")
            self.set_status("Phase B failed - stopped.")

    def _show_phase_message(self, kind: str, title: str, body: str) -> None:
        for child in self.phase_result_frame.winfo_children():
            child.destroy()
        if kind == "ok":
            bg, fg, border = GREEN_BG, GREEN, "#2f6f2f"
        else:
            bg, fg, border = RED_BG, RED, RED
        panel = self._make_panel(self.phase_result_frame, bg=bg, border=border, thickness=2)
        panel.pack(fill="x")
        tk.Label(panel, text=title, bg=bg, fg=fg, font=self.f_sub,
                 anchor="w", padx=10, pady=4).pack(fill="x")
        self._label(panel, body, bg=bg, fg=fg, padx=10, pady=4).pack(fill="x")

    # -- step 4 ------------------------------------------------------------

    def build_unlock_step(self) -> None:
        self.heading.configure(text="UNLOCK BOOTLOADER - LAST WARNING")
        panel = self._make_panel(self.content, bg="#fff4f4", border=RED, thickness=3)
        panel.pack(fill="x", anchor="n")
        tk.Label(panel, text="! LAST CHANCE - THE NEXT STEP WIPES THE PHONE !",
                 bg="#fff4f4", fg=RED, font=self.f_sub, anchor="w",
                 padx=10, pady=6).pack(fill="x")
        body = (
            "fastboot oem unlock will run with no code. The phone will show\n"
            "its normal confirmation screen. On the phone:\n"
            "\n"
            "  1. Use the VOLUME keys to highlight UNLOCK THE BOOTLOADER.\n"
            "  2. Press POWER to confirm.\n"
            "  3. Choosing DO NOT UNLOCK THE BOOTLOADER aborts before the wipe.\n"
            "\n"
            "On confirm, ABL erases userdata and metadata, writes the unlock\n"
            "state and blows the warranty fuse if it is not already blown.\n"
            "There is no undo. Do not unplug the phone while this is running."
        )
        self._label(panel, body, bg="#fff4f4", padx=10, pady=4,
                    font=self.f_mono).pack(fill="x")
        if self.verdict == "checked_untested":
            tk.Label(panel,
                     text="REMINDER: THIS BOOTLOADER BUILD IS STATIC-CHECKED ONLY. IT IS UNTESTED ON HARDWARE AND MAY FAIL OR BRICK THE PHONE.",
                     bg="#fff4f4", fg=RED, font=self.f_ui_bold, anchor="w",
                     justify="left", wraplength=620, padx=10, pady=4).pack(fill="x")

        self.unlock_ack_var = tk.BooleanVar(value=False)
        self.unlock_word_var = tk.StringVar(value="")
        self.unlock_panel = self._make_panel(self.content, bg=PANEL_BG,
                                             border="#404040", thickness=1)
        self.unlock_panel.pack(fill="x", pady=(8, 0))
        self.unlock_cb = self._checkbox(
            self.unlock_panel,
            "I understand ALL data on this phone will be erased and the bootloader "
            "will be permanently unlocked.",
            self.unlock_ack_var,
            command=self._update_unlock_button)
        self.unlock_cb.configure(wraplength=550)
        self.unlock_cb.pack(fill="x", padx=8, pady=(6, 4))
        entry_row = tk.Frame(self.unlock_panel, bg=PANEL_BG)
        entry_row.pack(fill="x", padx=8, pady=(0, 6))
        tk.Label(entry_row, text="Type UNLOCK to enable the button:",
                 bg=PANEL_BG, fg=TEXT, font=self.f_ui).pack(side="left")
        self.unlock_entry = tk.Entry(entry_row, textvariable=self.unlock_word_var,
                                     width=12, font=self.f_mono, relief="sunken", bd=2)
        self.unlock_entry.pack(side="left", padx=(8, 0))
        self.unlock_entry.bind("<KeyRelease>", lambda _e: self._update_unlock_button())

        row = self._button_row(self.content)
        row.pack(fill="x", pady=(10, 0))
        self.unlock_btn = self._button(row, "ERASE DATA AND UNLOCK", self.on_unlock,
                                       danger=True, enabled=False)
        self.unlock_btn.pack(side="left")
        self.continue_unlock_btn = self._button(
            row, "CONTINUE TO VERIFY >", lambda: self.show_step(4), enabled=False)
        self.continue_unlock_btn.pack(side="right")

        self.unlock_result_frame = tk.Frame(self.content, bg=BG)
        self.unlock_result_frame.pack(fill="x", pady=(8, 0))
    def _update_unlock_button(self) -> None:
        if self.unlock_succeeded:
            self._enable(self.unlock_btn, False)
            return
        ok = bool(self.unlock_ack_var.get()) and self.unlock_word_var.get().strip() == "UNLOCK"
        self._enable(self.unlock_btn, ok)

    def on_unlock(self) -> None:
        if self.busy or self.phase_state != "passed" or self.unlock_succeeded:
            return
        if self.unlock_word_var.get().strip() != "UNLOCK" or not self.unlock_ack_var.get():
            return
        self._enable(self.unlock_btn, False)
        self._enable(self.continue_unlock_btn, False)
        self.unlock_entry.configure(state="disabled")
        self.unlock_cb.configure(state="disabled")
        for child in self.unlock_result_frame.winfo_children():
            child.destroy()
        panel = self._make_panel(self.unlock_result_frame, bg=AMBER_BG,
                                 border="#8a5a00", thickness=2)
        panel.pack(fill="x")
        tk.Label(panel, text="WAITING FOR CONFIRMATION ON THE PHONE",
                 bg=AMBER_BG, fg=AMBER, font=self.f_sub, anchor="w",
                 padx=10, pady=4).pack(fill="x")
        self._label(panel,
                    "On the phone: VOLUME keys -> UNLOCK THE BOOTLOADER, then POWER.\n"
                    "Do not unplug the cable. Choosing DO NOT UNLOCK aborts cleanly.",
                    bg=AMBER_BG, fg=AMBER, padx=10, pady=4).pack(fill="x")
        self.set_status("Waiting for on-device confirmation...")

        def work():
            rc, out = self.backend.oem_unlock()
            return {"ok": unlock_ok(rc, out), "rc": rc, "out": out}

        self._run_worker(work, self._on_unlock_done)

    def _on_unlock_done(self, result, exc: Optional[Exception]) -> None:
        for child in self.unlock_result_frame.winfo_children():
            child.destroy()
        if exc:
            ok, detail = False, f"Error while running unlock: {exc}"
        else:
            ok = bool(result.get("ok")) if isinstance(result, dict) else False
            detail = "Unlock did not complete."
        if ok:
            self.unlock_succeeded = True
            panel = self._make_panel(self.unlock_result_frame, bg=GREEN_BG,
                                     border="#2f6f2f", thickness=2)
            panel.pack(fill="x")
            tk.Label(panel, text="BOOTLOADER IS UNLOCKED",
                     bg=GREEN_BG, fg=GREEN, font=self.f_sub, anchor="w",
                     padx=10, pady=4).pack(fill="x")
            self._label(panel,
                        "The unlock command returned OKAY.\n"
                        "The phone will have erased userdata + metadata.\n\n"
                        "Continue to reboot to bootloader and verify that securestate\n"
                        "is flashing_unlocked.",
                        bg=GREEN_BG, fg=GREEN, padx=10, pady=4).pack(fill="x")
            self._enable(self.unlock_btn, False)
            self._enable(self.continue_unlock_btn, True)
            self.set_status("Unlock command returned OKAY.")
        else:
            panel = self._make_panel(self.unlock_result_frame, bg=RED_BG,
                                     border=RED, thickness=2)
            panel.pack(fill="x")
            tk.Label(panel, text="UNLOCK DID NOT COMPLETE",
                     bg=RED_BG, fg=RED, font=self.f_sub, anchor="w",
                     padx=10, pady=4).pack(fill="x")
            self._label(panel,
                        "The fastboot output is in the box below. Read it before doing\n"
                        "anything else.\n\n"
                        "If you chose DO NOT UNLOCK on the phone, the phone aborted\n"
                        "cleanly before wiping. You can retry the unlock command if the\n"
                        "phone is still on the fastboot screen.\n\n"
                        "If it failed partway, the phone may be locked with userdata\n"
                        "erased. Do not retry blindly - reboot to bootloader and check\n"
                        "securestate, or post the log for help.",
                        bg=RED_BG, fg=RED, padx=10, pady=4).pack(fill="x")
            self.unlock_entry.configure(state="normal")
            self.unlock_cb.configure(state="normal")
            self._update_unlock_button()
            self.set_status("Unlock did not complete.")

    # -- step 5 ------------------------------------------------------------

    def build_verify_step(self) -> None:
        self.heading.configure(text="REBOOT AND VERIFY")
        panel = self._make_panel(self.content, bg=PANEL_BG, border="#404040", thickness=1)
        panel.pack(fill="x", anchor="n")
        text = (
            "The unlock is only confirmed when the phone boots back into fastboot\n"
            "and reports:\n"
            "\n"
            "    securestate: flashing_unlocked\n"
            "\n"
            "Click REBOOT TO BOOTLOADER. The phone will disconnect and reconnect\n"
            "in fastboot mode. Then click VERIFY UNLOCK."
        )
        self._label(panel, text, bg=PANEL_BG, padx=10, pady=8,
                    font=self.f_mono).pack(fill="x")

        self.verify_info_box = self._make_panel(self.content, bg="#f7f7f7",
                                                border="#808080", thickness=1)
        self.verify_info_box.pack(fill="x", pady=(8, 0))
        self.verify_info_label = self._label(self.verify_info_box, "Not verified yet.",
                                             bg="#f7f7f7", font=self.f_mono,
                                             padx=10, pady=8)
        self.verify_info_label.pack(fill="x")

        self.verify_result_frame = tk.Frame(self.content, bg=BG)
        self.verify_result_frame.pack(fill="x", pady=(8, 0))

        row = self._button_row(self.content)
        row.pack(fill="x", pady=(10, 0))
        self.reboot_bootloader_btn = self._button(
            row, "REBOOT TO BOOTLOADER", self.on_reboot_bootloader)
        self.reboot_bootloader_btn.pack(side="left")
        self.verify_btn = self._button(row, "VERIFY UNLOCK", self.on_verify,
                                       enabled=False)
        self.verify_btn.pack(side="left", padx=(8, 0))

        self.finish_row = self._button_row(self.content)
        self.finish_row.pack(fill="x", pady=(8, 0))
        self.reboot_android_btn = self._button(
            self.finish_row, "REBOOT TO ANDROID", self.on_reboot_android, enabled=False)
        self.reboot_android_btn.pack(side="left")
        self.close_btn = self._button(self.finish_row, "CLOSE", self._on_close, enabled=False)
        self.close_btn.pack(side="right")

    def on_reboot_bootloader(self) -> None:
        if self.busy:
            return
        self._enable(self.reboot_bootloader_btn, False)
        self._enable(self.verify_btn, False)
        self.set_status("Rebooting to bootloader...")
        serial = self.serial

        def work():
            rc, out = self.backend.reboot_bootloader()
            ok_reboot = rc == 0
            found = False
            if ok_reboot:
                self.on_line("# waiting for fastboot device to come back...")
                found = self.backend.wait_for_device(serial, timeout=25.0)
            return {"reboot_ok": ok_reboot, "found": found}

        self._run_worker(work, self._on_reboot_done)

    def _on_reboot_done(self, result, exc: Optional[Exception]) -> None:
        self._enable(self.reboot_bootloader_btn, True)
        self._enable(self.verify_btn, True)
        if exc:
            self.verify_info_label.configure(text=f"Reboot error: {exc}")
            self.set_status("Reboot error.")
            return
        if isinstance(result, dict) and result.get("reboot_ok") and result.get("found"):
            self.verify_info_label.configure(
                text="Phone reconnected in fastboot mode.\nClick VERIFY UNLOCK.")
            self.set_status("Phone back in fastboot. Click VERIFY UNLOCK.")
        else:
            self.verify_info_label.configure(
                text="Phone did not show up in fastboot automatically.\n"
                     "Wait for the fastboot screen, check the cable, then click VERIFY UNLOCK.")
            self.set_status("Phone not seen yet - check USB and click VERIFY UNLOCK.")

    def on_verify(self) -> None:
        if self.busy:
            return
        self._enable(self.verify_btn, False)
        self.set_status("Checking securestate...")

        def work():
            info = {
                "securestate": self.backend.getvar("securestate"),
                "current-slot": self.backend.getvar("current-slot"),
                "iswarrantyvoid": self.backend.getvar("iswarrantyvoid"),
            }
            return info

        self._run_worker(work, self._on_verify_done)

    def _on_verify_done(self, result, exc: Optional[Exception]) -> None:
        self._enable(self.verify_btn, True)
        if exc or not isinstance(result, dict):
            self.verify_info_label.configure(text="Verify failed.")
            self.set_status("Verify failed.")
            return
        info = result
        lines = [
            f"securestate:         {info.get('securestate') or '<not reported>'}",
            f"current-slot:        {info.get('current-slot') or '<not reported>'}",
            f"iswarrantyvoid:      {info.get('iswarrantyvoid') or '<not reported>'}",
        ]
        self.verify_info_label.configure(text="\n".join(lines))
        for child in self.verify_result_frame.winfo_children():
            child.destroy()
        if info.get("securestate") == "flashing_unlocked":
            self.verified = True
            self._enable(self.reboot_bootloader_btn, False)
            self._enable(self.verify_btn, False)
            self._enable(self.reboot_android_btn, True)
            self._enable(self.close_btn, True)
            panel = self._make_panel(self.verify_result_frame, bg=GREEN_BG,
                                     border="#2f6f2f", thickness=2)
            panel.pack(fill="x")
            tk.Label(panel, text="VERIFIED - securestate is flashing_unlocked",
                     bg=GREEN_BG, fg=GREEN, font=self.f_sub, anchor="w",
                     padx=10, pady=4).pack(fill="x")
            self._label(panel,
                        "The bootloader unlock is persistent.\n\n"
                        "Android will start at the setup wizard because userdata and\n"
                        "metadata were erased. ADB is off until you finish setup and\n"
                        "enable Developer Options > USB debugging.\n\n"
                        "Redact the serial before posting the log file in the thread.",
                        bg=GREEN_BG, fg=GREEN, padx=10, pady=4).pack(fill="x")
            self.set_status("VERIFIED: flashing_unlocked.")
        else:
            state = info.get("securestate")
            panel = self._make_panel(self.verify_result_frame, bg=RED_BG,
                                     border=RED, thickness=2)
            panel.pack(fill="x")
            tk.Label(panel, text=f"NOT UNLOCKED - securestate: {state}",
                     bg=RED_BG, fg=RED, font=self.f_sub, anchor="w",
                     padx=10, pady=4).pack(fill="x")
            self._label(panel,
                        "fastboot does not report flashing_unlocked. Do not run the\n"
                        "exploit again blindly. Check the fastboot output in the log,\n"
                        "check the USB cable, and post the log if you want help.",
                        bg=RED_BG, fg=RED, padx=10, pady=4).pack(fill="x")
            self.set_status(f"Not unlocked (securestate: {state}).")

    def on_reboot_android(self) -> None:
        if self.busy:
            return
        self._enable(self.reboot_android_btn, False)
        self.set_status("Rebooting to Android...")

        def work():
            rc, out = self.backend.reboot_system()
            return {"rc": rc}

        self._run_worker(work, self._on_reboot_android_done)

    def _on_reboot_android_done(self, result, exc: Optional[Exception]) -> None:
        if exc:
            self.set_status("Reboot command failed - check the output.")
            self._enable(self.reboot_android_btn, True)
            return
        self.set_status("Reboot command sent. Android will start at the setup wizard.")
        self._enable(self.reboot_android_btn, False)

    def _on_close(self) -> None:
        self._closed = True
        try:
            self.root.after_cancel(self._poll_id)
        except Exception:
            pass
        if self.log:
            try:
                self.log.write(f"# closed {datetime.now(timezone.utc).isoformat()}")
                self.log.close()
            except Exception:
                pass
        try:
            self.root.destroy()
        except Exception:
            pass


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Guided GUI for the fogona ABL CmdFlash bootloader unlock.")
    parser.add_argument("--demo", "--simulate", dest="demo", action="store_true",
                        help="test build: simulate fastboot and never touch a phone")
    parser.add_argument("--scenario", default="tested",
                        choices=list(SCENARIOS.keys()),
                        help="demo scenario (default: tested)")
    parser.add_argument("--fastboot", default=None,
                        help="path to fastboot executable (default: PATH or next to exe)")
    parser.add_argument("--log-dir", default=None,
                        help="directory for GUI session logs")
    args = parser.parse_args(argv)
    if tk is None:
        print("ERROR: tkinter is not available in this Python installation.", file=sys.stderr)
        return 1
    root = tk.Tk()
    app = UnlockApp(root, demo=args.demo, scenario=args.scenario,
                    fastboot=args.fastboot,
                    log_dir=Path(args.log_dir) if args.log_dir else None)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
