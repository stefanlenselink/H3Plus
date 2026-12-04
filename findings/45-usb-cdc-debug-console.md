# 45. USB CDC debug console — `--serial-console` (remote RAM peek + BT-name capture)

> **Status: v3b FIELD-PASSED 2026-12-04 — the console WORKS** (two consecutive `test`
> replies = r7 fix hardware-confirmed; statics: oracle 0 `???` / jl_sim 16/16 /
> vendor-objdump round-trip / both suites green). Remaining open item: name-capture
> trial T3 — **fresh pairing proved NOT to fire the capture** (run #2): incoming joins
> never classify (§30.14.19); decisive trigger = RADIO-ORIGINATED dial (menu Paired→
> Connect with link down) + `read b464 1` routing-byte discriminator, card T3 rewritten.
> Image
> `work/ch45_console.bin` `b0f0402471bea7872fbcd6a0222fe73c5ff138143980bbaa225cf33b3578254b`
> = S1 + 4 sectors `0x61000`+`0x76000`+`0x83000`+`0xAC000` (279 B, uboot equal);
> stage `work/ch45_console.sh`, field card `work/ch45_consolec.sh`, host helper
> `work/ch45_console.py`.
> **v3 `49ebe82d…` FIELD 2026-12-04: FIRST console reply ever** (`test` → `"console alive"`)
> = hook B + task-context emit **HARDWARE-CONFIRMED** — but exactly **ONE command per
> radio boot** (2nd `test` silent; USB replug no help; radio reboot recovers). Root cause
> (disasm-confirmed, §45.1d): the v3 stub stashed `n` in **`r7`**, which is actually the
> loop's flag pointer (loaded once @`0x01E717A6`, loop head `0x01E717AC`, back-edges skip
> the reload) → after the first command the loop read `b[n]` forever. **v3b** stashes in
> `r8` (the loop uses only `r0-r7`) and consumed console frames jump straight to the loop
> head, **skipping the stock 5AAA5 processor `0x01E716CC`** entirely.
> **v1 `baa45bc2…`** (2026-12-03): all-silent bench run, flash status unconfirmed.
> **v2 `e7f4c0bf…`** (added the user-requested `t` liveness command + card Step 0):
> Step 0 + a manual full-chip write CONFIRMED the image was flashed, yet every frame —
> including the 1-byte `t` — got zero replies while the radio app stayed healthy.
> User bench evidence (no dmesg event, no reboot, no wedge, port alive) + this static
> pass (§45.1d) pin the root cause: **the v1/v2 RX tap sits in a scanner callback that
> normal USB mode never invokes** — the live receive path is a polling-loop task
> reading via `cdc_read_data` @`0x01E717D0`. v3 taps **both** paths and drops the `w`
> (write) command to pay for it in the 295 B cave.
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

### (a) RX path 1 — the CDC scanner callback (hook A)

`FUN_01e5c0ac` @`0x01E5C0AC` is a registered CDC receive handler (installed at
`0x01E6E74E: r0 = 0x1E5C0AC; call 0x01E6E5EE` → RAM `0x1AF34`; invoked by
`FUN_01e5bb84` @`0x01E5BB84` from the **precompiled USB-device library** — the
invoker is referenced only as a table pointer @`0x01E5BB70`). Body (trimmed):

```
01E5C0B8  call 0x021127B4          ; memset(buf, 0, 64)          buf = sp
01E5C0C2  call 0x01E5BC4A          ; n = cdc_read_data(0, buf, 64)
01E5C0C6  dc e9 00 10  r1 = b[sp]  ; *** HOOK A: 4 B → goto32 rx_entry; resume 0x01E5C0CA
01E5C0CA  04 16        r4 = r0     ; r4 = n
...magic check 5A AA A5 on buf[0..2]; complete frames → dispatcher 0x01E5BFA0;
non-magic bytes accumulate into RAM 0x118C0 (len u8 @0x102F9) and flush the same way.
```

