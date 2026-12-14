<!--
  Copyright (c) 2026 Stefan Lenselink <Stefan@lenselink.org>

  SPDX-License-Identifier: MIT

  Permission is hereby granted, free of charge, to any person obtaining a copy
  of this software and associated documentation files (the "Software"), to deal
  in the Software without restriction, including without limitation the rights
  to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
  copies of the Software, and to permit persons to whom the Software is
  furnished to do so, subject to the following conditions:

  The above copyright notice and this permission notice shall be included in all
  copies or substantial portions of the Software.

  THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
  IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
  FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
  AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
  LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
  OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
  SOFTWARE.
-->

# TIDRADIO H3 Plus — Tools Reference

Companion document to [`../findings/Findings.md`](../findings/Findings.md) (the index; chapters live in `findings/`). Every script in `tools/`, what it does,
why it exists, and how to use it.

**Environment:** platform-independent — every tool is pure Python 3 (stdlib only,
`numpy` only for `jl_phasemap.py`) and runs identically on Windows, Linux and macOS;
the exception is the Bluetooth test-rig scripts, which need Linux (BlueZ stack).
All paths below are relative to the repo root.

> [!IMPORTANT]
> The example command lines reference `BIN/`, `FW/`, `Dumps/` and `work/` — **none of
> which are published in this repository.** You must supply the firmware yourself
> (vendor download) and create your own dump. See
> [ARTIFACTS.md](../ARTIFACTS.md) for the acquisition procedures.

> **Key addresses used throughout** (see Findings §2, §9, §12A):
> SoC = JieLi BR23 (AC635N/AC695N), chip key `0xF181`, 1 MiB SPI NOR.
> App region: flash `0x5000`–`0xC8FE0`, loaded at VA `0x01E00000`.
> In a raw `.bin` / full dump, container offset == flash address; in a `.fw` the app sits
> at container offset `0x5200` (0x400 header + 0x100).

---

## Table of Contents

