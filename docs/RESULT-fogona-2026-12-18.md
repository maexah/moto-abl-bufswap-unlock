# Result — `fogona` test unit (2026-12-18)

## Target

| Field | Value |
|---|---|
| Model | Motorola Moto G Play 2024 (`fogona`, XT2413-1) |
| Serial | redacted for public release |
| Build | `U1TFS34.100-35-4-1` |
| Slot | `b` |
| SoC | Qualcomm SM6225 / Snapdragon 680 4G (`bengal`) |
| Storage | UFS (`sda` under `4804000.ufshc`) |

## Prior state

- Fuse index 2 bit 1 was already blown via a fresh `prov` TA instance:
  `Prov_WriteFuse(2,2)` returned status 0, `ReadFuse(2)` changed `1 → 3`.
- A prior raw `devinfo[0x9B]=0` edit was ignored on the secure path because
  keymaster/RPMB DeviceInfo still had `record[7]=1`.
- `fastboot getvar securestate` was `oem_locked`, `current-slot: b`,
  `iswarrantyvoid: yes`; Android was rooted with the GhostLock/temp-root
  channel for earlier research.

## Live run

Host transcript: [`evidence/run-2026-12-18.log`](../evidence/run-2026-12-18.log)
(serial redacted for public release; the unmodified raw transcript is kept in
the private research archive). Timestamps in the transcript are UTC
`2026-12-19 01:10Z` (evening of 2026-12-18 local session).

### Baseline

```text
securestate: oem_locked
current-slot: b
iswarrantyvoid: yes
```

### Phase A — `fastboot flash debug_token nonpkg_A.bin`

```text
Sending 'debug_token' (0 KB)  OKAY
Writing 'debug_token'         FAILED (remote: '')
exit=1
```

Expected failure. ABL `CmdFlash` swapped fastboot buffers, failed the
debug-token check (`0x1b810`), and the dispatcher cleared the alternate
buffer while leaving the non-package A buffer at `0xeb208`.

### Phase B — `fastboot flash debug_token pkg_empty_recipe.bin`

```text
Sending 'debug_token' (13 KB)  OKAY
Writing 'debug_token'           (bootloader) Validating 'empty.recipe.xml'
                                (bootloader) Committing 'empty.recipe.xml'
OKAY [  0.009s]
exit=0
```

The minimal `SINGLE_N_LONELY` package (0x3500 bytes, SHA-256
`1dd72227508ca33b74a35bac40a0b8cf6d27dd25abb1bd53817930d6da85c9c3`)
parsed with zero partition/DeviceInfo writes and returned 1. The
post-validator `0x4a380` saw the non-package buffer at `0xeb200` and called
`0x14af0(1)`, setting RAM state2 `[0xea000+0xe48]=0x3579`.

### Phase C — `fastboot oem unlock` (no unlock code)

On-device confirmation screen was accepted with Volume keys (select
`UNLOCK THE BOOTLOADER`) and Power:

```text
(bootloader) Bootloader is unlocked!
OKAY [  6.017s]
exit=0
```

ABL erased `userdata` + `metadata`, repeated the fuse-2 write, persisted
DeviceInfo `record[7]=record[8]=0` via keymaster, and set state `0x77ee`.

### Persistence verification

Rebooted to bootloader:

```text
securestate: flashing_unlocked
current-slot: b
iswarrantyvoid: yes
```

Then `fastboot reboot` rebooted the phone; it enumerated as Motorola USB
`22b8:2e82` (Android/MTP mode). ADB did not come up because userdata was
wiped and USB debugging was off/unauthorized, so Android
`ro.boot.flash.locked` / `ro.boot.verifiedbootstate` were not read. The
`securestate: flashing_unlocked` after reboot is the authoritative
persistence proof.

## Payload hashes

```text
e075f2f51cad23d0537186cfcd50f911ea954f9c2e32a437f45327f1b7899bbb  payloads/nonpkg_A.bin
1dd72227508ca33b74a35bac40a0b8cf6d27dd25abb1bd53817930d6da85c9c3  payloads/pkg_empty_recipe.bin
```

## Outcome

- **Bootloader persistently unlocked** (`flashing_unlocked`).
- **Userdata and metadata erased** by the unlock flow.
- Device functional and rebooting into Android/MTP mode.
- Verified research chain, reproducible from host scripts and payloads in
  this repository.
