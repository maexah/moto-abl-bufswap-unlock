# Technical write-up: ABL `CmdFlash` buffer-swap → `debug_token` state2 bypass

Tested binary: Motorola Moto G Play 2024 (`fogona`, XT2413-1),
build `U1TFS34.100-35-4-1`, ABL extracted as PE32+ AArch64 `abl_pe32.bin`.
On the tested image the PE ImageBase is 0 and `.text`/`.data` RSZ/raw offsets
match their virtual addresses (VA == file offset). Addresses below are
file/VA offsets in that exact ABL image.

## Summary

Two independent weaknesses combine:

1. **Fastboot buffer-swap bug in `CmdFlash` (`0x1f6c0`).** It swaps the two
   fastboot data-buffer globals (`0xeb200` ↔ `0xeb208`) at entry, before
   validating or processing the incoming image. The raw fastboot dispatcher
   (`0x1dda0`) reloads `[0xeb200]` and `[0xeb180]` for its post-validators
   after the handler returns. Therefore a fail-then-success pair of
   `flash:debug_token` commands makes the post-validator see attacker-chosen
   non-package data while a different buffer held the valid package.
2. **Post-validator `0x4a380` sets the `debug_token` engineering state for
   any non-package flash named `debug_token`.** It calls `0x14af0(1)`,
   writing `0x3579` to `0xea000+0xe48` (`state2`). Normally this path is
   unreachable because `CmdFlash` calls the signed-token verifier `0x1b810`
   for non-package `debug_token` data; the buffer swap makes the
   post-validator inspect the *other* buffer, which is non-package, while
   `CmdFlash` successfully parses a benign package from the original buffer
   and returns success.

No signature is forged and no partition is written. The package used in
Phase B contains an empty recipe and starts/commits a zero-entry transaction
with no writes.

---

## 1. `CmdFlash` (`0x1f6c0`)

At entry (`0x1f70c–0x1f7e8`), both `[0xeb218] & 1` branches perform:

```asm
ldr x9,  [eb208]        ; B
ldr x10, [eb200]        ; A
ldr x11, [eb178]        ; current download size
str x9,  [eb200]        ; eb200 = B
str x10, [eb208]        ; eb208 = A
str x11, [eb238]        ; copy size
```

The handler's original data argument is preserved in `x19` (pre-swap
`eb200`, i.e. A) and is what `CmdFlash` later parses. The dispatcher passes
`[eb200]` at call time; after return it reloads `[eb200]` for post-validators
(`0x1e3ac–0x1e3b8`).

Relevant handler branches:

- `0x1f838`: `avb_custom_key` special branch.
- `0x1f86c/0x1f910`: package detection via `FUN_a1fc0`; if package, calls
  `FUN_5d010` (`simg_loadpkg`).
- `0x1f930`: if `simg_loadpkg` returns 1 and the partition name (UTF-16)
  is not `"partition"`, returns 1 at `0x1ff60`.
- Non-package `debug_token` (`0x1fac4`/`0x1fc2c`): calls `0x1b810(data,size)`.
  `0x1b810` requires `size == 0x14c`, the magic `22 ff 11 ee` at `+0x3c`,
  and RSA-2048 verification via `0x6b320` with key `0xe7ad0`. A
  0x100-byte non-package blob fails this and CmdFlash returns 3 via
  `0x1fc38–0x1fc40`.

## 2. Raw dispatcher (`0x1dda0`)

- Validators are stored in doubly-linked lists initialized by `0x4a7a0`.
  Traversal starts at the sentinel Blink and follows `[node+8]`, giving FIFO
  order:
  - pre-validators: `0x49af0`(type 4), `0x49590`(type 3), `0x498c0`(type 1),
    `0x49b50`(type 1), `0x4a700`(type 10);
  - post-validators: `0x4a380`(type 1), `0x4a6c0`(type 1), `0x4a5b0`(type 3).
- The `flash` command table entry (`0xd6698`) has type 1. For type 1:
  - pre order: **`0x498c0` → `0x49b50`**;
  - post order: **`0x4a380` → `0x4a6c0`**.
- Handler call (`0x1e2f4–0x1e300`) uses fresh `[eb200]`/`[eb180]`.
- Handler return 1 goes to post-validators (`0x1e364`); return 3 goes to
  `0x1e3d0`, which executes:
  ```asm
  ldr x0, [eb200]
  cbz x0, ...
  ldr x1, [eb210]        ; buffer half-size
  ...
  blr SetMem(x0, x1, 0)  ; clears the current eb200 buffer
  ```
  then sends `FAIL` (`0xd0d9a`) and returns to the fastboot loop without
  resetting.
