# moto-abl-bufswap-unlock

Reproducible **bootloader unlock** for the Motorola Moto G Play 2024
(`fogona`, XT2413-1) using an ABL `CmdFlash` fastboot-buffer swap bug, plus a
reusable CLI for testing devices with the same ABL logic.

**Status: verified success on the spare `fogona` test unit (2026-12-18):**
`fastboot getvar securestate` → `flashing_unlocked` after reboot. See
[`docs/RESULT-fogona-2026-12-18.md`](docs/RESULT-fogona-2026-12-18.md) and
the redacted transcript in
[`evidence/run-2026-12-18.log`](evidence/run-2026-12-18.log). XDA post draft:
[`docs/XDA-POST.md`](docs/XDA-POST.md).
[Latest release](https://github.com/maexah/moto-abl-bufswap-unlock/releases/latest).

## Related project: working custom recovery

Once the bootloader is unlocked, a verified OrangeFox R12.0_0 recovery port for
the same `fogona` / stock Android 14 `U1TFS34.100-35-4-1` build is available at
[maexah/moto-fogona-orangefox-recovery](https://github.com/maexah/moto-fogona-orangefox-recovery).
It has working `/data` metadata + FBE decryption, internal storage, ADB and MTP
(the stock 35-4-1 kernel modules and KeyMint/QSEECom recovery fixes are baked in).

> **Warning:** This is a research/unlock tool for devices you own and can
> afford to wipe or brick. The unlock step **erases userdata and metadata**
> and permanently changes the bootloader unlock state. Read
> [`docs/SAFETY-AND-RECOVERY.md`](docs/SAFETY-AND-RECOVERY.md) before using it
> on any device.

---

## What this does

ABL's `CmdFlash` handler (`0x1f6c0` in the tested `abl_pe32.bin`)
unconditionally swaps the two fastboot buffer pointers (`0xeb200` ↔
`0xeb208`) when it starts, then processes the original `x1` data argument.
The raw fastboot dispatcher reloads `[0xeb200]` after the handler returns for
its post-validators.

That lets us set the `debug_token` engineering flag (`state2 = 0x3579` at
`0xea000+0xe48`) in RAM **without a Motorola-signed debug token**:

1. **Phase A — `flash debug_token nonpkg_A.bin`**: pre-validators pass for
   `debug_token`, `CmdFlash` swaps the buffers, token validation fails, and
   the dispatcher clears the alternate buffer (B). The original buffer A
   remains non-package and is now at `0xeb208` (the post-swap "other"
   buffer).
2. **Phase B — `flash debug_token pkg_empty_recipe.bin`**: download a tiny
   `SINGLE_N_LONELY` package into the current buffer B. Pre-validators pass,
   `CmdFlash` swaps back so `0xeb200` is A, parses the package, and returns 1.
   The package contains an **empty `<recipe>`**, so the transaction layer
   starts/commits with zero writes and does **no partition or DeviceInfo
   writes**. The post-validator `0x4a380` reloads `0xeb200`, sees the
   non-package A, matches `debug_token`, and calls `0x14af0(1)` →
   `state2 = 0x3579`.
3. **Unlock — `fastboot oem unlock` (no code)**: because `state2` is set,
   ABL skips the 20-byte unlock-code check and enters the normal unlock flow:
   physical on-screen confirmation, `userdata`/`metadata` erase, fuse-2 write
   (idempotent if already blown), DeviceInfo record[7]=0 persist via
   keymaster, and boot state `0x77ee`. On next boot the device stays
   `flashing_unlocked`.

Full address-level proof: [`docs/TECHNICAL-WRITEUP.md`](docs/TECHNICAL-WRITEUP.md).

The tested device already had fuse index 2 bit 1 blown (`ReadFuse(2)=3`) from
an earlier step; the raw `devinfo` edit did not persist because the secure
keymaster-backed DeviceInfo record still said `record[7]=1`. The unlock flow
above also handles the fuse write itself on devices where it is still 0.

---

## Requirements

- Linux/macOS host with:
  - Python 3.8+ (standard library only; no pip packages)
  - Android platform-tools (`fastboot`; `adb` only to reboot a running phone
    into bootloader)
- USB cable + charged device
- Fastboot access to the phone
- A device backup plan and acceptance of data wipe / brick risk

## Repository layout

```text
.
├── abl_bufswap.py              # reusable build/check/exploit/unlock/verify CLI
├── payloads/
│   ├── nonpkg_A.bin            # 0x100 'A' control blob
│   └── pkg_empty_recipe.bin    # minimal SINGLE_N_LONELY package (0x3500 bytes)
├── tests/test_payload.py       # offline payload/layout/CLI tests
├── docs/
│   ├── TECHNICAL-WRITEUP.md    # ABL address-level analysis
│   ├── RESULT-fogona-2026-12-18.md  # actual tested-device result
│   ├── SAFETY-AND-RECOVERY.md  # risks, preflight, recovery
│   ├── XDA-POST.md             # XDA-Developers post draft (Markdown)
│   └── XDA-POST-BBCode.txt     # forum-ready BBCode version
├── evidence/run-2026-12-18.log # redacted fastboot transcript from the test unit
├── scripts/make-release.sh     # builds release archives + SHA256SUMS
├── Makefile                    # test/build/dist/clean targets
├── pyproject.toml              # optional `pipx install .` entry point
├── LICENSE                     # MIT
├── CHANGELOG.md
└── logs/                       # tool writes new timestamped run logs here
```

## Step-by-step: unlock a device

### 0. Safety and preflight (do this first)

Read [`docs/SAFETY-AND-RECOVERY.md`](docs/SAFETY-AND-RECOVERY.md). In short:

- This wipes `userdata` and `metadata`.
- A wrong device/ABL version may fail or brick. Verify the target is a device
  you own and can recover or lose.
- Back up anything important on the phone.
- Always pass `--serial <your-serial>` if more than one fastboot device is
  connected.
- The tool **never confirms on-device prompts automatically**; you must press
  the phone's Volume and Power buttons.

### 1. Get the code and verify payloads offline

```bash
git clone https://github.com/maexah/moto-abl-bufswap-unlock.git
cd moto-abl-bufswap-unlock

# Optional: run offline tests and regenerate payloads from source
python3 -m unittest discover -s tests -v   # or: make test
python3 abl_bufswap.py build               # or: make build
```

Release archives can be reproduced from a clean commit with `make dist`
(creates `dist/` plus `SHA256SUMS`). The CLI can also be installed as an
entry point with `pipx install .` (then call `abl-bufswap ...`).

Expected payload hashes:

```text
e075f2f51cad23d0537186cfcd50f911ea954f9c2e32a437f45327f1b7899bbb  payloads/nonpkg_A.bin
1dd72227508ca33b74a35bac40a0b8cf6d27dd25abb1bd53817930d6da85c9c3  payloads/pkg_empty_recipe.bin
```

`build` also validates the package against an offline model of ABL's
`a1fc0` block walk and `0x5d9f0` XML regex.

### 2. Put the phone in fastboot mode

If Android is running and ADB is authorized:

```bash
adb -s <SERIAL> reboot bootloader
```

Or power off and use the phone's fastboot key combo. Verify:

```bash
fastboot devices
```

You should see `<SERIAL>  fastboot`.

### 3. Baseline check (read-only)

```bash
python3 abl_bufswap.py check --serial <SERIAL>
```

Expected baseline on the tested device:

```text
securestate: oem_locked
current-slot: b
iswarrantyvoid: yes
```

`exploit` will refuse to continue unless `securestate` is `oem_locked`
(use `--force` only if you have independently confirmed it is safe).

### 4. Phase A + Phase B: set RAM state2 (no persistent write)

```bash
python3 abl_bufswap.py exploit --serial <SERIAL>
```

What it runs and what you should see:

```text
fastboot -s <SERIAL> getvar securestate        # expect oem_locked
fastboot -s <SERIAL> flash debug_token payloads/nonpkg_A.bin
    -> Sending ... OKAY
    -> Writing 'debug_token' FAILED (remote: '')
    -> exit 1 (THIS FAILURE IS REQUIRED)
fastboot -s <SERIAL> flash debug_token payloads/pkg_empty_recipe.bin
    -> Sending ... OKAY
    -> Writing 'debug_token' ... Validating 'empty.recipe.xml'
    -> Committing 'empty.recipe.xml'
    -> OKAY
    -> exit 0
```

A `Warning: skip copying debug_token image avb footer (debug_token partition
size: 0...)` from the fastboot CLI is normal: the GPT has no `debug_token`
partition; ABL's special-case handler accepts the package path.

If Phase A succeeds instead of failing, or Phase B does not return `OKAY`,
stop and read the error. Phases A/B only affect RAM; rebooting clears any
partial state, and Phase B contains no partition/DeviceInfo writes.

A new timestamped log is written under `logs/`.

### 5. Unlock (erases userdata + metadata)

```bash
python3 abl_bufswap.py unlock --serial <SERIAL> --confirm-data-wipe
```

The command starts `fastboot oem unlock` with no unlock code and blocks while
the phone shows the unlock confirmation screen.

**On the phone:**

1. Use the **Volume keys** to move the `>` marker to
   **`UNLOCK THE BOOTLOADER`**.
2. Press the **Power** button to confirm.
3. Do **not** select `DO NOT UNLOCK THE BOOTLOADER` — that aborts cleanly.

On confirmation, ABL erases `userdata` + `metadata`, writes the unlock state,
and the fastboot output should include:

```text
(bootloader) Bootloader is unlocked!
OKAY
```

### 6. Reboot and verify persistence

```bash
fastboot -s <SERIAL> reboot bootloader
# wait a few seconds for fastboot to reconnect
python3 abl_bufswap.py verify --serial <SERIAL>
```

Expected:

```text
securestate: flashing_unlocked
current-slot: b
iswarrantyvoid: yes
VERIFIED: securestate is flashing_unlocked (persistent unlock).
```

Then boot Android again:

```bash
fastboot -s <SERIAL> reboot
```

Because userdata was erased, Android starts at the setup wizard. USB debugging
is off until you enable Developer Options and USB debugging; ADB will not be
available immediately after the wipe.

---

## Manual fastboot equivalent

If you prefer raw `fastboot` commands without the Python wrapper, the exact
tested sequence is:

```bash
fastboot -s <SERIAL> getvar securestate
fastboot -s <SERIAL> flash debug_token payloads/nonpkg_A.bin
# expected FAILED; do not continue if it succeeds
fastboot -s <SERIAL> flash debug_token payloads/pkg_empty_recipe.bin
# expected OKAY with Validating/Committing empty.recipe.xml
fastboot -s <SERIAL> oem unlock
# select UNLOCK THE BOOTLOADER on the phone, then Power
fastboot -s <SERIAL> reboot bootloader
fastboot -s <SERIAL> getvar securestate   # expect flashing_unlocked
```

Do not reboot between the two `flash debug_token` commands: Phase B relies on
the fastboot buffer pointers left by Phase A.

---

## CLI reference

```text
python3 abl_bufswap.py build [--outdir payloads] [--compatible "protocol:fastboot ..."]
python3 abl_bufswap.py check   [--serial S] [--fastboot PATH] [--log-dir logs]
python3 abl_bufswap.py exploit [--serial S] [--partition debug_token] [--payload-dir payloads] [--force] [--dry-run]
python3 abl_bufswap.py unlock  --confirm-data-wipe [--serial S] [--force] [--dry-run]
python3 abl_bufswap.py verify  [--serial S] [--dry-run]
```

- `--log-dir` writes a **new** timestamped `run-*.log` each run; existing logs
  are never overwritten.
- `--dry-run` prints the planned steps without executing device commands.
- `--compatible VALUE` adds `compatible="..."` to `index.xml`. Omitted by
  default because ABL's `0x5dc30` filter leaves nodes without a `compatible`
  attribute untouched; set it for a build that requires compatible filtering.
- `--partition` defaults to `debug_token`.

## Troubleshooting

| Symptom | Meaning / action |
|---|---|
| `fastboot devices` shows nothing | Phone not in fastboot, cable/port issue, or missing udev permissions. Try another USB port/cable and `fastboot devices`. |
| Phase A returns `OKAY` instead of `FAILED` | Unexpected: device may already have state2 set, a patched ABL, or a different handler. Stop; do not run Phase B/unlock blindly. |
| Phase B returns `FAILED` | No persistent write occurred. Check the log; reboot and retry, or verify target ABL version/package layout. |
| `fastboot flash debug_token` warns `debug_token partition size: 0` | Normal. There is no GPT `debug_token` partition; ABL handles the name specially. |
| `unlock` says refused without `--confirm-data-wipe` | Safety guard. Re-run with the flag once you accept data wipe. |
| `oem unlock` returns usage `oem unlock < unlock code >` | `state2` was not set (Phase B failed or device rebooted between phases). Re-run from Phase A without rebooting. |
| `oem unlock` prints `warranty void fuse fail` | Unlock flow reached the fuse write and it failed. The phone may have wiped userdata already; use stock fastboot recovery. See safety doc. |
| ADB unavailable after unlock | Expected after userdata wipe: Android is at setup wizard and USB debugging is off. Complete setup and enable Developer Options + USB debugging. |
| Phone enumerates as `22b8:2e82` and no ADB | Android/MTP mode; normal after reboot from fastboot on the tested device. |

## Porting / reusing on similar devices

This is not a universal Qualcomm exploit. It targets a specific ABL logic
pattern. Before running on another model/build:

1. Confirm the target ABL has the same structure (offsets will differ):
   - `CmdFlash` equivalent swaps `0xeb200`/`0xeb208` at entry;
   - raw dispatcher reloads the buffer pointer for post-validators;
   - `flash` pre-validators allow a `SINGLE_N_LONELY` package and literal
     `debug_token`;
   - `debug_token` post-validator calls `0x14af0(1)` (sets `state2 = 0x3579`);
   - `0x5d010` XML parser ignores non-self-closing `<recipe>` tags and
     accepts an empty recipe;
   - transaction start/commit return success with zero active writes;
   - unlock flow (`oem unlock`) skips code check when `state2 == 0x3579` and
     still does the normal on-device confirmation + wipe + persist.
2. If the firmware requires `compatible="..."` in `index.xml`, build with
   `--compatible "protocol:fastboot cpu.name:<CPU_NAME>"`.
3. Always test Phases A/B first (RAM only) and verify output (`FAILED` then
   `OKAY`) before running `unlock`.
4. Keep a stock fastboot restore path and backups. Do not commit proprietary
   firmware or personal device data to a public repo.

## Evidence and technical details

- [`docs/TECHNICAL-WRITEUP.md`](docs/TECHNICAL-WRITEUP.md) — exact ABL
  addresses, validator order, package layout, transaction verification, and
  unlock flow.
- [`docs/RESULT-fogona-2026-12-18.md`](docs/RESULT-fogona-2026-12-18.md) —
  tested device, commands, and before/after state.
- [`docs/SAFETY-AND-RECOVERY.md`](docs/SAFETY-AND-RECOVERY.md) — risks,
  preflight checklist, and recovery notes.
- [`evidence/run-2026-12-18.log`](evidence/run-2026-12-18.log) — host
  fastboot transcript from the successful test run (device serial redacted;
  unmodified raw transcript kept in the private research archive).

## License

MIT — see [`LICENSE`](LICENSE). This is independent research and is not
affiliated with Motorola or Lenovo.
