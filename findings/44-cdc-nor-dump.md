# 44 — USB CDC res_nor dump: `--nor-dump` (2026-12-03)

**Task (user, verbatim):** *"2 can be one shot operation under the main ptt button; main ptt
button press dumps full nor once over ttyACM0"*

**STATUS: v3 BUILT — READY TO FLASH (UNTESTED).** One main-PTT press dumps the **full external
NOR (`res_nor`, flash `0x100000..0x300000` = 2 MiB)** over `/dev/ttyACM0`: header line, then
8192 × 256 B raw chunks, or `ERR\n` if the read fails (v3 is self-diagnosing — §44.10). Chains
onto [`--serial-hello` ch. 43](43-usb-cdc-serial-hello.md) (its `serial_ptt` tail jumps into
this cave), so the press first prints `Hello`, then streams the dump. **Every press dumps**
(v1's once-per-boot guard was the v1 bug — §44.8/§44.9). Lineage: v1 `405c13f2…`
FIELD-PARTIAL-FAIL (§44.8) → v2 `307dde78…` FIELD-FAIL: header only, zero payload (§44.9,
currently on the radio) → **v3 `work/ch44_nordump3.bin`
`3905c9b7f3425a599058ad54ed817dc85e9ddae2764482ae83ad22d197cb0616`** = same cave length
(154 B @`0x01EA779E`) + preflight + `ERR` marker (§44.10). All built from **stock**
`Dumps/dump_internal.bin` with `--PTT=PTT` (★ §44.4a: the dump chain rides the plain-PTT path;
the BT-PTT remap must be OFF for the main PTT to trigger it). v3 vs the v2 image = 128 B in
sector `0x0AC000` only, uboot equal; stage `work/ch44_nordump3.sh` + card
`work/ch44_nordump3_c.sh` + host capture `work/ch44_nor_capture.sh`.

---

## §44.1 Why: the second flash has never been readable

[Ch. 40 §40.12](40-radio-jlfs-filesystem.md) proved the voice prompts live on a **second
(external) SPI NOR** at flash `[0x100000, 0x300000)` — the `res_nor` volume. The uboot
flash interface only ever mapped the internal 1 MiB, so this chip has been absent from every
dump ever taken. This option reads it through the **running app's own driver** and streams
it out the CDC port proven working in ch. 43.

## §44.2 Static pass: the read primitive

**`_norflash_read` @`0x01E4C386`**: `r0 = flash addr, r1 = dst buf, r2 = len, r3 = cache`;
**success = `r0 == 0`**; mutex taken internally; length clamped ≤ 4096 internally;
`r3 = 0` = direct DMA into the caller's buffer (no cache alloc).
Pinned by compiling the SDK twin `apps/common/device/norflash/norflash.c`
(`work/sdk-forks/Acy19888_fw-AC63_BT_SDK`, vendor clang, `-DTCFG_NORFLASH_DEV_ENABLE=1`)
and byte-matching the 16 B prologue; the two ops-table `[3]` readers
(`norflash_dev_read` → `0x01E4C5D8`, `norfs_dev_read` → `0x01E4CAF0`) both tail-call it.
Device table @`0x01E24734`; `res_nor` priv @`0x01E93604` = `{spi_num 2, cs 0x17, …,
start 0x100000, end 0x300000}` — raw flash address space, no FS layer. **AVOID** the driver
struct `_norflash` RAM `0x10330` and its cache span `0x1AF48..0x1BF48`.

**TX primitive**: `0x01E5BEF2` (ch. 43) — blocking, ≤ 256 B chunks, silent instant no-op when
the host port is closed (gates `[0x102F0+0x168]` handle + `b[0x1AF88]&0x12`).

**Scratch**: guard byte RAM `0x1C030`, 256 B buffer `0x1C040..0x1C13F` — pointer-scan CLEAN
(never referenced by any 32-bit word in the app). Cave window `0x01EA779E..0x01EA7849`
(171 B ALLZERO across v44/v45/v50, right after the ch. 43 v2 cave ending `0x01EA779D`).

## §44.3 The cave: `work/ch44/nordump.S` (168 B @`0x01EA779E`)

```
nordump:  guard: r3=0x1C030; if b[r3]!=0 goto tail; b[r3]=1
          emit "NORDUMP 100000 200000\n" (22 B) via 0x01E5BEF2
          push {r7-r4}
          r4=0x100000  r5=0x1C040  r6=0x01E4C386  r7=8192
top:      r0=r4 r1=r5 r2=256 r3=0; call r6; if (r0!=0) goto err
          r0=0 r1=r5 r2=256 r3=0x01E5BEF2; call r3
          r4 += 256;  r7 -= 1;  if (r7!=0) goto top
          emit "NORDUMP END\n" (12 B)
          pop {r7-r4}
err:      pop {r7-r4}
tail:     r0 = b[r4+0x77] >> 7   # recompute the stock TAIL_VFO value
          r3 = 0x01E75E56; goto r3
```

Design notes:

- **`r4`–`r7` are callee-saved and LIVE at `TAIL_B`** → push/pop around the loop; sim N5
  proves `r4 = gp (0x102F0)` is restored on every exit path.
- **TAIL_B consumes `r0`** (`b[r4+70] = r0` @`0x01E75E56`) — the tail must replay the stock
  value computation `r0 = b[r4+0x77] >> 7` (the current-VFO byte), exactly the 4 B that the
  `TAIL_VFO` redirect displaced.
- **No add-immediate on pi32v2** (`isa/pi32v2.toml`): `r4 = r4 + r3` / `r7 = r7 - r3` reg
  forms (`cc 1c` / `ff 1e`); `r2 = 256` via the 4 B mod-imm form.
- Read failure aborts to the tail — the host simply sees a truncated stream (no error line).
- Oracle (`pi32v2isa disasm --base 0x01EA779E`): **zero `???`**; vendor objdump shows every
  instruction in vendor form.
- **jl_sim 5/5** (`work/ch44/nordump_sim.sh`): N1 first-read args `(0x100000,0x1C040,256,0)` +
  guard set; N2 header emit args; N3 guard=1 → straight to `TAIL_B`; N4 read-fail → err path;
  N5 full 8192-chunk loop end-to-end (read+cdc stubbed) → `TAIL_B`, `r1` = footer, gp restored.

## §44.4 The chainer: `--nor-dump` rides on `--serial-hello`

The v2 cave's `serial_ptt` ends with the 8 B tail `c3ff565ee701d300`
(`li r3=0x01E75E56; goto r3`) at `SERIAL2_CAVE_BYTES[0x52]` (VA `0x01EA7774`). With
`--nor-dump` the **first 4 B** become `goto32 0x01EA779E` (`c0ea1300`), the remaining
`e701d300` stays as dead bytes:

```
NORDUMP_SERIAL2_CAVE_BYTES = SERIAL2[:0x52] + goto32(0x01EA7774→0x01EA779E) + SERIAL2[0x56:]
```

★ Replacing only 4 B (not the full 8) keeps the payload **123 B** so the cave's absolute
string VAs (`li r1=0x01EA777C…`) stay valid — a 6 B replacement shortens everything and
silently corrupts the strings. When the option is off the v2 bytes are **byte-identical**.

### §44.4a ★ Chain-path lesson: the dump image must be built `--PTT=PTT`

`serial_ptt` (and therefore the nordump chain) is reached through the **`TAIL_VFO` redirect
@`0x01E75E50` = the plain-PTT-action path**. The first image (`2f076fc9…`, built from S1 with
`--PTT=BT-PTT`) wired the chain correctly but the physical main PTT then took the BT-PTT hook
(`0x01E794A2`) and **never reached `serial_ptt`** — a main-PTT press would print
`Hello BT-PTT` and NOT dump. Further: building from a REMAPPED base with `--PTT=PTT` does not
revert the remap (the patcher writes nothing at PTT-action sites for the stock action), so the
fix is to build from **stock `Dumps/dump_internal.bin`** with `--PTT=PTT`. The result: the main
PTT is a stock plain action (keys TX normally, prints `Hello\n`, triggers the dump); PTT2 keeps
the BT-PTT2 remap (`Hello BT-PTT2`); OD-PTT is also plain → it too triggers the dump
(guard = once per boot). Final image `405c13f2…`; vs `work/ch43_hello2.bin` the diff is
176 B over `{0x057000, 0x0A0000, 0x0A1000, 0x0C2000}` (remap revert) + `0x0AC000` (serial
variant + nordump cave).

## §44.5 Wire format

**v3 (current):**

```
"NORDUMP 100000 200000\n" | (2 MiB raw, 256 B chunks)     success
"NORDUMP 100000 200000\n" ... "ERR\n"                     read failed / driver uninitialized
```

(v1/v2 had a `"NORDUMP END\n"` footer and a silent read-fail path — the footer was dropped in
v3 to pay for the diagnostics, §44.10.)

`work/ch44_nor_capture.sh` captures `cat /dev/ttyACM0` and verifies: every
`NORDUMP 100000 200000\n` header found, payload up to `NORDUMP END\n` must be exactly
2097152 B, prints per-dump sha256. Synthetic test (one full + one truncated dump) verified:
full → OK + sha256, truncated → `INCOMPLETE — no footer`, exit 1. ★ Under v3 the success
stream has no footer — treat "2097152 B after the header" as complete; an `ERR\n` segment is
the explicit failure marker (the capture script counts it as binary noise, the v3 card parses
it).

## §44.6 Patcher integration

`--nor-dump` (ch. 44): **requires `--serial-hello`**; exclusive with the cave-window options
(`--redial-*`, `--incoming-*`, `--led-probe`, `--bind-c`, `--jabra-keep`, `--cmd5-*`,
`--gate-close`, `--r1-*`, `--d1-target-wait`). New site `nordumpcave` @`0x01EA779E`
(states `native`/`nordump` + recognition overages of every longer window cave).

★ **Composite-teach lesson**: `find_app_start` validates EVERY site's ctx window, and the
wider sibling caves (`r1bcave` 78 B @`0x01EA7758`, `inchrdlcave` 174 B, `bindccave` 290 B @
`0x01EA7722`) SPAN the nordump window. Teaching them only the serial-variant slice made the
finished image unrecognizable. Fix: when teaching `serialhello_nordump`, overlay
`NORDUMP_CAVE_BYTES` wherever the sibling ctx intersects `[0x01EA779E, +168)` — the same
"sites sharing the window must mirror sibling states" rule as §39.19/§39.23, now in both
directions (nordump↔serial). R-series composites (`cmd5target`, `cmd5target+d1thunk`,
`d1thunk`, `incmode3`, `inchfp`, `inchrdlappswap`) taught likewise via `_nd_overlay`.

Both suites green (`verify_actions.py` / `verify_cli.py` = 0 failures); `--show` clean on
`work/ch43_hello2.bin`, S1 `work/ch32_bt_e7.bin`, `work/ch43_hello.bin`,
`Dumps/dump_internal.bin`, and the new image (targets `serialhello_nordump` + `nordump`).

## §44.7 Build + field protocol

```bash
# build (done): stock + --PTT=PTT so the main PTT reaches the chain (§44.4a)
python3 tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin \
    work/ch44_nordump.bin --bt 4 --PTT=PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2 \
    --no-kick --force-page-scan --force-role-keep --no-disconnect-13 --no-pairing-kick \
    --serial-hello --nor-dump
# image: work/ch44_nordump.bin 405c13f24ef8d0ba181826c3e5563e28fb0652b89f10c4cff03f606555ed051c
sudo bash work/ch44_nordump.sh          # stage: 5 sectors, uboot double-assert, full readback verify
bash work/ch44_nor_capture.sh &         # host capture (or use the card, it starts its own)
bash work/ch44_nordump_c.sh             # card: T1 dump / T2 watchdog gate / T3 guard / T4 re-arm / T5 PTT2 / regressions
```

**Risk gate T2**: the dump runs inline in the key-press task — 2 MiB over CDC takes seconds;
the watchdog budget is unknown. If the radio resets mid-dump, plan-B = per-press slices
(e.g. 256 KiB per press, index in the header line). Closed-USB press = silent no-op BUT the
guard still latches — that press is wasted until cold boot (card warns).

## §44.8 Field verdict

**PARTIAL 2026-12-04** — `Hello` paths confirmed on `work/ch44_nordump.bin`
`405c13f2…`: main-PTT press prints `Hello\n` (plain path ⇒ image held, remap
revert live), PTT2 prints `Hello BT-PTT2`. **No `NORDUMP` header observed** in
two captures (`/tmp/abc.out` 32 B, `/tmp/abc2.out` 6 B).

Zero-build discriminator run same day — **full chain jl_sim PASS**: overlay
`NORDUMP_SERIAL2_CAVE_BYTES` @`0x01EA7722` + `NORDUMP_CAVE_BYTES`
@`0x01EA779E`, `--start 0x01EA775C` (serial_ptt entry, `r4=0x102F0`,
guard seeded 0) → stop-va `0x01EA779E` HIT (18 steps: `Hello` emit + goto32
`c0ea1300` transfer correct) → continue to stop-va `0x01E4C386`:
`r0=0x100000 r1=0x1C040 r2=256 r3=0` all OK. **Chain bug excluded statically.**

⇒ LEADING CAUSE: **guard byte RAM `0x1C030` already consumed** — a main-PTT
press with the USB port closed (or before the capture started) fires the cave,
the header/chunks hit the closed-port instant no-op, and the guard stays set
for the boot (§44 design note). Every later press = `Hello` only.

DECISIVE TEST (no rebuild): cold-boot (power cycle) → start
`work/ch44_nor_capture.sh` → **ONE** main-PTT press. Header + 2 MiB + footer =
feature works, guard semantics confirmed. Still only `Hello` = escalate to
flash readback of sector `0x0AC000` (`0xAC722` variant / `0xAC79E` cave).

```
| date | image | T1 dump | T2 alive | T3 guard | T4 re-arm | T5 PTT2 | payload sha256 | notes |
| 2026-12-04 | 405c13f2… | n (no header) | y (radio fine) | n/a (guard suspect) | pending | y 'Hello BT-PTT2' | — | Hello plain-path print CONFIRMED (image held); chain sim PASS; guard-consumed hypothesis; cold-boot re-test prescribed |
```

**Verdict 2026-12-04 (cold-boot re-test, same day):** header + 2 MiB NOT observed even after
power-cycle with capture running first — the guard hypothesis held: cold RAM at `0x1C030` is
**never zeroed at boot**, so garbage ≠ 0 tripped the skip on the very first press. v1 =
FIELD-PARTIAL FAIL: chain proven ('Hello' prints), dump never starts. Fix = v2, guard removed
entirely (§44.9).

## §44.9 v2: guard removed — every press dumps

**Design (2026-12-04):** the RAM guard (`0x1C030`) was the only reason a press could be
wasted, and cold RAM made it fire falsely. v2 cave = same flow **without guard**: every
main-PTT press runs the full dump inline; re-press = retry; closed port = harmless no-op (TX
primitive returns instantly, §44.2). Footer `NORDUMP END\n` kept; read-fail path stayed
**silent** (pop → tail) — the gap that made the v2 field result ambiguous and forced v3.
Cave 154 B @`0x01EA779E` (ends `0x01EA7838`), oracle-clean, jl_sim 5/5
(`work/ch44/nordump_sim.sh` v-generation), suites 0/0, `--show` clean. Image
`work/ch44_nordump2.bin` `307dde78…` = v1 image + 158 B in sector `0x0AC000` only, uboot
equal; stage `work/ch44_nordump2.sh` + card `work/ch44_nordump2_c.sh`.

**FIELD 2026-12-05 — FAIL (headers only).** Capture
`/tmp/opencode/ch44_nor_raw_20261205_083232.bin` (user ran `work/ch44_nor_capture.sh`,
pressed buttons, Ctrl-C) contains exactly:

```
Hello
NORDUMP 100000 200000
Hello BT-PTT2
Hello
NORDUMP 100000 200000
```

Read: headers emit on **every** main-PTT press — guard fix + chain + T3 re-arm all
**hardware-proven**. But **zero payload bytes** after each header and **no footer**, while the
radio stayed alive between presses (a BT-PTT2 press printed in between; a second press emitted
a second header). Leading model: the dump loop enters and exits via the read-fail path — the
first `_norflash_read` returns non-zero and the silent err bail produces exactly this
signature. A deadlock inside the read was rejected because the second press fired normally.

## §44.10 v3: static re-verification + self-diagnosing cave

**Static pass 2026-12-05 — the v2 argument form was CORRECT** (prime suspect eliminated):

- `_norflash_read` @`0x01E4C386` = SDK fork
  `work/sdk-forks/Acy19888_fw-AC63_BT_SDK/apps/common/device/norflash/norflash.c:355`
  `int _norflash_read(u32 addr, u8 *buf, u32 len, u8 cache)` → `r0=addr, r1=buf, r2=len,
  r3=cache`, success `r0 == 0`. Vendor objdump entry: `79 04 [--sp]={rets,r9-r4}; r6=r3;
  r5=r2; r8=r1; r7=r0; r4=0x66C0; r9=r4+24; mutex_pend(0x66D8,0); if(r6==0) goto 0x1e4c3dc` —
  `cache==0` skips the cache window straight to the SPI command path (spi_num `b[0x66D0]`,
  spi_r_width `b[0x66D1]`, 0x3b dual / 0x6b quad, `[0x66C8]` = spi handle).
- Caller shapes confirm: `norflash_dev_read` @`0x01E4C5D8` calls it with
  `r0=[[dev+4]+4], r1=buf, r2=n<<9, r3=1`; `norfs_dev_read` @`0x01E4CAF0` (res_nor ops[3])
  same shape with `r3=0`. All 5 callers: `0x01E4C5AC/0x01E4C5EA/0x01E4C704/0x01E4C7B6/
  0x01E4CAFE`.
- **TX primitive safe for 256 B**: `0x01E5BEF2` chunks >256 internally (loop @`0x01E5BF24`,
  `min(len-4,256)` per `usb_g_ep_write` @`0x01E5BDD2`); gate fail = instant return 0.
- **Device table solved**: `struct device_info` = `{name ptr, OPS ptr, PRIV ptr}` — fat_nor
  @`0x01E24734` (ops `0x01E93484`, priv `0x01E935EC`), res_nor @`0x01E24740` (ops
  `0x01E934A4`, priv `0x01E93604` = `{spi_hw_num 2, cs 0x17, read_width 0, spi_pdata
  0x01E9361C, start 0x100000, end 0x300000}`). res_nor ops[3] = `0x01E4CAF0`.
- **The driver works at runtime**: tone-file playback (§40.12) reads res_nor through this same
  path, so it is initialized post-boot. Root cause of the v2 read-fail is **not reachable
  statically** ⇒ v3 makes the cave self-diagnosing.

**v3 cave** (`work/ch44/nordump.S`, 154 B — same length as v2, ends `0x01EA7838`): header
emit → **preflight** `r0=[0x66C8]; if (r0==0) goto err` (driver-uninit detector) → loop
{read 256 → on fail `goto err1`; emit; advance} → tail; **err emits `"ERR\n"`** before the
tail (footer dropped to pay for the diagnostics). Field discriminators:

| capture shows | meaning |
|---|---|
| `header` + data | FIXED |
| `header` + `ERR` | read refused (non-zero return) or driver uninitialized (preflight) |
| `header` + silence | hang/crash **inside** `_norflash_read` — card asks: boot tone seen? |

Build + validation: oracle as/ld/objcopy clean, disasm zero `???`; **jl_sim 6/6**
(`work/ch44/nordump_sim.sh`: M1 hdr args, M2 read args, M3 read-fail → `ERR` emit via TX
recording stub `work/ch44/stx.S`, M4 full-loop e2e, M5 chain entry→cave, M6 preflight-fail →
`ERR`); patcher `NORDUMP_CAVE_BYTES` swapped to v3, v2 payload kept as legacy recognition
state `nordump_v2` (+ composite `serialhello_nordump_v2`) in the end-of-`build_patches` teach
loop; both suites 0/0; `--show` clean on v1/v2/S1/stock images. Image
`work/ch44_nordump3.bin` `3905c9b7f3425a599058ad54ed817dc85e9ddae2764482ae83ad22d197cb0616`
(427 plaintext bytes vs stock; vs v2 image = 128 B in sector `0x0AC000` only), uboot asserted
equal to `Dumps/dump_pre_ch30.bin`; stage `work/ch44_nordump3.sh` + card
`work/ch44_nordump3_c.sh` (T1e = the reboot question).

```
| date | image | T1 dump | T2 alive | T3 re-arm | T4 cold-boot | T5 PTT2 | payload sha256 | notes |
| 2026-12-05 | 307dde78… (v2) | n — header only, 0 payload bytes | y | y (2nd press re-emits header) | pending | y | — | guard fix PROVEN; read-fail silent bail = signature; → v3 self-diagnosing |
| 2026-12-05 | 3905c9b7… (v3) | n — `ERR` FAST, no reboot | y | y | y | y | — | ★ ROOT CAUSE FOUND: preflight fired = `[0x66C8] == 0` = device NOT OPEN at press time → §44.11, v4 |
| 2026-12-05 | d0902aad… (v4) | n — `ERR` FAST again, no reboot | y | — | — | — | — | open/close wrapped yet ERR persists = open-fail OR read-fail, code invisible → v5 emits `E`+code §44.13 |
| 2026-12-05 | 23ef5f18… (v5) | n — `E`+`0x02` after header, no reboot | y | y | y | — | — | E 0x02 = **mutex_post result** — driver returns post result, not a status; v4/v5 `!=0` checks bailed ON SUCCESS §44.14 → v6 ignores returns |
| 2026-12-05 | cf53070c… (v6) | n — header emitted then **CRASH/reboot at press** (dmesg USB disconnect + hub re-enumeration); ZERO payload bytes | y | y | y | alive after reboot | §44.15: open failed (v5 `E` 0x02 = open's return), v6 ignored it → NULL `[0x66C8]` handle → read faulted in spi helpers → **v7 STATE-BLOCK PROBE** |
| 2026-12-06 | 2cebaf93… (v7) | n — **44 B: header + 16 B state block arrived, then REBOOT** (dmesg USB re-enumeration); no 256 B payload | y | y | y | alive after reboot | §44.16 DECODE: `flash_id` 0x00852018 / `capacity` 0x01000000 / `spi handle` 2 ⇒ **OPEN PROVEN OK** — crash at read OR 256 B payload TX (TX only proven ≤22 B in press ctx) → **v8 STATE-2 DISCRIMINATOR** |
| 2026-12-06 | 4c58fd4c… (v8) | **partial — read PROVEN, payload 2/6 presses, ZERO crashes** | y | y | y | alive | §44.17: real JLFS payload (‘tone’+‘index.idx’ at 0x100000) delivered presses 1+2, silently dropped 4/6 = TX FIFO-race zero-return bail (primitive returns bytes-written, no retry) → **v9 RETRY PROBE** |
| 2026-12-07 | c7efe907… (v9) | **partial — payload 3/5 presses (v8: 2/6), ZERO crashes** | y | y | y | alive | §44.18: retry helps; state blocks healthy every press (fid 0x00852018/cap 0x01000000/handle 2, open_cnt +1/press); 300-try spin < 1 full-speed USB frame (1 ms) = drain window too short → **v10 cap 65535** |
| 2026-12-07 | 319b21b2… (v10) | **FAIL — payload 2/4 presses (v9: 3/5, v8: 2/6) = ZERO improvement; cap theory DEAD** | y | y | y | alive | §44.19: TX primitive PRESERVES r4–r7 (retry loop structurally sound) + `usb_g_ep_write` decoded: success = returns len, **failure = 0 via a hardware busy/timeout path that is LATCHED for the press** — 65535 retries (~100 ms+) never recover ⇒ drops are state-latched, not spin-length. Next: (a) v10c delay probe (~2–5 ms busy-wait before the payload TX = latch-class discriminator), (b) v11 background/task streaming (true one-shot; console-task cave collides @`0x01EA7722`+293 vs `0x01EA779E`; TMRADD CREATE `0x01E248EC` field-UNVERIFIED), (c) stop at diagnostic closure |
| 2026-12-08 | 984a4361… (v10c) | **FIELD FLAKY 2026-12-08 — delay ZERO effect: 2/4 delivered (v10: 2/4, v9: 3/5, v8: 2/6); timing/latch theory DEAD (pre-registered FLAKY branch)** | y | y | y | zero crashes; state healthy every press; payload byte-identical JLFS dir data when delivered | §44.21: routes = (i) v11 task-context emitter (only path to a true one-shot; uncertain) / (ii) STOP at diagnostic closure. Radio holds v10c. |
| 2026-12-08 | 7d9c282d… (v11) | **FIELD PASS 2026-12-09 — FULL 2 MiB over CDC in <20 s (1 header + exactly 0x200000 B + zero extra bytes, payload sha256 `028bb1ed…`); DRAIN-TASK class CONFIRMED — task-context emitter delivers 100 % where the press-context inline path latched-dropped (v8–v10c); on-disk capture file later truncated to 0 B by a script re-run — deep payload verification PENDING re-capture** | — | — | — | — | §44.22: design+build record; verdict ladder: FULL 2 MiB = drain-task CONFIRMED; PARTIAL = v11.2 pacing/retry; HEADER ONLY = new class → STOP; §44.23 FIELD-PASS record |
```

## §44.11 v3 field: root cause FOUND — the device is not open at press time

**FIELD 2026-12-05** (user, verbatim): `bash work/ch44_nor_capture.sh /tmp/nor3.bin 20` →
32 bytes captured; `cat /tmp/nor3.bin` = `Hello\nNORDUMP 100000 200000\nERR\n`.

The `ERR` marker fired **fast**, radio alive, no reboot. Discriminator table resolved:
the only `ERR` source that can fire before any read is the **preflight** —
**`[0x66C8] == 0`, the SPI handle is NULL = the norflash device is NOT OPEN at press
time.** The chain (press → serial_ptt → goto32 → cave) and the TX path are both
hardware-proven by the header itself. v3's self-diagnosing design did exactly its job:
without the preflight the cave would have crashed inside the spi helpers.

**Why silence in v2 is now fully explained**: raw `_norflash_read` (full objdump
`0x01E4C386..0x01E4C46A`) has **no open check and no non-zero return path** — it returns
the `mutex_post` result (0 on completion); with `[0x66C8] == 0` the first
`spi_cs_l`/`spi_write_byte` on a NULL handle faults. v2's silent bail was this fault
class (watchdog) or the tone-path open/close racing ours — moot now: the fix is to open.

**Open/close decoded 2026-12-05** (vendor objdump; `li rN,0x66C0` scan of
`work/app_dec.bin` → 13 sites: `0x1E4BCF0/BD8E/DBBE/BE06/BE26/BE98/BEFC/BFFA/C028/C390
(read)/C47C/C85A/C974`):

| fn | VA | contract |
|---|---|---|
| `_norflash_open` | `0x01E4C478` | arg `r0` **ignored** (ops[1] thunk `0x01E4CAC2` = `r0=0; goto`); `mutex_pend(0x66D8,0)`; `open_cnt` (RAM `0x66D3`) `== 0` → full init: spi cs/clk config, JEDEC 3-byte id → `[0x66C0]`, capacity → `[0x66C4]`, **spi handle → `[0x66C8]`**, cache `b[0x102F0+248]=1` + `malloc(4096)` → `[0x102F0+252]`; else `open_cnt += 1`. Returns `r0`: 0 ok, `-14`/`-19` fail. **REFCOUNTED → safe while tones hold it open.** Callers `0x01E4C5CE`, `0x01E4CAE6`. |
| `_norflash_close` | `0x01E4C972` | arg `r0` ignored; `mutex_pend`; `open_cnt == 0` → exit; `-= 1`; only at **0** full teardown (cache flush/free via `0x102F0+252`, spi close/free of `[0x66C8]`). Balanced pair with open = **zero side effects on the tone path**. |
| boot init | `0x01E4C026` (via ops[0] thunk `0x01E4CABE`) | `_norflash_init` family — partition loop with ASSERTs. **DO NOT call** from a cave. |

RAM control block `0x66C0`: `flash_id +0`, `capacity +4`, spi handle `[0x66C8]`,
`spi_num b[0x66D0]`, `r_width b[0x66D1]`, `open_cnt b[0x66D3]`, mutex `+24`.

## §44.12 v4: open/close around the dump loop — BUILT, STAGED, UNTESTED

`work/ch44/nordump.S` v4 (**168 B**, ends `0x01EA7848`, window end `0x01EA7849`, 1 B
spare): header emit → `li r3=0x01E4C478; call r3; if (r0!=0) goto err` → push `{r7-r4}` →
loop {read 256 → fail `goto err1`; TX 256; `r4 += 256` (mod-imm `04 e1 00 41`);
`r7 -= 1` (`ff 3f`)} → pop → **close** `0x01E4C972` → tail; `err1`: pop → **close** →
`err`: emit `"ERR\n"` → tail. Preflight dropped (cause known); `ERR` now discriminates
open-fail/read-fail. `str_hdr` `0x01EA782C`, `str_err` `0x01EA7842`. Loop-overhead trim
(`r4 += 256` + `r7 -= 1` replace v3's `li`+reg-add pairs) paid for the two calls.

Validation: oracle as/ld/objcopy clean, disasm zero `???` (all branch targets verified:
open-fail → `0x01EA780C`, read-fail → `0x01EA7802`, `top`, tail); **jl_sim 6/6**
(`work/ch44/nordump_sim.sh`: M1 hdr args, M2 open reached after hdr, M3 open-fail → `ERR`
+ **no close** (counter `0x1C14C` = 0), M4 read-fail → **close once** + `ERR`, M5 full
e2e 8192 chunks → close once → tail, M6 chain `0x01EA775C` → cave; new close-recording
stub `work/ch44/stc.S`); patcher `NORDUMP_CAVE_BYTES` = v4 (byte-exact vs
`work/ch44/nordump.bin`), v3 payload kept as legacy state `nordump_v3` (+ composite
`serialhello_nordump_v3`); both suites 0/0; `--show` clean on v1/v2/v3/S1/stock.

Image `work/ch44_nordump4.bin`
`d0902aadebfe5f8d9a7c133bba52a3c4c624d5a97942a431c5e01d0d0dd340b0` (438 plaintext bytes
vs stock; **vs v3 image = 146 B in sector `0x0AC000` only** — VM sector now identical,
both built from `Dumps/dump_internal.bin`), uboot `0x0000-0x4FFF` asserted equal to
`Dumps/dump_pre_ch30.bin`. Stage `work/ch44_nordump4.sh` + card
`work/ch44_nordump4_c.sh`. **UNTESTED on hardware.**

```bash
sudo bash work/ch44_nordump4.sh          # user flashes
bash work/ch44_nordump4_c.sh             # trial card (expect header + ~2 MiB data)
bash work/ch44_nor_capture.sh /tmp/nor4.bin
```


## §44.13 v4 field: ERR again → v5 error-code diagnostic — BUILT, STAGED, UNTESTED

**v4 FIELD 2026-12-05 (user flashed the full image directly: `JL: write 0x00000000
../h3plus/work/ch44_nordump4.bin` + erase/write 1 M + exit; rebooted, USB in, one
main-PTT press, `cat /dev/ttyACM0`) — verbatim output:

```
Hello
NORDUMP 100000 200000
ERR
```

`ERR` FAST, no hang, no reboot — identical signature to v3. Analysis: v4 has no
preflight, so its `ERR` can only come from the **open-fail** or **read-fail** path;
static proof says `_norflash_read` has no non-zero return path (§44.11) ⇒ top suspect
= **`_norflash_open` returned non-zero**: `-19` (JEDEC id read fails in our press
context — spi not up the way the tone path has it up?) or `-14` (`open_cnt != 0` but
`flash_id == 0` — half-initialized block). Which one decides the next lever, and the
current cave cannot tell ⇒ **v5 = error-code emit**.

**v5 cave** (`work/ch44/nordump.S`, **162 B**, ends `0x01EA783E`, window end
`0x01EA7849`, 11 B spare): identical to v4 except the err path stores `0x45` (`'E'`) +
the failing `r0` low byte into the dead read buffer (RAM `0x1C040`/`0x1C041`) and emits
**2 bytes** `'E'+code` (no `\n` — 3 B would overflow the window); the `ERR\n` string is
dropped; the err1 (read-fail) **close is dropped** (diagnostic build — an unbalanced
open is harmless across reboot). `str_hdr` `0x01EA782A`; branches open-fail →
`0x01EA7804`, read-fail → `0x01EA7802`, tail `0x01EA781C`. New oracle encodings:
`b[r1+0]=r2` = `9a 40`, `b[r1+1]=r0` = `98 41`, `r2 = 69` = `52 25`.

Field discriminators (bytes right after the header — ★ read the capture with `xxd`, the
code byte is binary): `~2 MiB data` = FIXED; `E ED` = open `-19` JEDEC fail in press
context; `E F2` = open `-14` half-init; `E xx` other = read refused (`r0 = xx`);
silence = hang/crash.

Validation: oracle as/ld/objcopy clean, disasm zero `???`; **jl_sim 6/6**
(`work/ch44/nordump_sim.sh` re-pinned: M3 open-fail → TX `0x1C040`/2 + mem
`0x1C040:45` `0x1C041:ED` + close counter 0; M4 read-fail → `E 01`, no close; M5 e2e
8192 chunks → close once → tail); patcher `NORDUMP_CAVE_BYTES` = v5 (byte-exact vs
`work/ch44/nordump.bin`), v4 payload kept as legacy state `nordump_v4` (+ composite
`serialhello_nordump_v4`); both suites 0/0; `--show` clean on v1/v2/v3/v4/S1/stock.

Image `work/ch44_nordump5.bin`
`23ef5f181b409664d915aa0351d425641a053db44d5eec96d785f4cd6cc4218d` (432 plaintext bytes
vs stock; **vs v4 image = 62 B in sector `0x0AC000` only**), uboot `0x0000-0x4FFF`
asserted equal to `Dumps/dump_pre_ch30.bin`. Stage `work/ch44_nordump5.sh` + card
`work/ch44_nordump5_c.sh`. **UNTESTED on hardware.**

```bash
sudo bash work/ch44_nordump5.sh          # user flashes
bash work/ch44_nordump5_c.sh             # trial card (xxd the capture — E+code byte)
```

## §44.14 v5 field: `E` 0x02 → driver returns mutex_post result, not a status → v6 ignores return values — BUILT, STAGED, UNTESTED

**v5 FIELD 2026-12-05** (flashed via `sudo bash work/ch44_nordump5.sh` — all stage
asserts passed, boot check y; card `work/ch44_nordump5_c.sh`, raw capture
`/tmp/opencode/ch44_nordump5_raw_20261205_222415.bin`): T1 n — no data stream.
VERIFY block: `dump 1: header at 6 — E code 0x02`, `first 48 B after header:
45 02`. T1c y radio alive, T1d y `Hello`. ⇒ after the header EXACTLY `'E' 0x02`.

**0x02 is NOT a documented failure code** (open = −14/−19 → 0xF2/0xED). Static
re-proof (vendor objdump, full `_norflash_read` body `0x01E4C386..0x01E4C46E`):
the function's tail is `r0 = r9 (&mutex 0x66D8); pop; goto mutex_post` — **its
return value is the mutex_post RESULT, not a status**. The SPI path (cs_l →
cmd by `b[0x66D1]` → addr → dummy → DMA read → cs_h) FULLY EXECUTES before that
tail. The tone wrapper `norfs_dev_read` @`0x01E4CAF0` does map non-zero → −14
and tones work ⇒ in tone context post returns 0; in our press context it
returned 2 (plausibly a resumed-waiter code or open's init shifting mutex
state). ⇒ **v4's and v5's `if (r0 != 0)` checks bailed on a SUCCESS path** —
the reads may have been fine all along.

**v6 = IGNORE ALL DRIVER RETURN VALUES.** Cave (`work/ch44/nordump.S`, **130 B**,
ends `0x01EA7820`, window end `0x01EA7849`, 25 B spare, oracle-clean, zero
`???`): hdr emit → `open 0x01E4C478` (r0 ignored) → push{r7-r4} → 8192 ×
(`read 0x01E4C386(r4,0x1C040,256,0)` r0 ignored + TX `0x01E5BEF2` 256 B) → pop
→ `close 0x01E4C972` → TAIL_B `0x01E75E56`. NO err path, NO `E`/`ERR` markers —
the stream itself is the verdict; the host verifies the data (JLFS volume header
at res_nor offset 0, findings/40, `tools/jl_jlfs.py`).
jl_sim 6/6 (`work/ch44/nordump_sim.sh`): hdr args; open reached after hdr;
open-r0=2 stub IGNORED → read entry args; read-r0=2 ×8192 → loop completes →
close; e2e → close once → tail; chain `serial_ptt`→cave.
Patcher: `NORDUMP_CAVE_BYTES` = v6 (byte-exact vs `work/ch44/nordump.bin`);
v5 payload → legacy states `nordump_v5`/`serialhello_nordump_v5`; **fix
en route**: v2/v3 states switched `ljust(_nd_w)` → `[:_nd_w]` slices (window
shrank to 130 B — ljust states no longer matched, `--show` failed
`find_app_start` on v2/v3 images). Suites 0/0; `--show` clean ×7 (v1/v2/v3/v4/v5
→ matching legacy labels, S1 + stock → TARGET native).
Image `work/ch44_nordump6.bin`
`cf53070c1d72bae05808bfa64157c7a79b7c439179497490eee2bd898c02a0c1` (402 plaintext
bytes; diff vs v5 image = **133 B, sector `0x0AC000` only**; uboot equal).
**UNTESTED on hardware.** If the stream is short/absent, the SPI read is truly
dead in press context → next lever = tone-path-exact wrapper form
(`0x01E4CAF0` with dev handle). If it trips the watchdog (T2), plan-B = per-press
slices.

```bash
sudo bash work/ch44_nordump6.sh          # user flashes
bash work/ch44_nordump6_c.sh             # trial card (capture is BINARY)
python3 tools/jl_jlfs.py <carved .payload>   # host-verify stream = real NOR content
```

## §44.15 v6 field: header then CRASH/reboot → (hypothesis: open fails — REFUTED by v7 field, §44.16) → v7 STATE-BLOCK PROBE — BUILT, STAGED

**v6 FIELD 2026-12-06** (user, verbatim): `bash work/ch44_nor_capture.sh
/tmp/nor6.bin 20` → **28 bytes**; `cat /tmp/nor6.bin` =
`Hello\nNORDUMP 100000 200000\n` — header emitted, **ZERO payload bytes**.
"Radio hangs/freeses at ptt press". dmesg shows repeated
`usb 1-6: USB disconnect` + `usb usb1-port6: disabled by hub (EMI?),
re-enabling...` + full-speed re-enumeration (Jieli `4c4a:4155`, `ttyACM0`)
= the radio **crashed/rebooted at the press**. Second capture identical 28 B.
Radio now holds v6 `cf53070c…` — crash-on-press, not daily-driver grade.

**Analysis.** The header emitted ⇒ the cave ran through the hdr TX. Zero payload
+ crash ⇒ **open FAILED** (v5's `E` 0x02 was open's non-zero return — the read
never ran then either) and v6 ignored it ⇒ first `_norflash_read` entered with
NULL `[0x66C8]` spi handle ⇒ fault in the spi helpers ⇒ reboot. v5 bailed safely
(E fast); v6 same root cause, crashed instead of reporting. ⇒
**`_norflash_open` cannot bring the device up in press context** — or fails for
a reason the probe will show.
**CORRECTION (v7 field, §44.16): this hypothesis was REFUTED — the v7 state block
proved open SUCCEEDS (JEDEC id read, spi handle set); the crash is at the read or
the first (256 B) payload TX.**

**v7 = STATE-BLOCK DIAGNOSTIC PROBE** (`work/ch44/nordump.S`, **126 B**, entry
`0x01EA779E`, ends `0x01EA781C`, window end `0x01EA7849`, 43 B spare,
oracle-clean, zero `???`; jl_sim 6/6 — first sim run caught a missing
`r0 = 0x00100000` read-address load, fixed with the wide-imm form
`60 e0 80 09`): push{r7-r4} → hdr TX 22 B → `open 0x01E4C478` (r0 IGNORED) →
**TX(0, 0x66C0, 16) RAW CTRL BLOCK** (`flash_id` LE32 | `capacity` LE32 |
`spi handle` LE32 | `spi_num` | `r_width` | pad | `open_cnt`) →
`read(0x100000, 0x1C040, 256, cache 0)` (r0 IGNORED) → TX(0, 0x1C040, 256) →
pop → TAIL_B `0x01E75E56`. NO loop, NO close, NO err path.

**Verdict table (card `work/ch44_nordump7_c.sh` auto-decodes):**

| capture after header | verdict | next lever |
|---|---|---|
| 0 B, reboot | open itself faulted (unexpected vs v5) | deeper static |
| 16 B, reboot | **read** faulted ⇒ handle still 0 after open ⇒ open cannot init in press ctx | device-framework open (res_nor ops `0x01E934A4`, priv `0x01E93604` — framework may do power/clock enable before ops open) |
| 16 + 256 B, alive | open+read+TX ALL work ⇒ v6 died in the 8192-loop | v8 = per-press slices |

Expected state bytes: `capacity = 0x200000`, `spi_num = 2`, handle non-zero
after a good open; `flash_id = 0` ⇒ JEDEC failed.

Patcher: v7 native (`NORDUMP_CAVE_BYTES` byte-exact vs `work/ch44/nordump.bin`,
asserts len==126); v6 payload → legacy states `nordump_v6`/
`serialhello_nordump_v6`; suites 0/0; `--show` clean ×8 (v1..v6 → matching
legacy labels, S1 + stock → TARGET native).
Image `work/ch44_nordump7.bin`
`2cebaf93f6fe93bb70aae69d28659767755356e5d0166519a3d837252f666135` (diff vs v6
image = **121 B, sector `0x0AC000` only**; uboot equal). **UNTESTED on
hardware.**

```bash
sudo bash work/ch44_nordump7.sh          # user flashes
bash work/ch44_nordump7_c.sh             # probe card (capture is BINARY — xxd)
```

## §44.16 v7 field: 44 B state block then reboot — OPEN PROVEN OK → v8 STATE-2 DISCRIMINATOR — BUILT, STAGED, UNTESTED

**v7 FIELD 2026-12-06** (user, verbatim header: "Radio did not crash / freese:").
Stage `sudo bash work/ch44_nordump7.sh` all green (sha `2cebaf93…`, uboot assert,
sector-diff `['0AC000']` 121 B, readback IDENTICAL, full-flash strict region 0
mismatches, boot check ok). Capture `bash work/ch44_nor_capture.sh /tmp/nor7.bin 20`
→ **44 bytes**: `Hello\n` + `NORDUMP 100000 200000\n` + 16 binary bytes; VERIFY
'16 payload bytes'. dmesg at press: `usb 1-6: USB disconnect` + immediate
full-speed re-enumeration (Jieli `4c4a:4155`, `ttyACM0`) = the radio **rebooted
right after the 16 B state block** — no 256 B read payload arrived.

**16 B state decode** (bytes 28..44 of `/tmp/nor7.bin` = RAM `0x66C0..0x66CF`):

| field | value | verdict |
|---|---|---|
| `flash_id` LE32 @0 | `0x00852018` | **JEDEC READ SUCCEEDED in press ctx** — SPI hardware alive |
| `capacity` LE32 @4 | `0x01000000` | 16 MiB chip (SDK formula `64*2^(0x18-0x10)*1024` KiB); res_nor = 2 MiB window inside it |
| `spi handle` LE32 @8 | `0x00000002` | **NON-NULL — OPEN SUCCEEDED FULLY** (value = SPI hw index, not a pointer) |
| bytes @12..15 | 0 | RAM `0x66CC..0x66CF` = SDK struct gap (handle @+8, `spi_num` @+16) |

⇒ **§44.15 hypothesis CORRECTED: open is NOT the problem.** v5's `E` 0x02 = open's
mutex_post-result return on the SUCCESS path (consistent). The v7 crash happened
AFTER the state TX, BEFORE any payload ⇒ either (a) the read faulted despite a
valid handle (r_width/SFR/DMA — `b[0x66D1]` NOT captured, outside the 16 B window),
or (b) **read succeeded but the 256 B payload TX crashed** — TX in this context has
only EVER been proven at ≤22 B (Hello 6, hdr 22, state 16); v6 died at its first
payload TX too (header-only capture). (b) is the leading candidate.

**v8 = STATE-2 DISCRIMINATOR PROBE** (`work/ch44/nordump.S`, **140 B**, entry
`0x01EA779E`, ends `0x01EA782A`, window end `0x01EA7849`, 31 B spare, oracle-clean,
zero `???`; jl_sim 6/6 `bash work/ch44/nordump_sim.sh`): push{r7-r4} → hdr TX 22 →
`open 0x01E4C478` (r0 ignored) → **TX(0, 0x66C0, 24)** (now covers `spi_num`
`b[0x66D0]`=byte16, `r_width` `b[0x66D1]`=byte17, `open_cnt` `b[0x66D3]`=byte19) →
`read(0x100000, 0x1C040, 256, 0)` (r0 ignored) → **TX(0, 0x66C0, 24) AGAIN** (state-2
= proves the read survived) → **TX(0, 0x1C040, 64)** (small first payload write tests
the size hypothesis) → pop → TAIL_B. New encodings: `r2=24` = `42 38`; `r2=64` =
`52 20` (oracle picks the 2 B imm5-extended form).

**v8 verdict table (card `work/ch44_nordump8_c.sh` auto-decodes):**

| bytes after header | total | verdict | next lever |
|---|---|---|---|
| 24, reboot | 52 | **READ faulted** (handle valid) | decode `r_width` byte 17 first; SPI/SFR/DMA study |
| 48, reboot | 76 | read OK, crash at **64 B TX** ⇒ chunk-size wall in key ctx | v9 = payload emit via hello2-safe deferred context (ch. 43 §43.11 TX-start `0x01E794A2`) or tiny chunks |
| 112, alive | 140 | **ALL primitives work at 64 B** | v9 = full dump 32768 × 64 B chunks + watchdog gate |

State expectations: `spi_num` 2, `r_width` 0 (fast-read `0x0b` path), `open_cnt` ≥ 1,
`flash_id` `0x00852018`, `capacity` `0x01000000`.

Patcher: v8 native (`NORDUMP_CAVE_BYTES` byte-exact vs `work/ch44/nordump.bin`,
asserts len==140); v7 payload → legacy states `nordump_v7`/`serialhello_nordump_v7`
(v6/v7 states `.ljust(_nd_w)`-padded — shorter than the 140 B window); `nordump_v6`
label CORRECTED (v7 decode proved open OK — crash at read-or-payload TX, not
'open failed'); suites 0/0; `--show` clean ×9 (v1..v7 → matching legacy labels,
S1 + stock → TARGET native). Image `work/ch44_nordump8.bin`
`4c58fd4c62dad8bbcfa15e922b41291683f2ec9e0f5fecf8202b18239683f4e8` (diff vs v7
image = **72 B, sector `0x0AC000` only**; uboot equal). Stage
`work/ch44_nordump8.sh` + card `work/ch44_nordump8_c.sh`. **UNTESTED on hardware —
NO v8 field result exists as of this writing.**

```bash
sudo bash work/ch44_nordump8.sh          # user flashes
bash work/ch44_nordump8_c.sh             # discriminator card (capture is BINARY — xxd)
```

---

## §44.17 — v8 FIELD (2026-12-06): read PROVEN, payload flaky 2/6 = TX FIFO race; TX primitive FULLY DECODED; v9 RETRY PROBE

### v8 field result — PARTIAL SUCCESS, zero crashes

Card run (`work/logs/ch44_nordump8_card_20261206_214835.txt`): T1 size=**76 B**,
T1a alive=y, T1b reboot=n, T2 alive-60 s=y, T3 re-press=76 B, T4 cold boot=y same,
T5 ‘Hello BT-PTT2’=y. VERIFY decoded both 24 B state blocks:
`flash_id=0x00852018 capacity=0x01000000 handle=0x2` cs_port byte16=0x17,
`r_width=0`, `open_cnt=3` → “read SURVIVED”.

User 3-press capture `/tmp/nor8_3_press.bin` (356 B) decoded per press:

| press | bytes after header | payload |
|---|---|---|
| 1 (manual) | **112** | state1 24 + state2 24 + **64 B REAL NOR DATA** |
| 2 (manual) | **112** | identical payload — read deterministic-correct |
| 3 (manual) | 48 | absent |
| card ×3 | 48 | absent |

Payload hex head: `8946506a 20000000 f00b2b00 83ff0000 746f6e65 00 ffff… 91326efa
000a0000 5a040000 02ff0000 696e6465782e69647800 ffff…` = ASCII **‘tone’** and
**‘index.idx’** — JLFS directory content at flash 0x100000 (ch. 40 volume). The
read path WORKS end-to-end in press context. `open_cnt` 0x36/37/38 = +1 per press
(v8 never closes — diagnostic, harmless).

**Revised verdict:** read FULLY WORKS. The 64 B payload TX is FLAKY (2/6 delivered,
4/6 silently dropped, no crash ever). The 256 B TX (v6/v7) = crash class. ≤24 B
state TXs always arrive.

### ★ TX primitive `0x01E5BEF2` FULLY DISASSEMBLED (vendor objdump)

```
0x01E5BEF2 tx(ch=r0, buf=r1, len=r2):
  r8=0x102F0; r3=[r8+360]                      ; CDC handle; 0 → return 0
  r9=0x11AF28; if ((b[r9+96] & 0xFFFFFF12) != 18) exit  ; bmTransceiver DTR|RTS gate @0x11AF88
  mutex_pend(r3+16)
  loop: r1=buf+written(r4); r2=len-r4; if (r2>=256) r2=256   ; 256 B chunking
        r0=usb_g_ep_write(ch,buf,chunk)  → 0x01E5BDD2
        if (r0==0) goto exit              ; ★ ZERO-WRITTEN → BAIL, NO RETRY  = THE DROP
        if ((b[r9+96]&0xFFFFFF12)!=18) goto exit
        r4+=r0; if (r4<len) goto loop
        if (r0==256) usb_g_ep_write(ch,0,0)   ; ZLP after full-256 final chunk
  exit: mutex_post(r3+16); return r4 = BYTES WRITTEN
```

`usb_g_ep_write` @`0x01E5BDD2`: packet counter `0xB344`; endpoint table
`0x0105CC` (`[ep+84]` = FIFO ring capacity); USB SFR base `0x1E1800` (busy-wait
bit4, `[+4]=0xE04` command, spin bit15); returns 0 on failure. **Leading drop
theory:** ep FIFO ring still full from the 3 preceding TXs (22+24+24 B queued
microseconds apart) → `ep_write` returns 0 → wrapper bails = silent drop; success
when the host drains in time = race. AVOID len ≥ 256 TXs (crash class; ZLP/ring
path empirically fatal in press context, exact fault undecoded).

### v9 RETRY PROBE (built 2026-12-06)

`work/ch44/nordump.S` = v8 flow + capped retry on the 64 B payload TX
(primitive returns bytes-written → resume at `buf+written`, stream-correct even
on partial writes):

```
… v8 flow (hdr/open/state24/read/state24) …
r4=0 written; r5=300 cap; r7=0x1C040; r6=64
top @0x01EA7800: TX(0, r7+r4, r6-r4); r4+=r0
  if (r4==64) goto done; r5-=1; if (r5!=0) goto top
done: pop → TAIL_B 0x01E75E56
```

Closed port = wrapper returns 0 instantly → capped spin ~ms, harmless.
Cave **160 B** @`0x01EA779E` ends `0x01EA783E` (window end `0x01EA7849`, 11 B
spare), str_hdr `0x01EA7828`, oracle 0 `???`. New encodings: `r4=r4+r0` `44 1c`,
`r1=r7+r4` `71 1d`, `r2=r6-r4` `62 1f`, `r5-=1` `fd 3f`, `if(r4==r6)goto`
`06 e8 lo hi`, `if(r5!=0)goto` `f5 5c`, `r4=0` `44 20`, `r6=64` `56 20`,
`if(r2==64)goto` `02 f8 01 80`, `goto +8` `04 84`, `b[r3](u)` `38 40`.

jl_sim **7/7** (`work/ch44/nordump_sim.sh`) incl. NEW flaky-stub case:
`work/ch44/stxf.S` (first len==64 call returns 0, later full — exercises the
retry) + `work/ch44/stx9.S` (recording stub that RETURNS `r0=len` like the real
primitive; assembler rejects `[--sp]={pc,r4}` — stackless form used).

Patcher: v9 native (`NORDUMP_CAVE_BYTES` byte-exact vs `work/ch44/nordump.bin`,
asserts len==160); v8 payload → legacy states `nordump_v8`/`serialhello_nordump_v8`
(ljust-padded); ★ `--show` regression fixed en route: v2/v3 states switched
`[:_nd_w]`→`.ljust(_nd_w)` (154 B payloads vs 160 B window). RULE: legacy payload
shorter than window → ljust; longer → slice. Suites 0/0; `--show` clean ×10
(v1..v8 → matching labels, S1 + stock → native).

Image `work/ch44_nordump9.bin`
`c7efe9074c1e1ef8c3f9e19969216485ab301d65dd8d97657edefaf87890e522` (diff vs v8
image = **74 B, sector `0x0AC000` only**; uboot equal). Stage
`work/ch44_nordump9.sh` + card `work/ch44_nordump9_c.sh`. **UNTESTED on
hardware — NO v9 field result exists as of this writing.**

Verdicts (bytes after header): **112 B EVERY press** = retry works → v10 = full
dump 32768×64 B chunks with the same retry (T2 watchdog gate decisive).
**48 B** = drops are not the zero-return class → deferred hello2-safe emit
(ch. 43 §43.11, TX-start entry `0x01E794A2`).

```bash
sudo bash work/ch44_nordump9.sh          # user flashes
bash work/ch44_nordump9_c.sh             # retry-probe card (capture BINARY — xxd)
```

---

## §44.18 — v9 FIELD (2026-12-07): retry lifts delivery to 3/5, zero crashes → cap too short → v10 (cap 65535) — BUILT, STAGED, UNTESTED

### v9 field result — PARTIAL, zero crashes

Radio on `work/ch44_nordump9.bin` `c7efe907…`. Presses over `/dev/ttyACM0`:

- **payload (64 B) delivered 3/5 presses** (v8: 2/6) — the retry loop measurably
  helps; the dropped presses show the same 70 B header+2×state pattern, radio
  alive between all presses, **zero crashes**.
- State blocks healthy on every press: `flash_id 0x00852018`,
  `capacity 0x01000000` (16 MiB chip — the dump window `[0x100000,0x300000)` is
  well inside), spi handle 2, cs byte `0x17`, `r_width` 0; `open_cnt` +1 per
  press (v9 never closes on the success path — by design).
- Delivered payload identical every time (deterministic read of `0x100000` —
  JLFS dir strings, matches v8).

### Analysis — the cap, not the class

The retry loop spins `TX(0, buf+written, 64-written)` up to **300** times. Each
zero-return iteration costs only a few µs (FIFO check fails, return) — the whole
300-try spin takes **well under one full-speed USB frame (1 ms)**. When the ep
FIFO ring is still full from the three preceding TXs (22+24+24 B) the host-in
drain needs ≥ 1 frame; the spin gives up before the ring ever opens. The 3/5 vs
2/6 spread is exactly the timing coin-flip this predicts. Fix = raise the cap
until it spans several frames.

### v10 — same cave, retry cap 300 → 65535 (built 2026-12-07)

One source change in `work/ch44/nordump.S`: `r5 = 65535`. 65535 does **not** fit
the 4 B mod-imm form, so `li` emits the 6 B wide form
(`45 e0 2c 01` → `c5 ff ff ff 00 00`) — the cave grows **160 → 162 B**, ends
`0x01EA7840` (window end `0x01EA7849`, 9 B spare). `str_hdr` moves to
`0x01EA782A`, retry `top` `0x01EA7802`, `done` `0x01EA781A`. Worst case closed
port = 65535 × ~0.5 µs ≈ **30–60 ms capped spin** in the TX-start context —
harmless (no watchdog bite at this scale, same class as the proven inline flow).

Verified pre-flash: oracle disasm 0 `???`; jl_sim **7/7** (cap value not
asserted — same suite, str/stub VAs updated for the shifted `str_hdr`); patcher
v10 native (`NORDUMP_CAVE_BYTES` byte-exact vs `work/ch44/nordump.bin`, 162 B
assert) + v9 → legacy states `nordump_v9`/`serialhello_nordump_v9` (ljust);
suites **0/0**; `--show` clean ×11 (v1..v9 labeled, S1/stock native).

Image `work/ch44_nordump10.bin`
`319b21b215141367601245ebb3f09f6887b96948e20b6282798b2886ec5fe416` (diff vs v9
image = **70 B, sector `0x0AC000` only**; uboot equal to `Dumps/dump_pre_ch30.bin`;
`nordumpcave` shows **current v10** on the image). Stage `work/ch44_nordump10.sh`
(BASE = v9 image, one-sector write) + card `work/ch44_nordump10_c.sh` (P1 = 8
presses, per-press byte analyzer embedded).

Verdicts (bytes per press): **112 B EVERY press (5+)** = cap fix works → v11 =
full dump (RAM cursor `0x1C140` + range-validity init + per-press 64 B slices,
watchdog gate decisive). **Still flaky at 65535** = drops are not a spin-length
class at all → deferred hello2-safe emit (ch. 43 §43.11, TX-start entry
`0x01E794A2`).

```bash
sudo bash work/ch44_nordump10.sh         # user flashes
bash work/ch44_nor_capture.sh            # terminal 1 (binary capture)
bash work/ch44_nordump10_c.sh            # field card
```

## §44.19 — v10 FIELD (2026-12-07): payload 2/4 = cap 65535 changed NOTHING → TX/`usb_g_ep_write` static decode → drops are hardware-LATCHED → v10c delay probe / v11 background streaming / stop

### 44.19.1 Field runs + accounting

User ran the v10 image (`319b21b2…`) twice:

| run | presses | capture | capture verdict |
|---|---|---|---|
| `/tmp/nor10.bin` (40 s) | 1 | 76 B | 1 dump, 48 B body, no footer |
| `/tmp/nor10b.bin` (40 s) | 3 | 356 B | 3 dumps: 118 / 118 / 48 B, no footer |

`work/ch44_nor_capture.sh` accounting: splits at each `NORDUMP 100000 200000\n`
header; "payload bytes" = header-to-next-header (INCLUDES the next press's
`Hello\n`); footer `NORDUMP END\n` never exists in v8+ (dropped by design). So
the "118" dumps = **112 B body (state 48 + payload 64) + 6 B next-press
`Hello`** = FULL PRESS. The "48" = state-only = payload DROPPED.

My byte-level decode of both captures:

- Press 1 (`nor10.bin`): body 48 B → **payload dropped**.
- Presses 1–2 (`nor10b.bin`): body 112 B each → **payload delivered**;
  press 3: 48 B → dropped.
- **TOTAL 2/4 delivered. v9 = 3/5, v8 = 2/6 → cap 65535 gave ZERO
  improvement over cap 300. The spin-length theory (§44.18) is DEAD.**
- State block byte-identical and healthy on EVERY press: `flash_id
  0x00852018`, `capacity 0x01000000` (16 MiB chip), spi handle 2, cs port
  `0x17`, `r_width` 0, `open_cnt` 07→0a (+1/press, never closed — by design).
- Payload when delivered is **byte-identical across presses**: the real JLFS
  directory data at `0x100000` (`tone`, `index.idx` entries + timestamps) —
  the read path is deterministic and healthy. No crashes, no reboot, radio
  alive between presses.

### 44.19.2 Static decode #1 — TX primitive `0x01E5BEF2` (register class CLOSED)

Vendor objdump (`/tmp/opencode/app.elf`, range ..`0x01E5C0C6`):

- Prologue `[--sp] = {rets, r9-r4}` → **PRESERVES r4–r7** → the cave's retry
  loop state (`r4` written-counter, `r5` cap, `r6` 64, `r7` buf) is safe
  across TX calls → **register-clobber hypothesis DEAD**.
- Flow: handle = `[0x102F0+360]` (0 → return 0); gate `(b[0x1AF88] & 0x12)
  == 0x12` checked at entry AND after every successful `ep_write`;
  `mutex_pend(handle+16, 0)` (return unchecked); loop:
  `usb_g_ep_write(0, buf+written, min(remaining, 256))` — **ret == 0 →
  mutex_post → return written-so-far (ABORT, no internal retry)**; written +=
  ret; loop while written < len; ZLP `(0,0,0)` only after a full-256 B final
  chunk; `mutex_post`; return written.

### 44.19.3 Static decode #2 — `usb_g_ep_write` `0x01E5BDD2`

- Prologue `{rets, r15-r4}` + 20 B locals. EP table `r12 = 0x105CC`;
  ring capacity `[ep+84]`; chunk = `umin(cap, remaining)`; USB SFR base
  `0x1E1800`; packet arithmetic on `len>>6`.
- Hardware busy-wait: SFR bit `([0x1E1800] & 4)`; writes `0xE04` to
  `[0x1E1804]`; polls `[0x1E1804]` signed < 0 for up to ~20001 iterations
  (timeout marker `r0 = 17`); then reads status regs 17|18<<8, masks
  `0x4001`, `if (status == 1) goto restart` (internal HW retry).
- Copies the chunk to `ep->[20]` (EP DMA/FIFO pointer) via memcpy, then HW
  kick calls.
- **Return: SUCCESS = the original len; FAILURE = 0** (`r0 = 0` @`0x01E5BEEC`
  → epilogue). Confirms the wrapper's abort-on-zero semantics exactly.

### 44.19.4 Verdict — the failure is LATCHED, not drained

The payload TX is the 4th TX of a rapid burst (Hello 6 → hdr 22 → state1 24 →
state2 24 → payload 64). It fails **atomically**: every one of up to 65535
retries (≥100 ms of spinning) returns 0, yet the identical flow delivered the
payload on other presses. If the blocker were a ring/busy window that drains
with host reads (capture runs continuously), the spin would have caught it.
It didn't ⇒ **once the first payload attempt misses the hardware window
(previous 24 B transfer not complete / EP state), the failure condition is
latched for the press** — a state-latched drop, immune to retry count. The
~50/50 per-press split = whether the first payload attempt catches the window.

Alternatives considered and weakened: register clobber (dead — prologue
preserves r4–r7); host lag (dead — continuous reads + latch-over-100 ms);
gate flip (dead — state2 TX right before payload succeeds).

### 44.19.5 Routes forward (user picks)

- **(a) v10c DELAY PROBE** — cheapest discriminator: same cave + a ~2–5 ms
  busy-wait between the state2 TX and the payload TX (and/or inside the retry
  loop). **100 % payload delivery = timing/latch class CONFIRMED** → the fix
  is pacing, and v11 can be designed on that basis. Still ~50 % = the latch is
  independent of pre-payload timing → go (b) or (c).
- **(b) v11 BACKGROUND/TASK STREAMING** — the true one-shot: press arms a RAM
  cursor (`0x1C140` + range-validity init); a background context streams
  paced 64 B chunks while the radio stays usable (2 MiB at full-speed effective
  rates ≈ seconds). Blockers: the ch. 45 console-task cave `0x01EA7722`
  (293 B) COLLIDES with the nordump cave `0x01EA779E` — one image can't carry
  both without a redesign; TMRADD CREATE `0x01E248EC` (ch. 39 §39.60) is
  field-UNVERIFIED; inline press-context streaming of 2 MiB = ~33 s blocking =
  watchdog/lockup risk (ch. 43 lock class).
- **(c) STOP at diagnostic closure** — proven: open OK, read OK, real JLFS
  payload, TX works inline at ~50–60 % per 64 B chunk. The full-dump goal
  needs (a)→(b) investment.

v10c IS built + staged (user picked route (a), §44.20); v11 waits for the v10c field verdict. Radio holds v10 `319b21b2…`
(stable daily-driver class: zero crashes, zero freezes; the probe simply
delivers ~half the presses).

## §44.20 v10c DELAY PROBE — BUILT + STAGED 2026-12-08 (user picked route (a))

**Motivation**: §44.19 killed the cap theory (v10 FIELD: payload 2/4, ZERO improvement from
cap 65535) and decoded the drop as a LATCHED hardware-busy miss. Route (a) = the cheapest
discriminator: give the EP hardware time to clear its window before (and between) payload TX
attempts. If the payload then lands EVERY press, the class is timing/latch and the v11
streaming design gets per-chunk pacing; if it still drops, the class is drain/task and the
inline route is closed.

**Design (one change vs v10, three enablers)**:
- **Delay INSIDE the retry loop**: at `top:` (before EVERY payload TX attempt, including the
  first) load `r8 = 65535` (6 B `li` `c8 ff ff ff 00 00` @`0x01EA77FC`) and spin
  `r8 -= 1` (`f8 e0 01 80` @`0x01EA7802`) / `if (r8 != 0) goto dl` (`88 f8 fc 01` @`0x01EA7806`)
  ≈ 1.5–5 ms depending on clock/cycles-per-iter. `r8` is call-clobbered but the spin contains
  no calls and r8 is re-loaded every iteration — safe. Worst case cap 100 × (delay+TX) < 1 s.
- **Cap r5 65535→100** (6 B `li` → 2 B `5d 24`, −4 B): with per-attempt delays, 100 delayed
  attempts already span ~0.15–0.5 s; 65535 was only ever a spin-length knob and field-proven
  irrelevant (§44.19).
- **Read len 256→64** (4 B `42 e0 00 01` → 2 B `52 20`, −2 B): the payload TX only ever sends
  the first 64 B of the buffer, so the extra 192 B were dead weight.
- **Dead ends**: (1) persisting the TX VA in r9 across calls (would free 18 B) is DEAD —
  `_norflash_read`'s prologue CLOBBERS r9 (`r9 = r4+24` scratch for the mutex addr); per-TX
  `r3 = 0x01E5BEF2` + `call r3` stays. (2) The oracle `as` REJECTS a direct `goto <imm>` tail
  ("no encoding fits the operands") — the tail must stay `r3 = 0x01E75E56` + `goto r3`.
  (3) After a failed `as`, a stale `nordump.o` re-links into garbage — always check the `as`
  exit before trusting ld/objcopy output.

**Size**: 162 − 4 − 2 + 14 = **170 B**, entry `0x01EA779E`, ends `0x01EA7848` (window end
`0x01EA7849`, **1 B spare**); str_hdr `0x01EA7832`; disasm 0 `???` (string bytes after
str_hdr decode as garbage — expected).

**Verification**: jl_sim **7/7** — M5/M6 need `--max-steps 600000` (each press now runs 1–2
× 65535-iteration delay spins ≈ 263K steps; the 200000 default stopped M5 mid-spin-2).
Patcher: `NORDUMP_CAVE_BYTES` = v10c 170 B (byte-exact), v10 → legacy
`NORDUMP_V10_CAVE_BYTES` + `nordump_v10` state + `serialhello_nordump_v10` composite +
teach-loop. **★ RECOGNITION FIX**: `_nd_w = len(NORDUMP_CAVE_BYTES)` is DYNAMIC (now 170) and
the `show()` matcher compares EXACT-length slices — the v1/v4/v5 legacy states used bare
`[:_nd_w]` (168/168/162 B) and went UNKNOWN at the 170 B window. Fixed to the ljust form
(decrypted tails after the v1/v4/v5 payloads verified ALL-ZERO ⇒ ljust is byte-exact).
RULE: every legacy nordump state uses `.ljust(_nd_w, b"\x00")[:_nd_w]`. Suites 0/0;
`--show` ×13 all recognized (v1..v10 legacy + v10c current + S1/stock TARGET).

**Image/stage/card**: `work/ch44_nordump10c.bin` `984a4361…` = v10 image + **111 B, sector
`0x0AC000` ONLY**, uboot equal; stage `work/ch44_nordump10c.sh` (BASE = v10 = radio current);
card `work/ch44_nordump10c_c.sh` (8 presses ~3 s apart + embedded per-press analyzer).

**Verdict preregistration**: body ≥112 B (hdr+2×state+64 B payload) on EVERY press (5+) =
the delay clears the latched window ⇒ **timing/latch class CONFIRMED** ⇒ v11 = paced
streaming (per-chunk delay, RAM cursor `0x1C140` + per-press slices, watchdog gate decisive).
Body still 48 B = NOT a timing class ⇒ drain-task class ⇒ task-context emitter (ch. 45
console task or TMRADD-create `0x01E248EC`) or STOP at diagnostic closure. UNTESTED.

### 44.21 v10c FIELD 2026-12-08: FLAKY — the delay had ZERO effect; timing theory DEAD

**Field runs** (user, manual capture — the card was not run):

- `bash work/ch44_nor_capture.sh /tmp/nor10c.bin 60` — 1 press: 76 B total; body 48 B = state-only ⇒ payload DROPPED.
- `bash work/ch44_nor_capture.sh /tmp/nor10c2.bin 60` — 3 presses: 356 B; bodies 112 / 112 / 48 B ⇒ presses 1–2 DELIVERED the 64 B payload, press 3 DROPPED.
- **TOTAL 2/4 delivered — IDENTICAL to v10 (2/4). v9: 3/5, v8: 2/6. The delay changed nothing.**

**Raw-capture decode** (python over /tmp/nor10c*.bin):

- Per-press wire: `Hello\n`(6) + header(22) + body. The payload (when delivered) is BYTE-IDENTICAL to v8/v9/v10: JLFS dir data at `0x100000` (`8946506a…` + "tone" + "index.idx" + 0xFF padding) — the read path is deterministic and healthy.
- State blocks healthy every press: fid `0x00852018`, cap `0x01000000`, handle 2; open_cnt 3→4→5→6 (+1/press — the cave never closes).
- The 0xFF bytes before `Hello` on presses 2–3 = the previous press's payload tail (0xFF padding), not wire garbage.
- Observation: the 3-press pattern is delivered-delivered-dropped in BOTH the v10 and the v10c runs (n=2 runs — could be coincidence; a 10-press run would be needed to confirm a burst-position effect).

**VERDICT: pre-registered FLAKY branch ⇒ NOT a timing class.** The 1.5–5 ms busy-wait before EVERY payload TX attempt (inside the retry loop) had ZERO effect on the delivery rate. Combined with v10 (65535 instant retries, zero recovery): the drop is LATCHED for the press and immune to both retry count AND waiting. "Transient HW busy window that time clears" is DEAD.

**Remaining hypotheses** (statically unresolved):

1. **Drain-task class**: the EP-ring drain is driven by a task/stack path that does not run in the press context; once the press burst (Hello+hdr+2×state = 76 B) fills the ring, it cannot drain until the press returns ⇒ latched failure. Success ≈ whether ring room exists at payload time (~50 % coin-flip). A task-context emitter that yields between chunks would fix it.
2. **Length/position class**: the payload is ALWAYS the 5th TX and the ONLY 64 B TX (22/24 B always deliver). Length and position are confounded; never tested separately. (The v6/v7 256 B crash is a separate class.)
3. Per-press EP/driver state corruption (least likely — the state blocks are healthy every press).

**Routes** (user picks):

- **(i) v11 TASK EMITTER** — the only remaining path to a true one-shot 2 MiB dump: the press sets a RAM flag + cursor; the CDC polling task (ch. 45 hook site `0x01E717D4`, field-proven emit context) streams paced chunks with natural yields between them. Uncertainties: sustained-stream drain in task context UNPROVEN (console replies are small); cave crunch — the 295 B run is fully used, the emitter must restructure the 170 B nordump cave; the polling task blocks during the stream; TMRADD-create `0x01E248EC` still field-unverified. Big cycle, uncertain payoff. Optional cheap sub-probe first: v10d reorder (payload as the 3rd TX, states dropped) to test hypothesis 2.
- **(ii) STOP at diagnostic closure** — open/read/TX/mechanism all PROVEN and documented; inline 64 B-chunk delivery ≈50 % and latch-immune; the full dump over the inline press path is architecturally blocked. The chapter closes with the complete mechanism record.

Radio holds v10c `984a4361…` (stable; zero crashes across all field runs v1–v10c).

---

## §44.22 v11 TASK EMITTER — BUILT + STAGED 2026-12-09 (user picked route (i); UNTESTED)

**Static pass resolved the polling task.** CDC polling task `FUN_01e71734` loop head `0x01E717AC` (full.lst authoritative): two mystery calls into the `0x02xxxxxx` region (`0x021127B4` with buf/0/256, `0x02002B66` with 0x10F8C/0 — identity unknown, NOT chased; the design is robust to either a blocking or a spinning model), then `r0 = b[0xB2DC]; if (r0 != 1) goto 0x01E717DA` (`0x01E717C2`) — **the hook block `0x01E717C6..D8` runs ONLY while `b[0xB2DC]==1`** ⇒ host-side pumping required. Inside: `cdc_read_data` @`0x01E5BC4A` (r0=n, r5=buf 256 B), hook site `0x01E717D4` = 4 B `01 17 42 21` (`r1 = r0.b0(u); r2 = 1`), resume `0x01E717D8` → `0x01E717F2`. Live registers across the loop: r4=0x10F8C, r6=0x102F0, r7=0xB2DC (the ch. 45 C17 gate).

**Two-binary layout (both patcher slots reused; the serial2 payload is REPLACED).**
- **Stub @`0x01EA7722` (94 B; slot 123, 29 B spare)** — the serialhook target is UNCHANGED (identical 4 B); the tailvfo site RETARGETS to entry_b `0x01EA772E`. entry_a = pure passthrough (`r0 = b[r7+0x47]; r3 = 0x01E794A6; goto r3` — BT-PTT/BT-PTT2 presses neither arm nor emit; the serial2 variant strings are dropped). entry_b = the fire path (plain PTT via TAIL_VFO `0x01E75E50`): push {r7-r4} → cursor word `0x1C080` := `0x100000` → flag byte `0x1C084` := 1 → `_norflash_open` (r0 ignored; never closed — open_cnt +1/press harmless, v8-v10c precedent) → **TX the 22 B header `NORDUMP 100000 200000\n`** (str @`0x01EA776A`; same framing as v3-v10c — the capture keys on it) → pop → TAIL_B replay (`r0 = b[r4+0x77]>>7; goto 0x01E75E56`). Returns IMMEDIATELY — the inline dump is gone.
- **Emitter @`0x01EA779E` (170 B; slot 171, 1 B spare)** behind the **NEW rx2hook site `0x01E717D4`** (stock `01 17 42 21` → goto32): push {r9-r0} (`d8 e8 ff 03`; covers the live r4/r6/r7 + full-word r0) → flag check; **FAST PATH** (flag≠1): pop → replay `r1 = r0.b0(u); r2 = 1` → `li r3, 0x01E717D8; goto r3` (zero-clobber). **SLOW PATH**: end = min(cursor+1024, `0x300000`) → word `0x1C088`; loop 16×: `_norflash_read(cursor, buf 0x1C040, 64, 0)` (**clobbers r4-r9 → r9 RELOADED from the `0x1C040` base each iteration**; buf=+0/cursor=+0x40/end=+0x48) + `TX(0, buf, 64)` (preserves r4-r9) + cursor+=64; while cursor<end. done_flag: cursor ≥ `0x300000` → flag := 0 (mid-stream keeps flag=1 → the next invocation continues). Then the same replay+resume. NO retry loop (v11.1 lean bet); NO footer — **size-based completion** (exactly 0x200000 B after the header). 2 MiB = 32768 chunks = 2048 invocations.

**Verification.** Oracle disasm 0 `???` both binaries (branch targets hand-verified; 4-B branches base=addr+4, 2-B base=addr+2). jl_sim `work/ch44/v11_sim.sh` **10/10**: S1a/S1b entry_a passthrough (r0 replay 0/5, stream state untouched); S2/S3 entry_b arm (cursor+flag stored BEFORE open; TX record r1=`0x01EA776A` r2=22; TAIL_B r0=1/0); E1 fast-path zero-clobber (r0/r1/r2/r4/r6/r7 preserved); E2 slow one invocation = 16×64 (cursor `0x100000`→`0x100400`, end stored, flag stays 1); E2c read clobbers r4-r9 with garbage → identical result (the r9 reload PROVEN); E5 read-addr recording (last = `0x1003C0` = the 16th chunk); E3 end-of-stream clamp (`0x2FFC00`→`0x300000`, flag CLEARED); E4 already-done entry → flag cleared, no stream. Suites 0/0. `--show` clean ×4: v11 (all five sites current: serialcave/nordumpcave/serialtail `serialhello_nordump_v11`/serialhook/`nordump_stream` rx2hook), v10c (`nordump_v10c` legacy + rx2hook native), hello2, stock.

**Patcher.** `NORDUMP_CAVE_BYTES` = the v11 emitter (the old v10c blob → `NORDUMP_V10C_CAVE_BYTES` legacy); `NORDUMP_V11_STUB_CAVE_BYTES` = stub 94 B + 29 zeros (asserts: entry_a native replay, push @0x0C, header string @0x48); `NORDUMP_V11_TAIL_NEW` = goto32(`0x01E75E50`→`0x01EA772E`) + 2 B zero pad (the 6-B state pattern); `RX2HOOK_NORDUMP` = goto32(`0x01E717D4`→`0x01EA779E`). Sites: serialcave (v11 stub payload + state), nordumpcave (`nordump` = v11 + `nordump_v10c` legacy), serialtail (v11 target), rx2hook (`nordump_stream` state; console+nor_dump mutually exclusive). Teach loops version-matched (`_ndp2` — the v10c state pairs the v10c payload, v11 the v11; the hybrid-state bug class fixed). **Wanted fix: `if args.nor_dump: wanted += ["nordumpcave", "rx2hook"]`** — rx2hook was console-only; the FIRST v11 image build missed the stream hook (caught by the sector diff vs v10c). Dependency UNCHANGED: `--nor-dump` still requires `--serial-hello` (it supplies the serialhook; the tailvfo+serial2 slots are reused).

**Image + staging.** `work/ch44_nordump11.bin` sha256 `7d9c282de98caa2619481ed67555957c917a63f84c91ba4c2b5907644a467ef9` = stock `Dumps/dump_internal.bin` + recipe `--bt 4 --PTT=PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2 --no-kick --force-page-scan --force-role-keep --no-disconnect-13 --no-pairing-kick --serial-hello --nor-dump`; uboot asserted equal; diff vs v10c = **3 sectors `0x076000` (rx2hook, 4 B) + `0x07A000` (tailvfo, 1 B) + `0x0AC000` (cave run, 279 B) = 284 B**. Stage `work/ch44_nordump11.sh` (BASE = `work/ch44_nordump10c.bin` `984a4361…` = radio current; sector-diff assert 284 B; uboot double-assert; radio-state precheck + full-flash verify) + card `work/ch44_nordump11_c.sh` + **capture+pump `work/ch44_nor_capture11.sh`** (a persistent-fd writer sends 1 NUL byte every 3 ms — NUL ≠ the `0x5A` protocol magic; ONE open avoids per-byte serial-state toggling). Build history note: the first v11 build carried a `Hello\n` marker (sha `ce528782…`) — superseded by the 22 B header for capture framing (same string VA `0x01EA776A`; stub 78→94 B).

**UNTESTED — hardware. Verdict ladder (field run → §44.23):** FULL (header + exactly 0x200000) = drain-task class CONFIRMED → v11 is the working dumper; PARTIAL/stall = v11.2 (N=4 chunks / per-chunk pacing / bounded retry); HEADER ONLY = 64 B TX latched even in hook context ⇒ NEW class ⇒ STOP at diagnostic closure. Radio holds v10c until flashed.

## §44.23 v11 FIELD PASS 2026-12-09 — FULL 2 MiB; DRAIN-TASK class CONFIRMED

User flashed v11 (`work/ch44_nordump11.sh`, BASE = v10c) and ran the pump capture:

```
bash work/ch44_nor_capture11.sh work/ch44_nor_cap11.bin 20
capture ended: 2097174 bytes
VERIFY: headers found = 1
  dump 1: 2097152 payload bytes — FULL 2 MiB — TASK EMITTER WORKS
  sha256=028bb1ed7ad6705df9790919348ddc9f8559c5c63d80e435c1d5d039d09070eb
```

= 22 B header `NORDUMP 100000 200000\n` + **exactly 0x200000 payload** + zero extra
bytes, ONE header, in <20 s (pump 1 B/3 ms ⇒ ~2048 emitter invocations landed).

**Verdict ladder FULL branch ⇒ DRAIN-TASK class CONFIRMED.** The v8–v10c latched
drops were an EP-drain problem: in the CDC-polling-task context the SAME 64 B TX
path (`0x01E5BEF2`) delivers 32768/32768 chunks with zero drops, while the press
context latched at ~50 % regardless of retry count (v10: 65535) or delay (v10c:
1.5–5 ms before every attempt). The 11-version arc is CLOSED:

| v | verdict | one-liner |
|---|---|---|
| 1 | FAIL | one-shot guard tripped by cold-RAM garbage |
| 2 | FAIL | guard fixed; first read non-zero → silent err bail |
| 3 | FAIL | `ERR` fast ⇒ `[0x66C8]==0` device NOT OPEN at press |
| 4 | FAIL | open wrap; `ERR` again (open-fail or read-fail, invisible) |
| 5 | FAIL | `E`+0x02 ⇒ driver returns mutex_post result — `!=0` checks bailed ON SUCCESS |
| 6 | FAIL | ignore-returns streamer: CRASH at press (256 B chunk = crash class) |
| 7 | FAIL | 44 B = hdr + 16 B state then reboot — OPEN PROVEN OK (fid/cap/handle 2) |
| 8 | PARTIAL | read PROVEN (JLFS 'tone'/'index.idx'); 64 B TX flaky 2/6 |
| 9 | PARTIAL | capped retry 300: 3/5 |
| 10 | FAIL | cap 65535: 2/4 ⇒ retry-immune; TX primitive decoded (latched) |
| 10c | FLAKY | delay 1.5–5 ms: 2/4 ⇒ timing theory DEAD |
| **11** | **FULL** | **task emitter: 2 MiB in <20 s, zero drops** |

**Evidence note:** the on-disk capture file `work/ch44_nor_cap11.bin` was truncated
to 0 B by a later script re-run (08:11) — the terminal output above + the verifier
sha256 are the field record. Deep payload verification (first16 `8946506a…`,
'tone'/'index.idx' strings, JLFS parse via `tools/jl_jlfs.py`) is PENDING one
re-capture (single press, ~20 s).

**Operational notes (field-proven):** re-press re-arms (cursor := `0x100000`) — a
second press during a capture yields a second header; NO watchdog issue in task
context (2 MiB streamed with per-invocation yields); no close (open_cnt leak +1 per
press, harmless); mid-stream unplug only truncates the capture (radio side benign).

Radio holds v11 `7d9c282d…` (stable daily driver: plain PTT dumps, all other BT
behaviour = the S1/E7 feature set).

### §44.23 addendum — re-capture + deep payload analysis + ★ TRUNCATION (2026-12-09)

The first capture file was truncated to 0 B by a script re-run; the user re-captured
(`work/ch44_nor_cap11.bin`, 2,097,174 B): payload **byte-identical, sha256
`028bb1ed…`** = deterministic across runs. Deep verification PASSED (first16
`8946506a…`, 'tone'/'index.idx' present, 95.5 % real data). The payload decoded as a
`nor_sdfile`/JLFS volume "tone": **79 files, 2.82 MiB** — full analysis in
[findings/40 §40.13](40-radio-jlfs-filesystem.md) + `work/ch40_resnor/MANIFEST.txt`.

★ **TRUNCATION DISCOVERED**: volume `vol_size = 0x2B0BF0` (2.82 MiB) **exceeds the
2 MiB dump window** — 58 files full + `thirteen.wav` partial + **20 files beyond
`0x300000`** (701,384 B; `fourteen`..`twenty`, `thirty`..`ninety`, `hundred`,
`en_and`, `cn_10`, `cn_bai`, `cn_call_rem`, `call_rem`). The device-table
`0x100000`/`0x300000` region is not a read bound (chip = 16 MiB, read unchecked).

**v11.2 PROPOSAL (UNTESTED, user picks)**: widen the window `[0x100000, 0x3C0000)` =
0x2C0000 B = 45,056×64 B = 2816 invocations — changes: `v11emit.S` clamp `0x300000`
→ `0x3C0000` (2 sites) + done_flag compare; stub header string → `NORDUMP 100000
2C0000\n` (**same 22 B length** — no layout change); capture-script size check →
0x2C0000. Also answers whether the 701 KB beyond `0x300000` is factory-written real
data or 0xFF, and whether the app ever reads past its own descriptor region.

## §44.24 v11.2 FULL-CHIP — BUILT + STAGED 2026-12-10 (user question: "are there more volumes?"; field UNTESTED)

User directive: *"build 11.2 to be complete and answer my question or change to also
dump that part. If [0x100000,0x300000) = one JLFS volume named tone — are there more
volumes? and where are those dump those aswel so we can investigate!"*

**Scope = the ENTIRE external NOR `[0x000000, 0x1000000)` = 16 MiB** — wider than the
§44.23 addendum proposal (`[0x100000, 0x3C0000)`). Rationale: `_norflash_read`
@`0x01E4C386` is **gate-free** (no base add, no bound check; chip = 16 MiB Puya
fid `0x00852018` cap `0x01000000`, §44.16), so a full-chip sweep settles "more
volumes?" **definitively** — any partition table, other JLFS volumes, or factory
data anywhere on the chip shows up; the `[0x0, 0x100000)` prefix also answers whether
the first MiB is erased or holds data.

### Changes vs v11 (all verified byte-exact)
- **Emitter** (`work/ch44/v112emit.S` → `v112emit.bin`, 170 B @`0x01EA779E`): the two
  end-clamp immediates `0x300000` → `0x1000000` (encode `60 e0 80 57` — **same 4 B
  form** ⇒ emitter stays 170 B, every branch offset identical to v11).
- **Stub** (`work/ch44/v112stub.S` → `v112stub.bin`, 93 B @`0x01EA7722`, slot 123,
  30 B spare): arm cursor `0x1C080` := **0** (was `0x100000`); TX len 22 → **23**;
  header string `NORDUMP 000000 1000000\n` at stub offset 0x46 = **VA `0x01EA7768`**.
- **Hook geometry UNCHANGED**: entry_b @`0x01EA772E`; serialhook/tailvfo/rx2hook
  bytes identical to v11 ⇒ expected image diff vs v11 = sector `0x0AC000` ONLY
  (CONFIRMED by sector-diff below).
- N = 16 chunks/invocation unchanged; 16 MiB = 262,144 chunks = **16,384 invocations
  ≈ 160 s** at the v11 field rate (~105 KB/s) ⇒ capture timeout default **300 s**;
  pump 1 B/3 ms (hook fires only while `b[0xB2DC]==1`).

### Verification
- Oracle disasm **0 `???`** both binaries + round-trip proof.
- Sim `work/ch44/v112_sim.sh` **10/10 PASS** (S1a/S1b/S2/S3/E1/E2/E2c/E5/E3/E4 —
  E3/E4 re-seeded for the `0x1000000` end; S2 checks cursor:=0, str VA `0x01EA7768`,
  TX len 23).
- Patcher surgery (15 replacements, all-or-nothing): `NORDUMP_CAVE_BYTES` = v11.2
  emitter (current); NEW legacy `NORDUMP_V11_CAVE_BYTES`; NEW
  `NORDUMP_V112_STUB_CAVE_BYTES` (93 B + 30 zeros = 123); serialcave/nordumpcave
  states+labels+targets → v11.2 (`serialhello_nordump_v112` current,
  `nordump_v11` legacy state with FIELD-PASS label); teach-loop composites
  version-matched (`_ndp2`); argparse help → v11.2 FULL-CHIP. **Suites 0/0.**
- **Image `work/ch44_nordump11_2.bin` sha256 `9e8c99624183032c47af1c5531c79bf4ab0400e8553b561e5c8bd07f6a17d2bf`**; uboot assert PASS (`cmp -n 0x5000` vs
  `Dumps/dump_pre_ch30.bin`); **sector-diff vs v11 = `0x0AC000` ONLY, 71 B
  (offsets 0x736..0x827)** = stub cursor/TX-len/header + emitter clamps — exactly
  as predicted (rx2hook/tailvfo/serialhook identical).
- `--show` clean ×5: v11.2 image (serialcave=`serialhello_nordump_v112`,
  nordumpcave=`nordump` current, serialtail/serialhook/rx2hook current); v11 image
  (legacy recognized, `nordump_v11`); v10c; ch43_hello2; stock dump_internal.

### Field material (UNTESTED)
Stage `work/ch44_nordump11_2.sh` (BASE = radio-current v11 `7d9c282d…`; **single
sector `0x0AC000`**; sector-diff assert 71 B; uboot double-assert; 2-attempt flash
loop; full-flash verify; EVID prefix `ch44v112_`) + card
`work/ch44_nordump11_2_c.sh` + capture+pump `work/ch44_nor_capture11_2.sh` (header
23 B parse; payload size check == `0x1000000`; timeout 300 s).

**Cross-check**: the v11.2 payload at `0x100000` must reproduce the v11 capture's
first16 `89 46 50 6a 20 00 00 00 f0 0b 2b 00 83 ff 00 00` (JLFS dir data, tone
volume — §44.23/§40.13); the card analyzer prints it.

**Verdict ladder**: FULL 16 MiB → scan for other JLFS volume headers / partition
structures beyond `[0x100000, 0x300000)` → record §44.24 + findings/40 §40.13
addendum; PARTIAL → v11.3 pacing; HEADER ONLY → new class → STOP.
