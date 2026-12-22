# XDA post draft

Suggested thread title:

> **[Guide][Unlock] Moto G Play 2024 (fogona / XT2413-1) bootloader unlock — ABL CmdFlash buffer-swap method**

---

I unlocked the bootloader on my spare **Motorola Moto G Play 2024**
(`fogona`, XT2413-1) **without a Motorola unlock code**. This uses a logic
bug in ABL's `CmdFlash` fastboot handler combined with the `debug_token`
engineering-state post-validator.

**Tested on hardware:** `fogona` XT2413-1, build `U1TFS34.100-35-4-1`, slot
`b`, Cricket CID `0x0033`, UFS storage.

**Statically checked builds:** all 21 distinct `fogona` bootloader builds
available on the public firmware mirror (Android 13 and Android 14 carrier
variants) have the same ABL exploit path. Only `U1TFS34.100-35-4-1` has been
run on a real phone. The other 20 are **statically checked only and UNTESTED on
hardware** — you may try them at your own risk with the untested
acknowledgement, and they may fail, wipe the phone, or brick it unrecoverably.
Full table and residual risks: `docs/BUILD-COMPATIBILITY.md`.

**Code, payloads, GUI, CLI, full write-up and raw test log:**
https://github.com/maexah/moto-abl-bufswap-unlock

> **WARNING — READ BEFORE DOING ANYTHING**
>
> - **This erases `userdata` and `metadata`** when you confirm the unlock.
> - **It permanently unlocks the bootloader** (and may blow the unlock fuse
>   if it is not already blown). There is no undo.
> - **Only `fogona` build `U1TFS34.100-35-4-1` is tested on hardware.**
>   Twenty other Android 13/14 `fogona` builds are statically checked only
>   and untested on a phone; they could fail or leave it unrecoverable.
>   Other Motorola phones and unchecked bootloaders are blocked by the GUI
>   and CLI.
> - Use a device you own and can afford to lose. Back up first.
> - No Motorola firmware binaries are included in the repo.

**Three ways to run it:** manual `fastboot` commands (preferred if you know
what you are doing — raw commands have no built-in guards), the Python CLI
(`abl_bufswap.py`), or the new Tkinter GUI (`abl_bufswap_gui.py`, with a
`--demo` mode to click through the whole flow without a phone). The CLI and
GUI hard-block wrong phones and unchecked builds; the 20 statically checked
builds require `--allow-untested-build` (CLI) or the untested-risk checkbox
(GUI). All paths keep the on-phone confirmation step.

---

## How it works (short version)

ABL's `CmdFlash` handler (`0x1f6c0` in this build) unconditionally swaps the
two fastboot buffer pointers (`0xeb200` ↔ `0xeb208`) when it starts, then
processes the original data buffer. The raw fastboot dispatcher reloads
`[0xeb200]` for its post-validators after the handler returns.

`flash:debug_token` normally calls the signed debug-token verifier
(`0x1b810`) and fails for non-package data. A two-step flash sequence abuses
the swap instead:

1. **Phase A:** flash a tiny non-package blob to `debug_token` → expected
   **FAIL**. `CmdFlash` swaps buffers, fails token validation, and the
   dispatcher clears the alternate buffer (B). The original non-package blob
   (A) is now at `0xeb208`.
2. **Phase B:** flash a minimal valid `SINGLE_N_LONELY` package with an
   **empty `<recipe>`** to `debug_token` → expected **OKAY**. `CmdFlash`
   swaps back (`0xeb200` = A), parses the package without writing any
   partition/DeviceInfo data, and returns success. The `debug_token`
   post-validator (`0x4a380`) reloads `[0xeb200]`, sees the non-package A
   buffer, matches `debug_token`, and calls `0x14af0(1)` → sets RAM state2
   `0x3579`.
3. **`fastboot oem unlock` with no code:** state2 makes ABL skip the 20-byte
   unlock-code check and enter the normal unlock flow. You still get the
   on-screen confirmation, and confirming erases userdata/metadata and
   persists the unlocked state.

