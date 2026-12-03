# 43 — USB CDC serial Hello: `--serial-hello` (2026-12-02)

**Task (user, verbatim):** *"In earlier findings we found that connecting the radio to usb
while running gives us /dev/ttyACM0 device. Make a firmware patch option to send 'Hello' over
the serial connection when I press the PTT button. Reuse the existing findings about the
handling of the buttons and the serial connection. Send 'Hello BT-PTT' when pressing the
BT-PTT button and send 'Hello BT-PTT2' when pressing the BT-PTT2 button. The operation of
this firmware will be validated on the Linux side by cat /dev/ttyACM0 and pressing the button
should read the texts."*

**STATUS: v2 HARDWARE-CONFIRMED 2026-12-02 — `--serial-hello` works on ALL FOUR paths
(PTT→`Hello`, BT-PTT→`Hello BT-PTT`, BT-PTT2→`Hello BT-PTT2`, remote TID-PTT→`Hello BT-PTT`),
one clean line per press, ZERO radio locks, TX audio + one-shot VFO-B force intact, cold
USB-off = silent safe no-op, replug recovers — §43.11. Image `work/ch43_hello2.bin`
`8d73c0e0…` (currently on the radio). v1 (`work/ch43_hello.bin` `3331a76e…`) FIELD-PARTIAL —
its BT emit ran in the TX-start tail and locked the radio (§43.7); v1 must not ship.
Logger usage guide: **§43.9**. Stock-CDC (what the OEM firmware itself sends/accepts): **§43.12**.**

---

## §43.1 From ch. 41: the port exists, the app never writes it

[Ch. 41](41-usb-cdc-console.md) established: the running app enumerates `4c4a:4155`,
iface0 CDC-ACM control + iface1 CDC data (bulk OUT `0x04` / bulk IN `0x84`), `cdc_acm` binds
both → `/dev/ttyACM0`; the port is **silent** — the app never writes the ACM IN endpoint.
Ch. 41 route 3 ("an app-side patched reader/writer streaming over ACM") is exactly what this
chapter implements, in the write direction.

Descriptor **record** @VA `0x01E93590` (static EP numbers `0x82`/`0x02`/`0x83` — the library
remaps EP numbers into the RAM copy at enumeration, which is why the device enumerates
`0x85`/`0x04`/`0x84`): the only pointer reference is inside `FUN_01e5b3c0`, the CDC function
registration (`param == 0x400009` → stack block `{0x5A05, handler 0x01E5B3EE, ops 0x01EB40CC, 1}`
→ `FUN_01eb4d20` = usb function register, list head `[0x102F0+0x3B4]`).

## §43.2 The TX primitive: `cdc_write_data`-equivalent @`0x01E5BEF2`

The H3+ firmware contains the SDK `cdc_write_data()` (source twin:
`work/sdk-forks/*/apps/common/device/usb/device/cdc.c`) compiled into the app. Located by
SFR-immediate scan (USB SFR base **`0x1E1800`** per `br23.h` `JL_USB_BASE = ls_base(0x1E0000)
+ map_adr(0x18,0)` — the earlier `0x1EA000` guess was wrong) → driver cluster
`0x01E5B800..0x01E5D100`, then vendor-objdump (JieLi LLVM `objdump -mcpu=r3`, ELF-wrapped via
`tools/jl_rt_asm.py wrap`) — all decodings below are vendor-objdump-verified:

| VA | role |
|---|---|
| `0x01E5BEF2` | **`cdc_write_data(usb_id r0, buf r1, len r2)`** — gate 1: device handle `[0x102F0+0x168]` == 0 → return 0 (USB off = instant safe no-op); gate 2: `b[0x1AF88] & 0x12 != 0x12` → return 0 (`bmTransceiver`: BIT(1)\|BIT(4) set only after the host opens the port — SET_CONTROL_LINE_STATE); mutex pend; loop chunks ≤ 256 B through `0x01E5BDD2`; returns bytes written |
| `0x01E5BDD2` | `usb_g_ep_write` for the CDC bulk-IN EP: per-chunk txcsr 16-bit read = SFR pair `0x1E1844/45`, wait `(txcsr & 0x4001) == 1`, CON0 `0x1E1800` busy bit + CON1 kick with `-20001` timeout loops, FIFO writes, `umin(maxpkt, remaining)` |
| `0x01E69DE4` | USB init: static block @RAM `0x1AC90` (memset 696 B), `bmTransceiver` = `0x1AC90+96` = **`0x1AF88`**, cdc_desc_config vector, driver start `0x01E5C2D6` |

