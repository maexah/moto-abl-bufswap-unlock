# Payloads

Generated deterministically by `python3 abl_bufswap.py build`.

| File | Size | SHA-256 |
|---|---:|---|
| `nonpkg_A.bin` | 256 bytes | `e075f2f51cad23d0537186cfcd50f911ea954f9c2e32a437f45327f1b7899bbb` |
| `pkg_empty_recipe.bin` | 13,568 bytes | `1dd72227508ca33b74a35bac40a0b8cf6d27dd25abb1bd53817930d6da85c9c3` |

`nonpkg_A.bin`: 0x100 bytes of `0x41` used for Phase A (must not start with
`SINGLE_N_LONELY`).

`pkg_empty_recipe.bin`: minimal `SINGLE_N_LONELY` package:

- `index.xml` (81 bytes) — `<package filename="bootloader.pkg.xml"/>` (no
  `compatible` attribute; use `build --compatible ...` if needed).
- `bootloader.pkg.xml` (85 bytes) — `<recipe filename="empty.recipe.xml"/>`.
- `empty.recipe.xml` (41 bytes) — `<recipe></recipe>` with zero self-closing
  entries, so ABL `0x5d010` starts/commits an empty transaction and returns 1
  with zero writes.
- `LONELY_N_SINGLE` end marker at 0x3400; total size 0x3500.
