# 44 — USB CDC res_nor dump: `--nor-dump` (2026-12-03)

**Task (user, verbatim):** *"2 can be one shot operation under the main ptt button; main ptt
button press dumps full nor once over ttyACM0"*

**STATUS: BUILT + FULLY VERIFIED OFF-CHIP — UNTESTED on hardware.** One main-PTT press dumps
the **full external NOR (`res_nor`, flash `0x100000..0x300000` = 2 MiB)** once over
`/dev/ttyACM0`: header line, 8192 × 256 B raw chunks, footer. Chains onto
[`--serial-hello` ch. 43](43-usb-cdc-serial-hello.md) (its `serial_ptt` tail jumps into this
cave), so the press first prints `Hello`, then streams the dump. One dump per boot
(guard byte RAM `0x1C030`, re-armed by cold boot). Image `work/ch44_nordump.bin`
`405c13f24ef8d0ba181826c3e5563e28fb0652b89f10c4cff03f606555ed051c` — built from **stock**
`Dumps/dump_internal.bin` with `--PTT=PTT` (★ §44.4a: the dump chain rides the plain-PTT path;
the BT-PTT remap must be OFF for the main PTT to trigger it); vs the radio's
`work/ch43_hello2.bin` = 176 B over sectors `{0x057000, 0x0A0000, 0x0A1000, 0x0C2000,
0x0AC000}` (first four = remap revert; VM `0x0C9000` never touched), uboot equal; stage
`work/ch44_nordump.sh` + card `work/ch44_nordump_c.sh` + host capture
`work/ch44_nor_capture.sh`.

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

```
"NORDUMP 100000 200000\n" | (2 MiB raw, 256 B chunks) | "NORDUMP END\n"
```

`work/ch44_nor_capture.sh` captures `cat /dev/ttyACM0` and verifies: every
`NORDUMP 100000 200000\n` header found, payload up to `NORDUMP END\n` must be exactly
2097152 B, prints per-dump sha256. Synthetic test (one full + one truncated dump) verified:
full → OK + sha256, truncated → `INCOMPLETE — no footer`, exit 1.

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

**UNTESTED** — awaiting the hardware run. Ledger row to append here:

```
| date | image | T1 dump | T2 alive | T3 guard | T4 re-arm | T5 PTT2 | payload sha256 | notes |
```
