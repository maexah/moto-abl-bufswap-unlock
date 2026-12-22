# Static compatibility check - all available fogona bootloaders

Date: 2026-12-22. Host-side static analysis only; no device writes.

## Scope

Every fogona (Moto G Play 2024 / XT2413-1, -2, -3, -V) factory firmware package listed on
`mirrors.lolinet.com/firmware/lenomola/2024/fogona/official/` was enumerated: 52 ZIP files
covering 20 build IDs (Android 13 and Android 14 carrier variants). `bootloader.img` from each
build was downloaded (one representative per build; every carrier ZIP of the same build was
confirmed to carry an identical `bootloader.img` CRC, except `U1TF34.100-35` which has two
distinct AMXLA and CC bootloaders, both checked). 21 distinct MBM/ABL builds were extracted
and checked.

## Verdict per build

| Build | Android | MBM Version | ABL size | CmdFlash swap globals | state2 addr | Static result |
|---|---|---|---:|---|---|---|
| `T3TFS33.66-37-2-2-3` | 13 | `MBM-3.0-fogona-b6b9a351004-240725-T3TFS33.66-37-2-2-3-330494` | 1167360 | `0x10a810` <-> `0x10a818` | `0x10a458` | chain present; UNTESTED on hardware |
| `T3TFS33.66-43-1-2` | 13 | `MBM-3.0-fogona-b6b9a351004-240725-T3TFS33.66-43-1-2-ea6c35` | 1167360 | `0x10a810` <-> `0x10a818` | `0x10a458` | chain present; UNTESTED on hardware |
| `T3TFS33.66-56-3` | 13 | `MBM-3.0-fogona-b6b9a351004-240725-T3TFS33.66-56-3-2d71a0` | 1167360 | `0x10a810` <-> `0x10a818` | `0x10a458` | chain present; UNTESTED on hardware |
| `U1TFS34.100-35-5-5-8` | 14 | `MBM-3.0-fogona-a467e03d073d-260622-U1TFS34.100-35-5-5-8-5f991a` | 1028096 | `0xe8208` <-> `0xe8210` | `0xe7e50` | chain present; UNTESTED on hardware |
| `U1TFS34.100-35-5-5-11` | 14 | `MBM-3.0-fogona-a467e03d073d-260924-U1TFS34.100-35-5-5-11-a8ffb5` | 1028096 | `0xe8208` <-> `0xe8210` | `0xe7e50` | chain present; UNTESTED on hardware |
| `U1TFS34.100-35-14-1-21` | 14 | `MBM-3.0-fogona-c4cd6cf87739-260723-U1TFS34.100-35-14-1-21-e7791` | 1028096 | `0xe8208` <-> `0xe8210` | `0xe7e50` | chain present; UNTESTED on hardware |
| `U1TFS34.100-35-14-1-23` | 14 | `MBM-3.0-fogona-c4cd6cf87739-260924-U1TFS34.100-35-14-1-23-b60dc8` | 1028096 | `0xe8208` <-> `0xe8210` | `0xe7e50` | chain present; UNTESTED on hardware |
| `U1TFS34.100-35-14-1-2` | 14 | `MBM-3.0-fogona-8a6797a117f-250708-U1TFS34.100-35-14-1-2-2cb84` | 1036288 | `0xea200` <-> `0xea208` | `0xe9e48` | chain present; UNTESTED on hardware |
| `U1TFS34.100-35-5-5-1` | 14 | `MBM-3.0-fogona-8a6797a117f-250708-U1TFS34.100-35-5-5-1-ffa7d2` | 1036288 | `0xea200` <-> `0xea208` | `0xe9e48` | chain present; UNTESTED on hardware |
| `U1TFS34.100-35-14-1-4` | 14 | `MBM-3.0-fogona-8a6797a117f-250831-U1TFS34.100-35-14-1-4-1ab43` | 1036288 | `0xea200` <-> `0xea208` | `0xe9e48` | chain present; UNTESTED on hardware |
| `U1TFS34.100-35-5-5-2` | 14 | `MBM-3.0-fogona-8a6797a117f-250831-U1TFS34.100-35-5-5-2-431a6` | 1036288 | `0xea200` <-> `0xea208` | `0xe9e48` | chain present; UNTESTED on hardware |
| `U1TF34.100-35` | 14 | `MBM-3.0-fogona-8a6797a117f-240807-U1TF34.100-35-a47e75` | 1040384 | `0xeb200` <-> `0xeb208` | `0xeae48` | chain present; UNTESTED on hardware |
| `U1TF34.100-35-CC` | 14 | `MBM-3.0-fogona-8a6797a117f-240823-U1TF34.100-35-02ab0` | 1040384 | `0xeb200` <-> `0xeb208` | `0xeae48` | chain present; UNTESTED on hardware |
| `U1TFS34.100-35-1` | 14 | `MBM-3.0-fogona-8a6797a117f-240930-U1TFS34.100-35-1-5203b0` | 1040384 | `0xeb200` <-> `0xeb208` | `0xeae48` | chain present; UNTESTED on hardware |
| `U1TFS34.100-35-4-1` | 14 | `MBM-3.0-fogona-8a6797a117f-240930-U1TFS34.100-35-4-1-21139` | 1040384 | `0xeb200` <-> `0xeb208` | `0xeae48` | TESTED on hardware |
| `U1TFS34.100-35-2` | 14 | `MBM-3.0-fogona-8a6797a117f-241126-U1TFS34.100-35-2-6bc15` | 1040384 | `0xeb200` <-> `0xeb208` | `0xeae48` | chain present; UNTESTED on hardware |
| `U1TFS34.100-35-4-4` | 14 | `MBM-3.0-fogona-8a6797a117f-241126-U1TFS34.100-35-4-4-7b2a4` | 1040384 | `0xeb200` <-> `0xeb208` | `0xeae48` | chain present; UNTESTED on hardware |
| `U1TFS34.100-35-3` | 14 | `MBM-3.0-fogona-8a6797a117f-250127-U1TFS34.100-35-3-e4d1f6` | 1040384 | `0xeb200` <-> `0xeb208` | `0xeae48` | chain present; UNTESTED on hardware |
| `U1TFS34.100-35-4-6` | 14 | `MBM-3.0-fogona-8a6797a117f-250127-U1TFS34.100-35-4-6-171a44` | 1040384 | `0xeb200` <-> `0xeb208` | `0xeae48` | chain present; UNTESTED on hardware |
| `U1TFS34.100-35-4` | 14 | `MBM-3.0-fogona-8a6797a117f-250324-U1TFS34.100-35-4-4f3b6f` | 1040384 | `0xeb200` <-> `0xeb208` | `0xeae48` | chain present; UNTESTED on hardware |
| `U1TFS34.100-35-4-8` | 14 | `MBM-3.0-fogona-8a6797a117f-250324-U1TFS34.100-35-4-8-dd1b4` | 1040384 | `0xeb200` <-> `0xeb208` | `0xeae48` | chain present; UNTESTED on hardware |

