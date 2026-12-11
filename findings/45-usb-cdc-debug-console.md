# 45. USB CDC debug console — `--serial-console` (remote RAM peek/poke: r/w/t)

> **Status: v4 FIELD-PASSED 2026-12-11 — r/w/t console operational; the 'w' write frame hardware-confirmed (§45.7).** v4 (user decision
> 2026-12-10): the `'n'` BT-name-capture command + its classifier hook `0x01E7EC98`
> are **DROPPED** (~124 B: `cap_body` + `name_entry` + `n` branch) and the `'w'`
> RAM-write frame is **BACK** (~45 B) — read+write memory manipulation is the
> priority. Cave 293→**207 B** (~80 B headroom); the image releases sector `0x83000`
> (namehook gone, classifier stays stock). BT names remain available offline from
> the external-NOR dump BT cache @`0x800000` (ch. 40 §40.14). Image
> `work/ch45_console.bin` `a0753823b7bb9f44de7e40413b42c599e53fc44f9673da3fff200d265b780cd2`
> = S1 + **3 sectors** `0x61000`+`0x76000`+`0xAC000` (198 B, uboot equal);
> stage `work/ch45_console.sh`, field card `work/ch45_consolec.sh`, host helper
> `work/ch45_console.py`. Statics green: oracle 0 `???` (207 B) / jl_sim 15/15 /
> vendor-objdump splice 0 bad / both suites 0/0 / idempotent round-trip / --show sweep.
> **v3b `b0f04024…` FIELD-PASSED 2026-12-04 — the console WORKS** (two consecutive
> `test` replies = r7 fix hardware-confirmed). v4 keeps the two RX taps + the r8
> stash + the loop-head jump; only the frame set changed (name out, write in).
> The name-capture trial T3 (radio-originated dial + `read b464 1` discriminator)
> is closed by this decision; the revival procedure is preserved in §45.7/§45.8.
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
| write | `'w'` `[addr:4]` `[len:4]` `[data:len]` — len 1..55, addr < `0x01E00000` | `"OK\n"` (v4; memcpy to RAM) |
| test | `'t'` (1 byte) | `"OK\n"` — liveness test (v2, user-requested) |
| other / invalid | | `"E\n"` |

**Frame history:** v3 DROPPED the `'w'` (write) frame to pay for the second RX tap
(§45.1d) inside the 295 B cave; **v4 RESTORES it** by dropping the `'n'` name-capture
command + its classifier hook (user decision 2026-12-10 — read+write memory
manipulation is the priority). The `'w'` handler is a guard + `li r3,0x021127A8`
memcpy + OK send (≈ 45 B). No second ALLZERO cave exists (only `0x01EA76DE` is
ALLZERO across v44/v45/v50 and it carries BT-PTT2).

**v4 DROPS the `'n'` (name) frame** + the 44 B capture block @ RAM `0x1C000`
(name/BD_ADDR/mode) — the classifier hook `0x01E7EC98` is no longer touched, so RAM
`0x1C000..` is free scratch again. BT names stay available offline from the
external-NOR dump BT cache @`0x800000` (ch. 40 §40.14: "Jabra Evolve 654s",
"TID-PTT0cd28a-BO", "TID-PTT-PC"). Error strings live in the cave (v4 layout):
`"OK\n"` @`0x01EA77EA`, `"E\n"` @`0x01EA77EE`.

