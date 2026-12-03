# 45. USB CDC debug console — `--serial-console` (remote RAM peek/poke + BT-name capture)

> **Status: v2 BUILT + statically verified (oracle / jl_sim 13/13 / vendor-objdump
> round-trip / both suites green). UNTESTED on hardware** — image
> `work/ch45_console.bin` `e7f4c0bf…` staged via `work/ch45_console.sh`, field card
> `work/ch45_consolec.sh`. v1 (`baa45bc2…`) bench-ran 2026-12-03: **all frames silent,
> radio fully healthy** — signature identical to an image without the console
> (`§45.7`), so the console was most likely never actually flashed; v2 adds the user-
> requested `t` liveness command (→ `"OK\n"`) and a card **Step 0** that answers which
> image is on the radio before anything else.
> Chains from [ch. 43](43-usb-cdc-serial-hello.md) (TX emit idiom + context rule) and
> [ch. 44](44-cdc-nor-dump.md) (same cave window, same stage pattern).

## 45.0 The request — §43.13 ideas 1 and 3 ARE the same thing

User: *"§43.13 lists two ideas — 1 (full-duplex debug console) and 3 (RAM/flash peek) —
I don't see the difference, I think they are the same. From the linux side we send a
simple 'command' over the ttyACM0 like 'read <addr> <len>' and we get back the 'raw'
value. Possibly also 'write <addr> <len> <value>' … then we can remote 'watch' variables
and change / set variables to perform more sophisticated debug tasks. … As a trial we
could try to read the name of the connected bluetooth device from Linux."*

Correct: a peek/poke channel **is** the console — one RX command tap + the proven ch. 43
TX emit implements both. Shipped as one patcher option `--serial-console`. The trial
(connected-BT-device name) needed one extra ingredient: the firmware keeps **no
persistent copy** of the remote name (§45.1c), so the console also carries a tiny
name-capture probe on the BT name-result classifier.

## 45.1 Static decode (all vendor-objdump-authoritative, toolchain per ch. 37)

### (a) RX path — the CDC scanner (tap point)

`FUN_01e5c0ac` @`0x01E5C0AC` is the registered CDC receive handler (installed at
`0x01E6E74E: r0 = 0x1E5C0AC; call 0x01E6E5EE` → RAM `0x1AF34`; invoked by
`FUN_01e5bb84` @`0x01E5BB84` from the **precompiled USB-device library task** — the
invoker is referenced only as a table pointer @`0x01E5BB70`). Body (trimmed):

```
01E5C0B8  call 0x021127B4          ; memset(buf, 0, 64)          buf = sp
01E5C0C2  call 0x01E5BC4A          ; n = cdc_read_data(0, buf, 64)
01E5C0C6  dc e9 00 10  r1 = b[sp]  ; *** RX HOOK: 4 B → goto32 cave; resume 0x01E5C0CA
01E5C0CA  04 16        r4 = r0     ; r4 = n
...magic check 5A AA A5 on buf[0..2]; complete frames → dispatcher 0x01E5BFA0;
non-magic bytes accumulate into RAM 0x118C0 (len u8 @0x102F9) and flush the same way.
```