Phases A and B are **RAM-only** and perform no partition or DeviceInfo
writes. The persistent changes happen only when you confirm the unlock on
the phone.

Full address-level analysis:
[`docs/TECHNICAL-WRITEUP.md`](https://github.com/maexah/moto-abl-bufswap-unlock/blob/main/docs/TECHNICAL-WRITEUP.md)

---

## Requirements

- Linux/macOS/Windows host (manual commands need only fastboot; the CLI needs
  Python 3.8+ standard library; the GUI needs Python + Tkinter or a packaged
  GUI build)
- Android platform-tools (`adb` + `fastboot`)
- USB cable, charged device; Motorola USB driver on Windows if needed
- Moto G Play 2024 `fogona` (`getvar product` = `fogona` / `fogona_g`) on one
  of the 21 checked builds in `docs/BUILD-COMPATIBILITY.md`. Only
  `U1TFS34.100-35-4-1` is hardware-tested; the other 20 are statically
  checked only and untested on hardware.

## Step-by-step

### 1. Clone and verify

```bash
git clone https://github.com/maexah/moto-abl-bufswap-unlock.git
cd moto-abl-bufswap-unlock

python3 -m unittest discover -s tests -v
python3 abl_bufswap.py build
# try the GUI with no phone attached:
python3 abl_bufswap_gui.py --demo
```

Expected payload hashes:

```text
e075f2f51cad23d0537186cfcd50f911ea954f9c2e32a437f45327f1b7899bbb  payloads/nonpkg_A.bin
1dd72227508ca33b74a35bac40a0b8cf6d27dd25abb1bd53817930d6da85c9c3  payloads/pkg_empty_recipe.bin
```

### 2. Back up and boot to fastboot

Back up anything important from Android first. Then either:

```bash
adb -s <SERIAL> reboot bootloader
```

or power off and boot to fastboot with the phone's key combo. Confirm:

```bash
fastboot devices
```

### 3. Check baseline state

```bash
python3 abl_bufswap.py check --serial <SERIAL>
```

Expected:

```text
product: fogona
securestate: oem_locked
version-bootloader: MBM-3.0-fogona-8a6797a117f-240930-U1TFS34.100-35-4-1-21139
current-slot: b
iswarrantyvoid: yes
verdict: tested
```

`check` prints `checked_untested` for the 20 statically checked builds (then
`exploit`/`unlock` need `--allow-untested-build`), and `wrong_device` /
`unknown_bootloader` / `unlocked` / `bad_state` when the gate blocks. The GUI
shows the same warning with a required checkbox.

### 4. Run Phase A + Phase B (RAM-only)

```bash
python3 abl_bufswap.py exploit --serial <SERIAL>
# on a statically checked but hardware-untested build, only after accepting the risk:
python3 abl_bufswap.py exploit --serial <SERIAL> --allow-untested-build
```

You should see output like:

```text
Writing 'debug_token'         FAILED (remote: '')     # Phase A expected FAIL
...
Writing 'debug_token'         (bootloader) Validating 'empty.recipe.xml'
                              (bootloader) Committing 'empty.recipe.xml'
OKAY                                                  # Phase B expected OKAY
```

Do **not** reboot between Phase A and Phase B. If Phase A returns `OKAY`
instead of `FAILED`, stop and inspect; do not run unlock blindly.

### 5. Unlock (wipes data + on-device confirmation)

```bash
python3 abl_bufswap.py unlock --serial <SERIAL> --confirm-data-wipe
# add --allow-untested-build on a statically checked but untested build
```

The command blocks while the phone shows the confirmation screen.

**On the phone:**

1. Use **Volume keys** to move the `>` marker to **`UNLOCK THE BOOTLOADER`**.
2. Press **Power** to confirm.
3. Do not choose `DO NOT UNLOCK THE BOOTLOADER` unless you want to abort.

Expected bootloader output:

```text
(bootloader) Bootloader is unlocked!
OKAY
```

### 6. Reboot and verify persistence

```bash
fastboot -s <SERIAL> reboot bootloader
# wait for fastboot to reconnect, then:
python3 abl_bufswap.py verify --serial <SERIAL>
```

Expected:

```text
securestate: flashing_unlocked
current-slot: b
iswarrantyvoid: yes
VERIFIED: securestate is flashing_unlocked (persistent unlock).
```

Then reboot to Android:

```bash
fastboot -s <SERIAL> reboot
```

Because userdata was erased, Android starts at the setup wizard. ADB is not
available until you enable Developer Options + USB debugging after setup.

---

## Manual fastboot commands (preferred if you know what you are doing)

Raw `fastboot` commands have no GUI/CLI guards, so verify every step yourself.
These work for the 21 checked `fogona` builds; only `35-4-1` is hardware-tested,
the other 20 are statically checked only and may fail or brick the phone. Do
not run them on another Motorola model or an unchecked bootloader build.

```bash
fastboot devices
fastboot -s <SERIAL> getvar product             # must be fogona / fogona_g
fastboot -s <SERIAL> getvar version-bootloader  # must match docs/BUILD-COMPATIBILITY.md
fastboot -s <SERIAL> getvar securestate         # must be oem_locked
fastboot -s <SERIAL> flash debug_token payloads/nonpkg_A.bin
# expected FAILED; do not continue if it succeeds
fastboot -s <SERIAL> flash debug_token payloads/pkg_empty_recipe.bin
# expected OKAY with Validating/Committing empty.recipe.xml
fastboot -s <SERIAL> oem unlock
# select UNLOCK THE BOOTLOADER + Power
fastboot -s <SERIAL> reboot bootloader
fastboot -s <SERIAL> getvar securestate   # expect flashing_unlocked
```

If Phase A returns `OKAY` or Phase B fails, reboot and stop. Do not reboot
between the two `flash debug_token` commands.

---

## Verified result on the test unit

```text
baseline:  securestate: oem_locked
Phase A:   FAILED (remote: '')
Phase B:   OKAY  (Validating/Committing 'empty.recipe.xml')
Phase C:   (bootloader) Bootloader is unlocked! / OKAY
rebooted:  securestate: flashing_unlocked
```

The phone rebooted into Android/MTP mode afterward. The full redacted
transcript is in the repo under `evidence/run-2026-12-18.log`.

## FAQ / notes

- **`Warning: skip copying debug_token image avb footer (debug_token
  partition size: 0...)`** — normal. There is no GPT `debug_token`
  partition; ABL has a special-case name handler.
- **`oem unlock` prints `usage: fastboot oem unlock < unlock code >`** —
  state2 was not set (e.g., Phase B failed or you rebooted between phases).
  Start again from Phase A without rebooting.
- **ADB missing after unlock** — expected while Android is at fresh-setup
  with USB debugging off.
- **Will this work on other Moto devices/builds?** Not other phones: the GUI/CLI hard-block anything whose `product` is not `fogona`. For this phone, all 21 available Android 13/14 `fogona` bootloader builds were statically checked and accepted; only `35-4-1` is hardware-tested, the other 20 are untested and require the untested-risk acknowledgement. Unchecked builds and other models are blocked; post your `version-bootloader` in the thread if it is not in the compatibility table.
- **Data safety:** `exploit` only changes RAM; `unlock` is the permanent,
  destructive step. The CLI refuses `unlock` unless `--confirm-data-wipe` is
  supplied (plus `--allow-untested-build` on untested builds) and never
  automates the on-screen button press. The GUI requires checkboxes and typing
  `UNLOCK` before the final button is enabled, and still leaves the physical
  Volume/Power confirmation to you. Manual commands have no gates: verify
  `product`, `version-bootloader` and every output yourself.

## Credits / license

Research, tooling, and write-up: **Alexah Woods (`maexah`)**.
Released under the MIT License. This is an independent research project,
not affiliated with Motorola or Lenovo. Use responsibly and only on devices
you own.