Watch use-case (user's goal): `read 102f0 10` repeatedly, or `read b464 1` to trace the
routing byte; `write` now pokes values back.

## 45.3 Implementation — 207 B compiled-C blob in the ch. 23 cave

Sources in `work/ch45/`: `console.c` (C bodies: `rx_body`, `wr`, `ld32`) +
`stubs.S` (oracle-syntax entries `rx_entry` / `rx2_entry`) + `blob.ld`.
Build via `bash work/ch45/build.sh` (asserts ≤ 295 B):

```bash
LLVM=/home/stefan/h3plus/pi32v2-llvm-23.1.5-5-linux-x64/bin
$LLVM/clang -target pi32v2 -mcpu=r3 -Oz -mllvm -pi32v2-large-program -nostdlib -c console.c -o console.o
PYTHONPATH=/home/stefan/h3plus/pi32v2-isa python3 -m pi32v2isa as stubs.S -o stubs.o
$LLVM/ld.lld -T blob.ld stubs.o console.o -o console.elf
$LLVM/llvm-objcopy -O binary console.elf console.bin     # 207 B (v4)
```

Layout @`0x01EA7722` (v4): `rx_entry` (+0x00) / **`rx2_entry` (+0x16 = `0x01EA7738`)** /
`PASS` (+0x28) / `rx_body` (+0x36 = `0x01EA7758`) / `wr` (+0xA0 = `0x01EA77C2`) /
`ld32` (+0xB2 = `0x01EA77D4`) / `"OK\n"` (+0xC8 = `0x01EA77EA`) / `"E\n"` (+0xCC =
`0x01EA77EE`); ends `0x01EA77F1` — well inside the window (hard end `0x01EA7849`,
stock word `f800` @`0x01EA784A` untouched). **Entry offsets shifted vs v3b**
(`name_entry` removed), so hook B's encoding changes: `c2ea2c5b` (hook A, unchanged) /
**`c1eab0af`** (hook B → `0x01EA7738`; was `c1eabfaf` → `0x01EA7756`).
`name_entry`/`cap_body` are gone (namehook `0x01E7EC98` stays stock). `blob.ld` needs
**`SUBALIGN(2)`** (default 4 shifts `rx_entry` to `0x01EA7724`). `wr` is `noinline`
(inlining duplicated a 6 B `li` per call site, +18 B).

- `rx_entry` (hook A): `r5=r0` stash → `rx_body(n, buf=r4)` → restore `r0` → replay
  `r1=b[sp]` → `goto 0x01E5C0CA`. (`rx_body` prologue saves `r4-r6` ⇒ the `r5` stash
  survives the call.)
- `rx2_entry` (hook B, v3b logic unchanged): `r8=r0` stash n (r8 is dead in the polling
  loop — §45.1e; v3 used `r7` = the one-command-per-boot bug) → `r1=r5` (buf) →
  `call rx_body` → `if (r0 == 0) goto PASS` (pass-through: replay `r1=r0.b0 (u)` +
  `r2=1` from the restored `r8`, `goto 0x01E717D8` = stock path untouched) → consumed:
  `li r3,0x01E717AC; goto r3` = straight back to the loop head, stock processor skipped.
  `rx_body` returns 1 = consumed (any non-magic chunk with data is console traffic —
  stock never sends non-magic), 0 = pass through. `rx_entry` (hook A) ignores the flag —
  the stock accumulator path there is unchanged.
- **v4 `rx_body` `w` branch** (before the `ERRS` fallthrough): after `a=ld32(p+1)`,
  `l=ld32(p+5)`, `if (c=='w' && l && l<=55 && a<0x01E00000)` → `memcpy(a, p+9, l)` via
  `((void(*)(u,u,u))0x021127A8u)` → `wr(OKS,3)` → return 1. The XIP guard (`a <
  0x01E00000`) + the 55 B cap keep writes in RAM; the helper mirrors both.

Trim story (budget 295 B): ASCII parser 1474 → binary frames −823 → help-in-firmware
dropped (lives in helper) −60 → `memcpy` for `w` −20 → `noinline wr` −18 →
`d[40]/d[42]` + addr-guard −12 → v2 293 B (window full) → **v3: `w` dropped −16 net
(add `rx2_entry` +22) → 279 B** → **v3b: handled-flag return + `r8` stash + loop-head
jump +14 → 293 B** → **v4: `cap_body`+`name_entry`+`n` branch out −~124, `w` branch back
+~45 → 207 B** (ample headroom). v2 also replaced the `n<9` error guard with the `t`
branch via the memset invariant: the scanner/loop zero the buffer before every
`cdc_read_data`, so a short frame reads `len == 0` and falls through to `"E\n"`.

## 45.4 Verification (pre-flash, per AGENTS mandate)

1. **Upstream oracle**: 0 `???` across all 207 B (`pi32v2isa disasm`,
   `work/ch45/oracle_v4.lst`); decode agrees with vendor objdump.
2. **jl_sim** `work/ch45/console_sim.sh` — **15/15 PASS** (v4): via `rx_entry`: `r`→
   write(addr,len); len 0/0x401/bad-opcode → `"E\n"`; `0x5A` passthrough (no write,
   resumes `0x01E5C0CA` with `r0=n`); `t`→`"OK\n"`; **W1** `w` 0x1C030 → memcpy-stub
   fires + `--expect-mem` confirms the bytes landed (the `li r3,0x021127A8` call is
   redirected to a seeded copy stub @`0x1C200`, since `0x021127A8` is RAM-resident lib
   code absent from the flash image); **W2** `w` to `0x01E00000` (XIP) → refused `"E\n"`;
   **W3** `w` len 56 (over cap 55) → refused. Via `rx2_entry` (@`0x01EA7738`): `t`/`r`
   frame → write fires; `0x5A` passthrough resumes `0x01E717D8` with replayed `r1=n,
   r2=1` (PASS path intact); **C17 full round trip = THE r7-regression gate** (`r` frame
   with handle `[0x10458]=0` so `cdc_write_data` executes as a no-op, `--regs r7=0xB2DC`
   seeded, consumed frame must stop at the **loop head `0x01E717AC`** — stock processor
   skipped — asserting **`r7=0xB2DC`, `r4=0x10F8C`, `r6=0x102F0` all preserved**; v3
   failed exactly this, the sim caught it because C17 asserts the register the stub itself
   writes); **C18** `t` consumed → loop head + `r7` preserved. (The v3b name tests
   C1/C10–C12 are removed with the `n` command.)
3. **Vendor objdump round-trip** on the spliced image (`work/ch45/splice_check.py`):
   three regions decode clean — hook A (19 insns, resume `04 16` @`0x01E5C0CA`),
   **hook B (21 insns, resume `04 8c` @`0x01E717D8` aligned)**, cave code
   `0x01EA7722..0x01EA77EA` (73 insns); `f800` @`0x01EA784A` intact. Hook round-trips
   confirmed: `c2ea2c5b`→`0x1ea7722`, `c1eab0af`→`0x1ea7738`.
4. **Suites**: `tools/verify_actions.py` 0 failures, `tools/verify_cli.py` FAILURES: 0.
   Lesson re-learned the hard way (fixes lost to an environment revert): the `concave`
   window participates in `find_app_start` app-region recognition, so **every composite
   window content any option can build must be a taught state** — and the concave `new`
   must be padded to the taught 293 B window width (`.ljust(293, b"\x00")`) or
   `apply_patch`'s exact-match check fails on the shorter v4 blob. Debug idiom:
   build the failing image, `p.decrypt_rel(raw, 0x5000, p.va_to_off(0x01EA7722), 293)`,
   diff against the taught states.
5. **`--show` sweep** clean (no "partly modified") on the v4 image (concave/rxhook/
   rx2hook/jkhook all TARGET under `--serial-console`) + S1 / hello2 / e7ref / jk18 all
   rc=0 — sibling payloads in the window are recognized as `current`. Pre-existing quirk,
   unrelated: `--show` on `work/ch44_nordump.bin` fails app-region recognition even with
   the HEAD tool (composite-overlay build artifact).
6. **Idempotent round-trip**: re-running the patcher on the v4 output reports all 19
   sites (16 S1 + concave/rxhook/rx2hook) "already at target state, skipping", 0
   re-applied ⇒ the patches are present in correct plaintext.

## 45.5 Patcher option

`tools/patch_h3plus_firmware_bluetooth.py`: `--serial-console` (v4, FIELD-PASSED 2026-12-11),
sites `concave` (207 B @`0x01EA7722`, padded to the taught 293 B window), `rxhook`
(`0x01E5C0C6` `dce90010`→`c2ea2c5b`), **`rx2hook` (`0x01E717D4` `01174221`→`c1eab0af`
→ `0x01EA7738`)**. **v4 removes the `jkhook` `serialconsole` state** — the namehook
`0x01E7EC98` stays STOCK in console builds (sector `0x83000` released), so `wanted` is
now `["concave","rxhook","rx2hook"]`. Mutually exclusive with every other cave-window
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
# sha256 a0753823b7bb9f44de7e40413b42c599e53fc44f9673da3fff200d265b780cd2
# diff vs S1 = exactly 3 sectors: 0x61000 (rxhook), 0x76000 (rx2hook),
#   0xAC000 (cave); 198 B   (0x83000 namehook RELEASED in v4)
# uboot 0x0000-0x4FFF == Dumps/dump_pre_ch30.bin  ✔
sudo bash work/ch45_console.sh        # stage: uboot double-assert, sector writes, full readback verify
bash work/ch45_consolec.sh            # field card, T0 = `test` FIRST, T2 = write test
```

Build base is **S1 `work/ch32_bt_e7.bin`**, not stock (S1 carries asm-route artifacts —
`-BT` postfix + relocations — that the patcher does not reproduce; building from stock
adds spurious sector diffs, and S1 has no `--no-cleanup-kick`).

Host helper (Linux, stdlib-only; v4 verbs `read`/`write`/`test`/`raw`; `read` refuses
addresses outside RAM `<0x55000` / XIP `0x01E00000..0x01ECFFFF` unless `CH45_FORCE=1` —
unmapped reads reboot the radio, §45.8; `write` is RAM-only `<0x55000`, 1..55 B):

```bash
python3 work/ch45_console.py                      # interactive REPL on /dev/ttyACM0
python3 work/ch45_console.py test                 # liveness: 't' -> "OK\n" <= 1 s
python3 work/ch45_console.py read 102f0 10        # one-shot read
python3 work/ch45_console.py write 1c030 deadbeef # one-shot RAM write -> "OK\n"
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
| ch45 v4 | 2026-12-10 | **BUILT+STAGED, field-UNTESTED** — user decision: drop the BT-name capture ('n' + classifier hook 0x01E7EC98, ~124 B) to restore the 'w' RAM-write frame (~45 B) ⇒ r/w/t console. Cave 293→207 B, sector 0x83000 RELEASED (3 sectors 0x61000+0x76000+0xAC000, 198 B). Statics all green (oracle 0 ???, jl_sim 15/15, splice 0 bad, suites 0/0, idempotent, --show sweep). Names remain in the NOR-dump BT cache @0x800000 (ch.40 §40.14); the T3 name trial is CLOSED by this decision (revival procedure preserved in the gate table). Radio still holds v3b `b0f04024` | this chapter |
| ch45 card v4 | 2026-12-11 07:46 | **FIELD — v4 PASS, the 'w' write frame HARDWARE-CONFIRMED.** S0=y T0t=y T0t2=y (console alive ×2, r7 fix holds) T0a=y T0b=y (radio responsive) T1=y (b464=00; XIP 1e9b810 → 'V1.0.50-BT' readable). **T2 WRITE PASS: 'write 1c030 deadbeef' → wrote-OK reply + 'read 1c030 4' → 'de ad be ef' EXACT = the v4 'w' RAM-write frame WORKS; 'write 1e00000 41' → helper refused 'outside RAM' (XIP) = T2b=y.** Operator answered T2a 'n outside RAM' = a mix-up: 0x1C030 is INSIDE the RAM guard (<0x55000; console scratch 0x1C000..0x1C03F) and the write+readback passed — the 'outside RAM' refusal is the separate T2b XIP test. T4=y R2=y R3=y; **R1 (BT-PTT w/ headset mic) left BLANK/untested.** Radio now holds v4 'a0753823' | `work/logs/ch45_card_20261211_074610.txt` |

| # | gate | expected | result |
|---|---|---|---|
| T0t | `test` → `"OK\n"` ≤1 s | console answers via hook B | ☑ 2026-12-04 |
| T0t2 | second `test` also answers | r7-style loop-kill bug gone (v3 failed exactly here) | ☑ 2026-12-04 |
| T0 | `read 102f0 10` reply, radio responsive after | validates blocking `0x01E5BEF2` from the polling-task ctx | ☑ 2026-12-04 |
| T1 | RAM + XIP reads (v4: `b464 1` routing byte, `1e9b810 14` shows `V1.0.50-BT`) | hexdump correct | ◐ 2026-12-04 — RAM read OK (garbage = uninit, normal); card's old `9b810` address crashed (fixed: correct VA `1e9b810` + helper guard) |
| T2 | **WRITE test (v4 restored)**: `write 1c030 deadbeef` → `read 1c030 4` (expect `de ad be ef`) + `write 1e00000 41` (XIP must be REFUSED) | write replies OK, readback matches, XIP refused | ☑ 2026-12-11 — wrote-OK + readback 'de ad be ef' EXACT; XIP refused by the helper guard (T2a/T2b both pass) |
| T3 | ~~trial~~ **CLOSED by the v4 decision** (name capture + hook 0x01E7EC98 dropped; names in the NOR-dump BT cache @0x800000). Revival procedure: radio-dial a paired device (headset off → menu Paired→Connect → headset on), discriminator `read b464 1` before/after | (historical) name + BD_ADDR + mode; `b464` change ⇒ classifier ran | ☐ — fresh pairing proved incoming joins never classify; radio-dial retest never ran (v4 dropped the hook) |
| T4 | stock framed path hands-off (`5A` chunks) | vendor tool unaffected | ☑ 2026-12-04 |
| R1 | BT-PTT keys | unchanged | ☑ 2026-12-04 |
| R2 | no freeze anywhere | — | ☑ 2026-12-04 (crash was the card's unmapped read, not a freeze) |
| R3 | cold-boot auto-reconnect | unchanged | ☑ 2026-12-04 |

If T0t is silent again: hook B did not fire either ⇒ next discriminator is the
notification flag — read `b[0xB2DC]` is impossible without a live console, so probe by
`raw`-sending a stock `5A AA A5` frame and watching for the vendor response (proves the
polling loop + stock processor are alive), then re-check the install-site choice. The v3b
T3 name trial is **CLOSED by the v4 decision** (name capture + hook 0x01E7EC98 dropped);
if it is ever revived, see the radio-dial procedure + `b464` discriminator preserved in
the gate table above (incoming joins never classify, §30.14.19).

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
- RAM contents are **not zeroed at power-on** — reading scratch RAM (e.g. `0x1C000`)
  before anything writes it returns random garbage (differs per boot).
- **Name capture DROPPED in v4** (user decision 2026-12-10): the 'n' command + the
  classifier hook 0x01E7EC98 were removed to pay for the 'w' write frame. Historical
  note: capture fired on **name-result events** only, which occur **only on a
  RADIO-ORIGINATED dial** — boot auto-reconnect and fresh pairing / incoming joins
  produce NONE (§30.14.19). BT names remain available offline from the external-NOR
  dump BT cache @0x800000 (ch.40 §40.14: "Jabra Evolve 654s", "TID-PTT0cd28a-BO",
  "TID-PTT-PC"). Revival procedure preserved in §45.7.
- **`write` is RAM-only** — the v4 'w' frame `memcpy`s to a raw pointer via
  `0x021127A8`, so it is guarded to `addr < 0x55000` and `len 1..55`; XIP
  (`0x01E00000+`) and over-cap writes are refused (`"E\n"`). The helper mirrors these
  guards (override `CH45_FORCE=1`); the firmware itself stays unguarded — the debug
  contract. A bad poke can corrupt live state or crash the radio — poke scratch RAM.

## 45.9 PTT on-screen garbage — verification procedure (open question from run #2)

Run #2 (2026-12-04 16:02): the user saw a burst of garbage chars on screen while
pressing PTT (the paste landed in the card's T4 field: `;kj\f1j2jf;J|:k;\JFK;1j:DL`).
The console firmware emits **only** in reply to `r`/`w`/`t` frames — nothing in the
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
