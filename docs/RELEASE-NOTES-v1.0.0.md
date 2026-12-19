# moto-abl-bufswap-unlock v1.0.0

First public release of a reproducible bootloader unlock for the Motorola
Moto G Play 2024 (`fogona`, XT2413-1) using the ABL `CmdFlash` fastboot
buffer-swap bug.

## Verified result

- Tested on `fogona` XT2413-1, build `U1TFS34.100-35-4-1`, slot `b`, UFS.
- Baseline `securestate: oem_locked`.
- Phase A (`flash debug_token nonpkg_A.bin`) → expected `FAILED`.
- Phase B (`flash debug_token pkg_empty_recipe.bin`, empty-recipe
  `SINGLE_N_LONELY` package) → `OKAY`, no partition/DeviceInfo writes.
- `fastboot oem unlock` with no code + on-device `UNLOCK THE BOOTLOADER`
  confirmation → `Bootloader is unlocked!`.
- After `fastboot reboot bootloader`: `securestate: flashing_unlocked`.

## Included

- `abl_bufswap.py` CLI: `build`, `check`, `exploit`, `unlock`, `verify`.
- Deterministic payload builder + verified payloads:
  - `nonpkg_A.bin` — SHA-256
    `e075f2f51cad23d0537186cfcd50f911ea954f9c2e32a437f45327f1b7899bbb`
  - `pkg_empty_recipe.bin` — SHA-256
    `1dd72227508ca33b74a35bac40a0b8cf6d27dd25abb1bd53817930d6da85c9c3`
- Address-level technical write-up, safety/recovery guide, tested-device
  result, redacted evidence transcript, XDA post draft (Markdown + BBCode),
  offline test suite, CI workflow, MIT license.

## Warning

The unlock step erases `userdata` and `metadata` and permanently changes the
bootloader state. Only tested on `fogona` `U1TFS34.100-35-4-1`. Use at your
own risk on devices you own; back up first. No Motorola firmware binaries are
included.