RAM map: `0x102F0+0x168` = usb device handle; `0x1AF88` = `bmTransceiver`; `0x105CC` = EP-record
table; `0xB344` = jiffies. Dead ends (do not retry): `0x01E5BA4E` = suspend/resume, not TX;
`0x01E5BC4A` = EP0 cable-protocol helper; fork `.o` byte-fingerprinting (different SDK version);
`jl_oracle.py` (toolchain not fetched — vendor objdump 20250324.1 is the authority).

## §43.3 The patch: two hook points, one cave, three strings

Labels follow the **action**, exactly as the user words them: action `PTT` → `Hello`,
`BT-PTT` → `Hello BT-PTT`, `BT-PTT2` → `Hello BT-PTT2`.

| Entry | Hook | Mechanism |
|---|---|---|
| BT-PTT / BT-PTT2 | BT-PTT2 helper cave handler `0x01EA76DE` (installed by the BT-PTT2 action; fires at **every key-0x2A TX start** — field-proven by the ch. 36 led-probe) | handler variant: tail `goto32` → `serial_bt` @`0x01EA7722`; the force-VFO-B flag clear (`b[r7+0xC7]=0`) **moved from the handler into the cave** so the cave can read the flag (set → `Hello BT-PTT2`, clear → `Hello BT-PTT`) before clearing — one-shot semantics preserved |
| plain PTT | `TAIL_VFO` @`0x01E75E50` (the current-VFO tail every plain-PTT press body jumps through; zero external xrefs) | 6 B → `goto32 serial_ptt` + `0000`; the cave sends `Hello\n`, **replays the displaced 6 bytes** (`r0 = b[r4+0x77] >> 7`), falls into `TAIL_B` @`0x01E75E56` |

`+SPP=P` (remote BT PTT from the TID-PTT) pushes key 0x2A through the same TX-start path →
`Hello BT-PTT`. OD-press (`--OD-PTT=PTT`) falls through `TAIL_VFO` → `Hello`. Known limitation:
a build with `--PTT2=PTT2` plain whose body-8 jumps **directly** to `TAIL_B` bypasses the hook
(the S1 recipe `--PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT` has no such path).

Cave @`0x01EA7722`, **111 B** (ends `0x01EA7791`, window `…0x01EA7849`), source
`work/ch43/serial.S`, payload `work/ch43/serial.bin` (asserted byte-identical to
`SERIAL_CAVE_BYTES` in the patcher):

```
serial_bt @0x01EA7722:  r0=b[r7+0xC7]; r1=str_bt; r2=13; r3=0;
                        if (r0==0) goto clear;  r1=str_bt2; r2=14;
clear:                  b[r7+0xC7]=r3; r0=0; r3=0x01E5BEF2; call r3;
                        r3=0x01E794E8 (H2A_RESUME); goto r3
serial_ptt @0x01EA7750: r0=0; r1=str_ptt; r2=6; r3=0x01E5BEF2; call r3;
                        r0=b[r4+0x77]; r0>>7; r3=0x01E75E56; goto r3
strings @0x01EA7770:    "Hello\n"  "Hello BT-PTT\n"  "Hello BT-PTT2\n"
```

ABI: r4–r7 callee-saved across the C call (the stock handler relies on it; H2A_RESUME needs
r4/r6 live); `usb_id = 0`. **`call.xl 80ff imm32` is forbidden in caves** — ch. 39 lesson
re-confirmed by jl_sim: the sim executes it PC-relative and the vendor never emits it; all
absolute calls are `li rN, addr` (`cNff imm32`) + `call rN` (the field-proven JK pattern).

## §43.4 Patcher option

