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
| 2026-12-06 | 2cebaf93… (v7) | UNTESTED | — | — | — | — | flash `sudo bash work/ch44_nordump7.sh`; probe: header + 16 B ctrl block + 256 B read sample; verdict table §44.15 |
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

## §44.15 v6 field: header then CRASH/reboot → open itself fails in press context → v7 STATE-BLOCK PROBE — BUILT, STAGED, UNTESTED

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