At the hook: `r0 = n` (1..64), `r4 = buf` (scanner's 64 B stack buffer), `r5/r6` dead.
The stub re-executes the displaced `dc e9 00 10` and returns to `0x01E5C0CA`, so the
stock framed protocol is bit-identical afterwards. **§45.1d showed this scanner is NOT
the receive path in normal USB mode** — hook A is kept because it is the live path in
the other (vendor-tool) mode, but hook B (§45.1d) is what makes the console answer.

`cdc_read_data` @`0x01E5BC4A(r0=usb_id, r1=buf, r2=len) → r0=n` returns 0 when nothing
is pending; it uses critical sections `0x02001634/0x02001650` and jiffies `0xB344`
waits ⇒ task context, not an ISR.

### (b) TX path — ch. 43 primitive, reused verbatim

`cdc_write_data` @`0x01E5BEF2(r0=usb_id=0, r1=buf, r2=len) → r0=written`. Gates: handle
`[0x102F0+0x168]` (= RAM `0x10458`) == 0 → silent 0; `b[0x1AF88] & 0x12 != 0x12`
(bmTransceiver, host port not open) → silent 0. **Blocking** (`os_mutex_pend`
`0x020029C4`), internal ≤256 B chunk loop via `0x01E5BDD2` — unbounded reply lengths OK.
§43.9 lists task contexts (key-press, standby TX-start) as blocking-SAFE emit contexts;
the stock framed-response writer `0x01E5E8B2` calls it directly too, from the *consumer*
task (`0x01E5BF66` posts msg `"DBS"` → queue → `0x01E602E0` → `0x01E5E8F6` →
`0x01E5BEF2` @`0x01E5E8EE`). v3 emits directly from the **polling-loop task** (hook B) —
a normal task with `os_dly(100)` in its loop, the same proven-safe class as hello2's
standby TX-start emit. Bench gate **T0** still decides. Fallback if T0 wedges: post
replies through the stock async path `0x01E5BF66` (host strips `5A AA A5` framing).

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

### (d) ★ Why v2 was silent — normal USB mode never invokes the scanner

v2 was CONFIRMED flashed (manual full-chip `write 0x00000000 work/ch45_console.bin`)
yet totally silent. The user's dmesg experiment killed the crash/deadlock theories:
sending `t` produced **no new dmesg events, no disconnect, no reboot, no wedge** — the
frame simply went nowhere. Static pass on the callback-install chain found **two RX
callback modes**, installed through the same setter `FUN_01e6e5ee` @`0x01E6E5EE`
(`r1=[0x10458]` handle; if 0 return; `[0x1AF34] = r0`):

| install site | callback | role |
|---|---|---|
| `0x01E6E604..0x01E6E614` | `0x01E71816` — sets flag `b[0xB2DC] = 1`, reads nothing | **NOTIFICATION-ONLY** — normal mode |
| `0x01E6E74E` | `0x01E5C0AC` — the scanner (hook A) | the mode v1/v2 wrongly assumed |

In notification mode the data path is a **polling-loop task** `FUN_01e71734`
@`0x01E71734` (`sp += -288`): it registers a 288 B device block (`[0x102F0+452]` =
RAM `0x104C0` = a second device handle), then loops with `os_dly(100)`:

```
01E717A6  r7 = 0xB2DC                       ; loaded ONCE, before loop head 0x01E717AC
01E717AC  memset(sp, 0, 256)                ; call 0x021127B4   <== LOOP HEAD
01E717B8  if (b[0xB2DC] != 1) goto 0x01E717DA   ; no notification → other-device path
01E717C4  r5 = sp; r0 = 0; r2 = 256; r1 = r5
01E717D0  call 0x01E5BC4A                   ; *** n = cdc_read_data(0, sp, 256) — LIVE READ
01E717D4  01 17  r1 = r0.b0 (u)             ; *** HOOK B: 4 B → goto32 rx2_entry
01E717D6  42 21  r2 = 1                     ;      (source tag 1 = this device)
01E717D8  04 8c  goto 0x01E717F2            ; RESUME — r0 = r5; call → stock processor
...alt path 0x01E717DA: r0=[0x104C0]; if 0 → loop; else read OTHER device, source=2
01E716CC  processor(buf, n, source)         ; stock consumer of ALL CDC data
```

`cdc_read_data` has exactly two callers (tools/xref.py): the scanner (`0x01E5C0C2`) and
this loop (`0x01E717D0`). In normal mode the loop is the only reader ⇒ hook B is the
tap that must fire. v3 keeps **both** taps. At hook B: `r0 = n`, `r5 = sp = buf`
(256 B — full frames, never split: FS maxpacket is 64 B and a frame is ≤ 9 B),
`r4 = 0x10F8C` and `r6 = 0x102F0` are LIVE across loop iterations (must survive —
sim-verified C17). The loop body is a normal task ⇒ direct blocking
`cdc_write_data` is in the hello2-proven-safe context class (§43.9/§43.11).

### (e) ★ Why v3 answered exactly ONE command per boot — the `r7` clobber

`r7` is **NOT scratch**: it holds the flag pointer `0xB2DC`, loaded **once** at
`0x01E717A6` — *before* the loop head `0x01E717AC`. Both back-edges (`0x01E717F8`
main-path `goto -78`, and the alt-path `if 0 goto -52`) re-enter at `0x01E717AC` and
**skip the reload**, while `0x01E717C0 r0 = b[r7+0]` reads through it every iteration.
The v3 stub stashed `n` in `r7`, so after the first console command the loop polled
`b[n]` (e.g. `b[1]`) forever: the notification flag was never seen again ⇒ console dead
until reboot. Field signature (2026-12-04): `test` #1 → `"console alive"` — the FIRST
console reply ever, hardware-confirming hook B + task-context emit — then every later
frame silent; USB replug doesn't help (the task keeps running), a radio reboot does.
**v3b fix**: stash `n` in **`r8`** — grep over the whole loop *and* its 288 B init
(§45.1d listing range `0x01E71734..0x01E71810`) shows it uses only `r0-r7`, and the
compiled C bodies preserve `r4-r15` (C-ABI, sim-proven). Additionally the v3b stub
**skips the stock processor for consumed console frames** (jump to the loop head
`0x01E717AC` instead of resuming at `0x01E717D8`): `rx_body` now returns a handled flag,
and console bytes never reach the `5AAA5` framed engine `0x01E716CC` (v2/v3 evidence —
`cat` returning immediately after frames — suggests that engine dislikes non-magic
bytes; stock never sends them). Sim gate C17 asserts `r7=0xB2DC` survives the whole
round trip — the regression lock.

**Frame-splitting note (v2-era analysis, superseded):** with hook B the 256 B buffered
read makes splitting moot; the stateless per-chunk parser is safe as-is.

## 45.2 Wire protocol (binary frames; the helper speaks text)

An ASCII parser cost 1474 B compiled — 5× the cave budget. Final design: **tiny binary
frames on the wire, human text in the Linux helper** `work/ch45_console.py`. All
multi-byte fields little-endian. Any chunk whose first byte is `0x5A` is left
hands-off for the stock protocol.

| frame | bytes | reply |
|---|---|---|
| read | `'r'` `[addr:4]` `[len:4]` — len 1..0x400 | raw `len` bytes (RAM, SFR, or XIP flash — direct loads) |
| name | `'n'` (1 byte) | 44 B capture block (below) |
| test | `'t'` (1 byte) | `"OK\n"` — liveness test (v2, user-requested) |
| other / invalid | | `"E\n"` |

**v3 DROPS the `'w'` (write) frame** (`'w'+addr4+len4+data ≤ 55 B → "OK\n"`): the
second RX tap (§45.1d) had to be paid for inside the 295 B cave and `w` was the
largest removable feature (guard + `li r3,0x021127A8` memcpy + OK send ≈ 45 B).
A v4 could re-add it by inlining `ld32` / dropping `ERRS`; no second ALLZERO cave
exists (only `0x01EA76DE` is ALLZERO across v44/v45/v50 and it carries BT-PTT2).

Capture block @ RAM `0x1C000` (console build owns `0x1C000..0x1C03F`):
`name[32]` NUL-terminated `| BD_ADDR[6] @+32 | pad @+38..40 | mode @+41`; valid ⇔
`name[0] != 0`. Error strings live in the cave (v3b layout): `"OK\n"` @`0x01EA7840`,
`"E\n"` @`0x01EA7844`.

Watch use-case (user's goal): `read 102f0 10` repeatedly, or `read b464 1` to trace the
routing byte.

## 45.3 Implementation — 293 B compiled-C blob in the ch. 23 cave

Sources in `work/ch45/`: `console.c` (C bodies: `cap_body`, `rx_body`, `wr`, `ld32`) +
`stubs.S` (oracle-syntax entries `rx_entry` / `name_entry` / `rx2_entry`) + `blob.ld`.
Build via `bash work/ch45/build.sh` (asserts ≤ 295 B):

```bash
LLVM=/home/stefan/h3plus/pi32v2-llvm-23.1.5-5-linux-x64/bin
$LLVM/clang -target pi32v2 -mcpu=r3 -Oz -mllvm -pi32v2-large-program -nostdlib -c console.c -o console.o
PYTHONPATH=/home/stefan/h3plus/pi32v2-isa python3 -m pi32v2isa as stubs.S -o stubs.o
$LLVM/ld.lld -T blob.ld stubs.o console.o -o console.elf
$LLVM/llvm-objcopy -O binary console.elf console.bin     # 293 B (v3b)
```

Layout @`0x01EA7722` (v3b): `rx_entry` (+0x00) / `name_entry` (+0x16) /
**`rx2_entry` (+0x34)** / `cap_body` (+0x54) / `rx_body` (+0xA6) / `wr` (+0xF6) /
`ld32` (+0x108) / `"OK\n"` (+0x11E = `0x01EA7840`) / `"E\n"` (+0x122 = `0x01EA7844`);
ends `0x01EA7847` — 2 B headroom inside the window (hard end `0x01EA7849`, stock word
`f800` @`0x01EA784A` untouched). Entry offsets are **unchanged since v3**, so all three
hook encodings (`c2ea2c5b` / `c1ea4e45` / `c1eabfaf`) stay valid across the v3b fix.
`blob.ld` needs **`SUBALIGN(2)`** (default 4 shifts `rx_entry` to `0x01EA7724`).
`wr` is `noinline` (inlining duplicated a 6 B `li` per call site, +18 B).

- `rx_entry` (hook A): `r5=r0` stash → `rx_body(n, buf=r4)` → restore `r0` → replay
  `r1=b[sp]` → `goto 0x01E5C0CA`. (`rx_body` prologue saves `r4-r6` ⇒ the `r5` stash
  survives the call.)
- `rx2_entry` (hook B, v3b): `r8=r0` stash n (r8 is dead in the polling loop — §45.1e;
  v3 used `r7` = the one-command-per-boot bug) → `r1=r5` (buf) → `call rx_body` →
  `if (r0 == 0) goto PASS` (pass-through: replay `r1=r0.b0 (u)` + `r2=1` from the
  restored `r8`, `goto 0x01E717D8` = stock path untouched) → consumed: `li
  r3,0x01E717AC; goto r3` = straight back to the loop head, stock processor skipped.
  Bytes `0816 5116 80ea3500 0044 c3ffac17e701 d300`; PASS body `8016 0117 4221
  c3ffd817e701 d300`. `rx_body` returns 1 = consumed (any non-magic chunk with data is
  console traffic — stock never sends non-magic), 0 = pass through. `rx_entry` (hook A)
  ignores the flag — the stock accumulator path there is unchanged.
- `name_entry`: stash `r0`; `cap_body(len=r8, addr=r4, name=r9, mode=r1)` → restore
  `r0`, reload `r5=0xB390` → replay `b[r5+212]=r1` → `goto 0x01E7EC9C`. `cap_body`
  stores the routing byte **before its guards** (unconditional, exactly like stock), then
  copies name (guarded `len<33 && name<0x01E00000`) + BD_ADDR + mode to `0x1C000`.

Trim story (budget 295 B): ASCII parser 1474 → binary frames −823 → help-in-firmware
dropped (lives in helper) −60 → `memcpy` for `w` −20 → `noinline wr` −18 →
`d[40]/d[42]` + addr-guard −12 → v2 293 B (window full) → **v3: `w` dropped −16 net
(add `rx2_entry` +22) → 279 B** → **v3b: handled-flag return + `r8` stash + loop-head
jump +14 → 293 B**. v2 also replaced the `n<9` error guard with the `t`
branch via the memset invariant: the scanner/loop zero the buffer before every
`cdc_read_data`, so a short frame reads `len == 0` and falls through to `"E\n"`.

## 45.4 Verification (pre-flash, per AGENTS mandate)

1. **Upstream oracle**: 0 `???` across all 293 B (`pi32v2isa disasm`,
   `work/ch45/oracle_v3b.lst`); decode agrees with vendor objdump.
2. **jl_sim** `work/ch45/console_sim.sh` — **16/16 PASS**: via `rx_entry`: `n`→
   write(0x1C000,44); `r`→write(addr,len); len 0/0x401/bad-opcode → `"E\n"`; `0x5A`
   passthrough (no write, resumes `0x01E5C0CA` with `r0=n`); `t`→`"OK\n"`;
   `name_entry` full capture (`0x1C000` name, `0x1C020` addr, `0x1C029` mode, `0xB464`
   store, `r0` preserved, resume `0x01E7EC9C`); garbage-`len` and app-VA-`name` guards;
   `r8/r9` preserved. NOTE `r1` is clobbered by `cap_body` — legal: `r1` is dead after
   the stock store (the vendor special path itself enters the resume with `r1=6`).
   Via `rx2_entry`: `t`/`r` frame → write fires; `0x5A` passthrough resumes
   `0x01E717D8` with replayed `r1=n, r2=1` (PASS path intact); **C17 full round trip =
   THE r7-regression gate** (`r` frame with handle `[0x10458]=0` so `cdc_write_data`
   executes as a no-op, `--regs r7=0xB2DC` seeded, consumed frame must stop at the
   **loop head `0x01E717AC`** — stock processor skipped — asserting
   **`r7=0xB2DC`, `r4=0x10F8C`, `r6=0x102F0` all preserved**; v3 failed exactly this,
   the sim caught it because C17 now asserts the register the stub itself writes);
   **C18** `t` consumed → loop head + `r7` preserved.
3. **Vendor objdump round-trip** on the spliced image (`work/ch45/splice_check.py`):
   four regions decode clean — hook A (19 insns, resume `04 16` @`0x01E5C0CA`),
   **hook B (21 insns, resume `04 8c` @`0x01E717D8` aligned)**, name hook (12 insns,
   resume `20 55` @`0x01E7EC9C`), cave code `0x01EA7722..0x01EA7840` (102 insns);
   `f800` @`0x01EA784A` intact.
4. **Suites**: `tools/verify_actions.py` 0 failures, `tools/verify_cli.py` FAILURES: 0.
   Lesson re-learned the hard way (fixes lost to an environment revert): the `concave`
   window participates in `find_app_start` app-region recognition, so **every composite
   window content any option can build must be a taught state** — `inchrdlappswap`
   takes the `_CUR` base (`1052` guard), not `INCHRDL` (`7041`), and `--gate-close` +
   `--cmd5-target` combos need `gated+cmd5target(+d1thunk)` composites. Debug idiom:
   build the failing image, `p.decrypt_rel(raw, 0x5000, p.va_to_off(0x01EA7722), 293)`,
   diff against the taught states.
5. **`--show` sweep** clean (no "partly modified") on the v3b image (all four sites
   TARGET) + S1 / hello2 / e7ref / jk18 — sibling payloads in the window are
   recognized as `current`. Pre-existing quirk, unrelated: `--show` on
   `work/ch44_nordump.bin` fails app-region recognition even with the HEAD tool
   (composite-overlay build artifact).

## 45.5 Patcher option

`tools/patch_h3plus_firmware_bluetooth.py`: `--serial-console` (UNTESTED), sites
`concave` (293 B @`0x01EA7722`), `rxhook` (`0x01E5C0C6` `dce90010`→`c2ea2c5b`),
**`rx2hook` (`0x01E717D4` `01174221`→`c1eabfaf`)**, `jkhook` state `serialconsole`
(`0x01E7EC98` `52ee541d`→`c1ea4e45`). Mutually exclusive with every other cave-window
option (`--serial-hello`, `--nor-dump`, `--bind-c`, `--jabra-keep`, `--incoming-*`,
`--redial-*`, `--led-probe`, `--cmd5-target`, `--gate-close`, `--r1-*`,
`--d1-target-wait`); coexists with all S1 features
(`--bt/--PTT/--PTT2/--OD-PTT/--conn-num/--no-kick/...`). Generic teach loop + sibling
state table keep `--show` honest across all window occupants (lesson §39.19/§44.6).

## 45.6 Build + flash protocol

```bash
python3 tools/patch_h3plus_firmware_bluetooth.py work/ch32_bt_e7.bin work/ch45_console.bin \
  --bt 4 --PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2 --no-kick \
  --force-page-scan --force-role-keep --no-disconnect-13 --no-pairing-kick --serial-console
# sha256 b0f0402471bea7872fbcd6a0222fe73c5ff138143980bbaa225cf33b3578254b
# diff vs S1 = exactly 4 sectors: 0x61000 (rxhook), 0x76000 (rx2hook), 0x83000 (namehook),
#   0xAC000 (cave); 279 B
# uboot 0x0000-0x4FFF == Dumps/dump_pre_ch30.bin  ✔
sudo bash work/ch45_console.sh        # stage: uboot double-assert, sector writes, full readback verify
bash work/ch45_consolec.sh            # field card, T0 = `test` FIRST
```

Build base is **S1 `work/ch32_bt_e7.bin`**, not stock (S1 carries asm-route artifacts —
`-BT` postfix + relocations — that the patcher does not reproduce; building from stock
adds spurious sector diffs, and S1 has no `--no-cleanup-kick`).

Host helper (Linux, stdlib-only; v3b verbs `read`/`name`/`test`/`raw`; `read` refuses
addresses outside RAM `<0x55000` / XIP `0x01E00000..0x01ECFFFF` unless `CH45_FORCE=1` —
unmapped reads reboot the radio, §45.8):

```bash
python3 work/ch45_console.py                      # interactive REPL on /dev/ttyACM0
python3 work/ch45_console.py test                 # liveness: 't' -> "OK\n" <= 1 s
python3 work/ch45_console.py read 102f0 10        # one-shot
python3 work/ch45_console.py name                 # THE TRIAL
```

## 45.7 Field verdict

Ledger:

| run | date | result | log |
|---|---|---|---|
| ch45 card v1 | 2026-12-03 20:04 | T0=n (all frames timeout 0 bytes) T0b=y T4=y R1=y R2=y R3=y — flash status unconfirmed; silence identical to hello2/JK-13 ⇒ console NOT CONFIRMED flashed | `work/logs/ch45_card_20261203_200437.txt` |
| ch45 card v2 | 2026-12-03 22:28 | **S0=y (image manually full-chip-flashed, user 100% sure) T0t=n T0a=n T0b=y T1=n T2=n T3=n/n/n T4=y R1=y R2=n R3=y** — CONFIRMED flashed yet ZERO replies even to the 1-byte `t`; first `cat` blocks (normal), after one helper run a second `cat` returned immediately once | `work/logs/ch45_card_20261203_222728.txt` |
| ch45 v2 root cause | 2026-12-04 | **VERDICT CORRECTION (user dmesg follow-up + §45.1d static pass): the RX hook never fires — NOT the blocking-emit risk.** User: radio did not reboot, did not hang, port alive, **no dmesg change at frame time** (normal enumeration cycles only: `4c4a:4155` composite, EP 0x4/0x84 maxpacket-256→64 warnings, `cdc_acm 1-6:1.0`). Normal USB mode installs the NOTIFICATION callback `0x01E71816` (sets `b[0xB2DC]`) and reads via polling-loop task `FUN_01e71734` @`0x01E717D0` — the scanner carrying hook A is never invoked ⇒ frames go to the stock processor, console code never runs. The one-off immediate-return `cat` was incidental. | this chapter |
| ch45 card v3 | 2026-12-04 | **FIELD — FIRST CONSOLE REPLY EVER:** `test` #1 → `"console alive"` = hook B @`0x01E717D4` + task-context emit **HARDWARE-CONFIRMED**. But **exactly ONE command per radio boot**: `test` #2 timed out (0 bytes), USB replug did NOT recover, radio power-cycle did; radio healthy throughout, no freeze/reboot, no dmesg events at command time (user manual bench, no card log) | user bench notes |
| ch45 v3 root cause | 2026-12-04 | **r7 CLOBBER (§45.1e, disasm-confirmed):** the v3 `rx2_entry` stashed `n` in `r7`, but `r7` holds the flag pointer `0xB2DC`, loaded ONCE @`0x01E717A6` before the loop head `0x01E717AC` — both back-edges skip the reload ⇒ after the first command the loop polled `b[n]` forever ⇒ notification never seen again. v3b stashes in `r8` (loop + init use only r0-r7, grep-proven) and consumed console frames jump straight to the loop head, skipping the stock 5AAA5 processor `0x01E716CC` | this chapter |
| ch45 card v3b | 2026-12-04 15:15 | **FIELD — CONSOLE WORKS.** S0=y **T0t=y + T0t2=y = TWO consecutive `console alive` replies ⇒ r7 fix HARDWARE-CONFIRMED, multi-command console operational.** T0=y (`read 102f0 10` → plausible bytes, radio responsive). **T1 CRASH = CARD BUG, not console bug:** card asked `read 9b810 14` — that is a CPU address beyond RAM (empirical RAM top ≥`0x55000`, app data-refs reach `0x54FE4`) and not XIP ⇒ unmapped read faulted the CPU ⇒ radio rebooted. Correct VA for the version string = `1e9b810`. `read 1c000 2c` returned random bytes = NORMAL uninitialized RAM (differs per boot — T1 vs post-crash-T3 garbage differed). T3 `name` empty after boot-auto-reconnect ⇒ **no name-result event on that path** (consistent with §30.14.19) — decisive retest = fresh pairing (card T3 rewritten). T4=y R1=y R2=y R3=y | `work/logs/ch45_card_20261204_151529.txt` |
| ch45 card v3b #2 | 2026-12-04 16:02 | **FRESH-PAIRING RETEST — pairing does NOT fire the capture.** S0=y T0t=y T0t2=y T0a=y T0b=y (console multi-command again). T1=y fully: `read 1e9b810 14` → **`V1.0.50-BT` readable** (XIP read works; card address fix confirmed); `1c000` still uninit garbage. User deleted + re-paired the Jabra BEFORE the run ⇒ T3 `name` STILL empty ⇒ **incoming joins (pairing AND auto-reconnect) never produce a name-result** — exactly the §30.14.19 model; the classifier (hence our capture hook) runs only on a RADIO-ORIGINATED dial that reads the remote name. Card T3 rewritten: radio-dial procedure (headset off → menu Paired→Connect → headset on) + **`read b464 1` routing-byte discriminator** before/after (changed ⇒ classifier ran ⇒ capture must be filled; unchanged ⇒ no classification anywhere). SIDE OBSERVATIONS: user saw a burst of garbage chars on screen while pressing PTT (T4 answer field contains the paste) — console emits ONLY in reply to frames, so candidate = RF→USB coupling noise on the open port during 5 W TX (check `dmesg` after a PTT burst); R2=n pending user clarification (what froze/rebooted, when). R1=y R3=y | `work/logs/ch45_card_20261204_160224.txt` |

| # | gate | expected | result |
|---|---|---|---|
| T0t | `test` → `"OK\n"` ≤1 s | console answers via hook B | ☑ 2026-12-04 |
| T0t2 | second `test` also answers | r7-style loop-kill bug gone (v3 failed exactly here) | ☑ 2026-12-04 |
| T0 | `read 102f0 10` reply, radio responsive after | validates blocking `0x01E5BEF2` from the polling-task ctx | ☑ 2026-12-04 |
| T1 | RAM + XIP reads (`1c000 2c` = capture block, `1e9b810 14` shows `V1.0.50-BT`) | hexdump correct | ◐ 2026-12-04 — RAM read OK (garbage = uninit, normal); card's old `9b810` address crashed (fixed: correct VA `1e9b810` + helper guard) |
| T3 | **trial**: radio-dial a paired device (headset off → menu Paired→Connect → headset on) → `name`; discriminator `read b464 1` before/after | name + BD_ADDR + mode (TID-PTT `6f:e5:e7:fb:12:4f`); `b464` must change ⇒ classifier ran | ☐ — fresh pairing proved incoming joins never classify; radio-dial retest pending |
| T4 | stock framed path hands-off (`5A` chunks) | vendor tool unaffected | ☑ 2026-12-04 |
| R1 | BT-PTT keys | unchanged | ☑ 2026-12-04 |
| R2 | no freeze anywhere | — | ☑ 2026-12-04 (crash was the card's unmapped read, not a freeze) |
| R3 | cold-boot auto-reconnect | unchanged | ☑ 2026-12-04 |

If T0t is silent again on v3b: hook B did not fire either ⇒ next discriminator is the
notification flag — read `b[0xB2DC]` is impossible without a live console, so probe by
`raw`-sending a stock `5A AA A5` frame and watching for the vendor response (proves the
polling loop + stock processor are alive), then re-check the install-site choice. If T3
shows an empty name: check the `b464` discriminator — unchanged across the dial ⇒ the
classifier never ran (incoming joins never classify, §30.14.19 — use the radio-dial
procedure: headset off → menu Paired→Connect → headset on); changed with an empty capture
⇒ a real namehook bug (verify sector `0x83000` bytes on the radio via stage precheck).

## 45.8 Risks / notes

- **Blocking write from the polling-loop task** — v3b's emit context is a normal task
  with `os_dly(100)` in its loop (hello2-proven class, §43.11); v3's field run showed the
  first reply emit with zero freeze, so the context itself is **field-confirmed safe**;
  T0 still re-gates each build.
- v3b **consumed console frames never reach the stock processor `0x01E716CC`** — the stub
  jumps straight back to the loop head `0x01E717AC`. Only pass-through chunks
  (`0x5A`-magic or `n==0`) continue into the stock 5AAA5 framed engine, exactly as before
  the patch. (v2/v3 sent console bytes into the engine and an odd immediate-return `cat`
  was observed afterwards; skipping the engine removes that class entirely.)
- Console bytes reaching the scanner (hook A mode) still flow into the stock
  accumulator (`0x118C0`) via the no-magic path; harmless unless the vendor
  `5A AA A5` tool is used concurrently on the same port — helper drains noise.
- **`read` from unmapped addresses CRASHES the radio — HARDWARE-CONFIRMED 2026-12-04**
  (card's `read 9b810 14`: beyond RAM, not XIP ⇒ CPU fault ⇒ reboot). Safe windows:
  RAM `< 0x55000` (empirical: app data-refs reach `0x54FE4`) and XIP
  `0x01E00000..0x01ECFFFF`. The host helper now REFUSES addresses outside these
  (override `CH45_FORCE=1`); the firmware itself stays unguarded — that is the debug
  contract.
- RAM contents are **not zeroed at power-on** — reading `0x1C000` before any BT name
  event returns random garbage (differs per boot). A valid capture starts with
  printable ASCII.
- Name capture fires on **name-result events** only, and those occur **only on a
  RADIO-ORIGINATED dial** that reads the remote name. Field evidence 2026-12-04: boot
  auto-reconnect produced NONE, and a **fresh Delete + re-pair ALSO produced NONE**
  (incoming joins never classify — exactly the §30.14.19 model). Decisive trigger =
  menu Paired→Connect with the target off then on (radio pages it); `read b464 1`
  before/after is the discriminator (routing byte changed ⇒ classifier ran ⇒ capture
  must be filled). Block persists until overwritten.

## 45.9 PTT on-screen garbage — verification procedure (open question from run #2)

Run #2 (2026-12-04 16:02): the user saw a burst of garbage chars on screen while
pressing PTT (the paste landed in the card's T4 field: `;kj\f1j2jf;J|:k;\JFK;1j:DL`).
The console firmware emits **only** in reply to `r`/`n`/`t` frames — nothing in the
patch writes on a key press. Competing hypotheses:

1. **Stock framed event push** — the radio sends real packets on key/TX events (the
   same `5A AA A5` framed protocol as the vendor tool); binary framing + checksum
   bytes render as garbage in a terminal.
2. **RF→USB coupling** — 5 W TX electrically corrupts the USB full-speed data lines
   (board-level) and the radio emits junk bytes; usually accompanied by
   `cdc_acm`/USB errors in `dmesg`.
3. **Terminal artifact** — echo/paste; no bytes actually arrived.

Decisive experiment (no firmware change): **`bash work/ch45_noise_check.sh`** — clears
`dmesg`, captures raw `/dev/ttyACM0` bytes for 15 s while pressing PTT (TX keys) and
menu/volume (non-TX keys), then reports: `5A AA A5` header present or repeated 8-byte
windows ⇒ hypothesis 1 (real stock event packets — decodable); unstructured bytes +
dmesg USB errors ⇒ hypothesis 2; **zero bytes captured** ⇒ hypothesis 3. Controls:
repeat with Bluetooth OFF (isolates RF TX from BT activity) and with a different/
shielded USB cable. Result pending user bench run.