`tools/patch_h3plus_firmware_bluetooth.py`: **`--serial-hello`** — requires a BT-PTT2 action
in the build (like `--led-probe` did), exclusive with `--led-probe`/`--bind-c`/`--jabra-keep`/
`--incoming-*`/`--redial-*`/`--cmd5-target`/`--gate-close`/`--r1-*`/`--d1-target-wait`
(shared cave `0x01EA7722`). Sites: `serialcave` (111 B payload), `serialtail` (6 B redirect),
`pfcave` variant `bt2sh`; the `serialhello` state is taught into every sibling site whose
context window overlaps `0x01EA7722..+111` (ledprobefire/gatecave/inchrdlcave/bindccave/jkcave/
r1cave/r1bcave) so `--show` stays clean across all image families.

## §43.5 Verification (all pre-flash, 2026-12-02)

- **Upstream oracle** (`pi32v2isa disasm --base 0x01EA7722`): every code byte decodes exactly
  as designed (string region = data).
- **jl_sim** `work/ch43/ch43_sim.sh`: **7/7 PASS with real `stop-va hit`** — T1/T3/T5 arg
  checks at `0x01E5BEF2` (`r0=0`, correct string VA + length per flag), T2/T4 end-to-end to
  `0x01E794E8` (flag one-shot: stays 0 for BT-PTT, cleared for BT-PTT2), T6/T7 plain-PTT
  replay to `0x01E75E56` with `r0` = VFO B/A. The cdc call runs for real in the sim
  (handle `[0x10458]`=0 → fast return 0 = the USB-off path).
- **Vendor objdump** on the spliced+re-encrypted image (decrypted with `tools/jl_sfcenc.py`,
  wrapped with `tools/jl_rt_asm.py`): handler `0x01EA76DE` (branch/flag/goto32→`0x01EA7722`),
  cave `0x01EA7722..0x01EA7791` (li/call/goto targets `0x01E5BEF2`/`0x01E794E8`/`0x01E75E56`
  exact), `serialtail` `c1ea7e8c0000` @`0x01E75E50`, press/rel bodies and H2A trampoline
  untouched, word @`0x01EA784A` = stock `f800`.
- **Suites**: `tools/verify_actions.py` + `tools/verify_cli.py` → **0 failures**.
- **`--show`** clean (no UNKNOWN/partly-modified) on `work/ch32_bt_e7.bin` (S1),
  `work/ch43_hello.bin`, `work/ch30_e7ref.bin`. Note: `--show` on `work/ch39_jk19.bin` fails
  "could not locate a recognised app region" — **pre-existing** (reproduced with the tool
  changes stashed; unrelated to this work).

## §43.6 Image + stage + card

- `work/ch43_hello.bin` sha256 `3331a76e4cb395037f79ff9bffdc62b591007a2be3671e2b5d47504ad90e5fc2`
  = **S1 `work/ch32_bt_e7.bin` + 141 B** over exactly two flash sectors
  `{0x07A000, 0x0AC000}` (serialtail 6 B; handler variant 29 B + cave 111 B in 0xAC000).
  Build: patch tool on S1 with `--bt 4 --PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2
  --no-kick --force-page-scan --force-role-keep --no-disconnect-13 --no-pairing-kick
  --serial-hello`. (Deliberately **without** `--no-cleanup-kick`: S1 does not actually contain
  those three NOPs — the ch. 32 header claim is inaccurate — and this image must be a pure
  serial-hello delta over the field-proven daily driver.)
- **uboot `0x0000–0x4FFF` byte-identical to `Dumps/dump_pre_ch30.bin`** + 32 device bytes
  @`0x0C8FE0` identical — asserted.
- Stage `work/ch43_hello.sh` (2-sector erase+write+readback, precheck + full-flash strict-region
  verify per §30.3). Card `work/ch43_hello_c.sh` (port detect, 180 s `cat` capture to
  `/tmp/opencode/ch43_capture.txt`, press sequences, `od -c` dump, no-host + re-plug behaviour,
  regressions R1–R4).

**Expected field behaviour:** with `cat /dev/ttyACM0` open, main PTT → `Hello BT-PTT`, PTT2 →
`Hello BT-PTT2`, OD → `Hello` (one line per press). Port closed or USB unplugged → writes
dropped silently (gates §43.2), radio unaffected.

