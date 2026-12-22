# Safety, preflight, and recovery

## Scope

This repository documents and automates a **bootloader unlock** that relies
on an ABL logic bug found in the Motorola Moto G Play 2024 (`fogona`,
XT2413-1/-2/-3/-V). It is intended for the device owner, on a device they can
wipe, recover, or lose.

**Hardware-tested only on `U1TFS34.100-35-4-1`.** All 21 fogona bootloader
builds available on the public firmware mirror were checked statically and
are listed in [`BUILD-COMPATIBILITY.md`](BUILD-COMPATIBILITY.md). The other 20
Android 13/14 builds are **statically checked only and untested on hardware**;
they may fail, leave the phone locked with userdata erased, or brick it
unrecoverably. Android 13 builds also ship older TZ/keymaster components than
the tested build, so persistence after unlock is less certain.

The GUI and CLI hard-block non-fogona phones and unchecked bootloaders; the
20 statically checked builds require an explicit untested-risk acknowledgement
(`--allow-untested-build` in the CLI, a checkbox in the GUI). Manual fastboot
commands have no such enforcement: if you run them manually, check `product`
and `version-bootloader` against the compatibility table yourself. Manual
commands are the preferred path when you know exactly what you are doing.

It is **not** a generic Qualcomm secure-boot bypass. Do not run it on a
device you do not own or on a daily driver without backups and a recovery
plan.

## What changes

| Step | Changes | Persistent? |
|---|---|---|
| `build` | Writes local payload files only | Host files |
| `check`/`verify` | Reads fastboot variables only (product, securestate, version-bootloader, slot, warranty) | No |
| `exploit` preflight | Blocks non-fogona phone, unchecked bootloader, unexpected securestate; requires `--allow-untested-build` on the 20 statically checked builds | No |
| `exploit` Phase A | Fastboot RAM buffers; clears alternate buffer | No (cleared by reboot) |
| `exploit` Phase B | Fastboot RAM state2 `0x3579`; zero partition/DeviceInfo writes | No (cleared by reboot) |
| `unlock --confirm-data-wipe` | Same preflight gate; erases `userdata` + `metadata`; repeats fuse-2 write; writes keymaster DeviceInfo `record[7]=0`; boot state `0x77ee` | **Yes** |

The GUI applies the same gates plus required checkboxes and typed `UNLOCK`
before the unlock button becomes available.

The tested device already had fuse index 2 bit 1 blown (`ReadFuse(2)=3`).
The unlock flow still calls the normal fuse-write path; on units where the
fuse is not yet blown, that write blows it. **The fuse is one-way.**

## Risks

- **Data loss:** `userdata` and `metadata` are erased on unlock. Back up
  photos, documents, authenticator seeds, etc. before starting.
- **Brick / unbootable risk:** The spare test device was explicitly accepted
  as a research risk. A wrong device, modified bootloader, power loss during
  the persistent write, or unusual TZ/keymaster failure can leave the device
  unbootable or locked with wiped data.
- **Warranty / security state:** Bootloader unlock normally shows an unlocked
  warning; verified-boot state becomes orange/yellow; some banking/DRM apps
  may refuse to run.
- **No undo:** Re-locking may be possible depending on firmware/signatures,
  but is not guaranteed or documented here. The QFPROM fuse bit cannot be
  cleared.
- **Untested builds (20 of 21):** Static analysis found the same ABL exploit
  path, but no phone with those builds has been through Phase A/B/unlock.
  A failed unlock can leave the phone locked with userdata erased. On Android
  13 builds the older TZ/keymaster persistence path is not hardware-proven.
- **Manual commands bypass tool guards:** If you run raw fastboot commands,
  the CLI/GUI allowlist cannot stop you. Verify the exact `version-bootloader`
  against `docs/BUILD-COMPATIBILITY.md` before flashing anything.
- **On-device confirmation is required:** `0x30ad0(1)` blocks until a human
  selects `UNLOCK THE BOOTLOADER` and presses Power. The CLI never bypasses
  or automates this confirmation; if you choose `DO NOT UNLOCK`, the flow
  aborts before wiping or persisting unlock (RAM state2 remains only until
  reboot).