At the hook: `r0 = n` (1..64), `r4 = buf` (scanner's 64 B stack buffer), `r5/r6` dead.
The cave re-executes the displaced `dc e9 00 10` and returns to `0x01E5C0CA`, so the
stock framed protocol is bit-identical afterwards. ASCII/console chunks that are not
magic-framed flow into the stock accumulator harmlessly (vendor never reads it unless a
`5A AA A5` header completes) — but see §45.8 pollution note.

`cdc_read_data` @`0x01E5BC4A(r0=usb_id, r1=buf, r2=len) → r0=n` returns 0 when nothing
is pending; it uses critical sections `0x02001634/0x02001650` and jiffies `0xB344`
waits ⇒ the scanner runs in a **task**, not an ISR.

### (b) TX path — ch. 43 primitive, reused verbatim

`cdc_write_data` @`0x01E5BEF2(r0=usb_id=0, r1=buf, r2=len) → r0=written`. Gates: handle
`[0x102F0+0x168]` (= RAM `0x10458`) == 0 → silent 0; `b[0x1AF88] & 0x12 != 0x12`
(bmTransceiver, host port not open) → silent 0. **Blocking** (`os_mutex_pend`
`0x020029C4`), internal ≤256 B chunk loop via `0x01E5BDD2` — unbounded reply lengths OK.
§43.9 lists the usb task as a blocking-SAFE emit context (proven: key-press, standby
TX-start); the stock framed-response writer `0x01E5E8B2` calls it directly too, though
from the *consumer* task (`0x01E5BF66` posts msg `"DBS"` → queue → `0x01E602E0` →
`0x01E5E8F6` → `0x01E5BEF2` @`0x01E5E8EE`). **We emit directly from the scanner context**
— the one residual risk of this build; bench gate **T0** on the card decides. Fallback
v2 if T0 wedges: post replies through the stock async path `0x01E5BF66` (host strips
`5A AA A5` framing).

### (c) Where the remote BT name lives — nowhere persistent ⇒ capture hook

`_DAT_0000bf4c` is a **function pointer** (classifier `FUN_01e7ec28` installed there),
not a name buffer. Its sole caller is the btstack ACL dispatcher case 7 (name-result):
`(*_DAT_0000bf4c)(name_len, BD_ADDR, name_ptr)` — the event buffer is transient; the
classifier only extracts a *mode* and drops the string. So the console hooks the
classifier's routing-byte store:

```
01E7EC98  52 ee 54 1d  b[r5+212] = r1   ; r5 = 0xB390 → routing byte RAM 0xB464
                                        ; *** NAME HOOK: 4 B → goto32 name_entry
                                        ; resume 0x01E7EC9C
```

Live at the hook: `r0 = b[0x10E00]` (tested by the very next instruction — must be
preserved), `r1 = mode`, `r4 = BD_ADDR`, `r8 = name_len`, `r9 = name_ptr` (the special
early-exit path can leave `r4/r8/r9` garbage → guarded). This is the same JK-3-proven
store site (ch. 39 §39.19).

## 45.2 Wire protocol (binary frames; the helper speaks text)

An ASCII parser cost 1474 B compiled — 5× the cave budget. Final design: **tiny binary
frames on the wire, human text in the Linux helper** `work/ch45_console.py`. All
multi-byte fields little-endian. Any chunk whose first byte is `0x5A` is left
hands-off for the stock protocol.

| frame | bytes | reply |
|---|---|---|
| read | `'r'` `[addr:4]` `[len:4]` — len 1..0x400 | raw `len` bytes (RAM, SFR, or XIP flash — direct loads) |
| write | `'w'` `[addr:4]` `[len:4]` `[data:len]` — len ≤ 55, addr < `0x01E00000` | `"OK\n"` |
| name | `'n'` (1 byte) | 44 B capture block (below) |
| test | `'t'` (1 byte) | `"OK\n"` — liveness test (v2, user-requested) |
| other / invalid | | `"E\n"` |

Capture block @ RAM `0x1C000` (console build owns `0x1C000..0x1C03F`):
`name[32]` NUL-terminated `| BD_ADDR[6] @+32 | pad @+38..40 | mode @+41`; valid ⇔
`name[0] != 0`. Error strings live in the cave (v2 layout): `"OK\n"` @`0x01EA7842`,
`"E\n"` @`0x01EA7846`.

Watch use-case (user's goal): `read 102f0 10` repeatedly, or `read b464 1` to trace the
routing byte; poke experiment knobs with `write`.

## 45.3 Implementation — 293 B compiled-C blob in the ch. 23 cave

Sources in `work/ch45/`: `console.c` (C bodies: `cap_body`, `rx_body`, `wr`, `ld32`) +
`stubs.S` (oracle-syntax entries) + `blob.ld`. Build (ch. 37 toolchain):

```bash
LLVM=/home/stefan/h3plus/pi32v2-llvm-23.1.5-5-linux-x64/bin
$LLVM/clang -target pi32v2 -mcpu=r3 -Oz -mllvm -pi32v2-large-program -nostdlib -c console.c -o console.o
PYTHONPATH=/home/stefan/h3plus/pi32v2-isa python3 -m pi32v2isa as stubs.S -o stubs.o
$LLVM/ld.lld -T blob.ld stubs.o console.o -o console.elf
$LLVM/llvm-objcopy -O binary console.elf console.bin     # 293 B
```

Layout @`0x01EA7722`: `rx_entry` (+0x00) / `name_entry` (+0x16) / `cap_body` (+0x34) /
`rx_body` (+0x86) / `wr` (+0xF6) / `ld32` (+0x108) / strings (+0x11E..0x124); ends
`0x01EA7847`, stock word `f800` @`0x01EA784A` untouched (window hard end `0x01EA7849`).
`blob.ld` needs **`SUBALIGN(2)`** (default 4 shifts `rx_entry` to `0x01EA7724`).
`wr` is `noinline` (inlining duplicated a 6 B `li` per call site, +18 B).

- `rx_entry`: `r5=r0` stash → `rx_body(n, buf=r4)` → restore `r0` → replay `r1=b[sp]` →
  `goto 0x01E5C0CA`. (`rx_body` prologue saves `r4-r6` ⇒ the `r5` stash survives the call.)
- `name_entry`: stash `r0`; `cap_body(len=r8, addr=r4, name=r9, mode=r1)` → restore
  `r0`, reload `r5=0xB390` → replay `b[r5+212]=r1` → `goto 0x01E7EC9C`. `cap_body`
  stores the routing byte **before its guards** (unconditional, exactly like stock), then
  copies name (guarded `len<33 && name<0x01E00000`) + BD_ADDR + mode to `0x1C000`.
- `write` uses vendor `memcpy` `0x021127A8(dst, src, len)`.

Trim story (budget 295 B): ASCII parser 1474 → binary frames −823 → help-in-firmware
dropped (lives in helper) −60 → `memcpy` for `w` −20 → `noinline wr` −18 → dropped
`d[40]/d[42]` + addr-guard rework −12 → **293 B**.

## 45.4 Verification (pre-flash, per AGENTS mandate)

1. **Upstream oracle**: 0 `???` across all 293 B (`pi32v2isa disasm`,
   `work/ch45/oracle.lst`); decode agrees with vendor objdump.
2. **jl_sim** `work/ch45/console_sim.sh` — **12/12 PASS**: `n`→write(0x1C000,44); `r`
   →write(addr,len); len 0/0x401/`n<9`/bad-opcode → `"E\n"`; `0x5A` passthrough (no
   write, resumes `0x01E5C0CA` with `r0=n`); `w` → RAM `0x1C030=deadbeef` + `"OK\n"`
   (via `--patch 0x01EA7804` redirecting the `li r3,0x021127A8` to a seeded 18 B
   memcpy-stub — `0x021127A8` is RAM-resident, not in the flash image); `w` to
   `0x01E00000` refused; `name_entry` full capture (`0x1C000` name, `0x1C020` addr,
   `0x1C029` mode, `0xB464` store, `r0` preserved, resume `0x01E7EC9C`); garbage-`len`
   and app-VA-`name` guards; `r8/r9` preserved. NOTE `r1` is clobbered by `cap_body` —
   legal: `r1` is dead after the stock store (the vendor special path itself enters the
   resume with `r1=6`).
3. **Vendor objdump round-trip** on the spliced image (`work/ch45/splice_check.py`):
   both hook regions + full cave decode clean, resumes instruction-aligned
   (`04 16` @`0x01E5C0CA`, `20 55` @`0x01E7EC9C`), `f800` @`0x01EA784A` intact.
4. **Suites**: `tools/verify_actions.py` 0 failures, `tools/verify_cli.py` FAILURES: 0.
5. **`--show` sweep** clean (no "partly modified") on S1 / hello2 / e7ref / jk18 —
   sibling payloads in the window are recognized as `current`. Pre-existing quirk,
   unrelated to this chapter: `--show` on `work/ch44_nordump.bin` fails app-region
   recognition even with the HEAD tool (composite-overlay build artifact).

## 45.5 Patcher option

`tools/patch_h3plus_firmware_bluetooth.py`: `--serial-console` (UNTESTED), sites
`concave` (293 B @`0x01EA7722`), `rxhook` (`0x01E5C0C6` `dce90010`→`c2ea2c5b`),
`jkhook` state `serialconsole` (`0x01E7EC98` `52ee541d`→`c1ea4e45`). Mutually exclusive
with every other cave-window option (`--serial-hello`, `--nor-dump`, `--bind-c`,
`--jabra-keep`, `--incoming-*`, `--redial-*`, `--led-probe`, `--cmd5-target`,
`--gate-close`, `--r1-*`, `--d1-target-wait`); coexists with all S1 features
(`--bt/--PTT/--PTT2/--OD-PTT/--conn-num/--no-kick/...`). Generic teach loop + sibling
state table keep `--show` honest across all window occupants (lesson §39.19/§44.6).

## 45.6 Build + flash protocol

```bash
python3 tools/patch_h3plus_firmware_bluetooth.py work/ch32_bt_e7.bin work/ch45_console.bin \
  --bt 4 --PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2 --no-kick \
  --force-page-scan --force-role-keep --no-disconnect-13 --no-pairing-kick --serial-console
# sha256 baa45bc210088e8705ae46deaa68c1edfc4bb367366336df2b6ac23d677f1e89
# diff vs S1 = exactly 3 sectors: 0x61000 (rxhook), 0x83000 (namehook), 0xAC000 (cave); 274 B
# uboot 0x0000-0x4FFF == Dumps/dump_pre_ch30.bin  ✔
sudo bash work/ch45_console.sh        # stage: uboot double-assert, sector writes, full readback verify
bash work/ch45_consolec.sh            # field card, T0 gate FIRST
```

Build base is **S1 `work/ch32_bt_e7.bin`**, not stock (S1 carries asm-route artifacts —
`-BT` postfix + relocations — that the patcher does not reproduce; building from stock
adds spurious sector diffs, and S1 has no `--no-cleanup-kick`).

Host helper (Linux, stdlib-only):

```bash
python3 work/ch45_console.py                      # interactive REPL on /dev/ttyACM0
python3 work/ch45_console.py read 102f0 10        # one-shot
python3 work/ch45_console.py name                 # THE TRIAL
```

## 45.7 Field verdict — UNTESTED

| # | gate | expected | result |
|---|---|---|---|
| T0 | `read 102f0 10` reply ≤1 s, radio responsive after | validates blocking `0x01E5BEF2` from scanner ctx | ☐ |
| T1 | RAM + XIP reads (`1c000 2c`, `9b810 14` shows `V1.0.50-BT`) | hexdump correct | ☐ |
| T2 | `write 1c030 deadbeef` + read back | `OK` + value | ☐ |
| T3 | **trial**: connect device → `name` | name + BD_ADDR + mode (TID-PTT `6f:e5:e7:fb:12:4f`) | ☐ |
| T4 | stock framed path hands-off (`5A` chunks) | vendor tool unaffected | ☐ |
| R1 | BT-PTT keys | unchanged | ☐ |
| R2 | no freeze anywhere | — | ☐ |
| R3 | cold-boot auto-reconnect | unchanged | ☐ |

If T0 wedges the radio: emit path is the suspect → v2 = async replies via stock
`0x01E5BF66` post (host strips framing). If T3 shows an empty name: the classifier
never saw a name-result for that device (e.g. reconnect without re-read) — power-cycle
or re-pair to force the name event, then retry.

## 45.8 Risks / notes

- **Blocking write from the USB scanner context** — the only statically-unproven call
  (§45.1b); T0 gate + documented v2 fallback.
- Console bytes still flow into the stock accumulator (`0x118C0`) via the no-magic path;
  harmless unless the vendor `5A AA A5` tool is used concurrently on the same port —
  helper drains noise.
- `write` is write-anywhere-RAM/SFR below `0x01E00000` — deliberate (debugger); a bad
  poke can crash the radio (re-flash is always available: uboot untouched).
- `read` from unmapped addresses reads what the bus returns (no MPU fault class known on
  BR23 XIP for valid flash windows; RAM/SFR windows are safe reads).
- Name capture fires on **name-result events** (pair / reconnect-with-read), not
  continuously; block persists until overwritten.