## §43.7 Field verdict — PARTIAL (2026-12-02)

Card `work/ch43_hello_c.sh`, log `work/logs/ch43_HELLO_card_20261202_201403.log`, radio on
`work/ch43_hello.bin` `3331a76e…`.

**Hardware-confirmed (the good):**
- The CDC write path works: plain `Hello` lines arrive on `/dev/ttyACM0`, one clean line per
  press, zero garbage (C3/C4/C5 = y/n). The capture held exactly 7 × `Hello\n`.
- USB unplug/replug recovers the port (C7 = y). With no host attached the stock paths are
  unaffected — the handle gate makes the call a no-op there *in safe contexts*.

**Hardware-confirmed (the bad):** v1 must not ship. **Every BT-PTT / BT-PTT2 press hangs the
radio** — green TX icon stays on, UI locked, power-cycle only (C6 verbatim: "only the normal PTT
works when pressing the BT-PTT key an green icon appears (extra) on the screen top right and the
radio locks, same for the BT-PTT2 but the stock PTT option worked!"). The TID-PTT remote press
(`+SPP=P` → key 0x2A) hangs identically (R4 correction: "connection is possible but on press the
hang / green icon showed same as BT-PTT and BT-PTT2 options"). R2 (BT-PTT2 audio) = n.

**Why (static + field evidence).** The press bodies push key 0x2A unconditionally (patcher
`_pf_body7`/`_pf_body8`, lines 624-664 — no BT-connection branch), so every BT-PTT/BT-PTT2/
remote press runs the key-0x2A **TX-start handler tail** → `serial_bt` cave → `0x01E5BEF2`. The
capture contains ZERO BT-PTT strings ⇒ the hang is inside the cdc call **before the first EP
write**. `cdc_write_data` blocks: `os_mutex_pend` + txcsr/CON0 busy-wait loops. The TX-start
tail runs in the key-handler task at the RF TX transition — blocking there wedges the key/UI
task (green TX icon + lock). The same tail position was field-SAFE for the ch. 36 LED probe
(pure non-blocking GPIO bit-bang, no OS calls) ⇒ the hook position is fine, the **blocking call
in this context is not**. This matches the user's memory of the ch. 23 BT-PTT development-era
hangs — the handler was kept minimal for exactly this reason. The press-body context (plain
`Hello` via `TAIL_VFO`) is proven blocking-SAFE by this same run.

**v2 direction (UNTESTED).** Keep the TX-start path non-blocking; emit from a proven-safe
context instead: (a) move the BT-PTT/BT-PTT2 emits into the press bodies (PF-executor context,
same class as the working plain path — flag byte still distinguishes BT-PTT vs BT-PTT2), and
(b) a deferred emitter for anything that can only fire in unsafe contexts (remote `+SPP=P`):
RAM pending byte set by the hook, drained by a periodic safe hook (app 100 ms poll
`FUN_01e607b2` → `FUN_01e7ed4c`, ch. 42 §42.3 precedent). Rebuild = cave rework + same option.

## §43.8 Ledger

| # | date | image | change | result |
|---|---|---|---|---|
| ch43 build | 2026-12-02 | `work/ch43_hello.bin` `3331a76e…` | S1 + `--serial-hello` (141 B, 2 sectors) | static PASS (oracle/sim 7/7/objdump/suites 0-0) |
| ch43 card | 2026-12-02 | `work/ch43_hello.bin` `3331a76e…` | field run (`work/logs/ch43_HELLO_card_20261202_201403.log`) | **PARTIAL**: plain `Hello` PASS (7 clean lines, one/press, replug OK, USB-off safe); BT-PTT/BT-PTT2/TID-PTT TX-start cdc call = radio LOCK + green TX icon, power-cycle; zero BT bytes → §43.7 |
| ch43 v2 build | 2026-12-02 | `work/ch43_hello2.bin` `8d73c0e0…` | S1 + `--serial-hello` v2 (127 B, 3 sectors `0x07A000`+`0x07E000`+`0x0AC000`) | static PASS (oracle / jl_sim 8/8 / vendor objdump / suites 0-0 / `--show` sweep 4 images) |
| ch43v2 card | 2026-12-02 | `work/ch43_hello2.bin` `8d73c0e0…` | field run (`work/logs/ch43v2_HELLO_card_20261202_231448.log`) | **PASS** — T1 y/y · T2 y/y · T3 y · T4 y/y · T5 y · T6 y · T7 y · T8a y/T8b y · C5 y · R1-R4 y (R4 = as on S1, known limitation) — all four paths print, zero locks → §43.11 |
| §43.12 stock-CDC static pass | 2026-12-02 | stock v50 `work/app_dec.bin` | static analysis (vendor objdump) | TX silent (HW-confirmed ch. 41) + RX framed protocol decoded: magic `5A AA A5`, BE len, 6 cmds `0x22..0x27`, checksum `0x01E50BA0`, dispatcher `0x01E5BFA0`, scanner `0x01E5C0C2`, accum RAM `0x118C0` → §43.12; ideas register §43.13 |

## §43.9 Using `/dev/ttyACM0` as a debug logger

The TX primitive found for this task is a general-purpose on-device logger: any cave can print
a line to the host with one call. This section is the operating manual — follow it and the port
behaves like a serial console; ignore the context rule and you lock the radio (§43.7).

**Emit idiom (pi32v2, from any cave):**

```asm
    r0 = 0                      /* usb_id */
    r1 = msg                    /* li.u32 — pointer to NUL-free ASCII, '\n'-terminated */
    r2 = 12                     /* byte count */
    r3 = 0x01E5BEF2             /* cdc_write_data-equivalent */
    call r3                     /* li + call rN — NEVER call.xl (80ff: sim-relative, unproven) */
```

- `0x01E5BEF2` (r0=usb_id, r1=buf, r2=len) → `usb_g_ep_write` @`0x01E5BDD2` on the CDC bulk-IN
  endpoint. ≤256 B chunks automatically; keep lines short (host clamps maxpacket to 64).
- Return value = bytes written (0 when dropped); safe to ignore.
- Strings live in the cave (XIP-readable). Budget: window `0x01EA7722..0x01EA7849` = 295 B,
  shared with the `--jabra-keep`/`--bind-c` option family — one occupant per build.

**Host side:**

```bash
cat /dev/ttyACM0          # start BEFORE the events you want to capture
```

- **Port-open gate:** writes are silently dropped unless the host has the port open
  (`bmTransceiver` `b[0x1AF88] & 0x12` — set by SET_CONTROL_LINE_STATE when `cat`/minicom
  opens). No error, no queue: closed port = lost bytes.
- Membership in `dialout` avoids sudo. Unplug/replug re-enumerates and recovers (field C7).
- USB detached / radio USB-off = safe no-op via the device-handle gate `[0x102F0+0x168] == 0`.

**CONTEXT RULE (hardware-confirmed §43.7 + §43.11):** call `0x01E5BEF2` ONLY from blocking-safe
task contexts. Proven SAFE: key-press / PF-executor context (the plain-`Hello` path) **and** the
standby TX-start block entry `0x01E794A2` (v2: BT-PTT/BT-PTT2/remote presses print every time,
zero locks, TX audio unaffected — §43.11). This entry runs in the app key/UI task BEFORE the
mic-mux/TXSTART2 critical section, so it is the recommended BT-side emit point. Proven UNSAFE:
the key-0x2A TX-start **handler tail** at the RF transition (`H2A_TRAMP` `0x01E794DA` downstream)
— `os_mutex_pend` + txcsr waits there lock the radio (green TX icon, power-cycle only, §43.7).
When the event you want to log can only fire in an unsafe context, defer it:

```asm
    /* unsafe context: just stamp a pending byte (non-blocking) */
    r1 = 0x1C008                /* free RAM scratch (pick an unused word, pointer-scan it) */
    b[r1+0] = <event-code>
    /* a safe periodic hook drains it: if (b[r1+0] != 0) { map code → string; call 0x01E5BEF2; b[r1+0] = 0 } */
```

Drain candidates: a truly periodic safe hook. NOTE (v2 static recon): the app 100 ms poll
`FUN_01e607b2` → `FUN_01e7ed4c` (ch. 42 §42.3) is **not periodic** — one-shot armed by
`bt_conn`, re-arms only while audio is busy — unusable as a drain. v2 therefore does not defer:
it emits directly from the standby TX-start entry `0x01E794A2` (§43.10), the same task context
as the proven-safe plain-PTT path.

**Verify loop before flashing any logger cave:** assemble with
`PYTHONPATH=/home/stefan/h3plus/pi32v2-isa python3 -m pi32v2isa as/ld -Ttext=<cave VA>` →
oracle disasm (`python3 -m pi32v2isa disasm --base <VA> <bytes>`) → `tools/jl_sim.py --patch
VA:HEX --stop-va 0x01E5BEF2 --expect r1=<str VA> --expect r2=<len>` (in the sim the cdc call
fast-returns at the handle gate, so assert the ARGS at its entry, and separately the end-to-end
resume address) → splice into the image → vendor objdump → both patcher suites green. Reference
implementation: `work/ch43/serial.S` + `SERIAL_CAVE_BYTES` + `--serial-hello` (v1),
`work/ch43/serial2.S` + `SERIAL2_CAVE_BYTES` + `--serial-hello` (v2, §43.10).

## §43.10 v2 — emit moved to the standby TX-start entry (hardware hypothesis test)

v1 locked the radio because the BT emit ran in the key-0x2A TX-start **handler tail**
(`H2A_TRAMP` `0x01E794DA` → cave → blocking cdc call) — inside the RF TX transition (§43.7).
v2 keeps the plain-PTT path identical and moves the BT emit **upstream** to the standby
TX-start block **entry** `0x01E794A2` — the branch target that decides "start TX" before any
mic-mux/TXSTART2 work, in the same task as the proven-safe PF executor (the path that printed
`Hello` fine in the field). Direct emit; no deferral (see the §43.9 drain note — no usable
periodic safe hook exists).

**Hook (site `serialhook`, 4 B):** `0x01E794A2` stock `50ee7704` (`r0 = b[r7+0x47]`, the
standby-check byte; `==0` → TX-start) becomes `goto32 0x01EA7722`; resume `0x01E794A6`
(`80f8e600` = `if (r0 != 0) goto skip-TX-start`). Zero xrefs to the entry (fall-through only),
no patcher-site collision. The non-TX case passes through with `r0` intact.

**Cave (`serial2.S`, 123 B @`0x01EA7722`, ends `0x01EA779D` ≤ window `0x01EA7849`):**

| off | entry | behavior |
|---|---|---|
| `0x00` | `serial_hook` | replay `r0 = b[r7+0x47]`; `r0 != 0` → resume `0x01E794A6`; else fall into emit |
| `0x0E` | emit | `r1 = str_bt` / `r2 = 13`; read force-VFO-B flag `b[r7+0xC7]` (**READ, do NOT clear** — the stock handler at `0x01E794DA` still consumes it, one-shot VFO-B force stays intact); set → `str_bt2` / `14`; `r0 = 0`; `li r3 = 0x01E5BEF2; call r3`; **restore `r0 = b[r7+0x47]`** (the cdc return value would otherwise take the skip branch); resume `0x01E794A6` |
| `0x3A` | `serial_ptt` | unchanged v1 logic: send `Hello\n`, replay the `TAIL_VFO` 6 B, fall into `TAIL_B` `0x01E75E56` |
| `0x5A` | strings | `Hello\n` @`0x01EA777C` · `Hello BT-PTT\n` @`0x01EA7782` · `Hello BT-PTT2\n` @`0x01EA778F` |

**Patcher changes:** `pfcave` REVERTED to the default S1 handler (`bt2sh` kept as a legacy
state so v1 images still `--show` clean); new `serialhook` site; `serialcave`/`serialtail`
carry `serialhello` (v2) + `serialhello_v1` (v1 legacy) states; the v1 "requires a BT-PTT2
action" validation is RELAXED (v2 needs no handler variant — the `Hello BT-PTT2` label only
fires when a BT-PTT2 action is actually built). Bug found on the way: `bytes.ljust(n)` pads
with SPACES — v1-image recognition broke until `.ljust(n, b"\x00")` (lesson: always pass the
fillchar).

**Verification (all PASS, 2026-12-02):** oracle 0 unknowns; `tools/jl_sim.py` suite
`work/ch43/ch43v2_sim.sh` 8/8 with real stop-va hits (args at the cdc entry for both labels,
non-TX passthrough `r0` intact, e2e `r0` restored + flag NOT consumed, `Hello` path + VFO
replay); vendor objdump on the spliced plaintext (hook `goto`, every cave instruction,
`serialtail` → `0x01EA775C`, `TAIL_B` intact, `pfcave` = default 36 B, `H2A_TRAMP` untouched);
both suites 0 failures; `--show` clean on S1 / v1 / v2 / e7ref.

**Image:** `work/ch43_hello2.bin` sha256 `8d73c0e019df4eb5a858544f1c1a1e408361fa1c6a37b8e5ccea063c58ecd88c`
= S1 + 127 B, sectors `0x07A000`+`0x07E000`+`0x0AC000`, uboot `0x0000-0x4FFF` byte-equal to
`Dumps/dump_pre_ch30.bin`. Stage `work/ch43_hello2.sh`; test card `work/ch43_hello2_c.sh`
(T1 DECISIVE = BT-PTT press prints AND does not lock; T2-T9 label/remote/audio/one-shot/
USB-off-cold/replug gates; R1-R4 regressions).

**STATUS: HARDWARE-CONFIRMED 2026-12-02** — the v2 premise (standby-entry context is
blocking-safe while the TX-start tail is not) holds on hardware. Verdict: §43.11.

## §43.11 v2 field verdict

**PASS — HARDWARE-CONFIRMED 2026-12-02** (`work/ch43_hello2.bin` `8d73c0e0…`, card log
`work/logs/ch43v2_HELLO_card_20261202_231448.log`). Every gate green:

| gate | result |
|---|---|
| T1 main PTT (BT-PTT action) | `Hello BT-PTT` printed, radio alive — **the v1 lock is GONE** |
| T2 PTT2 (BT-PTT2 action) | `Hello BT-PTT2` printed, alive |
| T3 OD / plain action | `Hello` printed |
| T4 remote TID-PTT press (`+SPP=P`) | `Hello BT-PTT` printed, alive |
| T5 3 quick presses | exactly one line per press, no doubles/misses |
| T6 TX audio on the BT-PTT path | normal (voice goes out) |
| T7 one-shot VFO-B force (BT-PTT2) | intact — forced once, next TX back on original VFO |
| T8 cold boot without USB, presses | fine, no lock (silent no-op, handle gate) |
| T8b replug + `cat` | text flows again |
| C5 capture | 117 B, clean ASCII lines, zero garbage |
| R1-R3 regressions | pairing, BT-PTT2 headset audio, normal PTT — all y |
| R4 two-device (Jabra + TID-PTT) | behaves as on S1 — the known single-audio-bind limitation, **not** a v2 regression (two-device effort parked, §39) |

The task goal is fully met: `cat /dev/ttyACM0` + button press = the three texts, on all four
press paths, with no side effects. The context rule (§43.9) is confirmed as the v1 root cause:
same emit, moved from the TX-start tail (locked) to the standby TX-start entry (clean).

## §43.12 What the STOCK firmware does on `/dev/ttyACM0` (2026-12-02)

Answer to "what is written / which commands are accepted" — static decode of stock v50
(`work/app_dec.bin`, vendor objdump) against the ch. 41 hardware baseline.

**TX (radio → host): the stock app writes NOTHING in normal operation — HARDWARE-CONFIRMED
(ch. 41: 0 bytes idle, no reply to ASCII/AT probes, pyusb bulk-IN timeouts).** The only two
stock callers of the CDC writer `0x01E5BEF2` are both inside the framed protocol below
(`0x01E5E8EE` = framed response writer; `0x01E70F76` = tiny byte/callback shim), so outside a
host-started protocol session the port is mute. **There is no text console, no AT parser, no
printf-style debug output anywhere in the app.**

**RX (host → radio): a binary framed config/programming protocol, fully decoded (static):**

| piece | VA / value |
|---|---|
| frame scanner | `0x01E5C0C2` — reads USB into a malloc'd window, scans the accumulator for the magic, compacts partial frames |
| accumulator buffer | RAM `0x118C0` (= `[0x102F0+5584]`) |
| frame magic | bytes `5A AA A5` at frame offset 0..2 |
| frame length | big-endian u16 at offset +3/+4 (payload len; total = len+5) |
| checksum | over the payload, fn `0x01E50BA0` — mismatch ⇒ frame dropped |
| command byte | offset +8, accepted range `0x22..0x27` — **exactly 6 commands** (`tbb` table `0x01E5BFF4`) |
| param byte | offset +9; each case stores it into a config-struct field (`+4/+40/+64/+76` seen) |
| dispatcher | `0x01E5BFA0` (validate + `tbb` case jump) |
| response | framed ACK via `0x01E5BF6A` (same `5A AA A5` writer family), resp cmd bytes `0x24/0x25/0x26/0x27/0x0B`; error ⇒ resp `0xFF` |

This is the JieLi USB programming-cable family — the same world as `usb_wr_freq_task`
(`FUN_01e71734`, request-block magic `0xfa58`, create `0x01E71C84`): frequency/device writes.
It explains the ch. 41 silence exactly: ASCII/AT probes fail the magic and checksum and are
dropped without any reply. Unknowns left open (not needed for the verdict): exact semantics of
each opcode `0x22..0x27` (config-field writes, likely frequency/cal), the checksum algorithm,
frame layout beyond +9. `rcsp_task` (the BT-side JieLi control protocol) is unrelated to CDC
and still undecoded.

## §43.13 What else can the ttyACM0 be used for — ideas register

Ideas only; nothing here is built or authorized. Every TX idea rides the hardware-proven
logger idiom (§43.9); every RX idea needs a cave parser (new patch work).

1. **Full-duplex debug console (recommended next step).** RX: hook the stock scanner/dispatcher
   path (or read the bulk-OUT EP from the usb task context) with a cave line-parser; TX:
   `0x01E5BEF2` from the usb task (blocking-safe by the §43.9 rule — same task that already
   blocks in `cdc_write_data`). Gives `echo cmd > /dev/ttyACM0` → response. Budget: cave window
   `0x01EA76DE..0x01EA7849` shared with the option family (one occupant per build).
2. **`res_nor` dump — the first-ever view of the external NOR.** The app reads its own flash
   through the SFC; a peek command (dump VA range as hex lines over CDC) would for the first
   time expose flash `[0x100000, 0x300000)` — the `res_nor` volume (tone files, resources,
   ch. 40) that the 1-MiB-masked uboot can never reach. Highest unique value of all ideas.
3. **RAM/flash peek (`dump <addr> <len>`)** — same machinery as (2), also covers RAM: live
   values of `0x102F0`, conn records, routing byte — the two-device effort's missing
   observability (§39 telemetry wish).
4. **JLFS directory listing** — the app has the fs APIs (`tools/jl_jlfs.py` knows the on-flash
   format); a console command could list `storage/res_nor/C/tone/...` and confirm §40.12's
   tone-file model on the live device.
5. **Event telemetry stream** — BT connect/disconnect, TX start/stop, menu, squelch as log
   lines using the proven emit points; zero RX needed; each event = 4-8 B cave stub at a
   safe context + the §43.9 idiom.
6. **Private coexisting protocol** — extend the `5A AA A5` framing with our own opcodes
   (e.g. `0x40+`): stock cable tooling keeps working, our host scripts get a binary channel
   (framing/checksum code already in silicon).
7. **Debugger-lite** — pending-command byte + drain in the usb task; breakpoints = emit +
   bounded halt-loop. Technically plausible, operationally risky (watchdog, RF timing); bench
   territory only.
8. **Remote code execution** — trivially follows from any RX parser (jump into a RAM buffer).
   NOT recommended: bypasses every safety property this project holds dear (uboot brick rule,
   propose-don't-flash). Listed for completeness; treat as last resort.

Constraint that applies to all: the §43.9 CONTEXT RULE — `0x01E5BEF2` may block; emit only
from blocking-safe task contexts (proven: key-press/PF executor, standby TX-start entry
`0x01E794A2`, usb task; forbidden: the RF TX-start tail).