- Post-validator calls reload `ldr x1, [x21, #0x200]` (`0x1e3ac`) and
  `ldr w2, [x23, #0x180]` (`0x1e3b0`), i.e. they observe the swapped
  pointers and the latest download size.
- The debug_token/package paths do not set `eb270` ("Last flash failed"
  flag), so the next download is not blocked.

## 3. Validators

### `0x498c0` (flash permission)

1. Checks `FUN_a1fc0(data,size)` for `SINGLE_N_LONELY`; if package, returns 1
   immediately.
2. Otherwise parses the ASCII partition name and returns 1 early for
   `cid_prov`, **`debug_token`** (`0xd238e`), etc.

### `0x49b50` (flash preflash validator)

Parses the partition name and returns 1 early for `cid_prov`,
**`debug_token`**, `avb_custom_key` (no data inspection for those names).

### `0x4a380` (flash post-validator)

1. `a1fc0(data,size)`; if data is a package, returns 1 without action.
2. Parses partition name; compares in order `partition`, `cid_prov`, `cid`,
   `debug_token`.
3. On `debug_token` match (`0x4a4ac`/`0x4a4b4` → `0x4a570`):
   ```asm
   mov w0, #1
   bl 0x14af0
   ```
   `0x14af0(1)` executes `str 0x3579, [0xea000+0xe48]`.

### `0x4a6c0` (second flash post-validator)

Unconditional `mov w0, #1; ret`.

## 4. Empty-recipe package and XML parser

### Package container (`FUN_a1fc0`)

- `0x100`-byte top header starting `SINGLE_N_LONELY\0` (rest zero).
- Repeated file blocks, each:
  - `0x100`-byte header: filename at `+0x00` (max 0x7f), little-endian
    `uint64` size at `+0xf8`, data at `+0x100`.
  - `0x100`-byte header + `align_up(size, 0x1000)` total stride.
  - Entire package size must be at least 0x100 and each block must fit.
- End marker block header starting `LONELY_N_SINGLE\0`.
- `FUN_a2190`/`FUN_a2240` find files by filename. `a2240` writes a NUL over
  the **last byte** of the file, so XML files end with a trailing newline
  (the newline is replaced by NUL; markup stays intact).

The builder emits:

```text
0x0000  SINGLE_N_LONELY top header (0x100)
0x0100  header index.xml             data @0x0200, size 81
0x1200  header bootloader.pkg.xml    data @0x1300, size 85
0x2300  header empty.recipe.xml      data @0x2400, size 41
0x3400  LONELY_N_SINGLE end marker
0x3500  end of file (13,568 bytes)
```

### XML parser (`FUN_5d9f0`, regex at `0x5d9f0`)

The tag regex has four alternatives:

1. self-closing tag **with at least one attribute**: captures tag name and
   attributes (creates a node);
2. XML comment (no capture, ignored);
3. `<?xml version...?>` declaration (no capture, ignored);
4. `<tag>` or `</tag>` open/close tags (no capture groups → no node).

Thus `<recipe>\n</recipe>\n` produces **zero** nodes. Nodes with no
`compatible` attribute are left untouched by the compatibility filter
`0x5dc30`, so `index.xml` can omit `compatible=` to avoid runtime CPU-name
coupling. (`--compatible` is available for a build that requires it.)

### `FUN_5d010` (`simg_loadpkg`)

Flow for a recipe with zero child entries:

1. Parses `index.xml`, finds `<package filename="bootloader.pkg.xml"/>`,
   parses that file, finds `<recipe filename="empty.recipe.xml"/>`, parses
   that file.
2. Validation loop over recipe children is skipped (empty list).
3. Calls `FUN_29810` (transaction start).
4. Commit loop over entries is skipped.
5. Calls `FUN_29868` (transaction commit).
6. If start/commit return 0, increments good-recipe count; final return is 1.

### Transaction implementation (MotStorageDxe)

In the XBL compressed DXE FV, `MotStorageDxe` installs protocol GUID
`8e646e20-f3ec-42a5-8958-97511406cafd` with interface at `0x1c228`:

- method `+0x88` = `0x1e64` → child `0x479c` → `0x3aa4(-1)`
  (transaction start; increments per-LUN counters, returns 0);
- method `+0x90` = `0x1ef4` → child `0x47c4` → `0x3c94(-1)` (commit);
  with no active transaction/writes the commit path reaches `0x3ff8`
  (`cbz w2, 0x4164`) → `mov w0, wzr` (success). The per-LUN GPT save
  `0xd080` is skipped because the cached GPT handle remains `-1`
  (`0x3fa4: cmn w0,#1; b.eq`), since no write-prepare operation cached it.
