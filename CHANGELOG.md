# Changelog

## 1.0.0 — 2026-12-18

- Initial public release of the Moto G Play 2024 (`fogona`) ABL `CmdFlash`
  buffer-swap bootloader unlock.
- Added reusable CLI: `build`, `check`, `exploit`, `unlock`, `verify`,
  including `--dry-run`, timestamped append-only logs, payload validation,
  and a `--confirm-data-wipe` guard.
- Added deterministic payload builder and committed payloads:
  - `nonpkg_A.bin` — SHA-256
    `e075f2f51cad23d0537186cfcd50f911ea954f9c2e32a437f45327f1b7899bbb`
  - `pkg_empty_recipe.bin` — SHA-256
    `1dd72227508ca33b74a35bac40a0b8cf6d27dd25abb1bd53817930d6da85c9c3`
- Added offline test suite (11 tests), technical write-up, safety/recovery
  guide, tested-device result, redacted evidence transcript, and XDA post
  draft.
- Verified on the spare `fogona` XT2413-1 test unit: `securestate:
  oem_locked` → `flashing_unlocked` across reboot.