1. [⭐ Main patching tool — `patch_h3plus_firmware_bluetooth.py`](#1--main-patching-tool--patch_h3plus_firmware_bluetoothpy)
2. [Firmware patching](#2-firmware-patching)
   - [`patch_btname.py`](#21-patch_btnamepy)
3. [Crypto / decryption](#3-crypto--decryption)
   - [`jl_sfcenc.py`](#31-jl_sfcencpy-) ⭐
   - [UBOOT-era LFSR solvers: `jl_map.py`, `jl_phasemap.py`, `jl_decrypt.py`, `jl_solve.py`, `jl_recover_key.py`, `jl_bruteforce.py`, `jl_other_ciphers.py`](#32-uboot-era-lfsr-solvers)
4. [Disassembly & static analysis](#4-disassembly--static-analysis)
   - [`pi32dis.py`](#41-pi32dispy-) · [`xref.py`](#42-xrefpy) · [`tools/isa/pi32v2.md`](#43-toolsisapi32v2md) · [`pf78tbl.py`](#44-pf78tblpy) · [`findva.py`](#45-findvapy) · [`freespace.py`](#46-freespacepy) · [`isa_xcheck.py`](#47-isa_xcheckpy) · [`jl_sim.py`](#48-jl_simpy) · [`jl_oracle.py`](#49-jl_oraclepy)
5. [General binary inspection](#5-general-binary-inspection)
   - [`analyze.py`](#51-analyzepy) · [`strings.py`](#52-stringspy) · [`region.py`](#53-regionpy) · [`hexdump.py`](#54-hexdumppy) · [`headers.py`](#55-headerspy) · [`pedump.py`](#56-pedumppy)
6. [Bluetooth test rig (Linux)](#6-bluetooth-test-rig-linux)
   - [`bt_be_headset.sh`](#61-bt_be_headsetsh-) ⭐ · [`bt_spp_hold.py`](#62-bt_spp_holdpy-) ⭐⭐ · [`bt_spp_ptt.py`](#63-bt_spp_pttpy) · [`bt_ag_capture.py`](#64-bt_ag_capturepy) · [`bt_hf_sim.py`](#65-bt_hf_simpy) · [`bt_audio_check.sh`](#66-bt_audio_checksh) · [`bt_wait_and_pair.sh`](#67-bt_wait_and_pairsh) · [`bt_multipoint_probe.py`](#68-bt_multipoint_probepy) · [`bt_ptt_emulator.py`](#69-bt_ptt_emulatorpy-) ⭐ · [`bt_ptt_channel_probe.py`](#610-bt_ptt_channel_probepy-)
7. [Verification & regression suites](#7-verification--regression-suites)
   - [`verify_cli.py`](#71-verify_clipy) · [`verify_actions.py`](#72-verify_actionspy)
8. [Typical workflows](#8-typical-workflows)
9. [Ghidra pi32v2 decompile ⇒ compile route](#9-ghidra-pi32v2-decompile--compile-route)
   - [`ghidra/MoveBlock.java`](#91-ghidramoveblockjava) · [`ghidra/SeedFunctions.java`](#92-ghidraseedfunctionsjava) · [`ghidra/DumpDecompiled.java`](#93-ghidradumpdecompiledjava) · [`ghidra/rt_is1t2.c` + `ghidra/splice_rt.py`](#94-round-trip-example) · [`disassemble_app.py` + `ghidra/DumpAll.java`](#95-full-app-disassembly--decompilation-tree)
10. [USB bootloader client — `jl_hidboot.py`](#10-usb-bootloader-client--jl_hidbootpy-) ⭐ (Linux, root)
10b. [USB_KEY dongle firmware — `jl_usbkey_dongle.py`](#usbkey-dongle-firmware--jl_usbkey_donglepy) (RP2040 MicroPython, UNTESTED)
11. [`jl_rt_asm.py`](#11-jl_rt_asmpy--provable-asm-round-trip-image--asm-text) — provable asm round-trip pipeline
12. [`jl_jlfs.py`](#12-jl_jlfspy--jlfs-resource-chain-extractor) — JLFS resource-chain extractor + config.dat (JCRT) parser (ch. 40)

---

## 1. ⭐ Main patching tool — `patch_h3plus_firmware_bluetooth.py`

**The end-all tool of this project.** Patches H3 Plus firmware (v1.0.50 derived) so that:

- **A)** *any* Bluetooth headset name is treated as a duplex speaker-mic (not just the
  hard-coded `TID-PTT` / `TID-MIC` / `TID-MIC-EAR` whitelist), and
- **B)** a physical key on the radio acts as the virtual `+SPP=P` / `+SPP=R` command —
  i.e. **press the radio's own PTT and it transmits the microphone audio received over
  Bluetooth** (BT mic when a headset is linked, the radio's own mic otherwise).

Together these give the project's goal state (Findings §9A.44–§9A.47). Both the main-PTT
patch and the PF1/PF2 variants are **hardware-confirmed**.

### Why it works the way it does

- The tool **auto-detects the container type**: it looks for the scrambled app region at
  container offset `0x5200` (`.fw`) or `0x5000` (`.bin` / full dump), and accepts a
  candidate only when *every* patch site's context signature descrambles correctly with
  chip key `0xF181`. That single check validates offset, chip key **and** firmware version
  at once — it refuses to run against an unrecognised image instead of corrupting it.
- Every patch site carries a table of **known states** (factory bytes plus every value the
  tool itself can write) and a surrounding **context signature**, so an already-patched
  image — even patched with a different `--bluetooth-mode` or different key actions — is
  still recognised, and a foreign firmware version is rejected.
- Patching happens on the **decrypted** app image; the result is re-scrambled with the
  symmetric SFC/ENC transform (from `jl_sfcenc.py`) and verified by round-trip before
  writing.
- **Patch A** flips one immediate at VA `0x01E7EC86` (`41 23` → `41 2X`) so unrecognised
  headset names fall through to a routing mode other than 3.
- **Patch B** (the original "physical button → ring enqueue" at `0x01E60A7E`) is
  **KNOWN-BAD and unsafe** — it was tested on hardware, does nothing, and leaks ring
  slots. It is excluded from the default set and only retained so the tool can recognise
  and report an already-patched image. Do not use it except to inspect (`--only=ptt`).
- **`--PTT=BT-PTT`** (the default) exploits the fact that physical keys and
  `+SPP=P`/`+SPP=R` share one virtual key queue: making the main PTT key push
  `0x2A`/`0x2B` on press/release makes it byte-identical to the SPP commands, and only
  the `0x2A` standby handler switches the mic mux to the BT codec.
- **`--PTT2=` / `--OD-PTT=`** repurpose the two hold-type PF "S Press" menu options
  (radio menus 27/29). Each of the two options can be set to any of five actions —
  `PTT2`, `PTT`, `BT-PTT`, `BT-PTT2`, `OD-PTT` — and the tool **rewrites the executor
  bodies in place**, so **every pair of distinct actions works, in either order**
  (20 combinations, all ten unique unordered ones covered). Only same-action pairs are
  refused — one menu option is one code body and can only run one action; the user picks
  which option to sacrifice. Whatever an option is set to, its menu label follows in all
  nine language lists (Findings §9A.50).
- **`BT-PTT2`** is `BT-PTT` for the **second channel**: like `BT-PTT` it pushes virtual
  keys `0x2A`/`0x2B` (BT headset mic as the TX source), but it additionally forces the
  transmission onto **VFO B** — the `0x2A` standby handler's VFO select
  (`b[gp+0x46]`) is pinned to 1 by a one-shot flag (`gp+0xC7`) that the press body sets
  and the handler consumes. Implemented with a 4-byte trampoline over the native tail of
  that handler (`0x01E794DA`) into a 68-byte code cave at `0x01EA76DE` (verified ALLZERO
  in v1.0.44/v1.0.50). **Hardware-confirmed 2026-09-30.** See Findings ch. 23.

### Usage

```
python tools/patch_h3plus_firmware_bluetooth.py <src> [dst] [options]
```

| Argument / option | Meaning |
|---|---|
| `src` | Input container: `.fw`, `.bin`, or a full flash dump (e.g. `FW/TD-H3-PlusV1.0.50.fw`, `Dumps/dump_internal.bin`). |
| `dst` | Output file, same container type as `src`. Omit for a dry run / `--show`. |
| `--show` | Print the current state of **every** patch site (native / already-target / unknown) and exit. Safe, read-only. |
| `--bluetooth-mode`, `--bt`, `-b` (1–6, **default 4**) | What a connected Bluetooth headset whose name the radio does not recognise does. `1` = like `TID-PTT` (BT mic → TX, radio speaker ← RX); `2` = like `TID-MIC` (full duplex, hardware-confirmed); `3` = factory default (radio mic, = no patch); `4` = like `TID-MIC-EAR` (identical to 2 at the point of use, hardware-confirmed, **default**); `5`/`6` = link-class branch, the audio-routing-GPIO class — 6 tested (no BT mic on PTT), 5 untested. |
| `--PTT=ACTION` | What the radio's **main PTT key** does. **Default `BT-PTT`** (hardware-confirmed). `PTT` = stock (transmit on the current VFO, no patch); `BT-PTT` = transmit the Bluetooth headset's mic while one is linked, the radio's own mic otherwise. `PTT2` / `OD-PTT` / `BT-PTT2` are **not possible** for the main PTT key (the PF-menu executor is not reachable from it) and are refused. |
| `--PTT2=ACTION` | What the PF menu option **"PTT2"** does on every PF key assigned to it. **Default `PTT2`** (stock: TX forced to VFO B). Any of the five actions (`PTT`, `PTT2`, `BT-PTT`, `BT-PTT2`, `OD-PTT`) works as long as `--OD-PTT` differs from it. |
| `--OD-PTT=ACTION` | What the PF menu option **"OD PTT"** does. **Default `OD-PTT`** (stock: one-key duplex). Any of the five actions works as long as `--PTT2` differs from it. |
| `--conn-num=1\|2` | **EXPERIMENTAL / UNTESTED.** Rewrite the stack's `user_ctrl_conn_num` init (`r1 \|= 16` → `\|= 32` at VA `0x01E182DC`, one byte) — the 2-bit "how many BT connections may be active" gate ([§9B.10.2](../findings/22-bluetooth-7-multipoint-architecture.md#9b102-gate-fully-located--the---conn-num-one-byte-patch-2026-10-02-untested)). `1` = stock single-device; `2` = ask the stack for multipoint (headset + TID-PTT button). Default: site untouched (but `--show` reports both states). |
| `--no-kick` | **EXPERIMENTAL / UNTESTED.** Disable the app's disconnect kick — the ONLY code that disconnects a BT device ([Ch. 26 §26.4](../findings/26-bluetooth-9-eviction-decision.md#264--the-kick-routine-0x01e5b22a--the-eviction-decision)). The app runs it before paging a second device, which is why a second device always evicts the first even with `--conn-num=2` (hardware-confirmed). Rewrites the routine entry `0x01E5B22A` (`75 04 c5 ff` → `40 23 80 00` = `r0 = 3; rts`, the stock "no connection" return): no app-initiated disconnects ever happen, so a second device may survive as a passive "ghost link". **Side effects:** BT off / menu disconnect stop releasing the link. Option A of [§26.7](../findings/26-bluetooth-9-eviction-decision.md#267--options-for-getting-multipoint-working): combine with `--conn-num=2`. **HW round 1 (2026-10-05): the NOP is live — incoming connection attempts no longer evict the headset; radio-initiated paging still breaks it at controller level ([§26.9](../findings/26-bluetooth-9-eviction-decision.md#269--option-a-hardware-round-1-kick-nop-works-page-scan-is-the-next-gate-2026-10-05-06)).** Default: off (but `--show` reports both states). |
| `--force-page-scan` | **EXPERIMENTAL / UNTESTED.** Keep page scan enabled while a link is up, so a second device can connect **to** the radio ([Ch. 26 §26.9](../findings/26-bluetooth-9-eviction-decision.md#269--option-a-hardware-round-1-kick-nop-works-page-scan-is-the-next-gate-2026-10-05-06)). With `--no-kick` the radio no longer evicts, but it answers no incoming pages once connected (btmon: `Page Timeout`); the scan policy only re-enables page scan when `is_1t2_connection()` is false and the vendor's 1拖2 scan code (`multi_bd.c`) is compiled EMPTY. NOPs the page-scan disable branch at `0x01E18B0E` (`80 41 24 16` → `00 00 00 00`): every setter call enables page scan. **Side effect:** the radio is always connectable. Option A2: combine with `--no-kick --conn-num=2`. Default: off (but `--show` reports both states). |
| `--force-role-keep` | **EXPERIMENTAL / UNTESTED.** Accept incoming ACL links with the vendor **keep-role** parameter `0xAA` instead of the stock role `1` (become master) — experiment **E4** of [Ch. 27 §27.8](../findings/27-firmware-2slot-stack-controller-wall.md#278--experiment-matrix-hardware-user-flashes). The stack task (`0x01E19E44` case 4) always accepts incoming ACLs; the role comes from stack-config flag `b[0xC02B] & 8`, which is clear in this firmware → role 1. With a headset holding HFP, the controller kills the second link at LL level ~644 ms after the page (btmon Connect Complete `0x13`); keep-role tests whether that refusal is a role conflict. Rewrites the config test at `0x01E1A03A` (`50 ee 97 01 61 ff 08 00 42 02` → `c0 ea 45 02` + six nops = unconditional goto to the `mov r1,#0xaa` at `0x01E1A4C8`). SCO setup is unaffected (it branches away before the test). Combine with `--conn-num=2 --no-kick --force-page-scan`. Default: off (but `--show` reports both states). |
| `--no-disconnect-13` | **HW-CONFIRMED 2026-10-08 (E6, ch. 27 §27.11): multipoint works radio-initiated.** Disable the app's reason-`0x13` disconnect executor — experiment **E6** ([Ch. 27 §27.10](../findings/27-firmware-2slot-stack-controller-wall.md#2710--e3-run-2026-10-08-the-incumbent-kill-is-app-level---no-disconnect-13-e6)). E3 (btmon, 2026-10-08) proved a **second eviction path** beyond the kick: a radio-initiated headset join **gracefully** killed the incumbent PC SPP link (L2CAP Disconnection Request/Response, then Disconnect Complete `0x13`) even with `--no-kick` — the app's host stack, not the controller. The executor is the `disconnect(handle, 0x13)` call at `0x01E178CE` (find-conn `0x01E17420` modes 0/2 → wrapper `0x01E07B08`), reached from the BT API dispatcher `0x01E1792E` case `0x4A` ("disconnect current": mode-set `0x01E60188` + BT task UI "connect selected device" `0x01E61E22`) and stack dispatcher `0x01E21AF8` cases 8/10. NOPs the call (`bf ea 1b 81` → `00 00 00 00`); the function falls through to `mov r0,r4` (r4 = 0) and returns "disconnected", so every caller thinks the teardown succeeded. **E6 result:** the PC link survived the headset join, SPP PTT keys kept working, and the radio even re-paged the PC after reboot. **Known side effect:** after the headset becomes the app's current device, AT+MPTT squelch notifications arrive on the PC's SPP malformed (binary frames, RFCOMM `cr` bit flipped — §27.11; cosmetic, root-cause pending). **Side effects:** menu disconnect / explicit disconnect commands stop releasing links (power-cycle instead); app device state diverges from link state. Combine with `--conn-num=2 --no-kick --force-page-scan`. Default: off (but `--show` reports both states). |
| `--no-pairing-kick` | **EXPERIMENTAL — field-FAILED 2026-10-09 for the accessory-incumbent case (E7, ch. 27 [§27.12](../findings/27-firmware-2slot-stack-controller-wall.md#2712--e6-field-observations--the-pairing-kick-is-a-third-executor-reason-0x16---no-pairing-kick-e7)/[§27.13](../findings/27-firmware-2slot-stack-controller-wall.md#2713--e7-field-test-2026-10-09-failed--the-kick-survives-but-only-with-an-accessory-incumbent--pairable-gating-delete-weirdness-sco-stays-open)).** Disable the app's **reason-`0x16` pairing kick** — a *third* disconnect executor, distinct from the `0x13` one `--no-disconnect-13` NOPs. E6 field report: with multipoint working for already-paired devices, entering pairing mode / pressing *Connect* on a new device **still kicked** the incumbent. Cause: the stack BT-task dispatcher `0x01E21AF8` disconnects with reason `0x16` at two sites, both via thunk `0x01E19492` → wrapper `0x01E07B08`: `0x01E21DE4` (disconnect-**ALL** loop over the 2-slot conn array, stride `0x1C`) and `0x01E21EC4` (single disconnect, handle from the message). NOPs both calls (8 bytes total); the loop walk and scan-reset stay intact. **Requires the full multipoint recipe** (`--conn-num=2 --no-kick --force-page-scan --no-disconnect-13`). **E7 build:** diff vs the E6 image is 8 bytes in ONE sector — flash `0x026000` (pairings survive). **Field result (§27.13):** with a **TID-PTT accessory** as incumbent, Paired→Jabra→Connect still kicks — a *class-dependent* executor we have not located remains (the `0x16` sites are not the whole story; `0x026000` readback pending). With a **PC** incumbent the flow is clean (E6). **Side effects:** pairing-prep actions no longer release links (power-cycle to clear); a third ACL is still impossible — the pools are 2-slot. Default: off (but `--show` reports both states). |
| `--no-cleanup-kick` | **EXPERIMENTAL / UNTESTED (E8, ch. 27 [§27.13](../findings/27-firmware-2slot-stack-controller-wall.md#2713--e7-field-test-2026-10-09-failed--the-kick-survives-but-only-with-an-accessory-incumbent--pairable-gating-delete-weirdness-sco-stays-open)/[§27.14](../findings/27-firmware-2slot-stack-controller-wall.md#2714--v2b-run-2026-10-19-kick-target-side-proven-accessory-as-connect-target---no-cleanup-kick-e8)).** NOP the THREE remaining 0x13-capable disconnect executors that call wrapper `0x01E07B08` via thunk `0x01E19492`: `0x01E19AD0` (stack event handler `0x01E19A78`, variable reason from message), `0x01E19B14` (subtype-`0x73` orphan-ACL cleanup), `0x01E20AB2` (profile-record cleanup `0x01E20962`). V2b evidence (2026-10-19): with E7 flashed+readback-verified, PC incumbent + Paired→TID-PTT→Connect still evicted the PC with graceful L2CAP + reason `0x13` — the kick runs through one of these. NOPs all three calls (12 bytes); message/record bookkeeping stays intact. **Requires the full multipoint recipe.** **E8 build:** diff vs E7 = 12 bytes in TWO sectors — flash `0x01E000` + `0x025000` (pairings survive). **Side effects:** orphan/profile cleanup paths no longer release links (power-cycle to clear). **E8 HW-RUN 2026-10-19: PARTIAL SUCCESS** — the radio stopped sending HCI Disconnects entirely, but the PC was still evicted via an **L2CAP channel-close** one layer up (§[27.15](../findings/27-firmware-2slot-stack-controller-wall.md#2715--e8-run-2026-10-19-partial-success--the-hci-kick-is-dead-the-closer-is-an-l2cap-channel-close---no-l2cap-teardown-e9)). Default: off (but `--show` reports both states). |
| `--no-l2cap-teardown` | **EXPERIMENTAL / UNTESTED (E9, ch. 27 [§27.15](../findings/27-firmware-2slot-stack-controller-wall.md#2715--e8-run-2026-10-19-partial-success--the-hci-kick-is-dead-the-closer-is-an-l2cap-channel-close---no-l2cap-teardown-e9)).** Stop the app's **L2CAP channel-close** — the eviction layer that survived E6/E7/E8. NOPs the two `user_send_cmd_prepare(0x4a)` posts: `0x01E61E22` (Paired→Connect UI handler, unconditional) and `0x01E60188` (routing-mode setter, mode change while a link is active). The `0x4a` body is `l2cap_disconnect_all_channel()`: forces every L2CAP channel to state `0xd`, and `l2cap_run` then sends the L2CAP Disconnect Request seen in the E8 capture (ident 17, DCID 64, SCID 67) while all HCI-level kicks were already dead. The outgoing page still happens (connect-pending bit + the `0xc/0xe/0x12/5` posts remain). **Requires the full multipoint recipe.** **E9 build:** diff vs E8 = 8 bytes in TWO new sectors — flash `0x065000` + `0x066000` (pairings survive). **Side effects:** the app never tears down L2CAP/RFCOMM channels on these flows; stale channels persist until power-cycle. E10 fallback if the close persists: NOP the dispatcher branch `0x01E17974`. **E9 HW-RUN 2026-10-20: FAILED** — the close persisted identically; the posters were co-actors only (§[27.16](../findings/27-firmware-2slot-stack-controller-wall.md#2716--e9-run-2026-10-20-failed--the-0x4a-posters-were-co-actors-the-closer-is-spp_channel_disconnect---no-spp-close-e10)/[§27.17](../findings/27-firmware-2slot-stack-controller-wall.md#2717--e10-run-2026-10-20-failed--the-closer-is-the-all-channel-walk-kill-it-at-the-l2cap-door---no-l2cap-disconnect-e11)). Default: off (but `--show` reports both states). |
| `--no-spp-close` | **EXPERIMENTAL / UNTESTED (E10, ch. 27 [§27.16](../findings/27-firmware-2slot-stack-controller-wall.md#2716--e9-run-2026-10-20-failed--the-0x4a-posters-were-co-actors-the-closer-is-spp_channel_disconnect---no-spp-close-e10)).** No-op the app's `spp_channel_disconnect()` entry `0x01E173EC` — the primitive that actually sent the E8/E9 L2CAP Disconnection Requests against the incumbent's SPP channel (reads the SPP control block `0x1A740`, takes the live CID at `[cb+2]`, forces state `0xd` via `l2cap_disconnect` → `l2cap_run`). E9 evidence: both `0x4a` posters NOP'd, the close persisted identically; root cause = the `spp_connect` **single-SPP-session chokepoint** (`0x01E1750c`, busy-path `0x01E1751E`: close incumbent, return −2, retry) + the `0xB` DISCONN_SDP_MASTER path — dependence on target **profile**, not class. Entry no-op `r0=0; pc=[sp++]` (4 bytes @`0x01E173EE`, right after the entry `push rets` — clean return 0); callers tolerate the 0 return; outgoing page and pairing flow unaffected. **Requires the full multipoint recipe.** **E10 build:** diff vs E9 = 4 bytes in **ONE sector** — flash `0x01C000` (pairings survive). **Side effects:** stale SPP sessions until power-cycle. **Next wall:** the single SPP session itself (`0x1A740`) — a second SPP device may not bind while the first holds it. E11 fallback: NOP the 4 SPP-SM `FUN_01e173d0` calls (`0x01E235B8`/`0x01E2376A`/`0x01E23A50`/`0x01E23BF4`) or the `l2cap_disconnect` entry `0x01E173D0`. **E10 HW-RUN 2026-10-20: FAILED** — the close persisted as TWO L2CAP Disconnection Requests (CIDs 64+65): the `l2cap_disconnect_all_channel` walk bypasses `spp_channel_disconnect` entirely (§[27.17](../findings/27-firmware-2slot-stack-controller-wall.md#2717--e10-run-2026-10-20-failed--the-closer-is-the-all-channel-walk-kill-it-at-the-l2cap-door---no-l2cap-disconnect-e11)). Default: off (but `--show` reports both states). |
| `--no-l2cap-disconnect` | **EXPERIMENTAL / UNTESTED (E11, ch. 27 [§27.17](../findings/27-firmware-2slot-stack-controller-wall.md#2717--e10-run-2026-10-20-failed--the-closer-is-the-all-channel-walk-kill-it-at-the-l2cap-door---no-l2cap-disconnect-e11)).** The L2CAP-level kill of the channel-close eviction (the layer that survived E6–E10). NOPs the `je r11,#0x4a` dispatch branch `0x01E17974` (code `0x4a` → default no-op for every caller, incl. posters E9 missed) and entry-no-ops `l2cap_disconnect()` `0x01E173D0` (early return `r0=[sp+12]; rts` — r0 is caller-stack garbage, not 0; callers ignore it, E11-confirmed; spelling corrected 2026-11-10 via [ch. 34](../findings/34-pi32v2-isa-open-reference.md)) — kills all direct callers incl. the four SPP-state-machine sites. E10 evidence: with `--no-spp-close` + both `0x4a` posters NOP'd, Paired→Connect still closed ALL channels on the PC link (two L2CAP Disconnection Requests, CIDs 64+65) — the all-channel walk bypasses `spp_channel_disconnect`. **Requires the full multipoint recipe.** **E11 build:** diff vs E10 = 8 bytes in **ONE sector** — flash `0x01C000` (pairings survive). **Side effects:** the app can never tear down any L2CAP channel; stale channels persist until power-cycle. E12 fallback: gate `l2cap_run` state-`0xd` send. **E11 HW-RUN 2026-10-20: EVICTOR FULLY DEAD** — zero radio teardowns all capture (first time in the project); two new architectural walls exposed (pairing-flow lockup while PC holds SPP; two-SPP echo/no-keying from the single session `0x1A740` + current-device routing) — see §[27.18](../findings/27-firmware-2slot-stack-controller-wall.md#2718--e11-run-2026-10-20-the-evictor-is-dead--zero-teardowns-all-capture-two-new-walls-pairing-flow-lockup--single-spp-session-routing). Default: off (but `--show` reports both states). |
| `--cmd5-target` | **MULTIPOINT R1-e — EXPERIMENTAL / UNTESTED (ch. 30 [§30.14.11](../findings/30-two-device-plan.md#301411--r2-press-flow-analysis-and-the-r1-e-design-2026-10-28) + [Ch. 31](../findings/31-bluetooth-10-connect-press-flow.md)).** Targeted cmd-5 incumbent kill, two hooks: (1) `presstore` — the settings-press cmd-5 post `call 0x01E1792E` @`0x01E6ECDA` → call cave `0x01EA77D0`: copy the selected BD_ADDR (`[[r5]+r4+8]`) 6 B → saved-target cell `0x0001A5F1`, replay the post, `rts`; (2) `cmd5target` — the cmd-5 loop mask test `19 60 81 42` @`0x01E21EF0` → `goto` cave `0x01EA77A8`: kill a slot **iff** ACL handle@slot+6 == 0 (stuck) **or** slot[0..5] == `[0x0001A5F1]` (the pressed device); any other live incumbent survives, then the page fires (E6-proven direction). Repairs the R1-c same-address freeze (page guard `0x01E16824` @`0x01E21E76`) for any class AND stops the E7/F3V3-B accessory eviction. All four sites objdump round-trip verified; suites green. **R1-e2 (2026-10-30):** the first field build hard-locked the radio — the cmd-5 cave read the ODD cell `0x0001A5F1` with word/halfword loads and **pi32v2 faults on misaligned multi-byte access**; the cave is now a 40 B byte-wise XOR-fold (`rep 4 6` byte loads), semantics unchanged (ch. 30 [§30.14.12](../findings/30-two-device-plan.md#301412--r1-e-field-failed-2026-10-30-connect-freeze--pairing-timeout)). Mutually exclusive with `--no-cmd5-kill` / `--r1-conditional-kill` / `--r1-walker-kill` / `--cmd5-handle`. Requires the full multipoint recipe. Default: off (but `--show` reports all states). **FIELD-FAILED 2026-10-30/31 standalone** (R1-e `d2aa7d8d` misaligned cave; R1-e2 `033fd190` byte-wise cave → identical lockup = async-kill race, §30.14.12): combine with `--d1-target-wait` (R1-e3). |
| `--d1-target-wait` | **MULTIPOINT D1 (R1-e3) — EXPERIMENTAL / UNTESTED (ch. 31 [§Q6](../findings/31-bluetooth-10-connect-press-flow.md) GO recipe; [ch. 30 §30.14.12](../findings/30-two-device-plan.md)).** Makes page function `FUN_01e600b4`'s two quiescence waits TARGET-SPECIFIC instead of GLOBAL: `d1wait1` @`0x01E600DC` (10 B) GLOBAL `call 0x17F26; if (r5==128) loop` → `r0=r4; call 0x01E16824; r5=r0; if (r5!=0) loop`; `d1wait2` @`0x01E6010E` (4 B) → `call` 6-B tail-call thunk cave @`0x01EA77F0` (`r0=r4; goto 0x01E16824`). `FUN_01e16824` returns the conn-record slot iff the TARGET BD_ADDR still holds an inused record — the page waits for the target's OWN record to die (the cmd-5 kill frees it) instead of racing it through the ~15 ms dly window (root cause of the R1-e/R1-e2 field lockups: GLOBAL check reads 0 on a stable link). Pair with `--cmd5-target` (R1-e3); works standalone (deterministic stock mask-kill repair). No exclusivities. All three sites objdump round-trip verified; suites green. Default: off. |
| `--incoming-mode3` | **MULTIPOINT R3 — EXPERIMENTAL / UNTESTED (ch. 30 [§30.14.18-21](../findings/30-two-device-plan.md#301421--r3-built--incoming-mode3-tbh-entry-hook--54-b-cave-suites-green-2-sector-image-2026-11-02)).** Fixes the crippled audio of the INCOMING second device: the name classifier `0x01E7EC28` runs only on the btstack remote-name result, so an incoming HFP join never classifies and the connect-complete mode-switch tbh `0x01E61270` takes the mode-1 NO-OP exit (no SCO bind). Hook `incmode3`: the routing-byte load `r0 = b[r6+212]` (RAM `0xB464`) `50 ee 64 0d` @`0x01E61270` → `call` 54-B cave `incmode3cave` @`0x01EA77F6` (free tail of the 364 B ALLZERO run `0x01EA76DE..0x01EA7849`): byte != 1 → return it (exact stock); byte == 1 AND both conn records (`0x1A5B8`/`0x1A5D4`, inused = `byte@slot+0x12 & 0x20`, read byte-wise — misaligned word loads fault) → write `0xB464 = 3`, return 3 → tbh takes the mode-3 bind `call 0x01E503CA(3)` (P6-proven: BT mic TX + RX in earphones). Uses only r0/r1 (r1 dead). Accepted caveat: a second TID-MIC-class device is also forced to 3 (goal flow = one SPP + one HFP). Does NOT fix the once-per-boot incoming re-join (P7). No exclusivities; combine with the E7 recipe. Objdump round-trip verified; suites green. Default: off. |
| `--incoming-hfp` | **MULTIPOINT R4 — FIELD-FAILED 2026-11-03, §30.14.28 (ch. 30 [§30.14.26-27](../findings/30-two-device-plan.md#301427--r4-built---incoming-hfp-implemented-3-sites-suites-green-image-staged-2026-11-03)).** Gives the INCOMING second device its profiles: the radio only brings up HFP/SCO by dialing the profile toward a device — the outgoing page fn ends with `user_send_cmd_prepare(1, 6, addr)` = START_CONNEC_VIA_ADDR (@`0x01E60114`); an incoming join never posts it (§30.14.23 root cause). Three sites: `inchfp` hook @`0x01E61270` (`50 ee 64 0d` → `call` cave @`0x01EA77F6`, same hook bytes as R3); `inchfpcave` 58 B — byte != 1 → stock; byte == 1 AND both conn records inused → `r2 = [sp+20]` (joining BD_ADDR ptr), `r0=1; r1=6; call 0x01E1792E`, return the byte UNCHANGED (no forced bind, far path `0x01D7C` never entered); `inchfpbail` NOP @`0x01E17A2A` (`80 f8 cb 00` → 4×`00`) — the cmd-1 handler's `is_1t2_connection()` bail, which rejects cmd 1 exactly when 2 links are up. **Mutually exclusive with `--incoming-mode3`** (shared hook + cave window; CLI-enforced; `--show` cross-recognizes both caves). Objdump round-trip verified (`02 25` = `r2 = [sp+20]`, `41 26` = `r1 = 6`); suites green. Combine with the E7 recipe. Default: off. |
| `--incoming-redial` | **MULTIPOINT R5 — EXPERIMENTAL / UNTESTED (ch. 30 [§30.14.29-32](../findings/30-two-device-plan.md#301432--r5-built---incoming-redial-implemented-2-sites-objdump-round-trip--both-suites-green-image-workch30_r5bin-dc4b2704-staged-2026-11-03)).** Turns the INCOMING second device into an OUTGOING dial so its HFP/SCO profiles come up: R4 (FIELD-FAILED §30.14.28) proved cmd 1 replayed for an already-connected ACL no-ops at the same-address page guard `0x01E16824`; R3 (§30.14.23) proved a forced routing byte binds nothing without SCO. Two sites: `inchrdl` hook @`0x01E61270` (`50 ee 64 0d` → `call` cave @`0x01EA7722`, same hook bytes family as R3/R4); `inchrdlcave` 174 B — byte == 1 AND both conn records inused → copy joining BD_ADDR `[sp+20]` **byte-wise** into the stack re-dial mailbox `0x0001A5F1` (ODD cell — word accesses FAULT), then HCI-Disconnect the joiner (find-conn `0x01E17420` → `0x01E07B08(handle, 0x13)`); the btstack dispatcher event-0 epilogue `0x01E2232E`→`0x01E21E46` OR-folds the mailbox and posts cmd 1 = radio-originated dial (E6/P6-proven profile path). Loop guard: mailbox already == joiner → untouched. Teardown sentinel `0xF0` + mailbox match → byte := 3 (mode-3 local enablers). NO cmd-1 bail NOP (at redial time 1 link < conn_num 2). Cave ends exactly at `0x01EA77D0` (presstcave start). **Mutually exclusive** with `--incoming-mode3`/`--incoming-hfp` (same hook) and `--gate-close`/`--r1-conditional-kill`/`--r1-walker-kill`/`--cmd5-target` (cave run) — CLI-enforced; STATIC cross-recognition states everywhere (lesson: `find_app_start` gates on the DEFAULT `build_patches()` — recognition states must never be flag-dynamic). Objdump round-trip verified; suites green. Combine with the E7 recipe. Image `work/ch30_r5.bin` `dc4b2704…` = E7-ref + sectors `0x066000`+`0x0AC000` (158 B); stage `work/ch30_r5.sh` + card `work/ch30_r5c.sh`. Default: off. |
| `--redial-bind` | **MULTIPOINT R6a — EXPERIMENTAL / UNTESTED (ch. 30 §30.14.35).** Requires `--incoming-redial`; modifies its cave by **exactly one byte** (offset +73, `0x41→0x44`): the ARM loop-guard `if (r0==0) goto RET` (r0 = CMP6(mailbox, joiner) — true at OUR redial's connect-complete) is retargeted to the DONE branch, which re-runs CMP6 (same inputs → 0) then stamps the routing byte `b[r6+212] := 3`. Rationale (§30.14.34 static pass): the R5 kick+redial chain is sound and fires, but the stack-originated redial never runs the app classifier, so the byte stays 1 (mode-1 no-op). R3's failure mode cannot apply: the guard fires only on the cmd-1 redial, which brings HFP/SCO up by construction. Idempotent (byte 3 → RET later); mailbox stays armed, `is_1t2` bail prevents a dial storm. Recognition: new STATIC `inchrdlbind` state on the cave site + the overlapping legacy windows (`gatecave`/`r1cave`/`r1bcave`/`cmd5tcave`). Objdump round-trip verified; suites green. Image `work/ch30_r6a.bin` `62214f14…` = E7-ref + sectors `0x066000`+`0x0AC000` (= R5 image + 1 byte @ flash `0xAC76B`); stage `work/ch30_r6a.sh` + card `work/ch30_r6ac.sh`. Default: off. |
| `--redial-current` | **MULTIPOINT R6b — FIELD-FAILED 2026-11-04 (ch. 30 §30.14.37–39).** Requires `--incoming-redial`; mutually exclusive with `--redial-bind` (both retarget the loop-guard branch) and `--d1-target-wait` (its thunk cave lies inside the CUR window). R6a proved stamping byte 3 at the redial connect-complete is a state path, not a bind — the bind queries the **stack current-device record**. R6b retargets the ARM loop-guard branch at cave +72 from RET to a new 90 B window @`0x01EA77D0` (the 174 B R5 cave ends exactly there; guard `70 41`→`10 52` via `encode_branch2`): at OUR redial's connect-complete it (1) zeroes the re-dial mailbox `0x1A5F1..F6`, (2) copies the joiner BD_ADDR `[sp+20]` byte-wise into `0xBF41..46` and sets valid `b[0xBF3A] |= 0x40` (dword @`0xBF39` bit 14 — the record `is_current_device` `0x01E184D6` reads), (3) posts `user_send_cmd_prepare(6 = READ_REMOTE_NAME, 6, [sp+20])` via dispatcher `0x01E1792E` → name result → btstack dispatcher `0x01E19E5E` tbh event 5 → ops `[0xBF48+4]` classifier `0x01E7EC28` → unconditional self-stamp `b[0xB464] := 3`. **FIELD VERDICT (§30.14.39): goal-miss, 5th identical signature (TX TID-PTT mic + RX silence; CUR firing unconfirmed — no redial delay heard) + new regressions: S4 press-FREEZE, S5 both-kicked/TX-dead, S3c no re-join (P7 self-heal dead). The byte/command-level tbh route is DEAD FOR GOOD — the bind needs the full app-originated connect flow. MUST NOT SHIP.** Image `work/ch30_r6b.bin` `7f2af259…` = E7-ref + sectors `0x066000`+`0x0AC000` (237 B); Default: off. |
| `--redial-bind2` | **MULTIPOINT R7 — FIELD-FAILED 2026-11-06 (ch. 30 §30.14.41–43). Must NOT ship.** Requires `--incoming-redial`; mutually exclusive with `--redial-bind`/`--redial-current` (all retarget the loop-guard branch) and `--d1-target-wait` (its thunk lies inside the window). Phase A decoded the bind: the tbh hook lives in the **bt-task main loop** `FUN_01e60e44`, whose event case `0xB` = bind block @`0x01E61292` (`b[0xB4FA]:=120`, 6-byte addr copy `[sp+16]→[sp+12]`, free `[0x102F0+0x280]`, `is_current_device([sp+12])` abort-if-2, `b[0x10E00]&1` abort, state `|=5`, 500 ms timer, post stack cmd `0x1E` = SCO start). R7 reuses the R6b CUR window @`0x01EA77D0` (guard `70 41`→`10 52`) with a new tail: R6b prefix (zero mailbox `0x1A5F1..F6`, joiner→`0xBF41..46`, `b[0xBF3A]|=0x40`) then **stamp `b[r6+212]:=3`, synthesize the payload pointers `[sp+12]=[sp+16]=[sp+20]`, and `goto 0x01E61292` direct** — the stock bind block runs itself synchronously in the bt task. Objdump round-trip pixel-perfect (`a7826: fd ea 34 cd goto 0x61292`); both suites 0 failures (static `inchrdlbind2` state + legacy-window teaching). Image `work/ch30_r7.bin` `575e593d…` = E7-ref + sectors `0x066000`+`0x0AC000` (238 B); stage `work/ch30_r7.sh` + card `work/ch30_r7c.sh`. **FIELD VERDICT §30.14.43: FAIL — 6th identical goal-miss (TX TID-PTT mic + RX silence; bind2 firing unconfirmed); S4 no freeze (R6b's did not reproduce) but S5 both-kick + TX-dead regression persists; S3c P7 self-heal dead. ⇒ IN-IMAGE BIND EMULATION DEAD — the bind needs the app-originated dial flow setting struct `0x102F0` state before connect-complete. NEXT route: SDK rebuild (ch. 28) / ch. 25 deep rewrite / ESP32 combo device.** Default: off. |
| `--only=NAME` | Apply only this internal patch (repeatable; expert / inspection). Names: `duplex`, `ptt` (known-bad), `pttdown`, `pttup`, `pf1down`, `pf1up`, `pf2down`, `pf2up` (legacy scanner literals), `pfbody7`, `pfbody8`, `pfrelease`, `pftable`, `pfhandler`, `pfcave`, `pflabels`, `connum`, `nokick`, `pagescan`, `rolekeep`, `disc13`, `pairkickall`, `pairkickone`, `cleanupkickvar`, `cleanupkickorphan`, `cleanupkickprof`, `l2capteardownui`, `l2capteardownmode`, `sppclose`, `l2capdiscbranch`, `l2capdiscentry`, `cmd5target`, `presstore`, `presstcave`, `cmd5tcave`, `d1wait1`, `d1wait2`, `d1thunk`, `incmode3`, `incmode3cave`. Default set is `duplex` plus the key patches implied by the action options. When `--only` is given, the default `--PTT=BT-PTT` is **not** added unless `--PTT` is also given explicitly. |
| `--sectors=PREFIX` | Also export each changed 4 KiB flash sector as `PREFIX_<addr>.bin`, and print the exact `jl-uboot-tool` `erase` / `write` / `read … verify` commands. **Raw `.bin` / full dump only** — on a `.fw` container offsets ≠ flash addresses, and the tool refuses. |

Option **names** and **action values** are matched case-insensitively (`--ptt=bt-ptt`
works); `BT-PTT` may also be written `BTPTT` / `BT_PTT`, `BT-PTT2` as `BTPTT2` /
`BT_PTT2` / `BT PTT2`, `OD-PTT` as `ODPTT` / `OD_PTT`.

**Running with no options is exactly:**

```
--bluetooth-mode 4 --PTT=BT-PTT --PTT2=PTT2 --OD-PTT=OD-PTT
```

i.e. any Bluetooth headset is treated as a duplex speaker-mic (mode 4), the main PTT key
transmits the headset's Bluetooth mic while one is linked (the radio's own mic otherwise),
and the two PF menu options `PTT2` / `OD PTT` keep their stock behaviour.

### `--PTT2` / `--OD-PTT` combinations (direct-rewrite model)

Each menu option's press body and the release dispatch are rewritten in place to the
requested action, so **all 20 ordered pairs of distinct actions build directly** — the
ten unique combinations in either option order:

| combination | `--PTT2=… --OD-PTT=…` | note |
|---|---|---|
| PTT + PTT2 | `--PTT2=PTT --OD-PTT=PTT2` or reversed | |
| PTT + OD-PTT | `--PTT2=PTT --OD-PTT=OD-PTT` or reversed | |
| PTT + BT-PTT | `--PTT2=PTT --OD-PTT=BT-PTT` or reversed | |
| PTT + BT-PTT2 | `--PTT2=PTT --OD-PTT=BT-PTT2` or reversed | ✅ tested 2026-09-30 (`--PTT2=BT-PTT2 --OD-PTT=PTT`) |
| PTT2 + OD-PTT | `--PTT2=PTT2 --OD-PTT=OD-PTT` | **stock** (default) |
| PTT2 + BT-PTT | `--PTT2=PTT2 --OD-PTT=BT-PTT` or reversed | |
| PTT2 + BT-PTT2 | `--PTT2=PTT2 --OD-PTT=BT-PTT2` or reversed | BT-PTT2 HW-confirmed; this pair untested |
| OD-PTT + BT-PTT | `--PTT2=OD-PTT --OD-PTT=BT-PTT` or reversed | tightest stock combo; OD release also stops TX unconditionally (self-guarded) |
| OD-PTT + BT-PTT2 | `--PTT2=OD-PTT --OD-PTT=BT-PTT2` or reversed | BT-PTT2 HW-confirmed; this pair untested |
| BT-PTT + BT-PTT2 | `--PTT2=BT-PTT --OD-PTT=BT-PTT2` or reversed | both BT mic; A-channel vs B-channel. ✅ labels + function HW-confirmed 2026-10-01 (`--PTT2=BT-PTT2 --OD-PTT=BT-PTT` → "BT2"/"BT PTT") |

**Refused:** same-action pairs (`--PTT2=PTT --OD-PTT=PTT`,
`--PTT2=BT-PTT2 --OD-PTT=BT-PTT2` etc. — one option, one action; the tool prints the full
list of valid pairs) and `--PTT=PTT2` / `--PTT=OD-PTT` / `--PTT=BT-PTT2` (the main PTT key
cannot reach the PF-menu executor).

The obsolete *swap model* (which exchanged the `tbb` dispatch entries instead of rewriting
the bodies) is gone; images carrying it are detected (swapped table at `0x01E75DE2`) and
refused so they cannot be mislabelled — re-flash a stock image first.

The old `--bt-ptt pf1/pf2/odptt` sources are no longer CLI options; the underlying
legacy scanner-literal patches (`pf1down` … `pf2up`) remain available to experts via
`--only` (they take over PTT2 / OD PTT on one physical key before the menu action runs,
which is why they cannot be combined with the `--PTT2=` / `--OD-PTT=` patches — the tool
refuses the mix).

### Examples

```bash
# inspect the current state of every site
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin --show

# default: duplex mode 4 + main PTT = BT mic when linked, else radio mic
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin

# classic combo: PF menu "PTT" (radio mic) + "BT PTT" (BT mic)
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin --PTT2=PTT --OD-PTT=BT-PTT

# keep OD PTT, only replace PTT2 with "PTT" — or the other way round
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin --PTT2=PTT
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin --OD-PTT=BT-PTT

# any pair of distinct actions, in either order — e.g. PTT2 slot runs OD duplex,
# OD slot runs the BT mic (no "swap" concept exists anymore, it just builds)
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin --PTT2=OD-PTT --OD-PTT=BT-PTT

# BT mic on the SECOND channel: PTT2 button transmits the headset mic over VFO B
# (hardware-confirmed 2026-09-30)
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin --PTT2=BT-PTT2

# both BT-mic actions at once: OD slot = BT mic on VFO A, PTT2 slot = BT mic on VFO B
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin --PTT2=BT-PTT2 --OD-PTT=BT-PTT

# main PTT stays stock (BT duplex still on)
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin --PTT=PTT

# another routing mode (any of --bluetooth-mode / --bt / -b)
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin --bt 2

# EXPERIMENTAL (UNTESTED): ask the BT stack for two concurrent connections —
# the user_ctrl_conn_num gate (§9B.10.2); combine with the normal actions
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin \
    --PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2

# EXPERIMENTAL (UNTESTED): multipoint Option A (ch. 26 §26.7) — conn-num=2
# PLUS disabling the app's disconnect kick (the actual evictor)
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin \
    --PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2 --no-kick

# EXPERIMENTAL (UNTESTED): multipoint Option A2 (ch. 26 §26.9) — Option A PLUS
# keeping page scan enabled while connected, so a second device can connect TO
# the radio (kick-NOP stops the eviction; page scan was the next gate, btmon:
# "Page Timeout" while connected)
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin \
    --PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2 --no-kick --force-page-scan

# EXPERIMENTAL (UNTESTED): multipoint experiment E4 (ch. 27 §27.8) — Option A2
# PLUS accepting incoming ACL links with keep-role 0xAA instead of the stock
# become-master role 1 (the controller kills the second link ~644 ms after the
# page while a headset holds HFP; E4 tests whether that is a role conflict)
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin \
    --PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2 --no-kick \
    --force-page-scan --force-role-keep

# HW-CONFIRMED 2026-10-08 (E6, ch. 27 §27.11): the full E4 recipe PLUS NOP-ing
# the app's reason-0x13 disconnect executor at 0x01E178CE, which E3 proved is
# the SECOND eviction path (a radio-initiated headset join gracefully killed
# the incumbent PC SPP link despite --no-kick). Result: PC SPP survived the
# headset join; SPP PTT worked with both devices up (see §27.11 for the
# malformed-AT-notification side effect). Diff vs the flashed E4 image is 4
# bytes in ONE sector: flash 0x01C000.
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin work/e6_twodev.bin \
    --PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2 --no-kick \
    --force-page-scan --force-role-keep --no-disconnect-13 --sectors=work/e6

# EXPERIMENTAL (field-FAILED 2026-10-09 for the accessory-incumbent case,
# ch. 27 §27.12/§27.13): multipoint experiment E7 — the full
# E6 recipe PLUS NOP-ing the app's reason-0x16 pairing kick (disconnect-ALL
# loop at 0x01E21DE4 + single disconnect at 0x01E21EC4, both via thunk
# 0x01E19492), the THIRD disconnect executor: E6 field report showed entering
# pairing mode / pressing Connect on a new device still kicked the incumbent.
# E7 field test: with a PC incumbent the flow is clean, but a TID-PTT
# accessory incumbent is STILL kicked — a class-dependent executor remains
# unlocated (0x026000 readback pending).
# Diff vs the E6 image is 8 bytes in ONE sector: flash 0x026000 (pairings
# survive). A third ACL stays impossible — the pools are 2-slot.
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin work/e7_twodev.bin \
    --PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2 --no-kick \
    --force-page-scan --force-role-keep --no-disconnect-13 --no-pairing-kick \
    --sectors=work/e7

# EXPERIMENTAL (UNTESTED): multipoint experiment E8 (ch. 27 §27.14) — the full
# E7 recipe PLUS NOP-ing the three remaining 0x13-capable cleanup disconnect
# executors (0x01E19AD0 variable-reason event handler, 0x01E19B14 orphan-ACL
# cleanup, 0x01E20AB2 profile-record cleanup). V2b proved the accessory-involved
# kick survives E7 through one of these. Diff vs E7 = 12 bytes in TWO sectors:
# flash 0x01E000 + 0x025000 (pairings survive).
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin work/e8_twodev.bin \
    --PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2 --no-kick \
    --force-page-scan --force-role-keep --no-disconnect-13 --no-pairing-kick \
    --no-cleanup-kick --sectors=work/e8

# EXPERIMENTAL (UNTESTED): multipoint experiment E9 (ch. 27 §27.15) — the full
# E8 recipe PLUS NOP-ing the two user_send_cmd_prepare(0x4a) posts that run
# l2cap_disconnect_all_channel() (0x01E61E22 Paired->Connect UI, 0x01E60188
# routing-mode setter). E8 proved the HCI-level kicks are dead and the surviving
# eviction is this L2CAP channel-close. Diff vs E8 = 8 bytes in TWO sectors:
# flash 0x065000 + 0x066000 (pairings survive).
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin work/e9_twodev.bin \
    --PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2 --no-kick \
    --force-page-scan --force-role-keep --no-disconnect-13 --no-pairing-kick \
    --no-cleanup-kick --no-l2cap-teardown --sectors=work/e9

# EXPERIMENTAL (UNTESTED): multipoint experiment E10 (ch. 27 §27.16) — the full
# E9 recipe PLUS no-op-ing spp_channel_disconnect() just after its entry push
# rets (0x01E173EE: r0=0; pc=[sp++] -> return 0). E9 proved the 0x4a posters were only co-actors: the real
# closer is this function, called by the spp_connect single-SPP-session
# chokepoint (0x01E1751E) and the 0xB DISCONN_SDP_MASTER path whenever an SPP
# device becomes the connect target. Diff vs E9 = 4 bytes in ONE sector:
# flash 0x01C000 (pairings survive).
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin work/e10_twodev.bin \
    --PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2 --no-kick \
    --force-page-scan --force-role-keep --no-disconnect-13 --no-pairing-kick \
    --no-cleanup-kick --no-l2cap-teardown --no-spp-close --sectors=work/e10

# EXPERIMENTAL (UNTESTED): multipoint experiment E11 (ch. 27 §27.17) — the full
# E10 recipe PLUS the L2CAP-level kill: NOP the je r11,#0x4a dispatch branch
# (0x01E17974) and entry-no-op l2cap_disconnect() (0x01E173D0: r0=[sp+12]; rts
# early return - r0 garbage, callers ignore; ch. 34 correction).
# E10 proved the all-channel walk bypasses spp_channel_disconnect: with E10
# flashed the radio still sent TWO L2CAP Disconnection Requests (CIDs 64+65).
# Diff vs E10 = 8 bytes in ONE sector: flash 0x01C000 (pairings survive).
python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin work/e11_twodev.bin \
    --PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2 --no-kick \
    --force-page-scan --force-role-keep --no-disconnect-13 --no-pairing-kick \
    --no-cleanup-kick --no-l2cap-teardown --no-spp-close --no-l2cap-disconnect \
    --sectors=work/e11

# minimal in-place flashing: export just the changed 4 KiB sectors + flash commands
python tools/patch_h3plus_firmware_bluetooth.py BIN/TD-H3-PlusV1.0.50.bin --sectors=work/sect
```

The default build (duplex + main PTT) changes **3 bytes in 2 sectors** (`0x057000`,
`0x083000`). Each key action adds its own sectors. Per combo (on `Dumps/dump_internal.bin`,
with the default `--PTT=BT-PTT` included): `--PTT2=PTT --OD-PTT=BT-PTT` 72 B,
`--PTT2=PTT` alone 23 B, `--OD-PTT=BT-PTT` alone 52 B, the tightest
`--PTT2=OD-PTT --OD-PTT=BT-PTT` 86 B. With BT-PTT2 (adds the trampoline + code cave):
`--PTT2=BT-PTT2` alone 117 B, `--OD-PTT=BT-PTT2` alone 123 B,
`--PTT2=PTT --OD-PTT=BT-PTT2` 146 B, `--PTT2=BT-PTT --OD-PTT=BT-PTT2` 156 B.
`--sectors` lists exactly the sectors that differ.

⚠️ Always keep the original `.fw`. Flashing is at your own risk; keep `Dumps/dump_internal.bin`
as brick-insurance.

---

### `--led-probe` (ch. 36 LED debug probe)

v3: paints the LED state bytes RAM `0xB301..0xB307` all-ON (`0xFF`) and calls the
vendor renderer `0x01EB70CE` itself at EVERY key-0x2A TX start (PTT / PTT2 / BT-PTT),
then resumes the stock TX start at `0x01E794E8` unchanged. Root cause of v1/v2
invisibility (§36.8): the LED bit-bang library is a **RAM-relocated blob** (app entry
copies `0xCAF8` B from flash `0x01EB6140` to RAM `0x0`; live primitives CS `0x180`,
lock `0xDAA`, shift `0xDCC`, init `0xE6C`, runner `0xF8E`) and the renderer recomposes
the whole panel from the state bytes (payload + SFR `0x1E0000 |= 0x10` latch), so raw
frames sent outside the renderer lose the render race. Implementation: 44 B fire
routine @`0x01EA7722` (ends `0x01EA774E`) + 4 B redirect of the BT-PTT2 cave handler
tail @`0x01EA76FE`; task context (key-scan standby handler, HW-confirmed safe per
ch. 23). Requires a BT-PTT2 action (`--PTT2=BT-PTT2` or `--OD-PTT=BT-PTT2`); mutually
exclusive with `--incoming-redial/--incoming-mode3/--incoming-hfp/--cmd5-target/
--gate-close/--r1-kill/--r1-walker-kill/--d1-target-wait` (cave-window overlap). Use
as an on-hardware marker for statically-predicted paths.
Full LED hardware model + evidence: [findings/36](../findings/36-led-debug-probe.md).
Status: v1 (`00a36286…`) and v2 (`efa32090…`) both field-ran 2026-11-12 — **no visible
effect, stock behavior** (§36.6/§36.7); v3 image `work/ch36c_ledprobe.bin` sha
`387a4cf3…` (44 B, sector `0xAC000`, uboot equal) oracle-verified, both suites green,
jl_sim PASS (state bytes FF + runner call + GPIO writes). **v3 field-ran 2026-11-13
— STILL stock (3rd identical result, no crash) ⇒ verdict IMPRACTICAL, probe
DROPPED (§36.10); the option stays in the tool marked dropped — no v4.**

### `--bind-c` (ch. 37 compiled-C bind routine, v4)

The first deliverable of the compiled-C splice route: a **hand-authored C routine**
(work/ch37/bind4_c.c) compiled with open clang
(`-target pi32v2 -mcpu=r3 -Oz -mllvm -pi32v2-large-program -nostdlib`) and linked at
a fixed cave VA with ld.lld (zero relocations), spliced in via this tool. v4 design
(SS37.16, supersedes the v3 wrapper-dial that FIELD-FAILED SS37.14 and the v1
press-replay that FIELD-FAILED SS37.7):
- **DIAL stamp**: 4 B hook at the dial wrapper `0x01E600B4` entry (`750441e0`→
  `c2eab93b`) → 26 B tramp in the cave copies every radio-dialed BD_ADDR to RAM
  `0x1C000..05` and resumes at `0x01E600BA` — the instruction boundary after the 6 B prologue the stamp replays (v3 resumed at `0x01E600B8`, mid-instruction: field-FATAL, §37.12). All 3 dial callers are covered.
- **Body** (252 B @`0x01EA772A` behind the 8 B thunk `r0=[sp+20]`, tbh hook
  `0x01E61270: 50ee640d`→`82ea5732`): engages only when routing byte `b[0xB464]==1`
  && idle && both conn records live (`0x1A5B8`/`0x1A5D4`: `b[+0x12]&0x20` +
  `u16[+6]!=0`) && DIAL matches EXACTLY one record ⇒ target = the OTHER record (the
  last-dialed device can NEVER be kicked — v1 self-kick fixed structurally). Saves
  target to `PRIM 0x1C008`, STATE:=1, arms TMRADD `0x01E249CE(0, tick, 500 ms)` and
  RETURNS (nothing blocking in connect-complete context).
- **tick**: `FIND 0x01E17420(0, PRIM)`; handle live → `KDISC 0x01E07B08(h, 0x13)`,
  TICKS++ (≥10 give up), re-arm; gone → `b[0x10E00] := (b&~0x3F)|0x40` DIRECT (no
  setter(1)) + **v4: post `USP(1, 6, PRIM)` DIRECTLY @`0x01E1792E`** — the wrapper's
  own inner dial post; the wrapper CALL was dropped because its preamble posts
  `0x4A` `l2cap_disconnect_all_channel` whenever any handle is live = the incumbent-SPP
  killer (SS37.16), and the cmd-1 dispatcher `is_1t2_connection` bail is NOP'd
  @`0x01E17A2A` (site `inchfpbail`, else cmd 1 is silently dropped in our conn-num=2
  build) = the press-proven app-originated dial (`0x3e` sink rewrites `_DAT_00010372`, classifier
  stamps byte 3, HFP+SCO ride the dial); STATE:=3 sticky.
- **Re-arm**: routing byte `0xF0` (teardown) → CTRL:=0 — every later join is fixed
  again (self-heal; v1's one-shot-per-boot limitation gone).
Statics RAM `0x1C000..0x1C013`. Cave 290 B @`0x01EA7722..0x01EA7844` (thunk 8 +
body 256 + stamp 26 @`0x01EA782A`); mutually exclusive with `--incoming-*/--redial-*/
--cmd5-target/--gate-close/--r1-kill/--r1-walker-kill/--d1-target-wait/--led-probe`
(shared hook and/or cave run). Evidence: upstream-oracle byte-verified (stamp built
with the real `pi32v2isa` assembler), jl_sim 12 scenarios PASS on the BUILT image (engage ×2 mirror/
dormant variants/sticky/kick args/re-arm/give-up/gone-post/teardown/stamp end-to-end), both suites 0 failures.
Full design + build pipeline: [findings/37](../findings/37-compiled-c-splice-route.md).
Status: v1 image `work/ch37_bindc.bin` `3753c796…` FIELD-FAILED 2026-11-14 (§37.7,
must not ship); v3 image `work/ch37c_bindc.bin` sha `2b488a23…` (E7 recipe +
`--bind-c`, 266 B, sectors `0x065000`+`0x066000`+`0x0AC000` only, uboot equal);
stage `work/ch37c_bindc.sh` + card `work/ch37c_bindcc.sh`; v3 FIELD-FAILED SS37.12
(mid-instruction resume); **v3b** image `work/ch37d_bindc.bin` `73b6747b…` (1-byte fix,
stage `work/ch37d_bindc.sh` + card `work/ch37d_bindcc.sh`) FIELD-RAN SS37.14: connectivity
FIXED (all connect paths, zero freezes) but 9th goal-miss (no live SCO on the redial) +
SPP dies post-engage; DECISION POINT SS37.15 (user chose v4). **v4 BUILT SS37.16** (root causes statically proven: wrapper `0x4A` preamble = SPP killer; `is_1t2` dispatcher bail dropped cmd 1 — v3b never re-dialed): image `work/ch37e_bindc.bin` sha `b91b3535…` (274 B, sectors `0x01C000`+`0x065000`+`0x066000`+`0x0AC000`, uboot equal), oracle 0 unknowns, jl_sim 12/12 PASS, suites green; stage `work/ch37e_bindc.sh` + card `work/ch37e_bindcc.sh` — **v4 FIELD-FAILED SS37.17: goal-miss #10 + first crash of the series + SPP keying dead all card => IN-IMAGE BIND ROUTE CLOSED (no v5); next = free reverse-order test on S1 SS37.18.**

### `--jabra-keep` (ch. 39 B3.4 jabra-first two-device keep, UNTESTED)

**What:** the FIRST radio-hardware experiment with a NEW firmware using the
**unmodified** TID-PTT button. Keeps the native Jabra-first audio bind untouched
and adds one thing: after the Jabra connects, the radio *dials the button
itself* (radio-originated second link — the E6-proven direction), then
**restores the app current-device handle** so audio stays on the Jabra while the
button's SPP ch 2 session keys the radio (SPP RX `FUN_01e5b2f4` has no
current-device gate; the single-SPP cell `0x1A740` is free because the Jabra is
HFP ch 6). This is NOT a bind attempt — every dead lever in ch. 39 §39.3 tried
to *force* a bind; this one *preserves* the native bind and only repairs a
handle around our own dial.

**Sites (current = JK-15, §39.48; classifier hook unchanged since JK-3, §39.19;
★ NEW 6th site = the boot-dial redirect hook `0x01E19EEC`; the state-machine prose
below this site list describes the JK-10..13 machine and is HISTORY — the current
cave body is JK-15, see Current build below):**
classifier-store hook `0x01E7EC98` (`52 ee 54 1d` = `b[r5+0xD4] = r1` → `call 0x01EA7722` =
`81 ea 43 45`) + tbh connect-complete hook `0x01E61270` (`50 ee 64 0d` = `r0 = b[r6+212]` →
`call 0x01EA7780` = `82 ea 86 32`, resume `0x01E61274`) + **JK-11 bail hook** `0x01E17A2A` (`80 f8 cb 00` = `if (r0 != 0) goto 0x01E17BC4` → `c4 ea b7 8d` = `goto32 0x01EA959C`) + 28 B stub `0x01EA959C` (cross-version ALLZERO window len 53, 0 inbound pointers; `work/ch39/jk11_stub.S` + patched goto32 slots) + **JK-15 boot-dial redirect hook** `0x01E19EEC` (`02 e1 09 e0` = `r2 = r14 + 0x9` →
`c4 ea 36 6c` = `goto32 0x01EA775C`, resume `0x01E19EF0` `40 21` untouched)
+ 242 B cave `0x01EA7722..0x01EA7814`
(14 B preamble `7904 0516 1016 80ea0200 5016 5904` = push `{rets,r9-r4}` + `r5 = r0` +
`r0 = r1` + call body + `r0 = r5` + pop; ★ MODE IS IN r1 at the classifier site and the BODY
MUST carry its own prologue — a missing body prologue decodes clean in objdump yet fails every
sim case, lesson §39.37 — + 228 B **hand-assembled** body @`0x01EA7730`, source
`work/ch39/jk15_a.S` via the pi32v2-isa oracle assembler, zero relocations; TRIPLE ENTRY:
`jkc` @`0x01EA7730` classifier tail, `jkr` @`0x01EA775C` boot-dial redirect stub,
`jkb` @`0x01EA7780` tbh arm entry). State machine (RAM statics: state u32 `0x1C010` magic
`0x4A4B…`, low byte 1 = ST_DIAL (byte 1 unused in JK-10 — ONE-SHOT, no retry countdown),
3 = ST_BIND (landed, audio bind deferred to the tick), 2 = ST_DONE; `0x1C014` unused, BTN addr
scratch `0x1C018`/`0x1C01C`, saved joiner BD_ADDR `0x1C020`/`0x1C024` + handle `0x1C026`):
`jkb` (tbh — fires on EVERY connect-complete incl. incoming auto-joins): `state==0` (one-shot
per boot) && `exactly-one-conn-record-inuse` (slots `0x1A5B8`/`0x1A5D4`, inused bit `0x20` of
byte `+0x12` — XOR of flag bytes `0x1A5CA`/`0x1A5E6`, ch. 27 §27.1) && sole record != BTN
`6F:E5:E7:FB:12:4F` (button-first = no-arm reverse guard) → capture the record's
BD_ADDR+handle → `0x1C020..26`, write the BTN constant → `0x1C018`, state := `0x4A4B0001
ST_DIAL`, post `USP(1,6,&BTN)` **DIRECT** @`0x01E1792E` ONCE (the JK-4/5 field-proven landing
form; the 500 ms flood is DELETED — D4-2 churned the button LED but the ACL never completed,
§39.36; NEVER the dial wrapper `0x01E600B4` — its `0x4A` preamble kills the incumbent SPP,
§37.16); returns the routing byte UNCHANGED (`r6 = 0x0000B390; r0 = b[r6+212]` before the pop
— no r6-liveness risk across the call). `jkc` (classifier): writes `*b = mode` FIRST
(replicates the stock store for every mode — passthrough-identical when not engaging);
`mode != 1` → return (mode-3 radio-dialed connects = stock bind, no arm — §39.36);
`mode==1 && ST_DIAL` → SPP-open `FUN_01e1782C(0x1C018,0,0x1101)` (the §39.20 keying fix) →
restore `_DAT_00010372` + rewrite the app record addr `0x102F1..6` from `0x1C020..25` (the 0x3e
sink `FUN_01e5af40` rewrote the WHOLE record — §39.22 consistency fix) → byte0 := 3 `ST_BIND`
— the case-7 enabler pair `FUN_01e50398(1)` + `FUN_01e503ca(1)` is NOT called in this
dispatcher context (the JK-7 freeze root-cause suspect, §39.30) — and posts TMRADD(0, `jkt`,
500 ms) @`0x01E249CE` ONCE; the top-level `jkt` tick runs MIC+SPK then `ST_DONE` (the JK-8
deferred bind, §39.31, kept in JK-10) → **TERMINAL** — one bind per boot, no `0xF0` re-arm.
**Known gap:** no teardown repair (echo after Jabra power-off is stock-unpatched; card S7
observes). Button-first = stock passthrough (tbh reverse guard). **No NOPs anywhere**; the
JK-11 bail stub is a redirect, not a NOP: §39.39 ROOT-CAUSED the JK-10 zero-churn to the
`is_1t2_connection` bail @`0x01E17A2A` SILENTLY DROPPING every cmd-1 dial while a link is up
(§37.16 decode `(h[0x1A682]&7)==conn_num` = TRUE with the Jabra ACL up — the §39.14 "FALSE
with one link" reading was wrong; v3b never re-dialed, v4's GLOBAL NOP fired but crashed
§37.17). The stub forwards to the stock post path `0x01E17A2E` ONLY when `r0 == 0` (is_1t2
false anyway) or state `0x1C010 == 0x4A4B0001 ST_DIAL` (our one-shot window); otherwise the
stock drop `0x01E17BC4` is preserved byte-for-byte ⇒ the v4 crash class is structurally
excluded. r0 preserved; only r1/r2 clobbered (dead after the stock `call is_1t2`). Stub sim
`work/ch39/jk11_stub_sim.sh` 6/6.

**Exclusivity:** shares the `0x01EA7722` cave run AND the tbh hook site
`0x01E61270` (JK-11 patches both) AND the bail site `0x01E17A2A` (shared with the R4/ch. 37
v4 `inchfpbail` global NOP — mutually exclusive) — mutually exclusive with
`--incoming-mode3`/`--incoming-hfp`/`--incoming-redial`/`--redial-*`,
`--bind-c`, `--led-probe`, `--cmd5-target`/`--cmd5-handle`, `--gate-close`,
`--r1-*`, `--d1-target-wait`. Intended base = S1 (`--bt 4 --PTT=BT-PTT
--PTT2=BT-PTT2 --OD-PTT=PTT` + E7 kick-NOPs + `--conn-num=2`).

**Current build (2026-12-01):** **JK-19 CREATE-TIMER** (§39.61/62) — image `work/ch39_jk19.bin` `949a8e572f9012d4d09e06f157579c4188f23bb1526c6048005bb31de69ce33b` = S1 + `--jabra-keep` (275 B over TWO sectors `0x083000`+`0x0AC000`, `0x066000` released, uboot equal): same classifier arm engine (`81ea4345` @`0x01E7EC98`, mode-3 guards, mode-1 SPP-open+clear) with the timer FIXED at root cause — §39.60/61 decode: TMRADD `0x01E249CE` NEVER binds cb (restart-or-post only; explains every dead tick JK-13/17/18, context-independent); JK-19 calls CREATE `0x01E248EC(0, jkt, 3000, 1)` DIRECT (`c5ffec48e201`+`c500`) + re-posts per tick (one-shot, vendor precedent). Cave 292 B (jkt=`0x01EA77D4`, clmbx=`0x01EA7828`, counter `[r4+24]`); tbh STOCK; no record restore. ONE new hardware variable: does a created entry fire its cb (blob servicing opaque). Suites 0/0, `--show` clean ×5 (jk18legacy teach), jl_sim 16/16 (`work/ch39/jk19_sim.sh`); stage `work/ch39_jk19.sh` + card `work/ch39_jk19c.sh`; **FIELD-FAILED §39.63 2026-12-11 (GOAL FAIL #16)**: P1b n + P1b2 ZERO LED churn ⇒ the CREATE-created timer entry never fired — 4th dead timer mechanism ⇒ TIMER-WAKE ABANDONED; P1c n field-SAFE; E5 0/4; P4 y ambiguous (arm-vs-page-timeout). JK-19 must not ship (hijack hazard); radio holds it; daily = S1. NEXT = console-integrated experiment redesign (ch.45 console + ch.43.9 logging baked in, BT-PTT2 dropped +68 B, display-buffer-top reuse approved — ch.46).

**Harness build (2026-12-12):** **ch.47 CONSOLE-INTEGRATED HARNESS (Variant A)** — image `work/ch47_harness.bin` `c23497bade8863a89f85639e357076b26f7bd14997466c1d1e8a554f9ed1dc14` = clean stock v1.0.50 (`BIN/TD-H3-PlusV1.0.50.bin`) + `--bt 4 --PTT=BT-PTT --serial-console --btlog` (258 B over 6 sectors `057000/061000/066000/076000/083000/0AC000`, uboot equal). NOT S1-based: BT-PTT2 dropped (user decision), TBH-only ring logger + ch.45 v4 console. Stage `work/ch47_harness.sh` (union-write) + card `work/ch47_harnessc.sh`; UNTESTED field → findings/47 §47.9. ★ Pre-existing gap documented there: `--show` fails on ANY current `--jabra-keep` image (6 cave-window siblings lack window-aware current-payload states); fix deferred, harness unaffected.

**Prior build (2026-12-01):** **JK-18 CLASSIFIER-WAKE FIELD-FAILED §39.59** (§39.57/58) — image `work/ch39_jk18.bin` `c38b02e8af412977ba5733195f9dfe6cb09aba44526c0197ce72080d5f999fb3` = S1 + `--jabra-keep` (276 B over TWO sectors `0x083000`+`0x0AC000`, uboot equal): classifier hook `81ea4345` @`0x01E7EC98` (btstack task = where TMRADD fires; JK-7 field fact, §39.56 tbh-arm silence root cause) + 294 B cave @`0x01EA7722` (jkc/jcb/jkt/clmbx): mode==3 arm (mailbox+`0x1C018` := BTN + ST_ARMED + 3 s tick cap 20) / mode==1 && armed = landing → **SPP-open `0x01E1782C(0x1C018,0,0x1101)`** (JK-4-proven keying fix) + clear (hijack CLOSED, VM-last clean); **tbh `0x01E61270` back to STOCK** (zero connect-flow surface). §39.57 statics: classifier store-site r0-liveness + JK_PRE mechanics + TMRADD task-context bound + SPP-open full decode + oracle `-c 1` spacing bug (old oracle checks vacuous — objdump ones real; both bodies now correctly 0 unknowns). Suites 0/0, `--show` clean JK-17/JK-16/JK-15/S1 (jk17legacy teach; jkhook `new`-conditional BUGFIX), jl_sim 16/16 (`work/ch39/jk18_sim.sh`); stage `work/ch39_jk18.sh` + card `work/ch39_jk18c.sh`; **UNTESTED** → §39.59 (P1b classifier-timer wake decisive, P2b SPP-open keying, P4 hijack-gone).
**Prior build (2026-12-01):** **JK-17 FIELD-RAN §39.56** (§39.54/55) — image `work/ch39_jk17.bin` `0aaf1300edd282f30a12da1a1b6b8eeabad59ee1e8abb822b481d288eb807a72` = S1 + `--jabra-keep` (279 B over TWO sectors `0x066000`+`0x0AC000`, uboot equal): 296 B cave @`0x01EA7722` (HARD window end `0x01EA7849`) behind tbh hook `82ea5732` — JK-16 mailbox arm UNCHANGED + 3 s TMRADD tick (cap 20) posting `USP(1,6,mailbox)` as wake generator + CLEAR-ON-SUCCESS (both records inuse → zero mailbox + ST_DONE → hijack closed). §39.54 decode: USP DEFER-vs-PROCESS-NOW flag `b[0x1C0A6]` — process-now = caller-context churn never lands (explains the whole 0/15 series), deferred event-1 consumer = the only landing path. Suites 0/0, `--show` clean JK-15/JK-16/S1 (jk16legacy teach), jl_sim 14/14 (`work/ch39/jk17_sim.sh`); stage `work/ch39_jk17.sh` + card `work/ch39_jk17c.sh`; **UNTESTED** → §39.56 (P1b churn-wake decisive, P2b SPP session, P4 hijack-gone). FIELD VERDICT §39.56: GOAL FAIL #14 (tick never fired from tbh ctx) but ★ first-ever goal-audio state (TX Jabra mic + RX Jabra earphones both up) — engine proven.
**Prior state (2026-12-01):** **JK-16 FIELD-FAILED §39.53** (goal miss #13: event-0 spontaneous recurrence DEAD 0/10 — dispatcher needs a wake; ★ GOLD: armed mailbox `0x1A5F1` + dispatcher wake LANDS the button WITH the Jabra link up = first with-link-up dial success; hijack hazard: armed mailbox never clears → every menu-Connect dials BTN + VM-last poisoning; must not ship daily; radio holds `eedbe862…`; NEXT = user picks (a) **JK-17** timer-wake + clear-on-success [RECOMMENDED] / (b) stop at S1 → §39.54.)
**Prior build (2026-12-01, FIELD-FAILED §39.53):** **JK-16 ARM-MAILBOX** (§39.51/52) — image `work/ch39_jk16.bin` `eedbe862d4f9e107b2ed654602411b524f4afe1d7811f1d2b555bd3131f644af` = S1 + `--jabra-keep` REWIRED (119 B over TWO sectors `0x066000`+`0x0AC000`, uboot equal): 122 B arm-mailbox body @`0x01EA7722` (window kept 242 B zero-padded) behind the tbh hook `82ea5732` @`0x01E61270` ONLY (classifier/bail/redirect/stub hooks retired to stock, states kept for recognition + generic teach loop for the 16 sibling window sites); guards state==0 + exactly-one-inuse XOR + sole!=BTN; writes BTN byte-wise into the vendor re-dial mailbox `0x1A5F1` + ST_ARMED `0x4A4B0001`; the VENDOR event-0 engine `0x01E21BC4` (epilogue `0x01E2232E` fold → `USP(1,6,mailbox)` → consumer `0x01E21E54` → dial starter `0x01E2193A`) dials the button — the cave NEVER calls USP; §39.39 bail decode corrected (§39.51: `0x01E17A2A` = SCO 0x1E branch); suites 0/0, --show clean JK-15+S1, jl_sim 7/7 (`work/ch39/jk16_sim.sh`; BTN compare = dword `0xFBE7E56F` + halfword `0x4F12`); stage `work/ch39_jk16.sh` + card `work/ch39_jk16c.sh`; **UNTESTED** → §39.53 (P1b event-0 recurrence = THE decisive test, P2b SPP session).
**Prior state (2026-11-30):** no current build — **JK-15 FIELD-FAILED §39.50** (goal miss #12, boot-dial race: Jabra incoming page usually wins first; button-win 1/4 and its mirror-dial never landed — raw USP with a link up never lands in EITHER direction; hijack steals the reliable stock Jabra reconnect). Radio holds JK-15 `abb18236…` (not daily-driver grade; S1 installer `sudo bash work/ch32_bt_e7.sh`). NEXT = user picks (a) **JK-16** bind-stays-on-Jabra + button-second via R5 mailbox `0x1A5F1` + dispatcher epilogue (the ONLY with-link-up dial form ever landed; static pass for the fold trigger first) [RECOMMENDED] / (b) race tweak (pointless) / (c) stop at S1 → §39.51.
**Prior build (2026-11-29, FIELD-FAILED §39.50):** **JK-15 BOOT-DIAL REDIRECT** (§39.48/49) — image
`work/ch39_jk15.bin` `abb18236aba126c16ef18575a603bc89bda081499738f12c0d4638c4e5cd24b3` =
S1 + `--jabra-keep` (262 B over SIX sectors `0x01C000`+`0x01E000` (NEW)+`0x066000`+`0x083000`+
`0x0AC000`+`0x0AE000`, uboot equal); stage `work/ch39_jk15.sh` + card `work/ch39_jk15c.sh`.
Design B-v2 (user picked option (b) after the §39.47 gate killed dial-while-connected):
hijack the STOCK boot reconnect dial — which LANDS reliably (user hardware repro) — ONCE per
boot. `jkr` @`0x01EA775C` (hook `0x01E19EEC` `02 e1 09 e0`→`c4 ea 36 6c`, resume `0x01E19EF0`):
state==0 → ST_WAIT_BTN `0x4A4B0005` + r2 := BTN buffer `0x1C018` (the stock dial insn then pages
the BUTTON instead; reconnect record `0x1A4C9` keeps the Jabra addr UNTOUCHED); any other state
→ replay the insn + goto resume (stock reconnect fully intact). `jkb` @`0x01EA7780` (tbh hook
`82 ea 86 32`): ST_WAIT_BTN + exactly-one-conn-record XOR gate + sole record == BTN (button
landed) → GUARD stock record == BTN? (VM-last WAS the button → ST_DONE, button-only limitation,
never dial a connected device) else ST_DIAL + SINGLE-SHOT `USP(1,6,0x1A4C9)` = dial the stored
Jabra — the E6 §27.11-proven outgoing-second form; the bail stub passes it while ST_DIAL. `jkc`
@`0x01EA7730`: store-first + ST_DIAL && mode==3 (Jabra name result = NATIVE audio bind starting)
→ ST_DONE (releases the bail bypass). NO retry timer (jkt dropped for cave budget — E6 landed
first try; residual: Jabra never lands → bypass open until reboot = the JK-11-proven-safe class).
Body 228 B / cave 242 B; oracle 0 `???`, jl_sim 18/18 (`work/ch39/jk15_sim.sh`), both suites 0/0.
LESSON (sim-caught): `b[rN+disp>127]` byte loads execute WRONG-ADDRESS reads despite correct
rendering — use an explicit base register. **FIELD-RAN 2026-11-30 (§39.50): GOAL FAIL #12** — race model: Jabra incoming page wins ~3/4 (button page then never completes); button-win 1/4 lands the button but the mirror-dial never lands (0/1); bind pins to the race winner either way → route dead at root; voice-prompt cut-off at landing = bind engages (positive).
**Prior build (2026-11-29):** **JK-13 BOUNDED-RETRY** (§39.45/46) — image `work/ch39_jk13.bin`
`d2b20cc636ef08d5541aba58babd625c6655d5379abbb69a5c1bd965bd1c9c46` = S1 + `--jabra-keep` (308 B
over five sectors `0x01C000`+`0x066000`+`0x083000`+`0x0AC000`+`0x0AE000`, uboot equal); stage
`work/ch39_jk13.sh` + card `work/ch39_jk13c.sh`. §39.45 hardware: JK-12 tail-free ran 5 cold
boots, ALL churn ZERO landings ZERO freezes ⇒ the LAND RATE (not the tail) is the immediate
wall, and the lone JK-11 landing may have been the stock boot-reconnect dial (attribution
confound). JK-13 = bounded retry + landing detection, tail STILL disabled: `jkb` @`0x01EA77B0`
(tbh hook `82ea9e32`) arm + first dial + `TMRADD(0, jkt, 1000)`; `jkt` retries `USP(1,6,BTN)`
6x @1000 ms (counter `0x1C028`; give-up ST_DONE releases the bail bypass); `jkc` store-first +
ST_DIAL→ST_LANDED `0x4A4B0004` detector. Body 280 B / cave 294 B (`0x01EA7722..0x01EA7848`);
oracle 0 `???`, jl_sim 20/20, both suites 0/0. E2 decisive gate: landing + STABLE 60 s = our
tail caused the JK-11 freeze -> JK-14 defer-to-tick; landing + FREEZE = stock dual-connect
wall; 10 boots no land = dial-while-connected route dead. **FIELD-RAN 2026-11-29 (§39.47): 0/10 boots landed, zero freezes — §39.46 gate HIT, dial-while-connected route DEAD. User repro: the stock boot-reconnect dials the button (VM last-device) and LANDS reliably; static recon found the SDK knob `__set_auto_conn_device_num` (`_stack_config` `0xBF39`, blob `0x01EC2064`+21 = `0x11`, bit layout unpinned) = the JK-15 boot-window two-dial door; options (a) JK-14 patience retry 12x/60 s first +5 s / (b) JK-15 auto_conn boot two-dial / (c) stop here. Radio holds JK-13 as stable daily driver.**
**Prior build (2026-11-28):** **JK-12 TAIL-FREE DIAG** (§39.43/44) — image `work/ch39_jk12.bin`
`2a6443decc296b5e424ecab322710cb19f873afce5eac2a7356b4c5fd2b5523f` = S1 + `--jabra-keep` (184 B
over five sectors `0x01C000`+`0x066000`+`0x083000`+`0x0AC000`+`0x0AE000`, uboot equal); stage
`work/ch39_jk12.sh` + card `work/ch39_jk12c.sh` (E2 decisive gate: landing + STABLE 60 s = our
tail caused the JK-11 freeze -> JK-13 defer-all-side-effects-to-top-level-tick; landing +
FREEZE tail-free = stock simultaneous dual-connect wall). §39.42 HARDWARE-CONFIRMED the §39.39
root cause: the bail bypass pages the button on nearly every armed boot (LED churn vs ZERO in
JK-8/9/10) and ONE landing was achieved = first-ever auto-join two-device moment, followed by
freeze + auto-reboot AT the connect instant = first live execution of the `jkc` tail / `jkt`
bind (log `work/logs/ch39_jk11d_card_20261128_134901.txt`). JK-12 localizes the crash: `jkc` =
12 B store-first passthrough (`7404c2ff64b40000a8405404`: push frame, `b[0xB464]=r0`, pop-ret -
no SPP open, no restore writes, no ST_BIND, no TMRADD), `jkt` = 4 B dead stub (`74045404`),
`jkb` + bail stub + all three hooks byte-identical to JK-11. sim 14/14, both suites 0/0.
**UNTESTED - verdict §39.45.** Prior:
**Prior build (2026-11-27):** **JK-11** (§39.39/40) — image `work/ch39_jk11.bin`
`cb9ae1d1…` = S1 + `--jabra-keep` (301 B over sectors `0x01C000`+`0x066000`+`0x083000`+
`0x0AC000`+`0x0AE000`, uboot equal); stage `work/ch39_jk11.sh` + card `work/ch39_jk11c.sh`
(S3 = churn + land ≤10 s NOW EXPECTED = root-cause test; **NEW S3e = reboot watch within
60 s of the connect tone = bail-stub regression gate, STOP**); stub sim 6/6, body jl_sim
24/24, objdump + oracle 0 `???`, both suites 0/0. **FIELD-RAN 2026-11-28 (§39.41): GOAL FAIL #11
— INCONCLUSIVE on the root-cause test** (S3 n boot 1 with NO LED observation; **bail stub SAFETY
PASS** — zero freezes, zero reboots, all stock paths + reverse guard intact, healthy Jabra-first
daily driver; deferred bind never exercised; S9b=y on second cold boot ambiguous = possible
first-ever landing). Clarification card `work/ch39_jk11d.sh` (NO flash: D1 control churn / D2
button-advertising-first / D3 goal probes / D4 repeat boots) → §39.42. Prior:
**JK-10** (§39.37) `work/ch39_jk10.bin` `68393b8c…` **FIELD-RAN 2026-11-27 GOAL FAIL
(§39.38)** — S3 n, one-shot dial never landed, ZERO button-LED churn; machinery VALIDATED
zero freezes (arm/tail/deferred-bind kept byte-identical in JK-11); root cause found
statically §39.39 = the `is_1t2` bail drops cmd-1 while a link is up.**

**Status:** BUILT 2026-11-19 ([findings/39](../findings/39-two-device-master-plan.md)
§39.15). **JK-1 (218 B cave, no early gate) FLASHED + FIELD-FAILED 2026-11-19
§39.16: the unconditional joiner deref froze the BT task on tbh events 6/7 —
NO device could connect or pair, hard freeze on Paired→Connect; image
`work/ch39_jk.bin` `220c500b…` must not ship.** **JK-2 = the gate-order fix
§39.17:** body 216 B / cave 226 B; llvm-objdump clean (zero relocs, gate
before derefs), upstream pi32v2-isa oracle decode clean, jl_sim **8/8 PASS**
(T1 save+dial post / T2 restore+`ST_DONE` / T3a re-arm / T3b teardown-restore
/ T4 passthrough / T5a-c garbage-pointer passthrough), `verify_actions.py` +
`verify_cli.py` 0 failures. Image `work/ch39_jk2.bin` sha `ab68cf26…` = S1 +
sectors `0x066000`+`0x0AC000` only (208 B), uboot asserted equal; stage
`work/ch39_jk2.sh` + card `work/ch39_jk2c.sh` (R1 connect-regression gate
FIRST) ready. **JK-2 FLASHED + FIELD-RAN 2026-11-19 (findings/39 §39.18):
PARTIAL — §39.16 freeze FIXED (Jabra pairs + auto-joins); button unpairable +
invisible in Pairable + freeze on most Paired→Connect presses — preferred
hypothesis: the auto-dial FIRES and the button connects SILENTLY (see §39.18).**
**JK-3 BUILT 2026-11-20 §39.19 (supersedes the D-card wait — works under BOTH
§39.18 hypotheses):** hook moved to the classifier routing-byte store
`0x01E7EC98`, one-shot terminal state machine, 136 B body / 150 B cave;
upstream oracle 0 `???`, jl_sim **11/11 PASS** (T1 arm+dial with full BTN addr
/ T1b-c conn-record guards / T2 restore / T3–T6 one-shot passthroughs / T7
slot-1 / T8–T9 store-only modes), both suites 0 failures after the `jkcave`
ctx-state mirror fix (rule: sites sharing the `0x01EA7722` run must mirror
sibling states or `find_app_start` breaks). Image `work/ch39_jk3.bin` sha
`66415d78…` = S1 + sectors `0x083000`+`0x0AC000` only (141 B), uboot equal;
stage `work/ch39_jk3.sh` + card `work/ch39_jk3c.sh` (visible echoed
questions) ready. **JK-3 FLASHED + FIELD 2026-11-20 §39.20 PARTIAL — the
auto-dial FIRED (first ever) but keying stayed dead: the raw cmd-1 dial brings
the ACL only; the app opens SPP separately. JK-4 BUILT §39.21 + FLASHED +
FIELD 2026-11-21 §39.22 PARTIAL/BREAKTHROUGH #2 — the SPP-open fix made keying
WORK with good audio (first ever); NEW wall: the Jabra drops after the 1st TX
(0x3e sink `FUN_01e5af40` rewrites the whole app record `0x102F0`; handle-only
restore left a BTN-addr/Jabra-handle mismatch). JK-5 BUILT §39.23 —
record-consistency restore (BD_ADDR capture `0x1C020..25` at arm + record-addr
rewrite `0x102F1..6` at restore); body 238 B / cave 252 B, oracle 0 `???`,
jl_sim 14/14, both suites 0 failures after the patcher LEGACY-WINDOW RESOLVER
fix (`_jk_reg`/`_jk_resolve` + acceptance in `show`/`apply_patch`/
`find_app_start`/`check_context` — the 150→232→252 B window growth had
orphaned legacy cave payloads at offsets 54/134/174/206/212 → 25 failures →
0). Image `work/ch39_jk5.bin` sha `614e4e01…` = S1 + sectors
`0x083000`+`0xAC000` only (237 B), uboot equal; stage `work/ch39_jk5.sh` +
card `work/ch39_jk5c.sh` (decisive S4b = Jabra survives 3 consecutive TX).
**Radio on JK-5 `614e4e01…`; JK-5 FIELD-RAN 2026-11-24 findings/39 §39.24 —
GOAL FAIL but the JK-4 survival wall is FIXED (S4b y/y/jabra: Jabra survives
3 consecutive TX, record-consistency restore works; no freezes; clean teardown;
stable soak + cold boot; reverse guard intact). Remaining: S5 RX stays on the
radio speaker (case-7 enabler bind never re-run for the incumbent, ch. 42
§42.3/§42.7: `FUN_01e50398`/`FUN_01e503ca` keyed on `DAT_0000c094` inside
`FUN_01e60e44`, fed from single struct `0x102F0`) + S4 button keying dead after
auto-dial this run (S9b=y contradicts — repeat run needed; SPP uplink axis, not
audio) + cross echo loops both-up. **JK-6 BUILT 2026-11-24 (§39.25, UNTESTED):
the enabler re-run — at the mode-1 ST_DIAL restore point call
`FUN_01e50398(1)` + `FUN_01e503ca(1)` (case-7 bind, targets S5 RX-on-speaker);
body 258 B / cave 272 B `0x01EA7722..0x01EA7832`, oracle 0 ???, jl_sim 16/16,
suites 0/0; JK-5 payload registered as legacy for `--show`; image
`work/ch39_jk6.bin` `a2860e62…` = S1 + sectors `0x83000`+`0xAC000` (255 B),
uboot equal; stage `work/ch39_jk6.sh` + card `work/ch39_jk6c.sh` (prefix-y
matcher; keying probed at S4/S4k/S9b). **JK-6 FIELD-RAN 2026-11-24 (§39.26):
INCONCLUSIVE — the auto-dial never landed (one-shot page vs the button's
transient advertising window; user: "on no way I was able to get the TID-PTT
autoconntect/page in"), so the enabler tail was never exercised in a
Jabra-first state; no regressions (survival, keys, zero freezes, soak).
Decisive MANUAL procedure defined (§39.26): Jabra joins first (arm fires,
dial wasted, ST_DIAL stays armed) → power button → Menu→Paired→Connect →
the mode-1 ST_DIAL tail runs anyway → RX-in-Jabra = tail works (next step
JK-7 dial-retry), RX-on-speaker = tail dud (next suspects `DAT_0000c094`
mode value + sink name/profile bytes). **§39.27 MANUAL-PROCEDURE FIELD
2026-11-24: menu-Connect EVICTS the Jabra at the press (stock 0x4A
all-channel walk, UI `0x01E61E22`+setter `0x01E60188` — the E9/E10/E11 wall;
NOPs dead) ⇒ the manual path cannot test the tail; only the cave's DIRECT USP
dial preserves the incumbent ⇒ JK-7 dial-RETRY = critical path.** JK-7 BUILT
2026-11-25 (§39.28/29): the retry above, hand-assembled into the existing cave
(body 272 B, cave 286 B ..`0x01EA7840`; `jkt` @`0x01EA7820`); jl_sim 21/21,
suites 0/0; image `work/ch39_jk7.bin` `099f3150…` = S1 + sectors
`0x83000`+`0xAC000` (266 B), uboot equal; stage `work/ch39_jk7.sh` + card
`work/ch39_jk7c.sh` (S3 = lands ≤30 s?, S5 = RX-in-Jabra target, S8/S8b
exhaustion+re-arm). **JK-7 FIELD-RAN 2026-11-25 (§39.30): GOAL FAIL + hard
regression — BT-task FREEZE 3/3 when the button connects (any UI state, incl.
2 min later); BUT the retry LANDED the dial repeatably (first ever). Freeze =
first live run of the mode-1 tail; suspects: enablers nested in dispatcher
context (app defers audio ops via 100 ms audio-busy poll, ch. 42 §42.3) +
500 ms page-queue flood (~10-min backlog, matches the 2-min freeze). Must NOT
ship; radio holds JK-7 `099f3150…`. **JK-8 BUILT + STAGED 2026-11-25
(§39.31): 10 s × 6 retry + deferred bind — body 280 B (`work/ch39/jk8_a.S`),
cave 294 B ..`0x01EA7848` (`jkt` @`0x01EA780C`); objdump + oracle 0 ???,
jl_sim 23/23 (incl. tick-bind TB1–3 + T1t), suites 0/0; image
`work/ch39_jk8.bin` `88c0c050…` = S1 + sectors `0x83000`+`0xAC000` (276 B),
uboot equal; stage `work/ch39_jk8.sh` + card `work/ch39_jk8c.sh` (S3 lands
≤60 s, S3d freeze check, S5 = RX-in-Jabra target — wait ~15 s post-tone,
S8/S8b exhaustion+re-arm at 75+ s) UNTESTED — verdict → §39.32.** **JK-8
FIELD-RAN 2026-11-26 (§39.32): ZERO freezes but the 10 s × 6 retry NEVER landed
(S3 fail — regression vs the JK-7 flood 3/3); TMRADD has no max clamp ⇒ DENSITY
lands the page. JK-9 BUILT + STAGED 2026-11-26 (§39.33): 2-constant revert
(500 ms × 60 flood restored, deferred bind kept) — body 280 B (exactly 3-byte
diff vs JK-8, `work/ch39/jk9_a.S`), cave 294 B unchanged; objdump + oracle 0 ???,
jl_sim 23/23 (`work/ch39/jk9_sim.sh`), suites 0/0; image `work/ch39_jk9.bin`
`a04d0d81…` = S1 + sectors `0x83000`+`0xAC000` (276 B), uboot equal; stage
`work/ch39_jk9.sh` + card `work/ch39_jk9c.sh` (S3 lands ≤30 s, S3d freeze check =
THE decisive probe, S5 = RX-in-Jabra target — bind within ~1 s of landing)
UNTESTED — verdict → §39.34; radio on JK-8 `88c0c050…`.**

### `--serial-hello` (ch. 43 press-to-print over `/dev/ttyACM0`, v2 HARDWARE-CONFIRMED 2026-12-02)

Sends one line over the running app's USB CDC-ACM port (`/dev/ttyACM0`, ch. 41) on each PTT
press: action `PTT` → `Hello`, `BT-PTT` → `Hello BT-PTT` (incl. `+SPP=P` remote presses),
`BT-PTT2` → `Hello BT-PTT2`, OD-press with action `PTT` → `Hello`. TX primitive = the app's
own **`cdc_write_data`-equivalent @`0x01E5BEF2`** (`usb_id=0`, buf, len; gates device handle
`[0x102F0+0x168]` + `bmTransceiver` `b[0x1AF88]&0x12` = host has the port open → silent safe
no-op otherwise; chunks through `usb_g_ep_write` @`0x01E5BDD2`). **v2 (current):** 123 B cave
@`0x01EA7722` (`work/ch43/serial2.S`, hand-assembled with the upstream `pi32v2isa` assembler;
`li rN`+`call rN`, never `call.xl`) entered two ways — standby TX-start entry hook
`0x01E794A2` (4 B `r0 = b[r7+0x47]` → `goto32` cave, resume `0x01E794A6`; force-VFO-B flag
READ, not cleared — the stock handler still consumes it) and `TAIL_VFO` @`0x01E75E50` 6 B
redirect + replay into `TAIL_B`. Sites `serialhook`/`serialcave`/`serialtail`; v1 payloads
kept as legacy states (`serialhello_v1`, `bt2sh`) so v1 images still `--show` clean. No
BT-PTT2 action required (v2 needs no handler variant; the `Hello BT-PTT2` label only fires
with one); mutually exclusive with
`--led-probe`/`--bind-c`/`--jabra-keep`/`--incoming-*`/`--redial-*`/`--cmd5-target`/
`--gate-close`/`--r1-*`/`--d1-target-wait` (shared cave run). Verification: upstream oracle
byte-exact, jl_sim 8/8 stop-va (`work/ch43/ch43v2_sim.sh`), vendor objdump on the spliced image
exact, both suites 0 failures. Image `work/ch43_hello2.bin` sha `8d73c0e0…` = S1 + 127 B over
sectors `0x07A000`+`0x07E000`+`0x0AC000`, uboot equal; stage `work/ch43_hello2.sh` + card
`work/ch43_hello2_c.sh`. **`cat /dev/ttyACM0` must be running BEFORE the press** (closed-port
writes are dropped by design). Full design + evidence:
[findings/43](../findings/43-usb-cdc-serial-hello.md). **v2 FIELD 2026-12-02 = PASS
(hardware-confirmed, §43.11): all four paths print — PTT `Hello`, BT-PTT/BT-PTT2/remote
`Hello BT-PTT(2)` — one clean line per press, zero locks, TX audio + one-shot VFO-B force
intact, cold USB-off silent no-op, replug recovers. v1 (TX-start-tail emit) locked the radio
(§43.7) — kept only as legacy states. CDC debug-logger how-to: §43.9.**

### `--nor-dump` (ch. 44 external-NOR dump over `/dev/ttyACM0`; **v11.2 FULL-CHIP BUILT + STAGED 2026-12-10 — entire external NOR `[0x0,0x1000000)` = 16 MiB, answers "more volumes?" (§44.24); v11 TASK EMITTER FIELD-PASSED 2026-12-09 — FULL 2 MiB in <20 s, drain-task class CONFIRMED (§44.23)** — v10c FIELD FLAKY 2/4: delay ZERO effect, timing DEAD, drops LATCHED per press (§44.19-21) → route (i): press stub arms only + the CDC polling task streams 16×64 B per invocation behind rx2hook `0x01E717D4`, §44.22)

**v11.2 (current, 2026-12-10):** same geometry as v11, FULL-CHIP scope — stub 93 B
(cursor arm := **0**, TX **23 B** header `NORDUMP 000000 1000000\n`, str @`0x01EA7768`);
emitter clamps `0x300000`→`0x1000000` (same 4 B form `60 e0 80 57` ⇒ 170 B, branch
offsets identical); hook bytes identical to v11 (entry_b `0x01EA772E`) ⇒ diff vs v11 =
sector `0x0AC000` ONLY 71 B (CONFIRMED). 16 MiB = 16,384 invocations ≈ 160 s ⇒ capture
timeout 300 s. Patcher: `nordump` = v11.2 emitter, `nordump_v11` legacy,
`serialhello_nordump_v112` current, `serialhello_nordump_v11` legacy. Image
`work/ch44_nordump11_2.bin` `9e8c9962…` (uboot equal); stage `work/ch44_nordump11_2.sh`
(BASE = v11 = radio current) + card `work/ch44_nordump11_2_c.sh` + capture
`work/ch44_nor_capture11_2.sh`; jl_sim 10/10 (`work/ch44/v112_sim.sh`), oracle 0 `???`,
suites 0/0, `--show` clean ×5. **UNTESTED** — verdict: FULL 16 MiB → scan for other
JLFS volumes beyond the tone window; PARTIAL → v11.3 pacing; HEADER ONLY → STOP.

**v11 (FIELD PASS 2026-12-09, §44.23):** two binaries in the 295 B cave run — **stub @`0x01EA7722` (94 B)** replaces the serial2 payload (serialhook VA/bytes identical; **tailvfo retargets to entry_b `0x01EA772E`**; entry_a = pure passthrough — BT-PTT/BT-PTT2 presses neither arm nor emit; serial2 variant strings dropped). entry_b (plain-PTT fire path via TAIL_VFO `0x01E75E50`): arm cursor word `0x1C080` := `0x100000` + flag byte `0x1C084` := 1 + `_norflash_open` + **TX 22 B header `NORDUMP 100000 200000\n`** + TAIL_B replay → returns IMMEDIATELY (the v10c inline dump is gone). **Emitter @`0x01EA779E` (170 B)** behind **NEW site rx2hook `0x01E717D4`** (stock `01 17 42 21` → goto32; CDC polling task `FUN_01e71734` = the ch. 45 field-proven emit context; stock guard `b[0xB2DC]==1` @`0x01E717C2` ⇒ **host must pump** 1 B/3 ms): push {r9-r0}; flag≠1 → zero-clobber replay (`r1 = r0.b0(u); r2 = 1`) + resume `0x01E717D8`; flag==1 → 16×64 B chunks (end = min(cursor+1024, `0x300000`) word `0x1C088`; buf `0x1C040`; read clobbers r4-r9 → r9 reloaded per chunk; TX preserves r4-r9), flag cleared only when cursor ≥ `0x300000`. NO footer — size-based completion (exactly 0x200000 B after header); 2 MiB = 2048 invocations. Patcher: `nordump` = v11 emitter, `nordump_v10c` legacy, `serialhello_nordump_v11` (stub+tailvfo), `nordump_stream` (rx2hook); **`--nor-dump` wanted now adds `nordumpcave`+`rx2hook`**; dependency UNCHANGED (still requires `--serial-hello`). Image `work/ch44_nordump11.bin` `7d9c282d…` (diff vs v10c = `0x076000`+`0x07A000`+`0x0AC000`, 284 B); stage `work/ch44_nordump11.sh` (BASE = v10c) + card `work/ch44_nordump11_c.sh` + capture+pump `work/ch44_nor_capture11.sh`; jl_sim 10/10, oracle 0 `???`, suites 0/0, `--show` clean ×4.

Requires `--serial-hello`. Goal wire format (v11.2): every **main-PTT press dumps the
ENTIRE external NOR** (`[0x000000, 0x1000000)` = 16 MiB; the v11 window was
`0x100000..0x300000` = 2 MiB) over `/dev/ttyACM0`:
`NORDUMP 000000 1000000\n` + raw payload chunks. **v10c is a DIAGNOSTIC DELAY PROBE, not
the dumper: the press emits the header, opens the NOR, emits the 24 B RAW norflash ctrl block
(RAM `0x66C0`: `flash_id` LE32 | `capacity` LE32 | `spi handle` LE32 | 4 B gap | cs port |
`r_width` | pad | `open_cnt`), does ONE 64 B read of `0x100000`, emits the SAME 24 B state
block AGAIN (read-survived marker), then a 64 B payload TX wrapped in a DELAYED RETRY LOOP —
each attempt FIRST busy-waits ~1.5–5 ms (`top:` loads `r8 = 65535`, spin) then
`TX(0, buf+written, 64-written)`; cap 100 ⇒ worst-case press block < 1 s; closed port =
capped spin, harmless — the TX primitive returns BYTES WRITTEN and bails on zero with NO
internal retry, so the cave retries), then the stock tail — no dump loop, no close.**
Verdict table (auto-decoded by the card; bytes after header): **112 B EVERY press** = cap fix
works ⇒ v11 = full dump (RAM cursor `0x1C140` + per-press 64 B slices, watchdog gate decisive);
**48 B** = payload still absent after retry at any cap ⇒ drops are NOT a spin-length class.
**v10 FIELD RESULT: 48 B on 2/4 presses (v9: 3/5, v8: 2/6) — cap 65535 changed NOTHING. The
drops are hardware-LATCHED: the payload TX (4th TX of a rapid burst) misses a `usb_g_ep_write`
hardware window and the miss persists across ≥65535 retries (~100 ms+ of spinning) — a
state-latched drop, not a ring-drain class (§44.19). Routes (user picks): (a) v10c DELAY PROBE
= same cave + ~2–5 ms busy-wait before the payload TX = latch-class discriminator; (b) v11
BACKGROUND/TASK STREAMING = the true one-shot (console-task cave `0x01EA7722`+293 B collides
with nordump `0x01EA779E`; TMRADD CREATE `0x01E248EC` field-UNVERIFIED; inline 2 MiB = ~33 s
blocking = watchdog risk); (c) STOP at diagnostic closure (open/read/TX all PROVEN, inline
~50–60 % per 64 B chunk).**
 **User picked (a): v10c DELAY PROBE BUILT 2026-12-08 (§44.20) — busy-wait INSIDE the retry
loop before EVERY payload TX attempt (`r8 = 65535` spin ≈1.5–5 ms) + cap 100 + read len 64
(cave 170 B ends `0x01EA7848`); re-registered verdict: 112 B body EVERY press (5+) =
timing/latch class CONFIRMED → v11 paced streaming; still 48 B = drain-task class → task
emitter or STOP.**
The driver primitives: `_norflash_open` @`0x01E4C478` (arg ignored, refcounted `open_cnt` RAM
`0x66D3`, full init at 0 — JEDEC id/capacity/spi handle/cache) + `_norflash_close`
@`0x01E4C972` (teardown only at 0). Read primitive = the app's own **`_norflash_read`
@`0x01E4C386`** (`r0=addr, r1=buf, r2=len, r3=cache=0` direct DMA; form CONFIRMED via vendor
objdump + SDK `norflash.c:355` + wrapper callers `0x01E4C5D8` r3=1 / `0x01E4CAF0` r3=0).
**★ RETURN-VALUE GOTCHA (§44.14): `_norflash_read` (and the open/close tails) return the
`mutex_post` RESULT, NOT a status** — the SPI path fully executes before the tail; any
`if (r0 != 0)` bail is a success-path bail. **★ TX primitive `0x01E5BEF2` FULLY DECODED
(§44.17): RETURNS BYTES WRITTEN — gates `[0x102F0+360]` CDC handle + `b[0x11AF88]&0x12==0x12`
DTR|RTS; `mutex_pend(handle+16)`; loops `usb_g_ep_write` @`0x01E5BDD2` (ep table `0x0105CC`,
FIFO ring cap `[ep+84]`, USB SFR `0x1E1800`) in ≤256 B chunks; ep_write returning 0 → BAILS, NO
RETRY = the silent-drop mechanism — and §44.19 shows the zero is a **latched hardware-busy
state**, immune to retry count/cap; ZLP after a full-256 final chunk —
256 B TX = crash class in press context, AVOID.** Chains off the v2 cave: `serial_ptt`'s 8 B
tail at `0x01EA7774` becomes `goto32` → cave @`0x01EA779E` (`work/ch44/nordump.S`; v2 bytes
byte-identical when the option is off).
**Lineage: v1 once-per-boot guard (RAM `0x1C030`) field-FAILED — cold RAM garbage tripped it
(§44.8). v2 removed the guard; FIELD: header on EVERY press, ZERO payload (§44.9). v3 =
preflight `[0x66C8]` + `ERR\n`; FIELD: `ERR` fast ⇒ ROOT CAUSE = device NOT OPEN at press
time (§44.11). v4 = open/close around the loop; FIELD: `ERR` fast again — fail code
invisible (§44.13). v5 = E-code diagnostic; FIELD: `E` 0x02 — not a documented failure code
⇒ static re-proof that the driver returns the mutex_post result ⇒ v4/v5 bailed ON SUCCESS
(§44.14). v6 = ignore all returns (pure streamer); FIELD: header then CRASH/reboot at press
(§44.15). v7 = state-block probe; FIELD: 44 B = header + 16 B ctrl block then reboot —
**OPEN PROVEN OK** (`flash_id` `0x00852018` / `capacity` `0x01000000` / handle 2) (§44.16).
v8 = state-2 discriminator; FIELD 2026-12-06 **PARTIAL, ZERO crashes: read PROVEN — real
JLFS payload (‘tone’ + ‘index.idx’ dir strings at `0x100000`, identical across deliveries =
deterministic) arrived on 2/6 presses, silently dropped 4/6 = TX FIFO-race zero-return bail**
(§44.17). v9 = retry loop (cap 300) on the 64 B payload TX; FIELD 2026-12-07 **PARTIAL, ZERO
crashes: payload 3/5 presses (vs v8 2/6) — retry helps; the 300-try spin is shorter than one
full-speed USB frame (1 ms) so it gives up before the FIFO ring drains** (§44.18). v10 = SAME
cave, cap 65535 (6 B `li` form `c5 ff ff ff 00 00` — cave 160→162 B, ends `0x01EA7840`, window
end `0x01EA7849`; str_hdr `0x01EA782A`, retry top `0x01EA7802`, done `0x01EA781A`); FIELD
2026-12-07 **FAIL: payload 2/4 presses = ZERO improvement over cap 300 ⇒ cap/spin theory DEAD**.
★ Static decode closing the question (§44.19): TX primitive `0x01E5BEF2` prologue `[--sp] =
{rets, r9-r4}` **PRESERVES r4–r7** (retry-loop state safe — clobber class dead) and aborts on
`usb_g_ep_write` ret==0 returning written-so-far; `usb_g_ep_write` `0x01E5BDD2` chunk =
`umin([ep+84] cap, len)`, SFR `0x1E1800` busy-wait poll (~20001 iters, timeout marker 17) +
status-retry (mask `0x4001`), memcpy to `ep->[20]` + HW kick; **SUCCESS = returns original len,
FAILURE = 0** (`r0=0` @`0x01E5BEEC`). The payload TX misses a HW window and the miss is
**LATCHED for the press** — 65535 retries never recover. **v10c BUILT 2026-12-08 (§44.20):
busy-wait INSIDE the retry loop before EVERY payload TX attempt (`top:` loads `r8 = 65535`,
spin ≈1.5–5 ms) + cap r5 65535→100 (worst-case press block < 1 s) + read len 256→64 (payload
only sends the first 64 B anyway) — cave 170 B ends `0x01EA7848` (1 B spare), str_hdr
`0x01EA7832`; r9 TX-VA persist trick DEAD (`_norflash_read` prologue clobbers r9 = r4+24
scratch); oracle `as` REJECTS a direct `goto imm` tail; size math 162−4−2+14 = 170 B. Sim 7/7
needs `--max-steps 600000` (delay spins ≈263K steps). RECOGNITION FIX: `_nd_w` is dynamic →
v1/v4/v5 bare `[:_nd_w]` legacy states went UNKNOWN at the 170 B window; fixed to ljust
(tails verified all-zero). UNTESTED. Radio holds v10 `319b21b2…` until v10c is flashed.
**Current: v10c (FIELD FLAKY §44.21).**
**★ Fire path = the plain-PTT-action press — build with `--PTT=PTT` from a STOCK base**
(`--PTT=BT-PTT` never reaches `serial_ptt`; building from a remapped base does not revert,
§44.4a). `cat /dev/ttyACM0` must run BEFORE the press — a closed-port press is a harmless
silent no-op (cdc gates). Capture + verify: `work/ch44_nor_capture.sh` (multi-dump aware).
Verification: oracle byte-exact, **jl_sim 7/7** (`work/ch44/nordump_sim.sh` + TX-recording
stub `work/ch44/stx.S` + close-recording stub `work/ch44/stc.S` + returning stub
`work/ch44/stx9.S` + FLAKY first-fail stub `work/ch44/stxf.S` exercising the retry; open/read
stubs returning r0=2 are ignored by the cave), both suites 0 failures; `--show` recognizes v10c
native + `nordump_v10`/`nordump_v9`/`nordump_v8`/`nordump_v7`/`nordump_v6`/`nordump_v5`/
`nordump_v4`/`nordump_v3`/`nordump_v2`/`nordump_v1` legacy states (+ `serialhello_nordump_v1..v10`
composites; ALL legacy nordump payloads are `.ljust`-padded to the 170 B window — the v1/v4/v5
bare-slice forms broke recognition when the window grew, §44.20). Image
`work/ch44_nordump10c.bin` sha `984a4361…` = stock `Dumps/dump_internal.bin` + `--bt 4
--PTT=PTT --PTT2=BT-PTT2 --OD-PTT=PTT --conn-num=2 --no-kick --force-page-scan
--force-role-keep --no-disconnect-13 --no-pairing-kick --serial-hello --nor-dump`; stage
`work/ch44_nordump10c.sh` (writes sector `0x0AC000` only — 111 B — vs the v10 image on the radio,
VM identical) + card `work/ch44_nordump10c_c.sh` (BINARY capture; 8-press gate + embedded
per-press byte analyzer decoding BOTH 24 B state blocks + payload verdict). v10
`work/ch44_nordump10.bin` `319b21b2…` (payload 2/4 — FAIL), v9
`work/ch44_nordump9.bin` `c7efe907…` (payload 3/5), v8
`work/ch44_nordump8.bin` `4c58fd4c…` (payload flaky 2/6), v7
`work/ch44_nordump7.bin` `2cebaf93…` (press reboots), v6 `work/ch44_nordump6.bin`
`cf53070c…` (crashes on press), v5 `work/ch44_nordump5.bin` `23ef5f18…`, v4
`work/ch44_nordump4.bin` `d0902aad…`, v3 `work/ch44_nordump3.bin` `3905c9b7…`, v2
`work/ch44_nordump2.bin` `307dde78…` and v1 `work/ch44_nordump.bin` `405c13f2…` kept as
legacy states. Full design: [findings/44](../findings/44-cdc-nor-dump.md).

### `--serial-console` (ch. 45 full-duplex debug console over `/dev/ttyACM0`, v4 FIELD-PASSED 2026-12-11; v3b FIELD-PASSED 2026-12-04 — the console WORKS)

Full-duplex USB CDC debug console — remote RAM peek/poke from a Linux PC (ch.45 §45). Realizes §43.13 ideas 1+3 as ONE option: Linux sends binary frames, firmware answers.

**v4 wire protocol (little-endian; user decision 2026-12-10):**
- `r` + addr:4 + len:4 → reply raw len bytes (len 1..0x400, RAM/XIP)
- `w` + addr:4 + len:4 + data:len → RAM write (len 1..55, addr<0x01E00000) → reply OK
- `t` → reply OK (liveness test)
- anything else → reply E
- chunks starting `0x5A` are left to the stock framed protocol (hands-off)

**v4 change:** DROPPED the BT-name capture (`n` 44 B block + classifier hook 0x01E7EC98, ~124 B) and RESTORED the `w` RAM-write frame (~45 B). Cave 293→207 B, releases flash sector 0x83000. BT names remain available offline from the NOR-dump BT cache @0x800000 (ch.40 §40.14). The T3 name trial is CLOSED by this decision (revival procedure in findings/45 §45.7).

**RX taps (both CDC paths):** normal USB mode reads via the polling-loop task `FUN_01e71734` `cdc_read_data` @0x01E717D0, never the scanner `FUN_01e5c0ac` (v2 silence root cause, §45.1d). Hook A @0x01E5C0C6 (scanner, `dce90010`→`c2ea2c5b`, resume 0x01E5C0CA); hook B @0x01E717D4 (polling loop, `01174221`→`c1eab0af` →0x01EA7738, resume 0x01E717D8). v3b stashes `n` in `r8` (the v3 `r7` stash clobbered the loop flag pointer 0xB2DC = one-command-per-boot bug, §45.1e); consumed frames jump to the loop head 0x01E717AC, skipping the stock 5AAA5 processor 0x01E716CC.

**TX:** direct blocking `cdc_write_data` 0x01E5BEF2 from the polling-task context (hello2-safe class; silent no-op when the USB host port is closed). Bench gate T0.

**Cave:** 207 B compiled C (`work/ch45/console.c`, ch. 37 toolchain) @0x01EA7722. Layout (offsets from 0x01EA7722): rx_entry +0, rx2_entry +0x16=0x01EA7738, PASS +0x28, rx_body +0x36=0x01EA7758, wr +0xA0=0x01EA77C2, ld32 +0xB2=0x01EA77D4, OK +0xC8=0x01EA77EA, E +0xCC=0x01EA77EE.

**Verification (all green):** upstream pi32v2isa oracle 0 `???` over 207 B; jl_sim `work/ch45/console_sim.sh` 15/15 (W1-W3 write tests + C17/C18 r7/r4/r6-preservation regression); vendor objdump splice 3 regions 0 bad (hook A 19 / hook B 21 / cave 73 insns); patcher suites 0/0; idempotent round-trip (19 sites already-at-target).

**Image:** `work/ch45_console.bin` sha256 `a0753823…` = S1 + 3 sectors 0x61000+0x76000+0xAC000 (198 B, uboot 0x0000-0x4FFF equal; v3b `b0f04024` = 4 sectors 279 B; radio now holds v4 `a0753823`). Stage `work/ch45_console.sh`; field card `work/ch45_consolec.sh` (T0 = test twice; T2 = WRITE test: write 1c030 deadbeef + readback de ad be ef + XIP-refuse).

**Host helper:** `work/ch45_console.py` (Linux, stdlib-only) — text-UX verbs `read`/`write`/`test`/`raw`. Read guard: RAM `<0x55000` / XIP 0x01E00000..0x01ECFFFF (override `CH45_FORCE=1`); write: RAM-only `<0x55000`, 1..55 B. Example: `python3 work/ch45_console.py write 1c030 deadbeef`.

**History:** v1/v2 all-silent ⇒ §45.1d root cause (polling-loop task, not scanner). v3 FIRST reply but one-command/boot ⇒ §45.1e r7 clobber. v3b r8 fix FIELD-PASSED 2026-12-04 (T0t+T0t2 double reply = multi-command console operational); v3b T1 crash = CARD bug (unmapped `9b810` → correct VA `1e9b810`, read-anywhere hazard, helper guard added); v3b T3 name: incoming joins never classify (§30.14.19) — moot in v4 (name dropped).

## 2. Firmware patching

### `--btlog` (ch. 47 TBH ring logger — connect-complete event trace over the ch. 45 console)

Requires `--serial-console` (the ring's only readout is the console `r`-command) and **refuses** the resolved BT-PTT2 action (pfcave state collision). Adds: hook `82ea3532` @`0x01E61270` (encode_call = CALL-WITH-LINK, resume site+4; displaced `r0 = b[r6+0xD4]` replicated around the append) + 58 B stubs in the freed pfcave bottom @`0x01EA76DE` (ltbh 26 B + lapp 32 B; pfcave state `btlog` = 58+10 zeros) + new site `tbhlog` with sibling-mirror states for the shared tbh VA (bindchook/incmode3/inchfp/inchrdl/jktbh). Ring: stride-2 records `[tag=0x02][lo=routing byte]`, 60 slots @RAM `0x1C100..0x1C177`, pointer u8 @`0x1C178` (odd-garbage `&1` self-heal, byte-truncation wrap, offsets ≥120 self-limit into the pointer cell + padding). Read with `work/ch45_console.py read 0x1C100 0x100`. Built 2026-12-12 (findings/47 §47.8): oracle 0 unknowns, jl_sim 4/4 (`work/ch47/logger_sim.sh`), suites 0/0; image `work/ch47_harness.bin` `c23497ba…` = clean stock v1.0.50 + `--bt 4 --PTT=BT-PTT --serial-console --btlog` (258 B, 6 sectors `057000/061000/066000/076000/083000/0AC000`, uboot equal); stage `work/ch47_harness.sh` (union-write: WSET = sectors differing vs radio readback) + card `work/ch47_harnessc.sh`; **UNTESTED** field. The §47.9 FIELD verdict (2026-12-13) = **HARNESS PASS in substance — LOGGER PROVEN** (pointer +2/event ×2, visible `02 01` button record @`0x1C180`, Jabra routes as **0x04** not 0x03, mailbox `0x1A5F1` is STOCK-owned re-dial staging). **V2 (same day, card-side only, no reflash):** `work/ch47/ringread.py` = chunked window reader + baseline diff + automatic TBH-record decode (16 B chunks, `--save`/`--diff`, ROUTE map 0x04/0x01/0xF0); card `ring_save()`/`ring()` rewired to it (`bash -n` OK, helper compiles, offline unit tests incl. the exact run-3 scenario PASS). Firmware pointer guard DEFERRED (form exists: pi32v2.md line 723 `if (rXxx >= imm) goto`; 10 B slack; only on a future rebuild). Findings/47 §47.9/§47.9a.

### 2.1 `patch_btname.py`

**What:** Patches the Bluetooth accessory **name whitelist** in place. The radio only
enables the BT mic (HFP SCO uplink) for accessories whose name prefix-matches one of three
hard-coded slots:

| Slot | Flash address | Size | Factory value |
|---|---|---|---|
| `ptt` | `0x0A0968` | 8 B | `TID-PTT` |
| `mic` | `0x0A0970` | 8 B | `TID-MIC` |
| `micear` | `0x0A0F5C` | 12 B | `TID-MIC-EAR` |

The match is a **prefix** match (proven: the real PTT button advertises `TID-PTT0cd28a`
yet matches the 7-char entry), so writing the first 7 characters of any headset's name
into a slot makes the radio treat that headset as a speaker-mic — e.g.
`"Jabra Evolve 65"` → `"Jabra E"`.

**Why:** this was the *first-generation* fix (Findings §9A.9), before the routing-mode
patch in `patch_h3plus_firmware_bluetooth.py` made whitelisting unnecessary. Still useful when you want
one specific headset whitelisted while leaving the classifier untouched; patching `mic`
leaves `ptt` intact so a genuine TIDRADIO PTT button keeps working.

Because the SFC/ENC scrambler is position-deterministic and symmetric, the tool decrypts
the app region, edits the string slot, re-encrypts, and verifies the round-trip — only the
string's own bytes change in the ciphertext.

**Usage:**

```
python tools/patch_btname.py <in> [out] [--show | --mic=NAME | --ptt=NAME | --micear=NAME]
```

| Argument / option | Meaning |
|---|---|
| `in` | Input container (`.bin` or full dump; app assumed at `0x5000`). |
| `out` | Output file. Omit (or pass `--show`) for a read-only whitelist report. |
| `--show` | Print the current contents of all three slots and exit. |
| `--mic=NAME` | Write `NAME` into the `TID-MIC` slot (max 7 chars). |
| `--ptt=NAME` | Write `NAME` into the `TID-PTT` slot (max 7 chars). |
| `--micear=NAME` | Write `NAME` into the `TID-MIC-EAR` slot (max 11 chars). |

Names longer than the slot are rejected with a helpful message (use the first N
characters — prefix matching makes that sufficient).

**Examples:**

```bash
python tools/patch_btname.py Dumps/dump_internal.bin --show
python tools/patch_btname.py Dumps/dump_internal.bin out.bin --mic="Jabra E"
python tools/patch_btname.py Dumps/dump_internal.bin out.bin --ptt="Jabra E"
```

---

## 3. Crypto / decryption

### 3.1 `jl_sfcenc.py` ⭐

**What:** The SFC/ENC hardware-scrambler decryptor that **solved the app region**
(Findings §9). On BR23, the flash controller descrambles data per 32-byte cache line,
reseeding the JieLi ENC LFSR (poly `0x1021`) each line with `key = chipkey ^ (addr >> 2)`.
With `chipkey = 0xF181` (read from hardware) the whole app decrypts.

**Why:** this is the foundation every other firmware tool imports
(`patch_h3plus_firmware_bluetooth.py`, `patch_btname.py` both `from jl_sfcenc import sfc_enc_decrypt`).
The transform is **its own inverse**, so the same function re-encrypts a patched image.

**Usage:**

```
python tools/jl_sfcenc.py <file> [outfile] [--key=0xF181] [--start=0x5000] [--end=0xC8FE0] [--base=0]
```

| Argument / option | Meaning |
|---|---|
| `file` | Input container (a `.bin`, dump, or any file containing the scrambled region). |
| `outfile` | Output. Default: `<file>.sfcdec`. |
| `--key=HEX` | Chip key (default `0xF181`). |
| `--start=HEX` | Container offset where the scrambled region begins (default `0x5000`). |
| `--end=HEX` | End of region (default: EOF). For the app region use `0xC8FE0`. |
| `--base=HEX` | Mapped address of the first byte (default `0` — the app is mapped so it begins at address 0). |

Prints input/output entropy and zero/`0xFF` counts — a good phase/key is obvious from the
zero count spiking. Also exposes `find_base()` (importable) which brute-forces the mapped
base address by maximising the zero count.

**Example — produce the plaintext app used by the disassembler:**

```bash
python tools/jl_sfcenc.py BIN/TD-H3-PlusV1.0.50.bin work/app_dec.bin --key=0xF181 --start=0x5000 --end=0xC8FE0
```

### 3.2 UBOOT-era LFSR solvers

These are the tools that broke the **outer continuous ENC stream** (UBOOT region) before
the SFC/ENC discovery. They model the plain JieLi ENC cipher:
`out[i] = in[i] ^ lfsr_low_byte`, 16-bit LFSR poly `0x1021`, cycle length 32767. Wherever
plaintext is `0x00`, the ciphertext *is* the raw keystream — that oracle drives all of them.
Kept for historical completeness and for analysing other JieLi images.

#### `jl_map.py` — keystream-window mapper (the one that broke UBOOT)

Indexes every W-byte window of the LFSR cycle, scans the file for matches, groups
contiguous runs, and tests reset/block sizes — revealing where the cipher restarts.

```
python tools/jl_map.py <file> [window]     # window default 8
```

#### `jl_phasemap.py` — per-block best-phase solver (needs `numpy`)

For each block of the file, votes for the LFSR phase that maximises decrypted `0x00`
bytes (histogram trick — fast enough for all 65k phases × every block).

```
python tools/jl_phasemap.py <file> <blocksize>     # blocksize default 0x1000, hex ok
```

#### `jl_decrypt.py` — decrypt with a known phase

XORs the whole file with the LFSR keystream started at a given phase, writes
`<name>.p<phase>.dec`, then prints entropy, per-4K entropy histogram, and hexdumps of
interesting regions so you can eyeball whether the phase is right.

```
python tools/jl_decrypt.py <file> <phase>
```

(Outputs already in `work/decrypted/` were made this way: phase 32591 for `.bin`, 31567
for `.fw`.)

#### `jl_solve.py` — phase solver from repeated zero-runs

Builds the LFSR cycle, finds repeated non-`0xFF` runs in the file, and votes on the phase.

```
python tools/jl_solve.py <file>
```

#### `jl_recover_key.py` — per-phase mode statistics

Assumes a fixed-size repeating XOR table and ranks the most-frequent byte per phase.
Historically important because it **disproved the 32-byte-table hypothesis** for the app
region (which is what eventually pointed at the per-cache-line SFC scheme).

```
python tools/jl_recover_key.py <file> [period]     # period default 32
```

#### `jl_bruteforce.py` — 65536-key brute force *(deprecated)*

Tries all 16-bit keys against sampled chunks with a heuristic score (zeros, ASCII runs,
JieLi marker strings). **Too slow — superseded by `jl_phasemap.py`.**

```
python tools/jl_bruteforce.py <file>
```

#### `jl_other_ciphers.py` — negative-result checker

Tests the other known JieLi ciphers (CrcDecode/"MengLi" and RxGp) plus XOR
self-correlation against the app region. Both were **ruled out** — kept so the dead ends
aren't re-explored.

```
python tools/jl_other_ciphers.py <file> [app_start]     # app_start default 0x5000
```

---

## 4. Disassembly & static analysis

### 4.1 `pi32dis.py` ⭐

**What:** A working **pi32v2 disassembler** for JieLi BR-series code (Findings §9A.13).
The ISA has no official documentation and Ghidra/IDA have no module for it; this tool
parses kagaimiq's reverse-engineered spec (`tools/isa/pi32v2.md`) **at runtime** and builds
its decode table from the bit-pattern tables in that file.

**Why:** it is the only way to read the decrypted app. Every patch site in
`patch_h3plus_firmware_bluetooth.py` was located and verified with it.

**Usage:**

```
python tools/pi32dis.py <file> (--va ADDR | --flash ADDR | --off OFF) [options]
```

| Argument / option | Meaning |
|---|---|
| `file` | Decrypted app image (e.g. `work/app_dec.bin`), offset 0 = VA `0x01E00000`. |
| `--va=ADDR` | Start virtual address (accepts `0x…`). |
| `--flash=ADDR` | Start **flash** address (converted: file offset = flash − `0x5000`). |
| `--off=ADDR` | Start raw file offset. |
| `--count=N` | Number of instructions to disassemble. |
| `--end=ADDR` | Stop at this VA (alternative to `--count`). |
| `--func` | Disassemble one function — stop at the first return. |
| `--base=ADDR` | Load base VA (default `0x01E00000`). |
| `--upstream=DIR` | **Opt-in fallback (ch. 34):** decode words our spec cannot, using the oracle-confirmed table of a [`pi32v2-isa`](https://github.com/jvitkauskas/pi32v2-isa) clone (e.g. `../pi32v2-isa`). Output lines get a `;upstream` marker and sweeps advance by the true instruction length (6-byte `FF00–0xFFEF` forms included); words upstream calls undefined stop matching the empirical §9A.31 Group7/CONDBR special cases. Default (flag absent): behavior unchanged. |
| `--mcpu=MODEL` | Upstream CPU model for `--upstream` (default `r3` = our BR23 model). |

**Examples:**

```bash
python tools/pi32dis.py work/app_dec.bin --flash 0x083C40 --count 26
python tools/pi32dis.py work/app_dec.bin --va 0x01E7EC28 --func
python tools/pi32dis.py work/app_dec.bin --va 0x01E00040 --count 8 --upstream ../pi32v2-isa
```

### 4.2 `xref.py`

**What:** Cross-reference finder — locates every 32-bit `call` / `goto` site in a
decrypted app image that targets a given VA. Scans the encodings documented in
`tools/isa/pi32v2.md` lines 578/579 with PC-relative signed displacement
(`target = addr + 4 + sign_extend_23(A:B << 1)`).

**Why:** how "who reads this byte / who calls this function" questions were answered
during the RE (e.g. finding the six readers of the routing-mode byte, and proving the
pressed-key set at `0xFF59` has no reader).

**Usage:**

```
python tools/xref.py <file> <targetVA> [--base=ADDR] [--goto] [--both]
```

| Argument / option | Meaning |
|---|---|
| `file` | Decrypted app image. |
| `targetVA` | Target virtual address, e.g. `0x01E50398`. |
| `--base=ADDR` | Load base (default `0x01E00000`). |
| `--goto` | Scan `goto` sites instead of `call`. |
| `--both` | Scan both `call` and `goto`. |

**Example:**

```bash
python tools/xref.py work/app_dec.bin 0x01E52362
```

### 4.3 `tools/isa/pi32v2.md`

Not a script — the reverse-engineered **pi32v2 ISA specification** (from
[kagaimiq/jielie](https://github.com/kagaimiq/jielie)) that `pi32dis.py` parses at
runtime. Keep it next to `pi32dis.py` in `tools/isa/`; if you update it, the disassembler
picks up new opcodes automatically.

### 4.4 `pf78tbl.py`

**What:** Decodes the PF-menu value 7/8 dispatch machinery of the v1.0.50 app — the
`tbb r0` jump table at `0x01E75DDC` (8 entries, `target = table + 2*entry`, so
menu value 7 → entry index 6, value 8 → index 7) and the two release-executor compare
immediates at `0x01E75E7A`/`0x01E75E7E` (`imm = word1 >> 9`). Prints each menu value
1–8 with the body VA it dispatches to, and the two release imms.

**Why:** this is the read-only check behind the `--PTT2`/`--OD-PTT` feature
(Findings §9A.47/§9A.48): stock output must show value 7 → `0x01E75E38` (PTT2-or-PTT
body), value 8 → `0x01E75E42` (OD-PTT-or-BT-PTT body) and release imms `8, 7`. After a
`--PTT2=BT-PTT`-style patch the bodies swap accordingly — run it against a patched
decrypted image to confirm the dispatch changed without disassembling anything.

**Usage:**

```
python tools/pf78tbl.py [decrypted-app-image]     # default work/app_dec.bin
```

The input is a *decrypted app* image (offset 0 = VA `0x01E00000`), e.g. produced by
`tools/jl_sfcenc.py`. Exit 1 if the table doesn't look like a dispatch table.

### 4.5 `findva.py`

**What:** Raw byte-pattern reference finder — the complement of `xref.py` (§4.2).
Searches a decrypted image for the 32-bit little-endian encoding of each given VA
(pointer tables), optionally also the 24-bit absolute `target/2` encoding used by some
jump tables (`--half`), or any literal hex byte string (`--raw`). Every hit is printed
with both the file offset and the VA of the referring byte, ready to feed to
`pi32dis.py --off`.

**Why:** `xref.py` only decodes real call/goto displacements; the interesting
references in this firmware are *data pointers* (the nine PF S Press language lists
pointing at the "PTT2"/"OD PTT" strings) and table entries, which only a byte search
finds. This is how the 9 pointer sites of `PF_LIST_PTT2_PTRS` were enumerated.

**Usage:**

```
python tools/findva.py <file> <VA> [VA...] [--half] [--raw HEXBYTES]
```

```bash
python tools/findva.py work/app_dec.bin 0x01E8E30E        # who points at "PTT2"?
python tools/findva.py work/app_dec.bin --raw D09DD095D0A200   # RU "НЕТ" bytes
```

Exit 1 when nothing was found. (Note: the `tbb` table at `0x01E75DDC` encodes
*(target − table)/2*, a relative form — use `pf78tbl.py` for that one.)

---

### 4.6 `freespace.py`

**What:** Free-space verifier for the decrypted app. Lists every run of ≥ `--min`
zero bytes, marks each run `code`/`data` from the `full.lst` disassembly (`.word`
lines ⇒ data), and — given `--other VER=file` images of other firmware versions —
reports per run how many of them are ALSO all-zero there.

**Why:** candidate code padding must be zero in *every* version to be safely
overwritable. The ALLZERO column is the verdict; the `code=` flag is misleading
because `0x0000` decodes as a valid `nop`. Even ALLZERO runs need a pointer scan
(every 2-byte-aligned LE word in the block range) before use — see
[§9B.7](../findings/22-bluetooth-7-multipoint-architecture.md#9b7-code-space-none-inside-the-app--but-208-kib-of-erased-flash-beyond-it):
the last surviving candidate died because a draw call pointed into it.

**Usage:**

```
python tools/freespace.py <app_dec.bin> [--min 64] [--lst full.lst] [--other VER=file ...]
```

```bash
python tools/freespace.py work/app_dec.bin --min 64 --lst work/full.lst \
  --other 45=work/decrypted\v45_app_dec.bin --other 44=work/decrypted\v44_app_dec.bin
```

### 4.7 `isa_xcheck.py`

**What:** Cross-checks our hand-built ISA spec (`tools/isa/pi32v2.md` via
`pi32dis.py`) against the **oracle-confirmed** upstream table of
[`jvitkauskas/pi32v2-isa`](https://github.com/jvitkauskas/pi32v2-isa)
(ch. 34) over a whole decrypted image. Probes every 2-byte-aligned offset with both
decoders and reports: both-decode share, **length mismatches** (structure agreement),
ours-only words (our over-matches — the §9A.31 CONDBR/GROUP7_IDX first-word-only
special cases), theirs-only words (**our spec gaps**) and a histogram of the upstream
`insn.id`s we miss, plus sampled text pairs.

**Why:** proves every hand-derived encoding we rely on, quantifies what our spec
still cannot read (5.8 % of the image: hw divide, 32-bit stack ld/st, `beq/bne.ri.l`,
SFR `rmw.*`, 6-byte `FF00–0xFFEF` branches) and tracks regressions when either table
changes. Full run ≈ 40 s.

**Requires:** a clone of `pi32v2-isa` (default `../pi32v2-isa`, override `--upstream`)
and Python ≥ 3.11 (upstream uses `tomllib`).

```bash
python3 tools/isa_xcheck.py work/app_dec.bin --sample 1
python3 tools/isa_xcheck.py work/app_dec.bin --upstream ../pi32v2-isa --mcpu r3 --show 12
```

### 4.8 `jl_sim.py`

**What:** pre-flash **simulator** for cave logic and patch behaviour. Wraps the
hardware-fitted pi32v2 CPU model of
[`jvitkauskas/pi32v2-isa`](https://github.com/jvitkauskas/pi32v2-isa) `tools/llvm/sim.py`
(models fitted instruction-by-instruction to a real AC791N, ch. 34 §34.8) and runs it
over our decrypted app flat-loaded at `0x01E00000`. `--patch VA:HEX` overlays patch/cave
bytes before the run (= simulate the patched image), `--seed VA:HEX` primes RAM (conn
records `0x1A5B8`, routing byte `0xB464`, dispatcher base `0x1A520`, ...), `--start`/
`--call` + `--arg` enter stock or patched code, `--trace` prints every executed
instruction, and `--expect rN=VAL` / `--expect-mem VA:HEX` turn a run into a CI-able
assertion (exit 0/1). Reports stop reason, all 16 registers, flags/sp/rets and a
byte-run diff of every memory write.

**Why:** catches wrong cave logic, wrong branch conditions and mis-stamped bytes
**before** a flash round-trip. Coverage on our app: only 0.31 % of decoded words
(147 forms, all DSP/exception/debug) have no model - every ALU/memory/branch/call form
our caves use is modelled; hitting an unmodelled form stops the run with a clear
`unsupported form: <id> at <pc>` coverage message.

**Caveats:** models are fitted to the **AC791N**, not our BR23/AC635N die; SFR reads
return 0 and `mov.sr_r`-style SFR writes stop the run (our cave code does not use them);
no interrupts. A sim PASS is **logic evidence, not a hardware verdict** - flashing
remains the final authority (ch. 35).

```bash
# the --no-kick patch: r0 = 3; rts  ->  r0 == 3 and clean return
python3 tools/jl_sim.py --start=0x01E5B22A --patch=0x01E5B22A:40238000 --expect=r0=3 --trace
# walk the connect-complete tbh guard with routing byte 3
python3 tools/jl_sim.py --start=0x01E61270 --flags=2 --stop-va=0x01E612CA
# run a whole patched image instead of the stock one
python3 tools/jl_sim.py --image=work/ch30_r7.bin --start=0x01EA7722 --max-steps=500
```

**Requires:** a clone of `pi32v2-isa` (default `../pi32v2-isa`, override `--upstream`)
and Python ≥ 3.11. Works around an upstream artifact (uncommitted `/root/...`
ids-file in `semantics/m2.py`) by re-constructing the model list from the table.

---

### 4.9 `jl_oracle.py`

**What:** thin wrapper over the upstream **SHA-pinned JieLi toolchain oracle**
(`pi32v2isa.oracle`, ch. 34 §34.8): the vendor `clang` + `objdump` as a strict black box,
releases pinned by SHA-256 (`20250324.1` `f686586b...`, `20260730.1` `a1545cdd...`).
Sub-commands: `status` (which releases are pinned / present), `fetch [--release]`
(download + SHA-256 verify + unpack under the upstream `oracle/` dir - never committed),
`decode HEX...` (JieLi objdump's reading of raw bytes, two-nop padded so a probe cannot
swallow its neighbour), `encode "asm line"...` (JieLi assembler's bytes for a line) and
`site VA:HEX` - the **mandatory second opinion**: splices the patch into the image
context, shows JieLi's objdump reading of it and asserts the instruction at the site is
exactly the patch length and that re-entry at `VA+len` is instruction-aligned.

**Why:** the `.github/copilot-instructions.md` MANDATORY SECOND OPINION rule - every new
cave body / trampoline / patch encoding gets the vendor toolchain's verdict (length,
alignment, decode) before flashing; catches the class of bugs where our hand spec
decodes a form differently from the chip's own tools (ch. 34 §34.12).

**Requires:** a clone of `pi32v2-isa` (default `../pi32v2-isa`), Python ≥ 3.11, and -
for `decode`/`encode`/`site` - a fetched toolchain (`python3 tools/jl_oracle.py fetch`,
user's call; or set `PI32V2_TOOLCHAIN`). Degrades with a clean message when absent.

```bash
python3 tools/jl_oracle.py status
python3 tools/jl_oracle.py fetch
python3 tools/jl_oracle.py site 0x01E5B22A:40238000 --image=work/app_dec.bin
python3 tools/jl_oracle.py decode 40238000 40208000
python3 tools/jl_oracle.py encode "r0 = 3" "pc = [sp++]"
```

---

## 5. General binary inspection

Small dependency-free helpers used throughout the effort. All take file paths and print to
stdout.

### 5.1 `analyze.py`

Structural analysis of firmware images: entropy, index of coincidence, byte histogram,
per-4K-block entropy, repeating-XOR period scan, duplicate 16-byte block detection.
The first tool run on every new artifact; high entropy ⇒ encrypted/compressed, the 4K
histogram reveals region structure.

```
python tools/analyze.py [files...]     # defaults to the BIN/ + FW/ inventories
```

### 5.2 `strings.py`

ASCII **and UTF-16LE** string extraction with a built-in keyword filter (firmware,
upgrade, AES, CRC, BK4819, TIDRADIO, USB, bootloader, …). This is how the `JL_FW` magic,
`JL_A2DP_SRC`/`JL_HFP_AG` roles and the `+SPP=` protocol hints were first spotted.

```
python tools/strings.py <file> [filter|all] [minlen]    # default mode filter, minlen 6
```

### 5.3 `region.py`

Dump all printable strings within a specific file offset range — the quick way to read a
known region (e.g. the VM area at `0xC9000`) without filtering the whole file.

```
python tools/region.py <file> <start> <end> [minlen]    # hex ok, minlen default 4
```

### 5.4 `hexdump.py`

Classic hex+ASCII hexdump of an arbitrary byte range.

```
python tools/hexdump.py <file> <start> <end>            # hex ok
```

### 5.5 `headers.py`

Print head/tail (64 bytes each, hex+ASCII) of **every** file in `BIN/` and `FW/`. This is
what revealed the byte-identical 64-byte headers, the `JL_FW` trailer, and the per-version
checksum bytes. No arguments — it scans the repo layout itself.

```
python tools/headers.py
```

### 5.6 `pedump.py`

Minimal PE header / section / data-directory dumper with per-section entropy — no external
deps. Used to triage the official Windows updaters (`updata.exe`, `UpdateApp.exe`): detect
UPX packing, find the CLR directory (the CPS is .NET), locate resources.

```
python tools/pedump.py <exe>
```

---

## 6. Bluetooth test rig (Linux)

Scripts that ran on a Linux box (BlueZ) to talk to the radio over Bluetooth during the
live experiments of Findings §9A. They require root (except `bt_audio_check.sh`), Python 3
with `AF_BLUETOOTH` sockets, and `bluetoothctl`. **Do not stop PipeWire** when using the
SPP/HFP tools — the radio needs *some* profile to consider itself connected (§9A.21).

Connection model that finally worked (§9A.17): make the PC a *discoverable headset* and
let the **radio** initiate. The radio's SPP endpoint is RFCOMM **channel 2**; HFP is
channel 6.

### 6.1 `bt_be_headset.sh` ⭐

**What:** Makes the Linux box present itself as a discoverable Bluetooth **headset** and
auto-accepts inbound pairing/connections. Sets Class of Device `0x240404` (wearable
headset), turns BLE advertising **off** (essential — LE identity hides the CoD), sets the
system alias (advertised name), and runs an auto-confirming agent.

**Why:** outbound scanning for the radio proved unreliable (its BR/EDR endpoint appears in
a tiny burst and its BLE identity rotates — §9A.14). Letting the radio connect to *us* is
the working direction. **The advertised name selects the audio routing mode** (§9A.22):
`TID-MIC-EAR`/`TID-MIC` = full duplex, `TID-PTT…` = TX only, unrecognised = the radio's
own mic feeds TX. The peer caches the name at pairing time — re-pair on both sides after
changing it.

**Usage:**

```bash
sudo ./tools/bt_be_headset.sh "<advertised name>" [class-of-device]
```

| Argument | Meaning |
|---|---|
| `"<name>"` | Advertised name (system alias), e.g. `"TID-MIC-EAR"`. |
| `[CoD]` | Optional Class-of-Device override (default `0x240404`). Use `0x5a020c` (phone) when impersonating an Audio Gateway so an HF accessory (the TIDRADIO PTT button) will connect to us — pair with `bt_ag_capture.py`. |

### 6.2 `bt_spp_hold.py` ⭐⭐

**What:** Holds the SPP link (RFCOMM ch. 2) open to the radio for as long as you want —
which keeps the radio in "connected" state even with no audio profile up — and provides
interactive PTT. **Use this instead of `bt_spp_ptt.py` for anything beyond a single shot**
(a one-shot tool makes the radio connect and immediately disconnect).

**Usage:**

```bash
sudo python3 tools/bt_spp_hold.py <mac> [options]
```

| Argument / option | Meaning |
|---|---|
| `mac` | Radio's Bluetooth MAC. |
| `--channel=N` | SPP RFCOMM channel (default 2). |
| `--hold=SEC` | Seconds to hold PTT for a one-shot press (default 3). |
| `--gap=SEC` | Idle seconds between presses in `--cycle` mode (default 5). |
| `--cycle` | Automatically cycle press/release instead of prompting. |
| `--idle` | Just hold the link open and send **nothing** — keeps the radio connected unattended without ever keying TX; needs no terminal. |
| `--no-double-release` | Send release once instead of twice (the real button sends `R` twice). |

Interactive keys at the prompt: `Enter` = press/hold/release, `p` = press and hold,
`r` = release, `s` = link status, `q` = release then quit cleanly.

Note the protocol asymmetry (§9A.24/25): we send `+SPP=P`/`+SPP=R`; the radio sends back
`AT+MPTT=1/0` as an **RX squelch indicator** — it is not a command to send.

### 6.3 `bt_spp_ptt.py`

**What:** One-shot sender of the real PTT protocol captured from a genuine TID-PTT
accessory (§9A.20): NUL-terminated `+SPP=P` / `+SPP=R` over **SPP** (not `AT+MPTT=1` over
HFP — that red herring cost weeks). Fire-and-forget, no handshake.

**Usage:**

```bash
sudo python3 tools/bt_spp_ptt.py <mac> [options]
```

| Argument / option | Meaning |
|---|---|
| `mac` | Radio's Bluetooth MAC. |
| `--channel=N` | RFCOMM channel of the SPP endpoint (default 2). |
| `--hold=SEC` | Seconds to hold PTT down (default 5). |
| `--gap=SEC` | Seconds idle between presses (default 5). |
| `--once` | Single press/release, then exit. |
| `--double-release` | Send release twice, mimicking the real button exactly. |
| `--listen` | Also print anything the radio sends back. |

By design it disconnects on exit — prefer `bt_spp_hold.py` (§6.2) for sustained testing.

### 6.4 `bt_ag_capture.py`

**What:** Inverts the problem: instead of guessing what a genuine TIDRADIO PTT accessory
sends, this PC pretends to **be the radio** (Audio Gateway) and logs everything the real
button says. Registers HFP-AG/HSP-AG SDP records, answers the SLC handshake so the
accessory proceeds to its real behaviour, snapshots the peer identity (name, class, UUIDs,
PnP vendor/product), and logs every byte both directions with timestamps. Unknown commands
are logged loudly — those lines were the entire point (they yielded `+SPP=P`/`+SPP=R`).

**Prerequisite (only for `--listen`):** bluetoothd compat mode
(`ExecStart=.../bluetoothd --compat`, restart, `chmod 666 /var/run/sdp`).

**Usage:**

```bash
sudo python3 tools/bt_ag_capture.py (--scan | --connect <MAC> | --listen) [options]
```

| Argument / option | Meaning |
|---|---|
| `--scan` | Scan for classic BT devices and exit — find the PTT button's MAC while it is in pairing mode. |
| `--connect=MAC` | Dial **out** to the accessory and act as its AG. **This is the correct direction for the PTT button** (it advertises and waits; the radio connects to it). |
| `--listen` | Wait for an inbound connection instead (correct direction for the radio itself). |
| `--channel=N` | RFCOMM channel. With `--connect`, probed automatically if omitted; with `--listen`, defaults to 6. |
| `--log=PATH` | Log file path (default `ag_capture.log`). |
| `--unknown-reply=ok|error` | How to answer unrecognised commands. `ok` (default) keeps the accessory talking so it reveals more; `error` mimics the real radio's rejection to observe the accessory's reaction. |
| `--no-sdp` | Skip `sdptool` registration (`--listen` mode only). |

### 6.5 `bt_hf_sim.py`

**What:** Minimal Hands-Free (HF) role simulator: raw RFCOMM AT channel + raw SCO PCM
(8 kHz/16-bit mono) straight against kernel BT sockets — deliberately **not** PipeWire/
oFono/BlueALSA, none of which let you inject a non-standard vendor AT command. Cycles
`AT+MPTT=1` + looping mp3 into SCO / `AT+MPTT=0` + silence, and plays the radio's returned
PCM live via `aplay`. Exploratory/best-effort — run `sudo btmon` alongside when something
doesn't connect.

**Why:** this is the rig that proved `AT+MPTT=1` is parsed and actively rejected by the
radio (§9A.15/16), and that mapped the radio's RFCOMM channels when SDP stays silent.

Prerequisites (Ubuntu): `bluez bluez-utils ffmpeg alsa-utils`; pair/trust the radio first;
stop PipeWire user services to avoid races (unlike the SPP tools, this one grabs HFP
itself).

**Usage:**

```bash
sudo python3 tools/bt_hf_sim.py <mac> <mp3> [options]
```

| Argument / option | Meaning |
|---|---|
| `mac` | Radio's Bluetooth MAC. |
| `mp3` | Mp3 to loop as the simulated mic input (ignored with `--at-only`). |
| `--channel=N` | HFP-AG RFCOMM channel (auto-detected via `sdptool` if omitted). |
| `--on=SEC` | Seconds of `AT+MPTT=1` + audio per cycle (default 10). |
| `--off=SEC` | Seconds of `AT+MPTT=0` + silence per cycle (default 10). |
| `--no-mptt` | Don't send the vendor commands — use when validating the rig against a normal phone (which answers ERROR); the audio cycle still runs. |
| `--at-only` | Only open the RFCOMM AT channel and cycle `AT+MPTT`; don't touch SCO/audio. Lets PipeWire keep the HFP audio path while the vendor command is injected alongside. |
| `--no-slc` | Skip the SLC handshake — for use with `--at-only` when PipeWire already established the SLC. |
| `--probe-channels` | Brute-force probe which RFCOMM channels accept a connection, then exit. Use when `sdptool browse` returns nothing (this radio ignores SDP browse). |

### 6.6 `bt_audio_check.sh`

**What:** Diagnoses why radio audio is (or isn't) reaching the PC's speakers. Checks the
whole chain: PipeWire/WirePlumber running, HF/sink role endpoints registered with BlueZ,
profile connections, etc. Explains the two audio paths (A2DP sink = one-way high quality;
HFP HF = two-way SCO, needed for PTT mic audio) and the SPP red herring — if the radio
only says "Connected" once SPP is up, that means PipeWire did **not** take the audio
connection.

**Run as your user, NOT root** — PipeWire is a per-user service and invisible from root.

**Usage:**

```bash
./tools/bt_audio_check.sh [radio-mac]
```

### 6.7 `bt_wait_and_pair.sh`

**What:** One-command PC↔radio pairing, **both directions**. Rewritten 2026-10-07 around the
proven `bt_be_headset.sh` mechanics: makes the PC discoverable + pairable as a classic
audio device — BLE advertising off (else the radio latches the LE identity, §9A.17), CoD
`0x240404` (re-applied; profile registration resets it), `agent NoInputNoOutput` (Just
Works — this is what auto-rejected passkey 888531 in the E1 capture: no agent was
registered), `system-alias <name>`. With a MAC given it ALSO scans outward and fires
`pair` the instant the radio's classic endpoint appears, removes any stale bond first,
and answers leftover confirmation prompts with `yes`. Exits on `Pairing successful`.

**Name → mode** (§9A.22 — the radio caches the name at pairing time; rename = re-pair
both sides): default `TID-PTT-PC` → mode 1 (BT button, `+SPP=P` keys TX, RX on speaker);
`TID-MIC-EAR` → mode 4 full duplex; unrecognised → RX only, radio's own mic for TX.

**Usage:**

```bash
sudo ./tools/bt_wait_and_pair.sh                       # be discoverable only
sudo ./tools/bt_wait_and_pair.sh 0B:FF:59:E8:85:92     # + outward pair too
sudo ./tools/bt_wait_and_pair.sh 0B:FF:59:E8:85:92 TID-MIC-EAR
# then: radio BT menu -> BT Pairing -> select the PC's name (auto-accepted)
```

---

### 6.8 `bt_multipoint_probe.py`

**What:** Phase-0 experiment for the dual-device goal (headset + TID-PTT button at the
same time). Connects SPP (ch 2, button role) and holds it, then attempts HFP (ch 6)
while held; then the reverse order. Optional `--ptt-hold` presses PTT (sends
`+SPP=P`/`+SPP=R`) during both orders. Prints one verdict:
`MULTIPOINT OK` / `KICK-ON-CONNECT` / `SECOND LINK REFUSED` (with the EBUSY caveat).

**Why:** decides whether the JieLi stack accepts two concurrent ACL links *before* any
flashing. See [§9B.6](../findings/22-bluetooth-7-multipoint-architecture.md#9b6-phase-0-live-probe-decides-everything-no-flashing).

**Usage:**

```
sudo python3 tools/bt_multipoint_probe.py <radio-mac> [--hold 2] [--ptt-hold 3] [--no-hfp]
```

Run on the Linux box with the radio paired (and preferably the only paired host).

**Result 2026-10-01:** `MULTIPOINT OK` at profile level (SPP+HFP concurrent, PTT keys
with both up, both orders) — but note both legs come from one host = one ACL link.
The follow-up two-ACL tests showed **kick-on-connect** (real headset joining while
`bt_spp_hold.py` holds SPP evicts the host) and, in reverse (headset first, then
`bt_spp_hold.py`), `[Errno 112] Host is down` — the radio is not connectable at all
while a device is connected. Policy: one active device; radio-initiated joins evict;
incoming connections are refused at the page level. The ceiling is the app's
single-active-device policy, not the stack.
Details: [§9B.6.1](../findings/22-bluetooth-7-multipoint-architecture.md).

### 6.9 `bt_ptt_emulator.py` ⭐

**What:** software TID-PTT button — a PC/BlueZ RFCOMM **SPP server on channel 2** that
reproduces the real button's behavior and quirks (ch. 38/39): advertises name
`TID-PTT000000-E` (`--name` to override; keep the `TID-PTT` prefix — the radio's
classifier is name-based) with CoD `0x240404`, **never pages** (pure peripheral like the
real button), sends `+SPP=P\x00` on press and the double `+SPP=R\x00` on release
(§9A.20), and **drops the whole ACL when the radio closes the SPP channel** (the button
quirk that killed the R-series teardown paths) — suppress with `--hold-acl` to emulate a
patched button (ch. 39 §39.6 step 2.4b). Interactive keys `Enter`/`p`/`r`/`s`/`q` plus
`--cycle HOLD GAP` auto mode; logs everything the radio sends (`AT+MPTT` notifications).
Setup (`btmgmt power on/name/class` + `hciconfig hci0 piscan`) runs automatically;
skip with `--no-setup`.

**Why:** Phase 1.2 of the [two-device master plan](../findings/39-two-device-master-plan.md)
— every Route A/B patch must be exercised against this emulator (with `btmon`) before it
touches a radio image, and the emulator itself is validated against the real button on S1
(identical kick + rejoin signature on btmon).

**Usage:**

```
sudo python3 tools/bt_ptt_emulator.py [--name TID-PTT000000-E] [--cycle 1 4] [--hold-acl] [--no-setup]
```

Then dial it from the radio (menu Connect / auto-reconnect), exactly like the real button.

### 6.10 `bt_ptt_channel_probe.py`

**What:** enumerates a peer's **full RFCOMM channel map** — unlike
`bt_ag_capture.py` (which stops at the first opener), it **keeps every opening channel
connected**, holds them for `--hold` seconds while you press the button, then reports
per channel: open? bytes seen? `+SPP` events decoded? Closes all sockets at once at the
end so the button's drop-ACL-on-SPP-close quirk (§38.1) can't fire mid-test.

**Why:** P0.2 Run A found the button opens ch **10** in pairing-blink and ch **2**
bonded/idle (ch. 39 §39.4) — "open" ≠ "talks", and the rest of the map is unknown.
Run once bonded/idle and once right after a blink to compare the two states.

**Usage:**

```
sudo python3 tools/bt_ptt_channel_probe.py <mac> [--channels 1-30] [--only 2,10] [--hold 10]
```

---

## 7. Verification & regression suites

Both suites run **from the repo root** and exit non-zero on any failure. Run them after
any change to `patch_h3plus_firmware_bluetooth.py` (or its patch-site tables) before flashing anything.

### 7.1 `verify_cli.py`

**What:** The CLI matrix — self-contained end-to-end cases driving the real
`python tools/patch_h3plus_firmware_bluetooth.py ...` command line against `Dumps/dump_internal.bin`
and writing `work/cli/<name>.bin`: all ten unique `--PTT2`/`--OD-PTT` combinations
in both option orders (the direct-rewrite model builds every pair of distinct actions,
including BT-PTT2), case-insensitivity (`--ptt2=ptt`), value aliases (`OD_PTT`, `BTPTT`,
`BT PTT`, `BTPTT2`, `BT PTT2`), `--bluetooth-mode` aliases (`--bt`, `-b`), the main-PTT
restrictions (including `--PTT=BT-PTT2`), and every rejection path (same-action pairs,
bad action values) with expected exit codes. Also checks that equivalent spellings produce
**byte-identical** outputs (hash comparison) and that `--show` on a patched image reports
no `UNKNOWN`. Generated images are removed when all cases pass. Pure stdlib — runs the
same on Windows, Linux and macOS (port of the former `verify_cli.ps1`).

**Why:** catches CLI regressions (validation gaps, alias breakage, non-determinism) that
the byte-level suite below can't see.

**Usage:**

```bash
python tools/verify_cli.py     # prints one line per case, "FAILURES: N" last
```

### 7.2 `verify_actions.py`

**What:** The byte-level suite — **self-contained**: it builds all 20 ordered
`(--PTT2, --OD-PTT)` pairs itself (into `work/verify/`, removed on success unless
`--keep`) and checks each against the tables imported from `patch_h3plus_firmware_bluetooth.py`
itself: the duplex site, both main-PTT scanner sites, the rewritten press bodies
(`_pf_body7` / `_pf_body8`), the 32-byte release dispatch (`_pf_release`), the native
`tbb` table, the BT-PTT2 trampoline (`pfhandler` @`0x01E794DA`) and code cave (`pfcave`
@`0x01EA76DE`, including that the cave handler reproduces the stock tail bytes and calls
the TX-start routine), the string rewrites ("OD PTT"/"PTT" tails, RU "Нет"/"НЕТ", "BT PTT"
/ "BT PTT2"/"BT2" placement), all nine PF S Press language lists rendering the expected
labels, that the **changed-byte set equals exactly the expected patch set** (no collateral
edits), idempotency (rebuilding a patched image writes nothing), and `--show` cleanliness.
Plus the refusal cases: same-action pairs, `--PTT=PTT2`/`OD-PTT`/`BT-PTT2`, and images
carrying the obsolete swap model (swapped `tbb` table). Currently **784 checks, 0
failures**.

**Why:** proves the patches are *functionally* correct at the instruction/label level,
not just that the tool ran. Complements `verify_cli.py`: that one tests the CLI, this
one tests the emitted bytes.

**Usage:**

```bash
python tools/verify_actions.py          # builds + verifies, cleans up on success
python tools/verify_actions.py --keep   # leave work/verify/ images for inspection
```

---

## 8. Typical workflows

### Patch firmware for BT-mic PTT and flash it minimally

```bash
python tools/patch_h3plus_firmware_bluetooth.py BIN/TD-H3-PlusV1.0.50.bin --show          # verify version
python tools/patch_h3plus_firmware_bluetooth.py BIN/TD-H3-PlusV1.0.50.bin work/patched.bin --sectors=work/sect
# → flash only the exported sectors with jl-uboot-tool (commands are printed)
```

### Decrypt any archived firmware version for analysis

```bash
python tools/jl_sfcenc.py BIN/TID-H3-PlusV1.0.45.bin work/app_1045.bin --key=0xF181 --start=0x5000 --end=0xC8FE0
python tools/strings.py work/app_1045.bin all 8 > work/str_1045.txt
```

### Read a function around a flash address

```bash
python tools/pi32dis.py work/app_dec.bin --flash 0x083C40 --count 40
python tools/xref.py work/app_dec.bin 0x01E72C3C          # who calls the audio-path setter?
```

### Live BT test session (Linux)

```bash
sudo ./tools/bt_be_headset.sh "TID-MIC-EAR"        # PC becomes the headset; radio initiates
./tools/bt_audio_check.sh <radio-mac>              # (separate shell, non-root) audio sanity
sudo python3 tools/bt_spp_hold.py <radio-mac>      # hold SPP, interactive PTT
```

---

## 9. Ghidra pi32v2 decompile ⇒ compile route

Ghidra ≥ 11 with the [ghidra-jieli](https://github.com/quarkslab/ghidra-jieli)
processor module (SLEIGH, language `pi32v2:LE:32:default`) decompiles the
decrypted app; the JieLi LLVM toolchain recompiles the result. Verified
end-to-end 2026-10-03 — findings [ch. 25](../findings/25-ghidra-decompile-compile-route.md).

**Install (one-time):** copy the module into the Ghidra tree — Ghidra loads it
as a processor module with no build step (the shipped `pi32v2.sla` works
unchanged on Ghidra 12.1.4 / Java 25):

```bash
cp -r ../ghidra-jieli ../ghidra_12.1.4_PUBLIC/Ghidra/Processors/JieLi
```

### 9.1 `ghidra/MoveBlock.java`

Headless `BinaryLoader` ignores `-loader-"Base Address"` (Ghidra 12 prints
*“Skipping unsupported …”* and loads at 0). Import raw, then this pre-script
moves the block to **VA 0x01E00000** (= app offset 0).

### 9.2 `ghidra/SeedFunctions.java`

A raw import has no entry points, so auto-analysis finds nothing. This
pre-script does the `findva.py` trick inside Ghidra: every 2-byte-aligned LE
word pointing back into `[0x01E00000, 0x01EC4000)` gets a function (≈6.5 k),
plus the well-known BT seeds. Standard analyzers propagate afterwards; the
whole 784 KiB app imports + analyzes in ~2 minutes.

### 9.3 `ghidra/DumpDecompiled.java`

Post-script: `DumpDecompiled.java <outDir> [addr …]` writes one `.c` per
function (defaults to the BT-research set).

Full import recipe (from the repo root):

```bash
../ghidra_12.1.4_PUBLIC/support/analyzeHeadless work/ghidra_proj h3plus \
    -import work/app_dec.bin -processor pi32v2:LE:32:default -cspec default \
    -scriptPath tools/ghidra -preScript MoveBlock.java -preScript SeedFunctions.java \
    -postScript DumpDecompiled.java work/ghidra_out
```

### 9.4 Round-trip example

`ghidra/rt_is1t2.c` re-implements the two decompiled one-liners
(`is_1t2_connection` @`0x01E1787C`, `set_conn_num` @`0x01E182B0`). Build and
splice into a **decrypted-app-free** full image:

```bash
TC=../jieli-linux-toolchains-20250324.1/pi32v2/bin
$TC/clang -target pi32v2 -mcpu=r3 -Oz -c tools/ghidra/rt_is1t2.c -o work/roundtrip/rt_is1t2.o
$TC/objcopy -O binary -j .text work/roundtrip/rt_is1t2.o work/roundtrip/rt_is1t2.bin
python3 tools/ghidra/splice_rt.py <in.bin> <out.bin> work/roundtrip/rt_is1t2.bin
```

`splice_rt.py` context-checks both sites (stock bytes), splices, re-encrypts
(via `jl_sfcenc`), and verifies the crypto round-trip. The spliced image
re-decompiles to **byte-identical C** (fixed point, §25.5). Regenerate the
blob from the `.c` rather than committing binaries.

### 9.5 Full-app disassembly & decompilation tree — `disassemble_app.py` + `ghidra/DumpAll.java`

One command turns the decrypted app into a browsable `disassembled/` tree —
decompiled C for **every** function (Ghidra `ParallelDecompiler`, all cores),
per-function assembly, a linear listing, and function/symbol/string indexes:

```bash
python3 tools/disassemble_app.py                 # input defaults to work/app_dec.bin
python3 tools/disassemble_app.py BIN/TD-H3-PlusV1.0.50.bin   # full image: auto-decrypted
# options: --out DIR (default disassembled/) --ghidra DIR --project DIR --no-linear
```

| Output | Contents |
|---|---|
| `disassembled/decompiled/<addr>_<name>.c` | one file per function (~6.5 k) |
| `disassembled/decompiled_all.c` | concatenated — grep-friendly |
| `disassembled/disasm/<addr>_<name>.asm` | per-function assembly (Ghidra listing) |
| `disassembled/full.lst` | linear disassembly via `pi32dis.py` |
| `disassembled/functions.txt` | `addr size name` index |
| `disassembled/symbols.txt` · `strings.txt` | symbol table · defined strings (VA + flash) |

**`disassembled/` is gitignored on purpose** — it is derived from
user-provided firmware and never published; regenerate instead of curating.
The driver refuses to overwrite a directory without its
`.h3plus-generated` marker. Ghidra projects land in `work/ghidra_disasm_proj/`
(scratch). `DumpAll.java` is the post-script that does the dumping
(`<outDir>` as its only script arg). Findings:
[ch. 25 §25.8](../findings/25-ghidra-decompile-compile-route.md).

---

## 10. USB bootloader client — `jl_hidboot.py` ⭐

**Linux only, root** (opens `/dev/hidrawN` — the one deliberate Linux coupling
outside the BT rig, same class as §6). Client for the H3 Plus **OEM uboot**, which
is the JieLi official [fw-Bootloader](https://github.com/JieLi-Tech/fw-Bootloader)
speaking the "JL SU" upgrade protocol over **USB HID** (`4c4a:4155`). This is the
recovery/reflash path that works **even when the flashed app has no download-mode
combo handler** — it was built and hardware-verified 2026-11-07 after the ch. 32 P1
SDK image (which has no PTT combo) left the radio unreachable by
`jl-uboot-tool`/`/dev/sg` flows. Full protocol derivation:
[ch. 32 §32.10.2](../findings/32-sdk-rebuild.md).

### Entering HID mode

**PTT + 1 + power-on** → `Jieli Technology USB Composite Device` (`4c4a:4155`) on
USB, bound to `/dev/hidrawN`. (Normal `PTT+3` from the stock/OEM app sets a VM
flag and yields the SCSI `/dev/sg` UBOOT1.00 face instead — that combo is
*app-level*; only the OEM app implements it. The HID face is uboot-native.)

### Usage

```bash
# read-only handshake + zone info + first 4x4K CRCs (safe, do this first)
sudo python3 tools/jl_hidboot.py info

# read-only mapping test: chip FLASH_CRC vs a local 1MiB image
# (matches crc16-XModem of the ENCRYPTED bytes at 0x5000+addr)
sudo python3 tools/jl_hidboot.py crcfile work/ch32_p1.bin 0 4

# FLASH the app area (flash 0x5000..0xC9000, 196 sectors; VM untouched),
# verify every block by CRC, reboot — USER action, prints plan first
sudo python3 tools/jl_hidboot.py restore work/ch30_e7ref.bin --yes

# just reboot out of HID mode
sudo python3 tools/jl_hidboot.py reboot
```

### Protocol notes

* 64-byte HID reports; frame `AA 55 | cmd_len u16 | body | crc16 u16`, body
  XOR-encrypted with u32 key `12345678` (`4E 61 BC 00`, stock — TID did not
  change it), crc16 = XModem over sync+len+encrypted body.
* Commands: `C0` INIT (`app_dir_head` → addr 0 == flash `0x5000`), `C1` CHECK
  (sdk_id `0x12345678`), `C2` ERASE, `C3` WRITE (≤40 B data/packet), `C4`
  FLASH_CRC, `CA` REBOOT. **No READ command** — verify via CRC only; the chip
  CRCs the raw (SFCENC-encrypted) flash bytes.
* Official write quirk replicated: per 4K sector — erase, write bytes
  `32..4096`, then `0..32` last.
* Custom apps can request this mode in software: write
  `{'u','b','o','o','t',0x5A,'s','t'}` to the NV_RAM list + reset
  (§32.10.2) — implement in any image lacking a PTT combo.

### Field history

* 2026-11-07 — handshake + CRC mapping verified vs `work/ch32_p1.bin` (4/4 blocks
  byte-exact); `restore work/ch30_e7ref.bin` **PASSED**: 196/196 sector CRCs
  verified, radio rebooted to the E7 daily driver from the P1 SDK image.

### USB_KEY dongle firmware — `jl_usbkey_dongle.py`

**RP2040 MicroPython firmware** (not a host tool — the one deliberate exception to
the stdlib rule; it runs ON the dongle MCU). Implements the JieLi MaskROM USB_KEY
download-mode entry for devices with no firmware-side boot combo — built for the
TID-PTT puck (findings/39 §39.13, Route A step 2.1, UNTESTED). Protocol
(kagaimiq/jielie `isp/usb/usb-key.md`): send `0x16EF` MSB-first, **D+ = clock,
D- = data**, ~50 kHz, repeatedly until the chip ACKs by holding BOTH lines low
1–2 ms; then pulse D+ low 10 µs every 1 ms (SF-alike so the chip's PLL
calibration sees a clean 1 ms cadence) until the chip pulls D+ low ≥2 ms, and
only THEN connect the PC side of the bus (2× SPST analog switch gated by GP2 —
manual hot-plug is too slow for the chip's watchdog window). Wiring: GP0=CLK and
GP1=DATA, open-drain, external 4.7 kΩ pull-ups to 3V3 on the target-side node
(internal 20 kΩ pull-ups give false-ACK dividers against the chip's 15 kΩ
pulldowns); GP25=LED (blink=streaming, solid=PC connected). Copy to the board as
`main.py`. First-contact procedure = card P2.1 (ch39 §39.13): stream key → power
puck → record enumeration VID:PID (puck MaskROM face UNKNOWN, not necessarily
`4c4a:4155`) → `jl_hidboot.py info` / jl-uboot-tool read-only. **SWITCHLESS mode
added 2026-11-21** (`SWITCHLESS = True`): the field-proven simpler topology
(findings/38 §38.26-1) — PC permanently parallel on D+/D−, no analog switch, GP2
unused; after ACK the dongle releases the lines and the host's real 1 ms SOF packets
calibrate the chip (PC MUST be attached before target power-on). Also fixed: missing
`sleep_us` import (NameError on first packet).

## 11. `jl_rt_asm.py` — provable asm round-trip (image ⇄ asm text)

Pipeline for the asm-level edit route (findings/32 §32.11): wraps a raw app
plaintext into a minimal ELF32 (machine 0xF1) so the official JieLi objdump
decodes it, disassembles, then iterates assemble→re-decode until the output is
**BYTE-EXACT**: identical sizes, identical instruction text, and identical
bytes. Items whose re-encoding differs from stock (same text, different legal
encoding — hardware-visible bits objdump text does not show; 14,430 such items
on this image, which is why a mere text fixed point flashed DEAD) are pinned
as raw `.short` stock words. Data/garbage regions emit raw `.short` words;
>4-instruction displayed it-blocks and `} else {` blocks get their header
pinned raw (hardware it-blocks predicate ≤4 instructions). State persists in
`<tag>.pinned` / `<tag>.dropc` and seeds across images.

```bash
python tools/jl_rt_asm.py wrap work/app_dec.bin app.elf      # raw -> ELF32 0xF1
python tools/jl_rt_asm.py dis app.elf app_dis.txt            # objdump -D -j .text
python tools/jl_rt_asm.py round app_dis.txt 0x1e00100 0x1e0C4000 full   # self-heal loop
python tools/jl_rt_asm.py bin full.elf full_text.bin         # objcopy -j .text
```

Toolchain dir via env `JIELI_TC` (default the 20250324.1 Linux toolchain).
Verified 2026-11-08: BYTE-EXACT OK on the E7-ref daily driver app body —
`e7rt2_text.bin` 0 byte diffs vs stock; packaged image == `work/ch30_e7ref.bin`
across the whole strict flash region (VM pairing bytes aside). Editable source
lives at `work/rt/e7rt2.s`.
Editing workflow: modify instruction text lines in `<tag>.s` (keep sizes or use
labels), re-run `round`, then `bin` + `work/ch32_p2_pack.py` to package.

---

## 12. `jl_jlfs.py` — JLFS resource-chain extractor

Pure-stdlib reader for the JLFS resource chain that trails `app.bin` in the
decrypted app region (findings [ch. 40](../findings/40-radio-jlfs-filesystem.md)).
Our image uses the 16-byte-entry variant: `[u32 data_crc][u32 data_off]
[u32 block_size][u8 flags][u8 resvd][u16 index][name:16]`, blocks contiguous —
not the 32-byte form in the community `fwunpack_newfw.py` (which fails on it).

```bash
python3 tools/jl_jlfs.py work/app_dec.bin                 # list chain + parse config.dat
python3 tools/jl_jlfs.py work/app_dec.bin work/jlfs_out   # also extract files
python3 tools/jl_jlfs.py work/app_dec.bin --tones         # tone-name resource table
```

Output on the H3+ v1.0.50 app: `cfg_tool.bin` (969 B: BT name `TD-H3 Plus`,
PIN `1234`, BLE name `H3_Plus_BLE`, cfg_tool audio tables), `eq_cfg_hw.bin`
(1149 B), `config.dat` (336 B, JCRT TLV: `ver_info`, `ver_info_ext`,
`reset_io`, `pilot_lamp_io`, `link_key`, `power_io`), `md5.bin` (MD5 of
`app_dec[0x100:0xC2C60]` — verified). No `tone/` files: the tone table names
393 audio resources, but the audio volume is not in the dump (open question,
ch. 40 §40.7).

**Update 2026-12-09 (ch. 40 §40.13 — CLOSED):** the audio volume WAS reachable —
the ch. 44 `--nor-dump` v11 dump of res_nor `[0x100000,0x300000)` contains a
`nor_sdfile`/JLFS volume named "tone" (32-byte-entry format, 79 files, 2.82 MiB:
71 WAV + 4 wtg + 1 SBC; `index.idx` = TIDX container with the 78-label bilingual
prompt table). **`jl_jlfs.py` does NOT parse it** — different volume format;
extraction was ad-hoc python over the capture payload → `work/ch40_resnor/` +
`MANIFEST.txt`. ★ The volume EXCEEDS the 2 MiB dump window (20 files beyond
`0x300000`) — v11.2 window-widen proposal, ch. 44 §44.23 addendum.
