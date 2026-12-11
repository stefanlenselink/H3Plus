[<< Index](Findings.md)

## 13. Tooling Built During This Effort

All scripts live in `tools/`. Pure Python 3 except where noted.

| Script | Purpose | Usage |
|---|---|---|
| `analyze.py` | Entropy, index of coincidence, byte histogram, 4K-block entropy, XOR period scan, duplicate 16-byte blocks | `python tools/analyze.py [files...]` |
| `strings.py` | ASCII + UTF-16LE string extraction with keyword filter | `python tools/strings.py <file> [filter\|all] [minlen]` |
| `pedump.py` | PE header/section/data-directory dumper with per-section entropy (no external deps) | `python tools/pedump.py <exe>` |
| `region.py` | Dump all ASCII strings within a file offset range | `python tools/region.py <file> <start> <end> [minlen]` |
| `headers.py` | Print head/tail hex+ASCII of every file in `BIN/` and `FW/` | `python tools/headers.py` |
| `hexdump.py` | Range hexdump | `python tools/hexdump.py <file> <start> <end>` |
| `jl_map.py` | **The winner.** Indexes all keystream windows, scans file for matches, groups contiguous runs, tests reset block sizes | `python tools/jl_map.py <file> [window]` |
| `jl_phasemap.py` | **numpy** per-block best-phase solver (histogram vote) | `python tools/jl_phasemap.py <file> <blocksize>` |
| `jl_decrypt.py` | Decrypt whole file with a given phase → `<name>.p<phase>.dec`, print entropy, hexdump, strings | `python tools/jl_decrypt.py <file> <phase>` |
| `jl_other_ciphers.py` | Test CrcDecode/MengLi + RxGp ciphers, XOR self-correlation | `python tools/jl_other_ciphers.py <file> <offset>` |
| `jl_recover_key.py` | Per-phase mode statistics assuming a fixed-size table. **Used to disprove the 32-byte-table hypothesis** | `python tools/jl_recover_key.py <file> <period>` |
| `jl_solve.py` | Builds LFSR cycle, finds repeated non-FF runs, votes on phase | `python tools/jl_solve.py <file>` |
| `jl_bruteforce.py` | 65536-key brute force with heuristic scoring. **Too slow — superseded by `jl_phasemap.py`** | (deprecated) |
| **`jl_sfcenc.py`** ⭐ | **SFC/ENC hardware-scrambler decryptor. Solves the app region.** Symmetric — also re-encrypts. | `python tools/jl_sfcenc.py <file> [out] --key=0xF181 --start=0x5000 --end=0xC8FE0 --base=0` |
| **`jl_hidboot.py`** ⭐ | **fw-Bootloader USB-HID upgrade client (Linux, root)** — reflash/recovery via `PTT+1+power-on` HID face (`4c4a:4155`), works even with a combo-less app. HW-verified 2026-11-07 (restore e7ref: 196/196 CRCs). ch. 32 §32.10.2 | `sudo python3 tools/jl_hidboot.py info` / `restore <1MiB> --yes` |
| **`jl_usbkey_dongle.py`** | **RP2040 MicroPython firmware for the USB_KEY bit-bang dongle** (Route A step 2.1, UNTESTED) — streams MaskROM key `0x16EF` (D+=clock/D−=data, ~50 kHz), senses both-low ACK, pulses SOF-alikes on D+, then closes the analog switch to the PC. ch. 39 §39.13 | copy to RP2040 as `main.py`; first-contact card P2.1 |
| **`jl_jlfs.py`** | **JLFS resource-chain extractor** — walks the 16 B-entry resource chain trailing `app.bin` (`cfg_tool.bin`/`eq_cfg_hw.bin`/`config.dat`/`md5.bin`), parses the JCRT TLV in `config.dat`, lists the 393-entry tone-name table (`--tones`). ch. 40 | `python3 tools/jl_jlfs.py work/app_dec.bin [outdir]` |
| **`jl_rt_asm.py`** ⭐ | **Full-image asm round-trip** — raw app ↔ ELF (machine 0xF1) wrap, objdump dis, self-healing fixed-point assemble loop (`if`-blocks ≤4 instrs, raw-`.short` data pinning), objcopy bin. Proves bin→asm→bin offline. ch. 32 §32.11 | `wrap`/`dis`/`round`/`bin` subcommands; env `JIELI_TC` |
| **`patch_btname.py`** ⭐ | **Patches the Bluetooth accessory whitelist.** Decrypts, edits the name slot, re-encrypts, verifies round-trip. | `python tools/patch_btname.py <in> [out] --show \| --mic=NAME \| --ptt=NAME \| --micear=NAME` |
| **`patch_h3plus_firmware_bluetooth.py`** ⭐ | **The end-all patching tool.** Rewrites the routing-mode classifier and the 20 key-action body pairs (PTT/PTT2/BT-PTT/BT-PTT2/OD-PTT) directly, in place, on either `.bin` or `.fw` containers. Auto-detects container + version from context signatures; refuses unrecognised images. See [Ch. 12](12-bluetooth-5-patching-tool.md), [Ch. 13](13-bluetooth-6-key-remap-milestones.md) and [Ch. 23](23-bluetooth-8-bt-ptt2.md). | `python tools/patch_h3plus_firmware_bluetooth.py <src> [<dst>] [--show] [--bluetooth-mode 1-6] [--PTT2=...] [--OD-PTT=...] [--conn-num=1|2] [--no-kick] [--force-page-scan] [--force-role-keep] [--no-disconnect-13] [--sectors=PREFIX] [--only SITE]` |