All 21 builds passed the same static checks:

- `CmdFlash` handler (`0x1f6c0` on Android 14 builds, `0x1f270` on Android 13 builds) swaps the two
  fastboot buffer pointers unconditionally at entry in both flag branches. Swap globals above.
- The fastboot dispatcher reloads the swapped buffer pointer for its post-validators
  (3 load sites verified per build; e.g. `0x1e2a0`, `0x1e2f4`, `0x1e3ac` on Android 14;
  `0x1e0a4`, `0x1e0f8`, `0x1e1a8` on Android 13).
- The `debug_token` pre-validators compare the partition name and return success for `debug_token`.
- The `debug_token` post-validator calls the state setter with `w0=1`; the setter is
  `0x14af0` on Android 14 builds (writes `0x3579` to state2 address above) and `0x14aa0`
  on Android 13 builds (writes `0x3579` to `0x10a458`).
- The `oem unlock` handler tests state2 against `0x3579` and takes the bypass branch that skips the
  unlock-code check (verified per build; all match the tested build structure).
- The package loader accepts the empty-recipe `SINGLE_N_LONELY` package path used by Phase B:
  XML parser, tag regex, compatibility filter and transaction start/commit call structure match
  the tested build (normalized disassembly identical across code families).

## Code families and equivalence

- Android 14 `0xdc000` text family (ABL 1,040,384 bytes): 10 builds - U1TF34.100-35 (AMXLA + CC),
  U1TFS34.100-35-1/-2/-3/-4/-4-1/-4-4/-4-6/-4-8. Normalized disassembly matches the tested
  35-4-1 build exactly; data/string addresses differ only.
- Android 14 `0xdb000` text family (ABL 1,036,288 bytes): 4 builds - 35-14-1-2, 35-14-1-4,
  35-5-5-1, 35-5-5-2. Identical normalized code within the family; exploit path matches.
- Android 14 `0xd9000` text family (ABL 1,028,096 bytes): 4 builds - 35-14-1-21, 35-14-1-23,
  35-5-5-8, 35-5-5-11. Identical normalized code within the family; exploit path matches.
- Android 13 `0xfb000` text family (ABL 1,167,360 bytes): 3 builds - T3TFS33.66-37-2-2-3,
  T3TFS33.66-43-1-2, T3TFS33.66-56-3. Identical normalized code within the family; exploit path
  matches with shifted globals and an older loader layout (same empty-recipe result).

## Other boot-chain components (spot checks)

- XBL `MotStorageDxe` (provides the transaction start/commit protocol used by the empty-recipe
  package path): between Android 13 T3TFS33.66-56-3 and the tested 2024 35-4-1 build the PE code
  is identical; only 266 bytes of embedded Jenkins build path/metadata differ.
- `prov64.mbn`: byte-identical between Android 13 T3TFS33.66-56-3 and the tested 2024 35-4-1 build.
- `uefi_sec.mbn`: 6 bytes differ between those two builds; TZ and keymaster differ in code/metadata
  between Android 13 and Android 14 builds (matching files for their own firmware).
- Earlier representative comparisons (35-4-1, 35-14-1-4, 35-14-1-21, 35-14-1-23) found XBL/TZ/
  keymaster/prov/rpm/hyp changes limited to build metadata/signatures and one TZ parser hardening
  change (2024 to 2025); this audit did not individually diff every other component for every
  carrier build, only their file hashes. The ABL exploit path was checked in all 21 builds.

## Residual risk / limits

- Only `U1TFS34.100-35-4-1` has been run on a real phone (unlock verified persistently).
- The other 20 builds are STATICALLY CHECKED ONLY. The ABL code path is present, but no one has
  run Phase A/B or the unlock on hardware for them. They may fail, leave the phone locked with
  userdata erased, or brick it unrecoverably.
- Android 13 builds ship older TZ/keymaster components than the tested build; the fuse/DeviceInfo
  persistence path after unlock is therefore less certain than on Android 14 builds.
- The GUI only accepts the exact 21 MBM strings above and `fastboot getvar product` = `fogona`
  / `fogona_g`. Other phones and unchecked fogona bootloaders are hard-blocked.
- Users must still acknowledge UNTESTED status, pass Phase A/B (must return FAILED then OKAY),
  type UNLOCK, and confirm on the phone screen. Nothing here is a guarantee.