- method `+0x98` = abort (used only on failure).

So the empty recipe completes with zero disk writes and `0x5d010` returns 1.

## 5. Exact exploit state machine

Let A = `eb200` initial buffer, B = `eb208` initial buffer (UFS split:
`eb200 = base`, `eb208 = base + S/2`; storage type from `0x6c01c`: UFS=1,
EMMC=0, NAND=2, split applies when != 2; tested unit reports UFS via
`/sys/block/sda` under `4804000.ufshc`).

### Phase A: `fastboot flash debug_token nonpkg_A.bin`

1. Download 0x100 bytes of `0x41` into current `eb200` (A).
2. Pre-validators see data A, name `debug_token`: `0x498c0` rejects package
   magic and returns 1 by name; `0x49b50` returns 1 by name.
3. `CmdFlash` receives `x1=A`; swaps `eb200=B`, `eb208=A`.
4. `a1fc0` fails; debug_token non-package branch calls `0x1b810(A,0x100)`;
   magic/size verification fails → 0; `CmdFlash` returns 3.
5. Dispatcher `0x1e3d0` clears `eb200` (B) and sends `FAIL`; A remains
   non-package at `eb208`.
6. `eb270` is not set.

### Phase B: `fastboot flash debug_token pkg_empty_recipe.bin`

1. Download package P (0x3500 bytes) into current `eb200` (B).
2. Pre-validators see B/P:
   - `0x498c0` sees package magic via `a1fc0` → returns 1;
   - `0x49b50` matches `debug_token` → returns 1.
3. `CmdFlash` receives `x1=B`; swaps `eb200=A`, `eb208=B`.
4. `a1fc0(B)` succeeds; `a2130` frees temporary; `5d010(B)` returns 1.
5. `CmdFlash` compares partition name to `"partition"` (no), returns 1.
6. Dispatcher post-validators reload `eb200=A`, `eb180=0x3500`:
   - `0x4a380(A,0x3500)`: `a1fc0` fails (A is `'A'*0x100`), name
     `debug_token` matches → `0x14af0(1)` sets `[0xea000+0xe48]=0x3579`;
     returns 1.
   - `0x4a6c0`: returns 1.
7. Dispatcher sends `OKAY`. State2 is RAM-only.

### Phase C: `fastboot oem unlock` (no code)

With state2 `0x3579`:

- `0x16a90`/`0x16b20` skips the unlock-code argument requirement.
- `0x16d10` reaches the state2 bypass (`0x16de8`/`0x16e10`), skipping
  FRP/CID and code validation.
- `0x37b0c` returns 0 or 2 (never 1), so `0x30ad0(1)` always runs the
  on-device unlock screen: Volume keys select `UNLOCK THE BOOTLOADER`,
  Power confirms.
- Flow: `0x17950` erases `userdata`+`metadata` (Virtual A/B check
  `0xafafc` returns 1 unconditionally) → `0x40740` → `0x40240(2,2)` fuse
  write (if already `ReadFuse(2)=3`, QFPROM write verification checks
  requested bits as a subset of readback; redundant write succeeds) →
  `0x14130` reads 0x18-byte DeviceInfo record → zeros bytes 7 and 8 →
  writes back at `+0x94` → `0x8b6e4` persists via keymaster DeviceInfo write
  (software fuse 1 is clear in fastboot before SendMilestone) → prints
  `Bootloader is unlocked!`, sets state `0x77ee`.
- On next boot, `0x14550` with fuse gate `0x406f0()==1` and `record[7]==0`
  derives `0x77ee`; `securestate` is `flashing_unlocked`.

## 6. Preconditions and limits

- ABL must contain the same `CmdFlash` swap / post-validator reload logic
  and the `debug_token` branch (`0x14af0(1)` on non-package post-validation).
- `boot state [0xea000+e20] == 0` at unlock time (normal locked state).
- The package loader must have working transaction start/commit and allow
  zero-entry recipes.
- On the tested device, `0x3f950` ("prov enabled") returned true; the unlock
  flow's fuse write went through the Qseecom `prov` write path.
- If `state2` is already set, a reboot clears it unless unlock completed
  (do not reboot between Phase A and Phase B/Unlock).
- If the device is already `flashing_unlocked`, re-running is unnecessary.
- Other models/builds require re-verification of offsets and branches; this
  tool is not a generic Qualcomm exploit.
