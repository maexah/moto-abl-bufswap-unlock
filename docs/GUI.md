# GUI front-end (`abl_bufswap_gui.py`)

The Tkinter GUI wraps the same payload builder and fastboot commands as the
CLI in a five-step wizard. It is an alternative to the CLI and manual
commands, not a replacement for them: manual fastboot commands remain the
preferred path when you know exactly what you are doing.

## Run the test build (no phone)

```bash
python3 abl_bufswap_gui.py --demo
```

`--demo` never calls `fastboot` and never contacts USB. The scenario menu in
the window switches between:

1. Tested `35-4-1` full unlock
2. Checked `35-14-1-23` (statically checked only) full unlock
3. Checked Android 13 build (statically checked only) full unlock
4. Already unlocked
5. Phase A returns `OKAY` (safety stop)
6. Phase B fails (safety stop)
7. Different Motorola phone (wrong `product`, hard stop)
8. Unchecked fogona bootloader (hard stop)

`preview/gui-test-build.html` is a static click-through version of the same
screens for browser review.

## Run live (talks to the connected phone)

```bash
python3 abl_bufswap_gui.py
```

Requirements: Python 3.8+ with Tkinter, and `fastboot` on `PATH` (or
`fastboot.exe`/`fastboot` next to the executable, or `--fastboot PATH`).
The GUI logs each run to `logs/gui-*.log` in a source checkout, or
`~/MotoFogonaUnlock-logs/` when packaged as a frozen executable.

## Safety gates

The GUI applies the same allowlist as the CLI (`abl_compat.py`,
`docs/BUILD-COMPATIBILITY.md`):

- `product` must be `fogona`/`fogona_g`; any other phone is blocked before
  Phase A/B.
- `version-bootloader` must be one of the 21 checked MBM strings. The tested
  `U1TFS34.100-35-4-1` proceeds normally; the other 20 statically checked
  builds show an amber warning and require the untested-risk checkbox.
  Anything else is blocked.
- `securestate` must be `oem_locked`; `flashing_unlocked` stops as already
  unlocked; other values are blocked.
- Phase A must print `FAILED` and Phase B must print `OKAY` before the unlock
  step is reachable.
- Unlock requires the checkbox + typing `UNLOCK`; the phone's physical
  Volume/Power confirmation still has to be pressed by a human.

The GUI has not been tested against a real phone end-to-end; only the
simulation backend and shared payload/CLI logic have been tested. Treat live
GUI use with the same caution as the CLI.

## Packaging notes

A GitHub Actions workflow (`.github/workflows/build-gui.yml`) builds PyInstaller
artifacts for Windows, Linux and macOS via `workflow_dispatch` (and attaches
them to a release on a `v*` tag). Things to know:

- Binaries are unsigned: Windows SmartScreen and macOS Gatekeeper will warn;
  on macOS use right-click Open or sign/notarize if you have a certificate.
- `fastboot` is **not bundled**; users still need Android platform-tools
  installed or placed next to the GUI executable.
- Windows still needs the Motorola USB driver if fastboot cannot see the
  phone; Linux needs fastboot udev permissions.
- PyInstaller one-file builds can trigger antivirus false positives; publish
  checksums from the release and build provenance if distributing widely.
- Manual fastboot commands and the CLI remain available and preferred for
  users who want to verify every step themselves.
