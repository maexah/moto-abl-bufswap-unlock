# XDA post draft

Suggested thread title:

> **[Guide][Unlock] Moto G Play 2024 (fogona / XT2413-1) bootloader unlock — ABL CmdFlash buffer-swap method**

---

I unlocked the bootloader on my spare **Motorola Moto G Play 2024**
(`fogona`, XT2413-1) **without a Motorola unlock code**. This uses a logic
bug in ABL's `CmdFlash` fastboot handler combined with the `debug_token`
engineering-state post-validator.

**Tested on:** `fogona` XT2413-1, build `U1TFS34.100-35-4-1`, slot `b`,
Cricket CID `0x0033`, UFS storage.

**Code, payloads, full write-up and raw test log:**
https://github.com/maexah/moto-abl-bufswap-unlock

> **WARNING — READ BEFORE DOING ANYTHING**
>
> - **This erases `userdata` and `metadata`** when you confirm the unlock.
> - **It permanently unlocks the bootloader** (and may blow the unlock fuse
>   if it is not already blown). There is no undo.
> - **It is only tested on `fogona` build `U1TFS34.100-35-4-1`.** Other
>   builds/models may have different ABL code and could fail or brick.
> - Use a device you own and can afford to lose. Back up first.
> - No Motorola firmware binaries are included in the repo.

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

- Linux/macOS host (or any environment with Python and `fastboot`)
- Python 3.8+ (standard library only)
- Android platform-tools (`adb` + `fastboot`)
- USB cable, charged device
- Moto G Play 2024 `fogona` on `U1TFS34.100-35-4-1` (other builds not tested)

## Step-by-step

### 1. Clone and verify

```bash
git clone https://github.com/maexah/moto-abl-bufswap-unlock.git
cd moto-abl-bufswap-unlock

python3 -m unittest discover -s tests -v
python3 abl_bufswap.py build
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
securestate: oem_locked
current-slot: b
iswarrantyvoid: yes
```

### 4. Run Phase A + Phase B (RAM-only)

```bash
python3 abl_bufswap.py exploit --serial <SERIAL>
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

## Manual fastboot equivalent

```bash
fastboot -s <SERIAL> getvar securestate
fastboot -s <SERIAL> flash debug_token payloads/nonpkg_A.bin
# expected FAILED
fastboot -s <SERIAL> flash debug_token payloads/pkg_empty_recipe.bin
# expected OKAY
fastboot -s <SERIAL> oem unlock
# select UNLOCK THE BOOTLOADER + Power
fastboot -s <SERIAL> reboot bootloader
fastboot -s <SERIAL> getvar securestate   # expect flashing_unlocked
```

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
- **Will this work on other Moto devices/builds?** Not automatically. The
  repo includes a porting checklist; verify the same ABL branch structure
  before testing. Do not blindly run on a daily driver.
- **Data safety:** `exploit` only changes RAM; `unlock` is the permanent,
  destructive step. The CLI refuses `unlock` unless `--confirm-data-wipe` is
  supplied and never automates the on-screen button press.

## Credits / license

Research, tooling, and write-up: **Alexah Woods (`maexah`)**.
Released under the MIT License. This is an independent research project,
not affiliated with Motorola or Lenovo. Use responsibly and only on devices
you own.