| **`pi32dis.py`** ⭐ | **pi32v2 disassembler.** Builds its decode table by parsing `tools/isa/pi32v2.md` at runtime. Opt-in `--upstream ../pi32v2-isa [--mcpu r3]` fallback-decodes our spec's gaps with the oracle-confirmed upstream table and gates the §9A.31 special cases (ch. 34). See [§9A.13](08-bluetooth-1-discovery-and-whitelist.md#9a13-a-working-pi32v2-disassembler--toolspi32dispy). | `python tools/pi32dis.py work/app_dec.bin --flash 0x083C40 --count 26` |
| **`bt_be_headset.sh`** ⭐ | **Makes the Linux box a discoverable Bluetooth headset** and auto-accepts inbound pairing. Sets Class of Device and the advertised name; optional 2nd arg overrides the class (use `0x5a020c` to appear as a phone). Lets the *peer* initiate. See [§9A.17](09-bluetooth-2-live-testing-and-spp.md#9a17-the-working-connection-model--let-the-radio-initiate). | `sudo ./tools/bt_be_headset.sh "TID-PTT" [0x5a020c]` |
| **`bt_spp_hold.py`** ⭐⭐ | **Holds the SPP link open so the radio stays connected**, with interactive PTT (`Enter`/`p`/`r`/`s`/`q`) or `--cycle`. Use this rather than `bt_spp_ptt.py` for anything beyond a single shot. See [§9A.21](09-bluetooth-2-live-testing-and-spp.md#9a21-the-radio-waits-for-a-profile-connection-not-just-an-acl-link). | `sudo python3 tools/bt_spp_hold.py <mac>` |
| **`bt_spp_ptt.py`** ⭐ | One-shot send of the real PTT protocol — NUL-terminated `+SPP=P` / `+SPP=R` over SPP. Note it disconnects on exit by design; prefer `bt_spp_hold.py`. See [§9A.20](09-bluetooth-2-live-testing-and-spp.md#9a20--solved-the-real-ptt-protocol-is-sppp--sppr-over-spp). | `sudo python3 tools/bt_spp_ptt.py <mac> --once --hold 3` |
| **`bt_ag_capture.py`** ⭐ | **Impersonates the radio (Audio Gateway) and logs everything a genuine PTT accessory sends** — full AT stream both directions, plus a peer identity snapshot including the PnP vendor/product ID. Answers the SLC so the accessory keeps talking. `--connect` dials the button (the correct direction); `--listen` waits instead. See [§9A.19](09-bluetooth-2-live-testing-and-spp.md#9a19--changing-approach-capture-a-genuine-accessory-instead-of-guessing). | `sudo python3 tools/bt_ag_capture.py --scan` then `--connect <mac>` |
| `bt_hf_sim.py` | HF-role client: RFCOMM AT channel + SCO audio, cycles `AT+MPTT=1`/`=0` with looping mp3. `--no-mptt` validates against a phone; `--probe-channels` maps the peer's RFCOMM endpoints when SDP is silent ([§9A.18](09-bluetooth-2-live-testing-and-spp.md#9a18-the-radios-rfcomm-channel-map-obtained-by-brute-force)). | `python3 bt_hf_sim.py <mac> ghosts.mp3 [--probe-channels]` |
| **`bt_wait_and_pair.sh`** | Pair PC↔radio, both directions. Rewritten 2026-10-07 with the proven `bt_be_headset.sh` mechanics: PC made discoverable+pairable (BLE off, CoD `0x240404`, `agent NoInputNoOutput`, `system-alias`); optional MAC also scans outward, clears stale bond, fires `pair` on `[NEW]`/`[CHG]`, auto-answers passkey prompts. Name sets the mode ([§9A.22](09-bluetooth-2-live-testing-and-spp.md#9a22--full-duplex-achieved--the-name-selects-an-audio-routing-mode)): default `TID-PTT-PC` = mode 1, `TID-MIC-EAR` = mode 4. | `sudo ./tools/bt_wait_and_pair.sh [radio-mac] [name]` |
| `bt_audio_check.sh` | Diagnoses why radio audio is/isn't reaching PC speakers: checks PipeWire/WirePlumber, HF/sink role endpoints, profile connections. Run as your normal user, not root. | `./tools/bt_audio_check.sh [radio-mac]` |
| **`bt_ptt_emulator.py`** ⭐ | **Software TID-PTT button** — PC/BlueZ RFCOMM SPP server ch 2 with the real button's quirks: name `TID-PTT…`, CoD `0x240404`, never pages, `+SPP=P`/double `+SPP=R` on key/timer, drops the whole ACL when the radio closes SPP (`--hold-acl` emulates a patched button). Every ch. 39 Route A/B patch is exercised here (with btmon) before flashing. | `sudo python3 tools/bt_ptt_emulator.py [--cycle 1 4] [--hold-acl]` |
| `bt_ptt_channel_probe.py` | **Full RFCOMM channel-map prober** — keeps every opening channel connected, holds while you press, reports per-channel open/bytes/events, closes all at once (button ACL-drop quirk can't fire mid-test). Found ch10-in-blink vs ch2-bonded (ch. 39 §39.4). | `sudo python3 tools/bt_ptt_channel_probe.py <mac> [--only 2,10] [--hold 10]` |
| **`bt_multipoint_probe.py`** ⭐ | **Phase-0 multipoint experiment** ([§9B.6](22-bluetooth-7-multipoint-architecture.md#9b6-phase-0-live-probe-decides-everything-no-flashing)): connects SPP ch 2 (button role), holds it, tries HFP ch 6 while held, then the reverse order; prints `MULTIPOINT OK` / `KICK-ON-CONNECT` / `SECOND LINK REFUSED`. | `sudo python3 tools/bt_multipoint_probe.py <mac> [--hold 2] [--ptt-hold 3] [--no-hfp]` |

### Static-analysis helpers (decrypted app)

| Script | Purpose | Usage |
|---|---|---|
| **`xref.py`** ⭐ | Cross-reference 32-bit `call`/`goto` targets in the decrypted app (`target = addr + 4 + sign_extend_23(A:B<<1)`). `--goto` includes conditional gotos. **Finds nothing for callback-table functions — pair with `findva.py`.** | `python tools/xref.py work/app_dec.bin 0x01E50398` |
| **`findva.py`** ⭐ | Raw byte-pattern search, including 32-bit little-endian VAs — finds **pointer-table references** that `xref.py` cannot (this is how the classifier's only reference, file `0x018450`, was found). | `python tools/findva.py work/app_dec.bin 0x01E7EC28` |
| `pf78tbl.py` | Decodes the PF-menu value 7/8 dispatch machinery — the `tbb r0` jump table at `0x01E75DDC` and the two release-executor compare immediates. Read-only check behind `--PTT2`/`--OD-PTT` (§9A.47/§9A.48). | `python tools/pf78tbl.py [decrypted-app-image]` |
| `freespace.py` | Zero-run finder + free-space verifier: lists runs ≥ N bytes, flags `.word` data vs code from `full.lst`, and adds a cross-version ALLZERO column via `--other VER=file`. **Trust the ALLZERO column, not `code=`** (`0x0000` decodes as `nop`). See [§9B.7](22-bluetooth-7-multipoint-architecture.md#9b7-code-space-none-inside-the-app--but-208-kib-of-erased-flash-beyond-it). | `python tools/freespace.py work/app_dec.bin --min 64 --lst work/full.lst --other 45=work/decrypted/v45_app_dec.bin` |
| `isa_xcheck.py` | Both-decoder cross-check of our hand spec vs the oracle-confirmed [`pi32v2-isa`](https://github.com/jvitkauskas/pi32v2-isa) table over a whole image: agreement %, length mismatches (0 = structure agrees), ours-only over-matches, theirs-only spec gaps + upstream `insn.id` histogram. Requires a `pi32v2-isa` clone + Python ≥ 3.11. See [ch. 34](34-pi32v2-isa-open-reference.md). | `python3 tools/isa_xcheck.py work/app_dec.bin --sample 1` |
| `jl_sim.py` | Pre-flash simulator of cave/patch logic: runs the upstream hardware-fitted pi32v2 CPU model (`pi32v2-isa` `tools/llvm/sim.py`) over the decrypted app at `0x01E00000` with `--patch VA:HEX` overlays, `--seed` RAM priming, `--trace` and CI-able `--expect` assertions; memory-write diff. Models fitted to AC791N (not BR23) - sim PASS is logic evidence, flashing stays the authority. See [ch. 35](35-pre-flash-simulation-and-pinned-oracle.md). | `python3 tools/jl_sim.py --start=0x01E5B22A --patch=0x01E5B22A:40238000 --expect=r0=3` |
| `patch tool --led-probe` | ch. 36 LED debug probe option: v3 paints the LED state bytes RAM `0xB301..0xB307` all-ON and calls the vendor renderer `0x01EB70CE` at every key-0x2A TX start (execution marker for statics); requires BT-PTT2, exclusive with the other cave options; v1/v2 field = no visible effect (root cause §36.8: LED lib is a RAM-relocated blob, raw frames lose the render race), v3 field 2026-11-13 = still stock ⇒ verdict impractical, probe DROPPED (§36.10) — option kept in the tool marked dropped, no v4. See [ch. 36](36-led-debug-probe.md). | `python3 tools/patch_h3plus_firmware_bluetooth.py in.bin out.bin --PTT2=BT-PTT2 --led-probe` |
| `patch tool --bind-c` | ch. 37 compiled-C bind routine (first output of the compiled-C splice route): at tbh hook `0x01E61270`, incoming join with routing byte 1 + both slots inuse → save joiner addr, HCI-kick it, replay the stock press flow (setter(1) + USP 17/18/5 + dial `0x01E600B4`) so the app's own dial path binds audio; sticky one-shot/boot; 200 B compiled-C cave @`0x01EA7722`; exclusive with the other cave options; oracle + jl_sim PASS, image `work/ch37_bindc.bin` `3753c796…` **v1 FIELD-FAILED 2026-11-14 (§37.7): goal-miss + TID-PTT crippling regression when the bind engages; must not ship — decision: v2 non-blocking bind / ESP32 combo / SDK rebuild**. See [ch. 37](37-compiled-c-splice-route.md). | `python3 tools/patch_h3plus_firmware_bluetooth.py in.bin out.bin --bind-c` |
| `patch tool --serial-hello` | ch. 43 press-to-print over the running app's USB CDC-ACM port `/dev/ttyACM0`: `Hello` on plain-PTT action, `Hello BT-PTT` on BT-PTT (incl. `+SPP=P`), `Hello BT-PTT2` on BT-PTT2 — v2 (current) 123 B cave @`0x01EA7722` (`work/ch43/serial2.S`) calling the app's own `cdc_write_data`-equivalent `0x01E5BEF2` (host-port-open gate = silent no-op) from the standby TX-start entry `0x01E794A2` + `TAIL_VFO` redirect; exclusive with the other cave options; oracle + jl_sim + vendor objdump + suites green; image `work/ch43_hello2.bin` `8d73c0e0…` **v2 FIELD-PASSED 2026-12-02 (§43.11): all four paths print, zero locks**; v1 `work/ch43_hello.bin` `3331a76e…` locked the radio (§43.7, legacy states only). See [ch. 43](43-usb-cdc-serial-hello.md). | `python3 tools/patch_h3plus_firmware_bluetooth.py in.bin out.bin --serial-hello` |
| `patch tool --nor-dump` | ch. 44 external-NOR dump over `/dev/ttyACM0` on every main-PTT press (**v11 FIELD PASS 2026-12-09 — FULL 2 MiB in <20 s, drain-task CONFIRMED (§44.23); after v10c FIELD FLAKY 2026-12-08 — 2/4, timing DEAD (§44.21); route (i) v11 task emitter picked over (ii) STOP — busy-wait before EVERY payload TX = latch-class discriminator after v10 FIELD FAIL 2026-12-07 payload 2/4 killed the cap theory; drops hardware-LATCHED per press, §44.19/§44.20**): requires `--serial-hello`; goal = full `res_nor` (flash `0x100000..0x300000`, 2 MiB) as `NORDUMP 100000 200000\n` + 8192×256 B; lineage — v1 guard RAM `0x1C030` field-FAILED (cold-RAM garbage, §44.8); v2 header-only §44.9; v3 FIELD `ERR` fast = **device NOT OPEN** root cause §44.11; v4 `ERR` fast again §44.13; v5 `E` 0x02 ⇒ **driver returns the mutex_post RESULT, not a status** §44.14; v6 pure streamer FIELD: header then **CRASH/reboot at press** §44.15; v7 probe FIELD 2026-12-06: **44 B = header + 16 B ctrl block then reboot — OPEN PROVEN OK** (`flash_id` `0x00852018`/`capacity` `0x01000000`/handle 2) — crash at read-or-256 B payload TX (TX only proven ≤22 B in press ctx) §44.16; v8 discriminator FIELD 2026-12-06 PARTIAL ZERO crashes: **read PROVEN — real JLFS payload (‘tone’/‘index.idx’ at `0x100000`) 2/6 presses, 4/6 silent FIFO-race drops** §44.17; ★ TX primitive `0x01E5BEF2` decoded = RETURNS BYTES WRITTEN, bails on ep_write zero, NO retry (the drop); 256 B TX = crash class AVOID; v9 = v8 flow + capped RETRY loop (≤300 tries) on the 64 B payload TX — FIELD 2026-12-07 PARTIAL: payload 3/5 presses, ZERO crashes (§44.18); v10 = SAME cave, cap 65535 (6 B `li`; cave 162 B ends `0x01EA7840`) — FIELD 2026-12-07 **FAIL: 2/4 = ZERO improvement ⇒ cap theory dead**; ★ static decode §44.19: TX prologue `[--sp]={rets,r9-r4}` PRESERVES r4–r7 (clobber dead) + `usb_g_ep_write` `0x01E5BDD2` chunk=`umin([ep+84],len)`, SFR `0x1E1800` busy-wait + status-retry, **success=returns len / failure=0** ⇒ payload TX (4th of burst) misses a HW window and the miss is **LATCHED for the press** — 65535 retries never recover; routes: (a) v10c DELAY PROBE ~2–5 ms busy-wait before payload TX = discriminator, (b) v11 BACKGROUND streaming (console cave collides `0x01EA7722`+293 vs `0x01EA779E`; TMRADD CREATE `0x01E248EC` field-UNVERIFIED; inline 2 MiB = ~33 s = watchdog risk), (c) stop at diagnostic closure; open `0x01E4C478` / close `0x01E4C972` / read `0x01E4C386` cache=0 / TX `0x01E5BEF2`; host-verify via `tools/jl_jlfs.py` (JLFS header, ch. 40); 162 B cave @`0x01EA779E` chained off `serial_ptt`; ★ build `--PTT=PTT` from a STOCK base — the chain rides the plain-PTT-action path (§44.4a); oracle + jl_sim 7/7 (flaky-stub retry case `work/ch44/stxf.S`) + suites green, `--show` recognizes v1..v9 legacy images; image `work/ch44_nordump10.bin` `319b21b2…` (ON RADIO, 70 B, sector `0x0AC000` only vs v9), stage `work/ch44_nordump10.sh` + card `work/ch44_nordump10_c.sh` (capture BINARY — xxd) + capture `work/ch44_nor_capture.sh`. **v10c DELAY PROBE 2026-12-08 (§44.20): busy-wait INSIDE the retry loop (`top:` loads `r8 = 65535`, spin ≈1.5–5 ms) before EVERY payload TX + cap 100 + read len 64 = cave 170 B ends `0x01EA7848` (1 B spare), str_hdr `0x01EA7832`; r9 TX-VA persist DEAD (read clobbers r9); `as` rejects direct `goto imm`; sim 7/7 `--max-steps 600000`; RECOGNITION FIX v1/v4/v5 → ljust (`_nd_w` dynamic); image `work/ch44_nordump10c.bin` `984a4361…` = v10 + 111 B sector `0x0AC000` ONLY, uboot equal; stage `work/ch44_nordump10c.sh` (BASE = v10 = radio current `319b21b2…`) + card `work/ch44_nordump10c_c.sh` UNTESTED — verdict prereg: 112 B body EVERY press = timing/latch CONFIRMED → v11 paced; 48 B = drain-task class → task emitter or STOP**. See [ch. 44](44-cdc-nor-dump.md). | `python3 tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin --bt 4 --PTT=PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2 --no-kick --force-page-scan --force-role-keep --no-disconnect-13 --no-pairing-kick --serial-hello --nor-dump` — **v11 TASK EMITTER (current, UNTESTED 2026-12-09): stub arms + polling task streams 16×64 B/call behind rx2hook `0x01E717D4` (pump-needed capture `work/ch44_nor_capture11.sh`); image `work/ch44_nordump11.bin` `7d9c282d…` (3 sectors vs v10c, 284 B); §44.22** First full payload DECODED 2026-12-09 = JLFS volume "tone" 79 files/2.82 MiB (ch. 40 §40.13, `work/ch40_resnor/MANIFEST.txt`); ★ volume EXCEEDS the 2 MiB window — 20 files beyond `0x300000`. **v11.2 FULL-CHIP BUILT + STAGED 2026-12-10 (§44.24): ENTIRE external NOR `[0x0,0x1000000)` = 16 MiB (driver gate-free ⇒ settles "more volumes?" definitively); stub 93 B cursor:=0 + header `NORDUMP 000000 1000000\n` 23 B @`0x01EA7768`; emitter clamps `0x1000000` same 4 B form ⇒ 170 B offsets identical; diff vs v11 = `0x0AC000` ONLY 71 B; image `work/ch44_nordump11_2.bin` `9e8c9962…`, uboot equal; stage `work/ch44_nordump11_2.sh` (BASE = v11 radio current) + card `work/ch44_nordump11_2_c.sh` + capture `work/ch44_nor_capture11_2.sh` (300 s, ~160 s) UNTESTED; jl_sim 10/10 `work/ch44/v112_sim.sh`, suites 0/0, `--show` clean ×5** |
| `patch tool --serial-console` | ch. 45 full-duplex USB CDC debug console over `/dev/ttyACM0` (v4 FIELD-PASSED 2026-12-11; v3b FIELD-PASSED 2026-12-04 — the console WORKS). v4 wire (user decision 2026-12-10): `r`+addr4+len4 → raw bytes (1..0x400, RAM/XIP); `w`+addr4+len4+data → RAM write (len 1..55, addr<0x01E00000) → reply OK; `t` → reply OK (liveness); else reply E; `0x5A` hands-off. **v4 DROPPED the BT-name capture (`n` + classifier hook 0x01E7EC98, ~124 B) to RESTORE the `w` RAM-write frame (~45 B)**: cave 293→207 B, sector 0x83000 released, names in NOR dump @0x800000 (ch.40 §40.14), T3 name trial CLOSED. Hook B v4 `c1eab0af`→0x01EA7738; hook A `c2ea2c5b`; namehook 0x01E7EC98 GONE (stock). Verification: oracle 0 `???`, jl_sim 15/15 (+W1-W3, C17/C18), splice 3 regions 0 bad, suites 0/0, idempotent. Image `work/ch45_console.bin` `a0753823…` = S1 + 3 sectors 0x61000+0x76000+0xAC000 (198 B, uboot equal). Helper `work/ch45_console.py` verbs `read`/`write`/`test`/`raw` (write RAM-only <0x55000, 1..55 B; read guard RAM/XIP; `CH45_FORCE=1`). Card T0 = test twice; T2 = WRITE test. Build: `python3 tools/patch_h3plus_firmware_bluetooth.py work/ch32_bt_e7.bin work/ch45_console.bin --bt 4 --PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2 --no-kick --force-page-scan --force-role-keep --no-disconnect-13 --no-pairing-kick --serial-console` |
| `jl_oracle.py` | SHA-pinned JieLi toolchain oracle (upstream `pi32v2isa.oracle`): `fetch` (SHA-256-verified vendor toolchain), `decode`/`encode` (black-box objdump/clang), `site VA:HEX` = mandatory second opinion on every new cave encoding - JieLi's own reading + length + re-entry-alignment check. See [ch. 35](35-pre-flash-simulation-and-pinned-oracle.md). | `python3 tools/jl_oracle.py site 0x01E5B22A:40238000 --image=work/app_dec.bin` |
| **`ghidra/`** ⭐ | Ghidra (≥ 11, tested 12.1.4) + ghidra-jieli decompile ⇒ compile route: `MoveBlock.java` (raw import → VA `0x01E00000`), `SeedFunctions.java` (pointer-scan function seeding, 6558 functions), `DumpDecompiled.java` (C dump of chosen functions), `DumpAll.java` (dump everything — powers `disassemble_app.py`), `rt_is1t2.c` + `splice_rt.py` (round-trip example: recompile decompiled code with JieLi clang and splice back, context-checked + re-encrypted). **Hardware-validated 2026-10-03.** See [ch. 25](25-ghidra-decompile-compile-route.md). | `../ghidra_12.1.4_PUBLIC/support/analyzeHeadless work/ghidra_proj h3plus -import work/app_dec.bin -processor pi32v2:LE:32:default -scriptPath tools/ghidra -preScript MoveBlock.java -preScript SeedFunctions.java -postScript DumpDecompiled.java work/ghidra_out` |
| **`disassemble_app.py`** ⭐ | One-command full-app disassembly + decompilation tree: drives headless Ghidra (`MoveBlock` → `SeedFunctions` → `DumpAll.java`) and `pi32dis.py` into `disassembled/` — per-function C, per-function asm, linear listing, function/symbol/string indexes. Auto-decrypts a full `.bin`/`.fw` input. **Output is gitignored** (derived from user firmware); refuses to overwrite a directory lacking its `.h3plus-generated` marker. See [ch. 25 §25.8](25-ghidra-decompile-compile-route.md). | `python3 tools/disassemble_app.py` · `python3 tools/disassemble_app.py BIN/TD-H3-PlusV1.0.50.bin --out disassembled` |
| `verify_actions.py` | Test suite for the patch tool's action-pair rewrites — 0 failures expected. | `python tools/verify_actions.py` |
| `verify_cli.py` | Test suite for the patch tool CLI surface — 0 failures expected. Platform-independent (pure stdlib; port of the former `verify_cli.ps1`). | `python tools/verify_cli.py` |

### Shared LFSR helper used across tools

```python
POLY = 0x1021

def step(k):
    return ((k << 1) ^ (POLY if k & 0x8000 else 0)) & 0xFFFF

def build_cycle(seed=0xFFFF):
    states, seen, k = [], {}, seed
    while k not in seen:
        seen[k] = len(states)
        states.append(k)
        k = step(k)
    return states, bytes(s & 0xFF for s in states)   # P = 32767
```

### SFC/ENC decryptor (the one that solved the app region)

```python
POLY, LINE = 0x1021, 32

def sfc_enc_decrypt(data, base=0, chipkey=0xF181):
    out = bytearray(data)
    for off in range(0, len(data), LINE):
        k = (chipkey ^ ((base + off) >> 2)) & 0xFFFF   # reseed every cache line
        for i in range(off, min(off + LINE, len(data))):
            out[i] ^= k & 0xFF
            k = ((k << 1) ^ (POLY if k & 0x8000 else 0)) & 0xFFFF
    return bytes(out)
```

The function is its own inverse, so the same call re-encrypts a patched image.

### External ground-truth tools (2026-09-30)

- **Official pi32v2 objdump** (JieLi Linux toolchain, LLVM 4.0.1): cross-validates
  `pi32dis.py` — 12,786 common branch targets, 0 mismatches. The `.incbin` → `clang -c` →
  `ld --section-start` → `objdump -d` recipe for raw images is documented in
  [Ch. 24 §24.5](24-jieli-ecosystem-sdk-toolchain.md#245-official-toolchain--our-disassembler-validated-byte-exactly).
- **Community `jl-misctools`** (`fwunpack_newfw.py`, `keyfgen.py`, `recrypt.py`): independent
  confirmation of both ciphers and the container layout ([Ch. 24 §24.6](24-jieli-ecosystem-sdk-toolchain.md#246-containers-keys-flash-map--what-the-packagers-and-community-tools-proved)).

### Environment notes

- **Platform-independent:** every script in `tools/` is pure Python 3 (stdlib only,
  `numpy` for `jl_phasemap.py`) and runs unchanged on Windows, Linux and macOS. Use
  forward slashes in paths — Python accepts them everywhere, including Windows. The
  only OS-specific scripts are the Bluetooth test rig (`bt_*.sh`), which needs Linux
  with BlueZ.
- Analysis was carried out on Windows (Python 3.13.13, numpy 2.5.3) and Linux; UPX
  5.0.2 was used for unpacking the vendor CPS tool.

#### Historical shell gotchas (from the Windows/PowerShell phase)

Kept for the record — the tooling itself no longer depends on any of this.

- **`cd` in PowerShell does NOT change .NET's current directory.** `[IO.File]::ReadAllBytes()` therefore needs **absolute** paths.
- Long terminal output gets truncated/redirected to a temp file; read it back with the file reader rather than re-running.
- Pipe through `Select-Object -First N` to keep output manageable.

---

*[<< Index](Findings.md)*