## Preflight checklist

1. Confirm the phone model/codename/build:
   - Moto G Play 2024 (`fogona`, XT2413-1/-2/-3/-V); `fastboot getvar product`
     must report `fogona` (or `fogona_g`).
   - Check the exact `fastboot getvar version-bootloader` string against the
     21 allowed MBM strings in [`BUILD-COMPATIBILITY.md`](BUILD-COMPATIBILITY.md).
     `U1TFS34.100-35-4-1` is hardware-tested; the other 20 are statically
     checked only and untested on hardware.
2. Confirm the device is in fastboot and visible with `fastboot devices`.
3. Use `--serial <SERIAL>` to avoid touching a different connected device.
4. Confirm `securestate` is `oem_locked` (or already `flashing_unlocked`, in
   which case no work is needed).
5. Verify payload hashes:
   ```text
   e075f2f51cad23d0537186cfcd50f911ea954f9c2e32a437f45327f1b7899bbb  payloads/nonpkg_A.bin
   1dd72227508ca33b74a35bac40a0b8cf6d27dd25abb1bd53817930d6da85c9c3  payloads/pkg_empty_recipe.bin
   ```
6. Battery charged / USB powered; use a stable USB cable and port.
7. Backups:
   - Back up user data from Android if the phone still boots.
   - Keep stock firmware / `fastboot` restore images available.
   - Before the tested run, stock partition backups were taken; keep your
     own stock fastboot/partition backups for your device. They are not
     included in this repo.
8. Read the on-screen prompt carefully: select **`UNLOCK THE BOOTLOADER`**
   with the Volume keys and press **Power**. If you want to abort, select
   `DO NOT UNLOCK THE BOOTLOADER`.

## Recovery notes

### If the gate says wrong phone / unsupported bootloader / untested

- `wrong_device`: `getvar product` is not `fogona`/`fogona_g`. Stop; nothing
  was written. The exploit is not for other Motorola phones.
- `unknown_bootloader`: the exact `version-bootloader` is not in the 21-build
  table. Stop; nothing was written. Post the string in the thread to have it
  checked. Manual commands are not supported on unchecked builds.
- `checked_untested`: the build is in the table but has never been tested on
  hardware. Re-run with `--allow-untested-build` (CLI) or tick the untested
  checkbox (GUI) only if you accept the risk in this document. On Android 13
  builds, expect extra uncertainty around TZ/keymaster persistence.

### If Phase A or Phase B behaves unexpectedly

- Phases A and B only touch fastboot RAM. Reboot the phone (`fastboot reboot`
  or `fastboot reboot bootloader`) to clear all state, then investigate.
- If Phase A returns `OKAY` instead of `FAILED`, **stop**. Do not run Phase B
  or unlock blindly; the target may have a different ABL or patched state.
- If Phase B returns `FAILED`, no persistent write occurred. Check the log
  and target ABL/package compatibility.

### If `oem unlock` fails after userdata wipe

The normal unlock flow erases `userdata`/`metadata` **before** the fuse write
and DeviceInfo persist. If a later step fails:

- The phone may stay locked with userdata erased.
- Reboot to bootloader and check `fastboot getvar securestate`.
- Restore stock bootloader partitions with signed stock fastboot images if
  available, or use the phone's stock recovery/factory reset path.
- Do not attempt EDL/blankflash unless that path is separately authorized
  and you have a signed programmer/package for the device.
- Preserve any raw logs; the CLI writes new timestamped logs and never
  overwrites old ones.

### If the phone does not enumerate as fastboot after unlock attempt

- Wait for the phone screen to finish; it may show an unlocked-device warning
  or reboot into Android/MTP mode (`22b8:2e82` on the tested device).
- Check `lsusb` and `fastboot devices`; try reconnecting USB.
- If Android boots but ADB is absent, that is expected after a userdata wipe:
  USB debugging is off until Developer Options is enabled.

## Legal / ethical

- Use only on devices you own or are explicitly authorized to modify.
- Do not commit proprietary firmware blobs, personal data, or third-party
  credentials to public repositories. This repository is public under MIT;
  keep private device data and firmware out of it.
- No license for redistribution is granted by this research record.
