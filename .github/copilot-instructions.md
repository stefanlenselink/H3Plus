# copilot-instructions.md — TIDRADIO H3 Plus Firmware RE

Instructions for AI coding agents working in this repository. Read this before making
changes. It is distilled from `README.md`, `ARTIFACTS.md`, `findings/` (36 files),
`tools/Tools.md`, and the verified working practices of this project.

## What this repository is

Reverse-engineering notes, Python tools, and a firmware patcher for the **TIDRADIO
H3 Plus** handheld transceiver (JieLi BR23 / AC635N SoC, pi32v2 CPU, Beken BK4819 RF).
Both firmware encryption layers are broken; the Bluetooth stack is mapped; a 3–5 byte
patch makes any BT headset's mic the PTT transmit source, hardware-confirmed.

- **License:** MIT, © 2026 Stefan Lenselink (`LICENSE.md`). Every file in `tools/`
  carries an SPDX MIT header (Python: AFTER the module docstring; see `tools/jl_sfcenc.py`).
- **No firmware is published here, ever.** `BIN/`, `FW/`, `Dumps/`, `work/` are
  user-provided and gitignored in spirit — never commit firmware images, dumps, or
  derived binaries. Never add the vendor ZIPs at the repo root to any deliverable.
- **⚠️ ABSOLUTE RULE — THE STOCK UBOOT (flash `0x0000–0x4FFF`) MUST SURVIVE EVERY
  IMAGE WE BUILD OR FLASH.** Every image must contain the OEM uboot byte-identical to
  `Dumps/dump_pre_ch30.bin`, and no flash operation may ever write that region. The uboot
  is the ONLY way back into the chip: **PTT + 1 + power-on -> HID mode ->
  `python3 tools/jl_hidboot.py`** (findings/32 §32.10.2, hardware-verified restore) is the
  ultimate recovery fallback and works no matter which app — or no app — is installed.
  The H3+ cannot be opened, soldered, JTAGged or externally flashed: corrupting the uboot
  region = UNRECOVERABLE BRICK. Stage scripts and packagers must assert uboot-region
  equality with the stock dump before writing anything.
- All documentation, code, and analysis in this repo is AI-produced; the human runs
  tools, flashes the radio, and reports results. Keep that division: propose, don't flash.

## Repository layout

| Path | Contents |
|---|---|
| `findings/Findings.md` | **Index** of 35 numbered chapters; old §9A.x/§12A.x section numbers preserved inside chapters |
| `findings/08–13-*.md` | The Bluetooth effort (§9A.1–9A.50) |
| `findings/22-bluetooth-7-multipoint-architecture.md` | §9B: dual-device/multipoint analysis |
| `findings/23-bluetooth-8-bt-ptt2.md` | §9C: BT-PTT2 (BT mic on VFO B) — trampoline + code cave design, **hardware-confirmed 2026-09-30** |
| `findings/24-jieli-ecosystem-sdk-toolchain.md` | §24: SDK/toolchain/packager ecosystem — ufw table, SFCENC registers, stack 1拖2 multipoint, official-objdump validation, flash map |
| `findings/25-ghidra-decompile-compile-route.md` | §25: Ghidra 12 + ghidra-jieli decompile ⇒ compile route — headless import recipe, pointer-scan seeding, round-trip fixed-point proof, JieLi clang `-target pi32v2 -mcpu=r3 -Oz` |
| `findings/26-bluetooth-9-eviction-decision.md` | §26: the eviction decision located — app kick `0x01E5B22A` → controller-queue relay `0x01E22890`; multipoint options analysis |
| `findings/27-firmware-2slot-stack-controller-wall.md` | §27: 2-slot stack course-correction + the E1–E11 experiment log; **§27.19: NOP route exhausted, rollback to E7 prepared** |
| `findings/28-sdk-forks-survey.md` | §28: `fw-AC63_BT_SDK` fork survey for the SDK-rebuild route (12 forks, tree/API data); **§28.7: full git-history deep-dive — commit-level proof no fork touches the BT libs, Linux-build gotcha catalog, native-Linux `isd_download`, entry-point question answered** |
| `findings/29-static-analysis-reference-map.md` | §29: consolidated reference map — every SDK btstack/controller function VA, RAM structure, all patch sites (stock→patched + verdict) and wire-protocol facts from the E1–E11 hunt |
| `findings/30-two-device-plan.md` | §30: **PLAN OF RECORD** — goal = one SPP command device (TID-PTT) + one HFP audio device (Jabra) connected simultaneously, either order (two-SPP never intended); full-image clean-baseline reflash protocol, per-experiment recording discipline, M1–M4 stage ladder with six detailed cards per stage, fallbacks F1–F4; **§30.14.14–17: root causes — `0x1A5F1` is the stack's RE-PAGE MAILBOX (presst poisoned R1-e*/R2-a); E7-ref bisect CONFIRMED the 2-byte cmd-5 handle test (accessory-incumbent survival) itself freezes the app press flow ⇒ targeted-kill-on-manual-press DEAD on stock app; §30.14.17: STABLE press-free TWO-DEVICE state characterized on E7-ref (TID-PTT first, Jabra pages in at its own power-on; crippling = app audio routing bound to first device); §30.14.18–19: routing chain FULLY DECODED (classifier `0x01E7EC28` name-only via `DAT_0000bf4c`, sole caller btstack dispatcher case 7 name-result; teardown 0xF0 sentinel; connect-complete setup block + mode tbh @`0x01E61270`: mode 1 = NO-OP exit) ⇒ UNIFIED MODEL: incoming join never classifies (H-name) → mode-1 no-op = the crippling; fix candidate `--incoming-mode3`; **§30.14.20: P6 = PASS (Jabra-alone mic/RX fine), P7 exposed incoming-join accepted only ONCE per radio boot (stuck-record suspect); discriminator moot — fix must set the byte at tbh time; R3 BUILT 2026-11-02 (§30.14.21): `--incoming-mode3` implemented (tbh hook `0x01E61270` + 54 B cave `0x01EA77F6`, byte==1 && both conn records inused → byte:=3), objdump + both suites green; image `work/ch30_r3.bin` `d9c35315…` = E7-ref + sectors `0x066000`+`0x0AC000` only; stage `work/ch30_r3.sh` + card `work/ch30_r3c.sh`; **§30.14.22 field run: Jabra paged in (S1a PASS), but after the Jabra powered off a loud ECHO LOOP = TID-PTT mic broadcast on the radio speaker (teardown/restore gap after the forced bind) + RX back on speaker; **FULL VERDICT FAIL §30.14.23: both-up TX stayed TID-PTT mic + RX total silence ⇒ forced mode-3 binds nothing (no HFP/SCO to incoming device, H-noprofile leading); echo latched until reboot; **STATIC CORRECTION 2026-11-02 (§30.14.24): ch. 11 identities recovered (`0x50398`/`0x503CA` = local mic/speaker enablers, flags `0xB476`/`0xB477`) + tbh table off-by-one FIXED (indexed mode−1: mode1→`0x614A0`, mode3/5→`0x6128C` — state paths, not binds); R3 silence+echo explained (forced path + no incoming SCO). teardown dump §30.14.25: restores mic/speaker enables + routing byte but NOT the RX-source ⇒ echo latch root cause; **R4 STATIC 2026-11-03 (§30.14.26): outgoing connect = `user_send_cmd_prepare(1, 6, addr)` (START_CONNEC_VIA_ADDR) @`0x01E60114` — profiles/SCO ride on it; incoming joins never post it. R4 = replay cmd 1 at tbh hook `0x01E61270` (byte unchanged, far path avoided). **R4 BUILT + FLASHED + FIELD-FAILED 2026-11-03 (§30.14.27-28): `--incoming-hfp` = tbh hook + 58 B cave posting cmd 1 (START_CONNEC_VIA_ADDR) for the joining addr `[sp+20]` with routing byte UNCHANGED + cmd-1 `is_1t2` bail NOP `0x01E17A2A`; objdump + both suites green; image `work/ch30_r4.bin` `9168ac96…` = E7-ref + 3 sectors `0x01C000`+`0x066000`+`0x0AC000` (56 B). FIELD: Jabra paged in but TX stayed TID-PTT mic + RX SILENT — the replay fires (S4a SCO disturbance) but opens no HFP/SCO to an already-connected ACL (cmd 1 is a DIAL command; same-address guard `0x01E16824` no-ops it); echo at first RX after Jabra-off ⇒ worse than E7-ref. NEXT: R5 static — profile-start command family (far-path 12/14/18/74, NEVER 5) replayed at incoming tbh.** R5 BUILT 2026-11-03 (§30.14.29–32): kick+redial design — `--incoming-redial` = tbh hook `0x01E61270` + 174 B cave `0x01EA7722` (ends exactly `0x01EA77D0`): byte==1 && both conn records inused → copy joiner BD_ADDR `[sp+20]` byte-wise into re-dial mailbox `0x1A5F1` (ODD cell) + HCI-Disconnect the joiner (find-conn `0x01E17420` → `0x01E07B08(h,0x13)`); dispatcher epilogue `0x01E2232E`→`0x01E21E46` posts cmd 1 = radio-originated dial (E6/P6-proven); loop guard; teardown `0xF0`+match → byte:=3; NO cmd-1 bail NOP; objdump + both suites green (static legacy-window recognition states — `find_app_start` gates on DEFAULT `build_patches()`); image `work/ch30_r5.bin` `dc4b2704…` = E7-ref + sectors `0x066000`+`0x0AC000` (158 B); stage `work/ch30_r5.sh` + card `work/ch30_r5c.sh` ready. NEXT: user flashes + card; verdict §30.14.33 — **FIELD-FAILED 2026-11-03: two-device STABLE, ZERO freezes anywhere, but audio never bound to the Jabra (TX TID-PTT mic + RX silence — same signature as R3/R4); kick+redial firing UNCONFIRMED; R6 STATIC PASS DONE 2026-11-03 (§30.14.34): all three suspects CLEARED — slot reads correct, epilogue event-0→cmd-1 dial confirmed (vendor arm `0x21C3E` only writer, NO clear), find-conn walks both records ⇒ R5 kick+redial FIRED; wall = **app struct `0x102F0` never re-pointed on stack-originated redial**. **R6a BUILT 2026-11-04 (§30.14.35): `--redial-bind` = the ONE-byte cave change (cave +73 `0x41→0x44`, loop-guard RET→DONE stamps byte 3 at our redial's connect-complete); objdump + both suites green (new STATIC `inchrdlbind` recognition state); image `work/ch30_r6a.bin` `62214f14…` = E7-ref + sectors `0x066000`+`0x0AC000` (= R5 + 1 byte @ flash `0xAC76B`); stage `work/ch30_r6a.sh` + card `work/ch30_r6ac.sh` ready; **R6a FLASHED + FIELD-FAILED 2026-11-04 (§30.14.36): stamp EXECUTED (S1a redial delay + S3 CLEAN teardown, no echo unlike R5) yet audio never bound (TX radio mic, RX speaker — 4th identical signature) ⇒ byte-3 at redial connect-complete is a STATE path, not a bind; S5 repair press REGRESSION (kicks both, nothing reconnects) ⇒ R6a must not ship. Wall CONFIRMED = app current-device struct `0x102F0` (byte/command-level tbh tricks exhausted). Routes: R6b re-point design pass / SDK rebuild (ch. 28) / ch. 25 compile route. Radio on R6a `62214f14`; daily-use rollback recipe = 2 sectors `0x066000`+`0x0AC000` from E7-ref `90bec320`.** **R6b BUILT 2026-11-04 (§30.14.37–38): `--redial-current` = guard branch at cave +72 `70 41`→`10 52` → new 90 B CUR window @`0x01EA77D0` entered at OUR redial's connect-complete: zero re-dial mailbox `0x1A5F1` (fixes S5 regression + releases P7), write the STACK current-device record (BD_ADDR `0xBF41..46` + valid `b[0xBF3A]|=0x40`; `is_current_device` `0x01E184D6` — offsets corrected), post `user_send_cmd_prepare(6 = READ_REMOTE_NAME, 6, joiner)` → btstack dispatcher event 5 → classifier `0x01E7EC28` self-stamps routing byte 3 on the app's own classification path (tbh table off-by-one also corrected: mode−1 indexed, mode 3 → `0x61784`, tbh = enabler switch only). Objdump pixel-perfect + both suites green (new `inchrdlcur` states + `inchrdlcurcave` site); image `work/ch30_r6b.bin` `7f2af259…` = E7-ref + sectors `0x066000`+`0x0AC000` (237 B); stage `work/ch30_r6b.sh` + card `work/ch30_r6bc.sh` ready. **UNTESTED — if goal-miss again, byte/command-level tbh route DEAD for good ⇒ SDK rebuild (ch. 28) / ch. 25 compile route.** Radio still on R6a `62214f14`.** **R6b FLASHED + FIELD-FAILED 2026-11-04 (§30.14.39): flash clean; goal-miss = 5th identical signature (TX TID-PTT mic + RX silence; CUR firing unconfirmed, no redial delay heard) + NEW regressions: S4 press-FREEZE (E7-ref never froze), S5 both-kicked + TX completely dead, S3c no re-join (P7 self-heal dead). ⇒ BYTE/COMMAND-LEVEL tbh ROUTE DEAD FOR GOOD — the app audio bind needs the FULL app-originated connect flow (task-level state machine writing struct `0x102F0`); five levers exhausted (force byte 3 / replay cmd 1 / mailbox re-dial / stamp at redial-complete / current-device write + cmd 6 name replay). R6b must NOT ship. Radio on R6b `7f2af259`; daily-use rollback = 2 sectors `0x066000`+`0x0AC000` from E7-ref `90bec320` (no script). ESCALATION (user's choice): SDK rebuild ch. 28 / ch. 25 decompile⇒compile route / ESP32 combo device (single ACL presenting SPP+HFP = §9B.6.1-proven stock happy path).** **ROUTE CHOSEN = ch. 25 decompile⇒compile (§30.14.40). R7 BUILT 2026-11-04 (§30.14.41–42): Phase A DECODED THE BIND — tbh hook lives in the bt-task main loop `FUN_01e60e44`; event case `0xB` = bind block @`0x01E61292` (b[0xB4FA]:=120, addr copy `[sp+16]→[sp+12]`, free `[0x102F0+0x280]`, `is_current_device` abort-if-2, `b[0x10E00]&1` abort, state `|=5`, 500 ms timer, post stack cmd `0x1E`); poster lives in precompiled btstack. `--redial-bind2` = CUR window @`0x01EA77D0` with new tail: R6b prefix (mailbox zero + current-device write) then **byte:=3 + payload synth + direct `goto 0x01E61292`** = stock bind runs in-task. Objdump pixel-perfect + both suites green; image `work/ch30_r7.bin` `575e593d…` = E7-ref + sectors `0x066000`+`0x0AC000` (238 B); stage `work/ch30_r7.sh` + card `work/ch30_r7c.sh` ready. **UNTESTED — verdict §30.14.43; if goal-miss ⇒ in-image bind emulation dead ⇒ SDK rebuild (ch. 28).** **R7 FLASHED + FIELD-FAILED 2026-11-06 (§30.14.43): flash clean (first attempt stopped by the stage script's own stale 237 B assert — image innocent, script fixed); S1 GOAL FAIL — 6th identical signature (TX TID-PTT mic + RX silence; bind2 firing unconfirmed, no redial delay heard); S4 no freeze (R6b's press-freeze did NOT reproduce); S5 both-kick + TX-dead regression persists; S3c P7 self-heal dead. ⇒ IN-IMAGE BIND EMULATION DEAD — direct bind-block goto still goal-miss: the bind needs the app-originated dial flow setting struct `0x102F0` state BEFORE connect-complete (six levers exhausted). R7 must NOT ship. Radio on R7 `575e593d`; daily-use rollback = 2 sectors `0x066000`+`0x0AC000` from E7-ref `90bec320` (no script). NEXT: user picks final route — SDK rebuild (ch. 28) / ch. 25 deep rewrite / ESP32 combo device.** **R8 BUILT + STAGED 2026-11-10 (§§30.14.47–48): the app-slot swap — statics found app handle `_DAT_00010372` (0x102F0+0x82) written ONLY by the 0x3e connect-complete sink `FUN_01e5af40` (root cause of all 6 goal-misses); `--redial-appswap` = CUR window 106 B @`0x01EA77D0`: R6b prefix + `call 0x01E16E0E` live handle + guard + `h[0x10372]=r0` + R7 bind tail (goto re-encoded `fd ea 2c cd` — position-dependent catch); image `work/ch30_r8.bin` `4bb75a2c…` = E7-ref + sectors `0x066000`+`0x0AC000` (252 B), suites green + jl_sim window PASS lands exactly on the bind entry; stage `work/ch30_r8.sh` + card `work/ch30_r8c.sh` ready. **R8 FLASHED + FIELD-FAILED 2026-11-10 (§30.14.49): S0 clean; S1 join never landed yet TX TID-PTT mic + RX silent; S3a no echo (clean teardown); S3c P7 SELF-HEAL REVIVED (mailbox zeroing works) + the FIRST audio-state movement of the R-series — on rejoin the TX mic source followed the swap onto the Jabra path (SILENT: no live SCO) and RX fell back to the speaker; S4b transient menu-Connect stall (regression vs S1); S5 both-up = 7th identical goal-miss ⇒ IN-IMAGE BIND-EMULATION ROUTE CLOSED FOR GOOD (the wall is the app-originated HFP/SCO channel; seven levers exhausted). Radio currently on R8 `4bb75a2c…` — restore the S1 daily driver with `sudo bash work/ch32_bt_e7.sh`. ESCALATE: SDK rebuild (ch. 28) / compiled-C splice (ch. 35 §35.9) / ESP32 combo (§9B.6.1).** |
| `findings/31-bluetooth-10-connect-press-flow.md` | §31: R2 static analysis of the Connect-press flow (official-objdump-authoritative, 2026-10-28) — wait loops = *transitional*-link checks, freeze re-attributed to the same-address page guard `0x01E16824`; D1 = GO / D2 = NO-GO; corrections register vs §30.14.10 |
| `findings/36-led-debug-probe.md` | §36: the two top LEDs = serial 4-wire LED-driver IC bit-banged by app library `0x01EB6xxx` (CS PD3/PA13 strap, CLK PD0/DAT PD1, frame `[0x0F,0,0,3,0x40]`=both LEDs); `--led-probe` fires at every key-0x2A TX start as an on-hardware execution marker — v1+v2 field 2026-11-12 NO visible effect (§36.6/§36.7); **root cause §36.8: the LED lib is a RAM-RELOCATED BLOB** (app entry copies `0xCAF8` B `0x01EB6140`→RAM `0x0`; live primitives CS `0x180`/lock `0xDAA`/shift `0xDCC`/init `0xE6C`/runner `0xF8E`); vendor renderer `0x01EB70CE` recomposes the panel from state bytes `0xB301..0xB307` + SFR `0x1E0000|=0x10` ⇒ raw-frame probes lose the render race; v3 = paint state bytes all-ON + call vendor renderer, 44 B fire, oracle-verified, suites green, jl_sim PASS, image `work/ch36c_ledprobe.bin` `387a4cf3…` (44 B, sector `0xAC000`), **v3 field 2026-11-13 = STILL stock ⇒ verdict IMPRACTICAL — probe DROPPED (§36.10); option kept in tool marked dropped, no v4** |
| `findings/37-compiled-c-splice-route.md` | §37: **compiled-C splice route — toolchain live, pipeline PROVEN (2026-11-13)** — `pi32v2-llvm` `pi32v2-23.1.5-5` (sha-verified, `/home/stefan/h3plus/`), clang `-target pi32v2 -mcpu=r3 -Oz -mllvm -pi32v2-large-program` + ld.lld link at fixed cave VA; codegen vendor-form byte-verified; jl_sim executes compiled blobs; SFCENC lib round-trip splice (`work/ch37_pipeproof.bin`, 14 B, sector `0xAC000`, uboot equal); cave budget CORRECTED §37.6: BT-PTT2 handler fills FULL 68 B `0x01EA76DE..0x01EA7722`, free `0x01EA7722..0x01EA7849` = 295 B; **§37.5 = stock Connect-press flow decoded end-to-end** (setter(1) `0x01E60120` + USP 17/18/5 + DIAL `0x01E600B4(addr)`; `0x102F0`/`_DAT_00010372` written ONLY by the `0x3e` sink `FUN_01e5af40`); **§37.6 = `--bind-c` BUILT** — 200 B compiled-C routine @`0x01EA7722` behind tbh hook `0x01E61270`: incoming join byte==1 + both slots inuse -> save joiner + HCI-kick + replay the press flow for it (sticky sentinel `0xB17DF17D` @`0x1C008`, one attempt/boot); oracle-verified, jl_sim T1/T2/T3 PASS, suites green; image `work/ch37_bindc.bin` `3753c796…` (183 B, sectors `0x066000`+`0x0AC000`, uboot equal); stage `work/ch37_bindc.sh` + card `work/ch37_bindcc.sh`; **v1 FLASHED + FIELD-FAILED 2026-11-14 §37.7: 8th identical goal-miss + NEW TID-PTT crippling regression when the bind engages; v1 must not ship. §37.10/§37.11: v3 BUILT — DIAL-stamp discriminator (4 B hook dial wrapper `0x01E600B4` records every dialed BD_ADDR `0x1C000`); 252 B body @`0x01EA772A` behind tbh hook: join + byte 1 + both live + DIAL matches exactly one ⇒ kick the OTHER record (last-dialed never kickable), 500 ms TMRADD tick, gone ⇒ `b[0x10E00]|=0x40` direct + DIAL(joiner) = app-originated bind; `0xF0` re-arm (self-heal); 288 B cave + 4 B dial hook, oracle-verified, jl_sim 11/11 PASS, suites green, image `work/ch37c_bindc.bin` `2b488a23…` (266 B, sectors `0x065000`+`0x066000`+`0x0AC000`, uboot equal); stage `work/ch37c_bindc.sh` + card `work/ch37c_bindcc.sh`. **§37.12 v3 FIELD 2026-11-15: BROKEN — no BT connect at all (DIAL stamp resumed mid-instruction at `0x01E600B8`; entry prologue = 2 B push + 4 B imm, hook destroyed both). §37.13 v3b = 1-byte fix resume `0x01E600BA`; image `work/ch37d_bindc.bin` `73b6747b…` (266 B, 3 sectors, uboot equal), oracle + jl_sim end-to-end PASS, suites green; stage `work/ch37d_bindc.sh` + card `work/ch37d_bindcc.sh`. **§37.14 v3b FIELD 2026-11-15: dial-break FIXED (all connect paths work, zero freezes, both devices stay up, TID-PTT keys at join — first in series) but 9th goal-miss — TX silent both-up = no live SCO on the re-dialed device (fire unconfirmed) + TID-PTT SPP dies post-engage; §37.15 DECISION POINT: v4 profile-start replay / SDK rebuild (ch. 28) / ESP32 combo (§9B.6.1). **§37.16 v4 BUILT 2026-11-15: wrapper decode — `0x4A` preamble = SPP killer, `is_1t2` bail @`0x01E17A2A` dropped cmd 1 (v3b never re-dialed); v4 = direct `USP(1,6,addr)` @`0x01E1792E` + `inchfpbail` NOP, 290 B cave (stamp @`0x01EA782A`), oracle clean, jl_sim 12/12, suites green; image `work/ch37e_bindc.bin` `b91b3535…` (274 B, 4 sectors `0x01C000`+`0x065000`+`0x066000`+`0x0AC000`, uboot equal); stage `work/ch37e_bindc.sh` + card `work/ch37e_bindcc.sh`. **§37.17 v4 FIELD 2026-11-15: GOAL FAIL #10 (TX silent both-up) + FIRST CRASH of the series (reboot on Jabra auto-join — global `inchfpbail` NOP removes a stock cmd-1 safety check) + TID-PTT SPP keying dead all card; v4 must not ship ⇒ IN-IMAGE BIND ROUTE CLOSED (R3–R8 byte-level + ch. 37 compiled-C v1–v4; 12 levers). §37.18 DECISION + FREE reverse-order test on S1 (Jabra first = audio binds natively, TID-PTT joins second = sole SPP): card O1–O6 in §37.18. **§37.19 order test WITHDRAWN — field intel: TID-PTT never pages (pure peripheral, only joins when radio dials it); Jabra pages actively, radio always accepts. Mirror door: radio-remembers-Jabra + TID-PTT as INCOMING joiner = goal natively — blocked only by TID-PTT not initiating ⇒ TID-PTT-side patch (if flashable) / ESP32 combo (§9B.6.1) / stop at S1** |
| `findings/38-tid-ptt-accessory.md` | §38: **the TID-PTT accessory — make it PAGE (route chosen 2026-11-15 after the radio-side bind closed §37.17/§37.19)** — PTT is a pure peripheral (never pages); Jabra pages actively; radio-remembers-Jabra + PTT-paging-in meets the goal with zero radio patching (every link proven). §38.1 behavioral spec; §38.2 ID plan (BT recon `work/ch38_ptt_recon.sh` OUI/CoD/SDP/LE-OTA + label/FCC; JieLi AC63 = best case: SDK source + `jl_hidboot.py` USB HID flash; Bluetrum = hard); §38.3 propose-don't-flash risk note; §38.5–38.7 probe rounds 1–3 (GATT FF00/AE00 = TIDRADIO-style; USB-boot NEGATIVE — device-mode enumeration only, USB_KEY handshake untested; SPP ch2 server connects; §38.7's "events only on PTT-originated links" FORMALLY DEAD §38.24 (2026-11-18) — capture artifact: its section 5 piped `rfcomm connect` through `head`+`timeout` and never read the socket; events flow on ANY live ch-2 session, bonded or not); **§38.8 CHIPSET VERDICT = JieLi (mfr 1494, LMP 5.3 sub 0x22bb — already in §9A.20 record, priority corrected §38.23); §38.21/§38.22 boot-entry + programming-cable leads; **§38.25 OTA verdict: ch2/ch4/ch10 CANNOT read/write/bootloader-entry the PTT firmware (RCSP/JL_OTA write-only; ROM downloader never listens on BT) — dump route = USB_KEY dongle; §38.26 (2026-11-21): external field report (tmon.ch, JL7018F8/BR28) independently PROVED the USB_KEY→ROM-UBOOT→dump route — deltas: switchless parallel wiring (PC always attached, real SOFs calibrate; `SWITCHLESS` flag added to `jl_usbkey_dongle.py`, missing `sleep_us` import fixed), mass-storage UBOOT face + `dmesg` family string, shell reports chip key + flash ID, ROM recovery only after first entry + pristine dump, PB1-low-8s reset door, DP/DM flashing test pads, `config.dat` patch-without-code door, packer discipline. NEXT: ch. 39 Route A — USB_KEY dongle → dump → page-policy patch** |
| `findings/39-two-device-master-plan.md` | §39: **THE two-device master plan (2026-11-17)** — goal (§30.0) + dead-lever register consolidated; baseline `Dumps/dump_internal.bin` `bf86a705…` = unpatched stock v1.0.50 full-chip restore (now on the radio; S1 needed for Phase 1.2/2.5); §38.7-vs-§9A.20 contradiction RESOLVED 2026-11-18 (§39.4.1/§39.4.2): bond hypothesis REFUTED on the bench (Run B — unbonded +SPP events flow), §38.7 = capture artifact (§38.24); button channel map = ch 2 SPP events / ch 4 HF-role SLC (`AT+BRSF=671`) / ch 10 mute-unknown, rest refused; Phase 1 observability FIRST (HFP stand-in, TID-PTT emulator BUILT `tools/bt_ptt_emulator.py`, audio truth, telemetry); Route A = make the PTT page (JieLi USB_KEY bit-bang dongle — firmware BUILT `tools/jl_usbkey_dongle.py` + full design §39.13 2026-11-18, UNTESTED, card P2.1 awaits hardware build; dump, patch connect policy, P8 wall); Route B = scoped radio designs (P10 seesaw, restore-after-rebind, targeted 0x4A, stack-level dial, dual auto-reconnect; **USP relay `0x01E22890` case table + dial chain `FUN_01e16f60`→`FUN_01e07988`→HCI 0x0405 decoded §39.14 2026-11-18 — literal cmd 0x2001 does NOT exist, §39.12 corrected**); **`--jabra-keep` (B3.4) = FIRST radio-hardware experiment with a NEW firmware using the UNMODIFIED TID-PTT button — tbh hook `0x01E61270` + compiled-C cave `0x01EA7722` (save `_DAT_00010372` on non-BTN connect-complete + dial the button `USP(1,6,BTN)` DIRECT @`0x01E1792E`, restore handle on BTN connect-complete after the 0x3e-sink rewrite, `0xF0` re-arm/repair; button-first = stock passthrough; NO NOPs — is_1t2 proceeds with conn-num=2+1-active). JK-1 `work/ch39_jk.bin` `220c500b…` FIELD-FAILED 2026-11-19 (§39.16): unconditional joiner-pointer deref before the routing-byte gate — the tbh load fires on BT-task events 6 AND 7, so every pairing/Connect event wild-loaded → NO device could connect/pair + hard freeze on Paired→Connect (must not ship; radio currently holds it). **JK-2 BUILT §39.17: early gate `byte!=1 && byte!=0xF0 → return` (R5 order), body 216 B / cave 226 B @`0x01EA7722..0x01EA7804`; objdump order + upstream oracle clean + jl_sim 8/8 (incl. T5 garbage-pointer passthrough) + both suites green; image `work/ch39_jk2.bin` `ab68cf26…` = S1 + sectors `0x066000`+`0x0AC000` (208 B), uboot equal; stage `work/ch39_jk2.sh` + card `work/ch39_jk2c.sh` (R1 connect-regression gate FIRST) READY. **JK-2 FLASHED + FIELD-RAN 2026-11-19 (§39.18): PARTIAL — §39.16 freeze FIXED (Jabra pairs + auto-joins natively); TID-PTT unpairable + invisible in Pairable + freeze on MOST Paired→Connect presses + ~10 s LED dance. Preferred hypothesis (static §39.18): the auto-dial FIRES and the button CONNECTS SILENTLY (connected peripheral leaves scan; Connect-on-connected = stock same-address guard `0x01E16824` freeze §31); alternative: `0xF0`-re-arm re-dial loop (0xF0 is set by BT-task events 9/10 which break — cave sees it on the next event 6/7, loop-capable). Decisive NO-FLASH discriminator = diagnostic card `work/ch39_jk2d.sh` (D1: button LED SOLID on its own after Jabra join? D2 keying + mic source; D5 freeze context). **JK-3 BUILT 2026-11-20 §39.19 (supersedes the D-card wait — works under BOTH §39.18 hypotheses): hook MOVED to the classifier routing-byte store `0x01E7EC98` (`52ee541d`→`81ea4345`, the sole authoritative write of `b[0xB464]`; tbh site `0x01E61270` stock again) + 150 B cave `0x01EA7722` = 14 B preamble + 136 B body `work/ch39/jk3_c.c` (store-first replication; mode==3 && state==0 && exactly-one-conn-record → save `_DAT_00010372` + `USP(1,6,BTN)` DIRECT @`0x01E1792E`; mode==1 && ST_DIAL → restore + TERMINAL ST_DONE; no `0xF0` re-arm — re-dial loop structurally impossible; known gap: no teardown repair = echo risk S7); oracle 0 `???`, jl_sim 11/11, suites green after the `jkcave` ctx-state mirror fix (rule: sites sharing the `0x01EA7722` run must mirror sibling states or `find_app_start` breaks); image `work/ch39_jk3.bin` `66415d78…` = S1 + sectors `0x083000`+`0x0AC000` (141 B), uboot equal; stage `work/ch39_jk3.sh` + card `work/ch39_jk3c.sh` (visible echoed questions) READY; UNTESTED — field verdict → §39.20. **JK-3 FLASHED + FIELD 2026-11-20 §39.20 PARTIAL — auto-dial FIRED (first ever) via the classifier hook, but keying dead: raw cmd-1 dial brings ACL only, no SPP session. JK-4 BUILT §39.21 + FLASHED + FIELD 2026-11-21 §39.22 PARTIAL/BREAKTHROUGH #2 — SPP-open `FUN_01e1782C(0x1C018,0,0x1101)` at mode-1 ST_DIAL = keying WORKS with good audio (first ever); NEW wall = Jabra drops after 1st TX (0x3e sink `FUN_01e5af40` rewrites the WHOLE app record `0x102F0`; handle-only restore left BTN-addr+Jabra-handle mismatch → stock single-audio policy tore the Jabra). JK-5 BUILT §39.23 — record-consistency restore: capture Jabra BD_ADDR `rec+0..5` → RAM `0x1C020..25` at arm, rewrite `0x102F1..6` after the handle restore; 238 B body / 252 B cave, oracle 0 `???`, jl_sim 14/14, both suites green after a LEGACY-WINDOW RESOLVER fix in the patcher (`_jk_reg`/`_jk_resolve` + acceptance in show/apply_patch/find_app_start/check_context — the 150→232→252 B window growth had silently orphaned legacy cave payloads @offsets 54/134/174/206/212, 25 suite failures → 0); image `work/ch39_jk5.bin` `614e4e01…` = S1 + sectors `0x83000`+`0xAC000` (237 B), uboot equal; stage `work/ch39_jk5.sh` + card `work/ch39_jk5c.sh` (decisive S4b = Jabra survives 3 consecutive TX). **JK-5 FLASHED + FIELD-RAN 2026-11-24 (§39.24): GOAL FAIL but the JK-4 survival wall is FIXED — S4b y/y/jabra (Jabra survives 3 consecutive TX, mic source stays Jabra; record-consistency restore works), no freezes, clean teardown (no echo latch), stable 10-min soak + cold-boot repeat, reverse-order guard intact (S10). Remaining walls: S5 RX stays on the radio speaker once the button joined (the case-7 audio bind = enabler pair `FUN_01e50398`/`FUN_01e503ca` keyed on `DAT_0000c094` in BT-task loop `FUN_01e60e44`, fed from single struct `0x102F0` — never re-run for the incumbent; ch. 42 §42.3/§42.7) + S4 button keying dead after auto-dial this run (S9b=y contradicts — repeat run needed; SPP uplink axis) + cross echo loops both-up. Radio then on JK-5 `614e4e01…` (now superseded). **JK-6 BUILT 2026-11-24 (§39.25): `--jabra-keep` = case-7 ENABLER RE-RUN — at the mode-1 ST_DIAL restore point (after handle + record-addr restore) call `FUN_01e50398(1)` + `FUN_01e503ca(1)` (mic+speaker enable, ch. 42 §42.3/§42.7 bind anchors in BT-task loop `FUN_01e60e44` case 7 keyed `DAT_0000c094`, context struct `0x102F0`) so the incumbent Jabra re-claims the audio bind once the button is up (targets §39.24 S5 RX-on-speaker fail); body 258 B / cave 272 B `0x01EA7722..0x01EA7832`, oracle 0 ???, jl_sim 16/16, suites 0/0, JK-5 payload registered as legacy for `--show`; image `work/ch39_jk6.bin` `a2860e62…` = S1 + sectors `0x83000`+`0xAC000` (255 B), uboot equal; stage `work/ch39_jk6.sh` + card `work/ch39_jk6c.sh` (prefix-y matcher; keying probed at 3 moments S4/S4k/S9b to settle the §39.24 S4-vs-S9b contradiction; S5 = THE JK-6 TARGET) UNTESTED — **JK-6 FIELD-RAN 2026-11-24 (§39.26): INCONCLUSIVE — auto-dial never landed (one-shot USP page vs the TID-PTT's transient advertising window; the button joined on its own exactly once, does not appear in device search otherwise), so the enabler tail was never exercised in a Jabra-first state; no regressions (survival/keys/soak clean, zero freezes). §39.26 defines the DECISIVE MANUAL procedure (Jabra joins first → arm fires/wastes dial → power button → menu Connect → tail runs anyway; RX-in-Jabra = JK-6 works, go JK-7 dial-retry; RX-on-speaker = tail dud, suspect DAT_0000c094 + sink bytes). Radio holds JK-6 `a2860e62…`. **§39.27 MANUAL-PROCEDURE FIELD 2026-11-24: menu-Connect to the button EVICTS the Jabra at the press (stock 0x4A `l2cap_disconnect_all_channel` walk via UI `0x01E61E22`+setter `0x01E60188` — the E9/E10/E11 wall, NOPs dead) ⇒ the manual path can NEVER test the tail; only the cave's DIRECT USP dial preserves the incumbent ⇒ JK-7 dial-RETRY (re-post USP while ST_DIAL pending, capped; timer precedents ch.37 v3 TMRADD / app 100 ms poll `FUN_01e607b2`→`FUN_01e7ed4c`) = critical path.** **JK-7 BUILT 2026-11-25 (§39.28/29): dial-RETRY — after the Jabra connect-complete the radio re-pages the button every 500 ms ×60 (30 s window; TMRADD `0x01E249CE` callback `jkt` @`0x01EA7820`) until it answers (fixes the §39.26 one-shot-page miss); exhausted → state 0 RE-ARMABLE (fixes the stuck-ST_DIAL that killed the zero-build re-arm test); FIRST full hand-assembled cave body (`work/ch39/jk7_a.S`, pi32v2-isa oracle assembler; abs-call `80 ff` rejected — vendor-never-emitted, sim executes P+6+imm); body 272 B, cave 286 B ..`0x01EA7840`; jl_sim 21/21, suites 0/0; image `work/ch39_jk7.bin` `099f3150…` = S1 + sectors `0x83000`+`0xAC000` (266 B), uboot equal; stage `work/ch39_jk7.sh` + card `work/ch39_jk7c.sh` (S3 lands ≤30 s, S5 RX-in-Jabra = the target, S8/S8b exhaustion+re-arm) UNTESTED — verdict → §39.30. **JK-7 FIELD-RAN 2026-11-25 (§39.30): GOAL FAIL + HARD REGRESSION — BT-task freeze 3/3 when the button connects (any UI state, incl. 2 min after the Jabra join; power-cycle recovers); the retry DID land the dial repeatably (first ever — LED drops at ~10 s page timeouts prove queued pages completing). Freeze coincides with the mode-1 tail's FIRST LIVE run; suspects: (1) enabler pair called nested in the btstack dispatcher context — the app itself defers every audio-path op via a 100 ms audio-busy poll (ch. 42 §42.3); (2) 500 ms tick page-flood (~10-min controller backlog explains the 2-min freeze); JK-7 must NOT ship, radio holds `099f3150…`. JK-8 designed (§39.30): retry 10 s × 6 (spacing ≈ page timeout) + enablers MOVED to the top-level tick via ST_BIND state byte 3 (→ MIC(1)+SPK(1) → ST_DONE byte 2), exhausted→0 re-armable kept, budget ~280/281 B. **JK-8 BUILT + STAGED 2026-11-25 (§39.31): hand-asm body 280 B (`jkc` @`0x01EA7730`, `jkt` @`0x01EA780C`), cave 294 B ..`0x01EA7848`; jl_sim 23/23, suites 0/0; image `work/ch39_jk8.bin` `88c0c050…` = S1 + sectors `0x83000`+`0xAC000` (276 B), uboot equal; stage `work/ch39_jk8.sh` + card `work/ch39_jk8c.sh` (S3 lands ≤60 s, S3d freeze check, S5 RX-in-Jabra = target — wait ~15 s post-tone, S8/S8b exhaustion+re-arm) UNTESTED — verdict → §39.32; radio still on JK-7 `099f3150…` (freeze image).** **JK-8 FLASHED + FIELD-RAN 2026-11-26 (§39.32): ZERO freezes all card (the deferred-bind design held under the worst-case soak) BUT the 10 s × 6 retry NEVER landed — S3 fail, button never joined (regression vs the JK-7 flood 3/3); static: TMRADD thunk `0x01E249CE` has no max clamp (app posts 80 000 ms @`0x01E85174`) ⇒ DENSITY lands the page, not spacing; S10c teardown echo-latch = the known no-teardown-repair gap; deferred bind UNTESTED (tail never ran). JK-9 BUILT + STAGED 2026-11-26 (§39.33): 2-constant revert — JK-7 flood RESTORED (500 ms × 60 = 30 s) keeping ONLY the deferred bind; body 280 B (exactly 3-byte diff vs JK-8), jl_sim 23/23, suites 0/0; image `work/ch39_jk9.bin` `a04d0d81…` = S1 + sectors `0x83000`+`0xAC000` (276 B), uboot equal; stage `work/ch39_jk9.sh` + card `work/ch39_jk9c.sh` (S3 lands ≤30 s, S3d freeze check = THE decisive probe, S5 RX-in-Jabra = target — bind within ~1 s of landing) UNTESTED — verdict → §39.34; radio on JK-8 `88c0c050…`.** **JK-9 FLASHED + FIELD-RAN 2026-11-26 (§39.34): identical signature to JK-8 — zero freezes but the flood NEVER landed ⇒ §39.32 DENSITY HYPOTHESIS FALSIFIED (JK-9 dial+arm+retry byte-identical to JK-7). Zero-flash D-cards (`work/ch39_jk9d.sh` + `work/ch39_jk9d2.sh`, §39.35/36): UNIFIED MODEL = INCOMING AUTO-JOINS NEVER CLASSIFY (the classifier-hook arm cannot fire on the real Jabra-first flow = root cause of JK-8/JK-9 non-landing; the old §38.7-vs-§9A.20 axis was a FLOW difference, not code); D4 = on a radio-DIALED pairing the arm FIRES (first positive field evidence) and the flood churns the button LED (~10 s page timeouts, pages reach the button) but the ACL never completes ⇒ JK-10 = TRIGGER MOVE + ONE-SHOT dial (flood deleted; the JK-4/5 field-proven landing form). JK-10 BUILT + STAGED 2026-11-27 (§39.37): dual-entry hand-asm cave 286 B (`work/ch39/jk10_a.S` body 272 B; `jkc` @`0x01EA7730` classifier tail, `jkt` @`0x01EA7794` deferred-bind tick, `jkb` @`0x01EA77C0` NEW tbh arm hook `0x01E61270` `50ee640d`→`82eaa632` — arms on EVERY connect-complete incl. auto-join: state==0 one-shot + exactly-one-record-inuse XOR + BTN reverse guard → capture joiner → ONE `USP(1,6,BTN)`; ★ preamble semantics: MODE IS IN r1 at the classifier site and the body MUST carry its own prologue — the jkc-missing-prologue bug was caught by jl_sim, NOT by objdump review); jl_sim 24/24, suites 0/0; image `work/ch39_jk10.bin` `68393b8c…` = S1 + sectors `0x66000`+`0x83000`+`0xAC000` (272 B, rebuilt 2026-11-27 after the first file was lost to an environment revert), uboot equal; stage `work/ch39_jk10.sh` + card `work/ch39_jk10c.sh` (S3 = AUTO-JOIN lands button ≤10 s after the Jabra tone = THE trigger-move test, S3d freeze check kept, S5 = deferred-bind FIRST live test ~1 s post-landing; S8 exhaustion dropped) UNTESTED — verdict → §39.38; radio on JK-9 `a04d0d81…`.** **JK-10 FLASHED + FIELD-RAN 2026-11-27 (§39.38): GOAL FAIL — S3 n, the one-shot dial NEVER landed on the auto-join flow and the button LED showed ZERO churn (vs D4-2: arm fired + flood churned ~10 s bursts) ⇒ either the arm gates fail at tbh timing (joiner record-inuse bit possibly not yet set when `jkb` runs on the FIRST connection) or the single page never started; BUT the machinery is validated — ZERO freezes all card (tbh hook + deferred bind safe), R1/S4b/S6 all clean, and S10b stable PROVES the button-first reverse guard. The deferred bind (`jkt`) remains field-UNTESTED (needs a landing). NEXT = static pass before JK-11: Q1 inused-flag timing at `0x01E61270` on a first/incoming connect; Q2 JK-11 = dial the BTN via the dispatcher re-dial mailbox `0x1A5F1` (R5-proven epilogue `0x01E2232E`→cmd 1 `0x01E21E46` landing form) — check statically whether the epilogue folds the mailbox on the next dispatcher event or only after a disconnect. Radio on JK-10 `68393b8c…` (not a daily driver while the arm is suspect).** **§39.39 STATIC ROOT CAUSE 2026-11-27: JK-10's dial was SILENTLY DROPPED by the `is_1t2_connection()` bail @`0x01E17A2A` (`80 f8 cb 00`) — every cmd-1 dial dies while a link is up (§37.16 authoritative decode `(h[0x1A682]&7)==conn_num` TRUE with the Jabra ACL; §39.14 reading WRONG; v3b never re-dialed, v4 global NOP fired but crashed §37.17; R5 landed only at zero links; Q1: conn-record inused IS set before the tbh).** **JK-11 BUILT 2026-11-27 (§39.40): `--jabra-keep` = 5 sites jkhook+jkcave+jktbh+jkbail+jkstub — conditional bail-bypass stub: 4 B bail -> `goto32 0x01EA959C` (`c4 ea b7 8d`), 28 B stub (cross-version ALLZERO window, 0 inbound pointers) forwards to the stock post path `0x01E17A2E` only when is_1t2 false OR state `0x1C010`==ST_DIAL, else stock drop `0x01E17BC4` byte-for-byte (v4 crash class structurally excluded); machinery byte-identical to JK-10 (zero-freeze validated §39.38); image `work/ch39_jk11.bin` `cb9ae1d1…` = S1 + 5 sectors `0x01C000`+`0x066000`+`0x083000`+`0x0AC000`+`0x0AE000` (301 B), uboot equal; stub sim 6/6 + body sim 24/24 + both suites 0/0; stage `work/ch39_jk11.sh` + card `work/ch39_jk11c.sh` (S3 churn+land NOW EXPECTED = root-cause test; NEW S3e reboot-watch gate); **UNTESTED — verdict §39.41**; radio on JK-10 `68393b8c…`; flash `sudo bash work/ch39_jk11.sh`.** **JK-11 FLASHED + FIELD-RAN 2026-11-28 (§39.41): GOAL FAIL #11 INCONCLUSIVE on the root-cause test — S3 n boot 1 with NO LED observation, but **bail stub SAFETY PASS** (zero freezes, zero reboots, S3e stable, all stock paths + reverse guard intact: healthy Jabra-first daily driver, no echo); deferred bind never exercised (no confirmed landing); S9b=y on second cold boot AMBIGUOUS (may = first-ever landing ⇒ §39.39 CONFIRMED); S10c reverse order = classic goal-miss + echo gap re-confirmed. NEXT: NO-FLASH clarification card `work/ch39_jk11d.sh` (D1 control churn / D2 button-advertising-first landing test / D3 goal probes / D4 repeat boots) → §39.42**; radio HOLDS JK-11 `cb9ae1d1…** **jk11d CLARIFICATION CARD RUN 2026-11-28 (§39.42, log work/logs/ch39_jk11d_card_20261128_134901.txt): D1 churn + D2 mostly churn, ONE LANDING at the exact Jabra-join instant then FREEZE+AUTO-REBOOT ⇒ §39.39 is_1t2-bail ROOT CAUSE HARDWARE-CONFIRMED (page fires on (nearly) every armed boot vs ZERO churn in JK-8/9/10) + FIRST-EVER auto-join landing + NEW WALL = freeze at the landing instant = first live execution of the jkc tail/jkt bind (stub innocent: all non-landing boots stable). §39.43 STATIC TRIAGE: SPP-open classifier-context field-SAFE (JK-4); restore-writes race vs the 0x3e sink = mid suspect; TMRADD post + jkt MIC/SPK enablers (never live-tested) = highest suspects ⇒ JK-12 TAIL-FREE DIAG decision. **JK-12 BUILT 2026-11-28 (§39.44): jkc12 = 12 B store-first passthrough `7404c2ff64b40000a8405404` (no SPP/restore/ST_BIND/TMRADD), jkt12 = 4 B dead stub `74045404`, jkb + bail stub + 3 hooks byte-identical to JK-11; image `work/ch39_jk12.bin` `2a6443de…` = S1 + 5 sectors `0x01C000`+`0x066000`+`0x083000`+`0x0AC000`+`0x0AE000` (184 B), uboot equal; sim 14/14 + suites 0/0; stage `work/ch39_jk12.sh` + card `work/ch39_jk12c.sh` (E2 decisive: landing+STABLE 60 s ⇒ tail guilty ⇒ JK-13 defer-to-tick; landing+FREEZE tail-free ⇒ stock simultaneous dual-connect wall); **UNTESTED — verdict §39.45**; radio on JK-11 `cb9ae1d1…** **JK-12 DIAG CARD RUN 2026-11-29 (§39.45, log work/logs/ch39_jk12c_card_20261129_003236.txt): 5 cold boots ALL churn ZERO landings ZERO freezes ⇒ LAND RATE is the wall (one-shot page ~1/5-6 boots); attribution confound: the single JK-11 landing at the exact Jabra-join instant may have been the STOCK boot-reconnect dial ⇒ tail neither proven guilty nor innocent (zero tail-free landings ever). JK-13 decision = bounded retry + landing detection, tail STILL disabled. **JK-13 BUILT 2026-11-29 (§39.46): jkb @`0x01EA77B0` (tbh hook `82eaa632`→`82ea9e32`) arm + counter `0x1C028`:=0 + first dial + TMRADD(0,jkt,1000); jkt 6-shot retry @1000 ms, give-up ST_DONE releases the bail bypass; jkc store-first + ST_DIAL→ST_LANDED `0x4A4B0004` detector; body 280 B / cave 294 B window `0x01EA7722..0x01EA7848`; image `work/ch39_jk13.bin` `d2b20cc6…` = S1 + 5 sectors `0x01C000`+`0x066000`+`0x083000`+`0x0AC000`+`0x0AE000` (308 B), uboot equal; oracle 0 `???`, jl_sim 20/20, suites 0/0; stage `work/ch39_jk13.sh` + card `work/ch39_jk13c.sh` (E2 decisive: landing+STABLE 60 s ⇒ tail guilty ⇒ JK-14 defer-to-tick; landing+FREEZE ⇒ stock dual-connect wall; 10 boots no land ⇒ dial-while-connected route dead); **UNTESTED — verdict §39.47**. **§39.47 JK-13 FIELD-RAN 2026-11-29: 0/10 boots landed (6-shot/6 s retry fired harmlessly, zero freezes; log work/logs/ch39_jk13c_card_20261129_105049.txt) ⇒ §39.46 pre-registered gate HIT: DIAL-WHILE-CONNECTED ROUTE DEAD. User hardware repro on the same image: the STOCK boot-reconnect dials the button (VM last-device) with no link up and LANDS RELIABLY; once the Jabra is up the button is never dialed (stock = single VM last-device). STATIC RECON: SDK knob `__set_auto_conn_device_num(u8)` (avctp_user.h:411 — power-on reconnect searches N stored devices IN SEQUENCE; JieLi demos ship 2) lives in the folded `_stack_config` setter family — RAM `0xBF39` (blob file `0x01EC2064`+21 = `0x11`), exact auto_conn bit layout NOT yet pinned. OPTIONS for user: (a) JK-14 PATIENCE test — same cave, ~12 shots over ~60 s, first shot +5 s after the Jabra tone (decides page-latency vs controller wall); (b) JK-15 BOOT-WINDOW STOCK TWO-DIAL via the auto_conn knob (dial lands where landing works, bind rides the native connect-complete flow; needs bit-layout static pass + pair-order control); (c) stop at the S1/JK-13 daily driver. **Radio HOLDS JK-13 `d2b20cc6…` (stable daily driver; retries fire harmlessly, never land, zero freezes) — user picks (a)/(b)/(c) → §39.48. **USER PICKED (b). §39.48 JK-15 DESIGN + §39.49 BUILT 2026-11-29: BOOT-DIAL REDIRECT (design B-v2, SINGLE-SHOT) — exploit: the STOCK boot reconnect dial (no link up) LANDS reliably (user repro) + E6 §27.11 proved a radio-dialed outgoing second join lands; dial insn `r2 = r14 + 0x9` (`02 e1 09 e0`) @`0x01E19EEC` in reconnect dispatcher `0x01E19E44` (record `0x1A4C0`, flag `0x1A4C8` bit `0x10` gate, `&=0x24` after fire, BD_ADDR `0x1A4C9..CE` ODD) becomes `goto32 0x01EA775C` (`c4 ea 36 6c`, resume `0x01E19EF0`): `jkr` = first dial while state==0 → ST_WAIT_BTN `0x4A4B0005` + r2 := BTN buffer `0x1C018` (pages the BUTTON, stock record keeps the Jabra addr); else replay insn + goto (stock intact). `jkb` @`0x01EA7780` (tbh hook `0x01E61270` → `82 ea 86 32`): ST_WAIT_BTN + exactly-one-record XOR + sole==BTN → guard record==BTN? (VM-last was button → ST_DONE button-only) else ST_DIAL + ONE `USP(1,6,0x01E1792E→0x1A4C9)` dial of the stored Jabra (bail stub passes while ST_DIAL); `jkc` store-first + ST_DIAL && mode==3 → ST_DONE (native bind started, bypass released). NO retry timer (jkt dropped — E6 landed first try; residual bypass-open-until-reboot = JK-11-proven safe). Body 228 B / cave 242 B `0x01EA7722..0x01EA7814`; lesson: `b[rN+disp>127]` loads execute wrong-address reads (sim B2 catch) — explicit base register; oracle 0 `???`, jl_sim 18/18, both suites 0/0; image `work/ch39_jk15.bin` `abb18236…` = S1 + 6 sectors `0x01C000`+`0x01E000` (NEW)+`0x066000`+`0x083000`+`0x0AC000`+`0x0AE000` (262 B), uboot equal; stage `work/ch39_jk15.sh` + card `work/ch39_jk15c.sh` (P0 pair BOTH + VM-last==JABRA prep — hijack takes the FIRST reconnect dial; P1 button lands then Jabra dialed; P2 GOAL probes RX-in-Jabra/keying/mic; E5 land-rate). **§39.50 JK-15 FIELD-RAN 2026-11-30: GOAL FAIL #12 — boot-dial RACE (log work/logs/ch39_jk15c_card_20261130_202501.txt): the Jabra's own incoming page usually wins first (~3/4) → the redirected button page never completes; on the 1/4 button-win the `jkb` mirror-dial fired (bypass live) but NEVER landed (0/1) — RAW USP dial with a link up never lands, BOTH directions; the hijack STEALS the reliable stock Jabra boot reconnect → JK-15 must NOT ship (radio holds `abb18236…`, not daily-driver grade). Positive: voice-prompt cut-off at the button connect-complete = the bind machinery engages on landing. KEY INSIGHT → JK-16 DIRECTION INVERSION: keep the bind on the FIRST device (Jabra = native = RX works, S1/P6-proven) + land the BUTTON second via the ONLY with-link-up dial form ever landed = R5 mailbox `0x1A5F1` + dispatcher epilogue `0x01E2232E`→cmd-1 `0x01E21E46` (R5 field: two-device STABLE, ZERO freezes; E6 mirror: SPP keys fine with HFP incumbent); static pass needed for a benign epilogue-fold trigger. **§39.51 STATIC PASS + §39.52 BUILT 2026-12-01: JK-16 ARM-MAILBOX (user picked (a)) — direction inversion: bind stays NATIVE on the first device (Jabra lands via the UNTOUCHED stock boot reconnect = RX works) + a 122 B cave @`0x01EA7722` behind the tbh hook `82ea5732` @`0x01E61270` writes BTN `6F:E5:E7:FB:12:4F` byte-wise into the VENDOR re-dial mailbox `0x1A5F1` at the Jabra connect-complete (guards state==0 / XOR exactly-one-inuse / sole!=BTN; ST_ARMED `0x4A4B0001`); dispatcher event-0 engine `0x01E21BC4` epilogue `0x01E2232E` folds the mailbox → `USP(1,6,mailbox)` → consumer `0x01E21E54` → vendor dial starter `0x01E2193A` = the ONLY dial form that lands with a link up (stock reconnect/R5-proven); is_1t2=(links&7==conn_num)=FALSE with 1 link ⇒ all gates open; §39.39 bail (`0x01E17A2A`) MISATTRIBUTION CORRECTED (SCO 0x1E branch, not the cmd-1 gate); classifier/bail/redirect/stub hooks RETIRED to stock (states kept + generic teach loop for the 16 sibling window sites); suites 0/0, --show clean on JK-15 AND S1, jl_sim 7/7; image `work/ch39_jk16.bin` `eedbe862…` = S1 + 2 sectors {`0x066000`,`0x0AC000`} 119 B, uboot equal; stage `work/ch39_jk16.sh` + card `work/ch39_jk16c.sh` ready. **§39.53 JK-16 FIELD-RAN 2026-12-01: GOAL FAIL #13 — event-0 spontaneous RECURRENCE DEAD (P1b n ×10 boots + E5 0/4: armed mailbox never folds on an idle link — the dispatcher only wakes when events flow). ★★ GOLD: Menu→Paired→Connect of ANY device → the TID-PTT joins once 'Connecting...' shows + P4 both-up session ⇒ armed mailbox `0x1A5F1` + dispatcher wake LANDS the button WITH THE JABRA ACL UP = FIRST with-link-up outgoing-dial success of the whole series (15+1 raw-USP failures ended); bind stays native on the first device (direction inversion CORRECT). HIJACK HAZARD: armed mailbox never clears ⇒ every menu-Connect dials BTN + VM-last poisoning (P1a n = prep artifact, stock boot dial innocent) ⇒ JK-16 must NOT ship daily (radio holds `eedbe862…`). NEXT = user picks (a) **JK-17** = mailbox arm + benign TIMER WAKE while ST_ARMED (TMRADD tick posts harmless USP cmd → dispatcher wakes → epilogue folds → field-proven vendor dial) + CLEAR mailbox/state at button connect-complete (hijack closed) [RECOMMENDED] / (b) stop at S1 → §39.54.** **§39.54 STATIC PASS + §39.55 BUILT 2026-12-01: JK-17 TIMER-WAKE (user picked (a))** — ★★ static breakthrough: the USP post path bifurcates on flag `b[0x1C0A6]` (@`0x01E17A5A`): flag 0 (outside btstack task) = PROCESS-NOW executor `0x01E16F60` in caller context = churn, NEVER lands with link up (resolves ALL 0/15+0/1 failures; freeze-SAFE 60/60 JK-13); flag set (inside btstack task) = DEFER via `0x021127A8` enqueue → dispatcher `0x01E21AF8` event-1 consumer `0x01E21E58` → claim `0x01E2181C` + dial starter `0x01E2193A` = THE landing path (fold-dial, stock reconnect). Task = dispatcher @`0x01E18CBE` (OS create `0x01E18B22`); queues A `b[0x1A520]`/B `b[0x1A596]`; event-0 `0x01E21BC4` epilogue `0x01E2232E` folds mailbox. Wake model: menu-Connect churn → controller activity → task wake → fold → LANDS. JK-17 = JK-16 arm UNCHANGED + 3 s TMRADD tick (cap 20 = 60 s) posting `USP(1,6,mailbox)` from timer context as wake generator + CLEAR-ON-SUCCESS at tbh (state==ST_ARMED && both records inuse → zero mailbox + ST_DONE `0x4A4B0002` ⇒ hijack window CLOSED, VM-last clean, tick dies). Cave 296 B EXACT @`0x01EA7722` (window HARD end `0x01EA7849`; jkb/jkt@`+0xB2`/clmbx@`+0x10A`); tbh hook unchanged `82ea5732`; classifier/redir/bail STOCK. Patcher: asserts flipped (USP+TMRADD now IN), `JK16_LEGACY_CAVE_BYTES` + generic teach loop (16 sibling sites, JK-16 payload legacy), suites 0/0, `--show` clean on JK-15/JK-16/S1, jl_sim **14/14**; image `work/ch39_jk17.bin` `0aaf1300…` = S1 + 2 sectors {`0x066000`,`0x0AC000`} 279 B, uboot equal; stage `work/ch39_jk17.sh` + card `work/ch39_jk17c.sh` (P0 FRESH pairings kill JK-16 VM-last residue; P1b = churn-wake ≤60 s DECISIVE; P2b keying → JK-17b SPP-open fallback; P3a no-re-dial-after-success; P4 hijack-gone menu-Connect). **UNTESTED** → §39.56.** **§39.56 JK-17 FIELD 2026-12-01: strict GOAL FAIL #14 (P1b n — timer tick NEVER fired) BUT ★★ FIRST-EVER GOAL-AUDIO STATE observed organically: after the button landed (via menu-Connect churn → fold → deferred dial), TX = Jabra mic + RX = Jabra earphones with BOTH devices up = direction inversion CONFIRMED on hardware, goal ENGINE proven. New discovery: TMRADD armed from the tbh hook (app bt-task) NEVER fires (P4 hijack alive minutes post-boot = 20-tick cap never reached = jkt never ran) while the identical call fired repeatedly in JK-7 armed from the CLASSIFIER hook (btstack task) ⇒ timer registration is task-context-bound. Keying wall after landing = no SPP session on the fold-dial (predicted; JK-17b lever). E5 1/4 boots landed via menu-Connect use. Not a daily driver (hijack window, no keying). **§39.57 STATIC + §39.58 BUILT 2026-12-01: JK-18 CLASSIFIER-WAKE** (user picked (a)) — classifier store site decoded (`0x01E7EC98 52ee541d b[r5+0xD4]=r1`, r0 LIVE into +4, JK-3-proven 14 B JK_PRE preamble replicates store + preserves liveness, resume `0x01E7EC9C`); `--jabra-keep` = classifier hook `81ea4345` @`0x01E7EC98` (btstack task = the context where TMRADD FIRES) + 294 B cave @`0x01EA7722` (jkc/jcb@+14/jkt@`0x01EA77D2`/clmbx@`0x01EA782A`): mode==3 arm (mailbox := BTN + `0x1C018` := BTN + ST_ARMED + TMRADD(0,jkt,3000)); mode==1 && armed = LANDING → SPP-open `0x01E1782C(0x1C018,0,0x1101)` (JK-4-proven keying fix, same context) + clear (mailbox zero + ST_DONE ⇒ hijack CLOSED, VM-last clean); tick = wake-shot USP churn ≤20 + self-re-arm. **tbh hook RETIRED — `0x01E61270` stock `50ee640d` (zero connect-flow regression surface).** SPP-open decode: cb `0x1A740` busy→-2, r1==0→spp_connect `0x01E1750C` w/ 0x1101, no USP cmd exists, all stock callers btstack-task. Patcher: jkhook `new`+target conditional (BUGFIX: target flip alone left `[=]`), jktbh forced stock, `jk17legacy` teach + `_jk_reg`, suites 0/0, `--show` clean JK-17/JK-16/JK-15/S1, jl_sim 16/16; image `work/ch39_jk18.bin` `c38b02e8…` = S1 + 2 sectors {`0x083000`,`0x0AC000`} 276 B (tbh sector `0x066000` released), uboot equal; stage `work/ch39_jk18.sh` + card `work/ch39_jk18c.sh` (P0 FRESH pairings; P1b = classifier-timer wake DECISIVE; P2b = SPP-open keying; P3a no-re-dial; P4 hijack-gone). **UNTESTED** → §39.59.** **§39.59 JK-18 FLASHED + FIELD-FAILED 2026-12-01 (GOAL FAIL #15)**: P1b n / E5 0/4 — tick DEAD again, but ★ P4 hijack proved the classifier arm FIRES + fold-dial lands the button (goal-state form 2nd time: Jabra+TID-PTT both connected); hang side-effect = armed-mailbox hijack pages the flashing button (known JK-16 hazard, unbounded while cap tick dead); must not ship. **§39.60/61 TMRADD ROOT CAUSE FOUND (static, byte-exact)**: `0x01E249CE(id,cb,ms)` NEVER binds cb — ms>3 = restart-EXISTING (`[entry+24]|=0x1000000`, cb arg IGNORED) or bare OS post (NOT-FOUND → `id|0x300000` post only, NEVER creates); auto-id maps 0→1 so id 0 never exists ⇒ JK-13/17/18 ticks were all bare posts (CONTEXT-INDEPENDENT — §39.57 task-context hypothesis + §39.30 JK-7 attribution SUPERSEDED). CREATE `0x01E248EC(id→entry+0xC, cb→+0x8, ms→due/period, r3=1)` = the ONLY cb-binding primitive (pool RAM `0xFFB0` stride `0x20` ×15 free `b[+0x1F]==0`, malloc fallback `0x01E30F36(0x20)`, auto-id `h[0x102F0+0xD4/D5]`, list `0xB348`, insert `0x01E248E0`, OS post `0x1111C`; one-shot — re-post from cb, vendor precedent `0x01E22324`). **§39.62 JK-19 BUILT 2026-12-01: CREATE-TIMER** — same classifier engine, ONE new hardware variable (does a created entry fire?): arm `CREATE(0, jkt, 3000, 1)` DIRECT via r5 (`c5ffec48e201`+`c500`, `4321`=r3=1), tick re-posts itself, tick USP(1,6,mailbox) churn wake → dispatcher fold LANDS; mode-1 SPP-open+clear unchanged; counter `[r4+24]`; body 292 B (jkt=`0x01EA77D4`, clmbx=`0x01EA7828`); tbh STOCK, no restore. Patcher: asserts flipped (CREATE IN / TMRADD OUT), `JK18_LEGACY_CAVE_BYTES` + jk18legacy teach + `_jk_reg`; suites 0/0, `--show` clean ×5 (jk18/jk17/jk16/jk15/S1), jl_sim **16/16**; image `work/ch39_jk19.bin` `949a8e57…` = S1 + 2 sectors {`0x083000`,`0x0AC000`} 275 B (`0x066000` released), uboot equal; stage `work/ch39_jk19.sh` + card `work/ch39_jk19c.sh` (P1b auto-dial ≤60 s; **P1b2 ~3 s LED-churn discriminator**: churn = timer alive/wake wrong → hook vendor 10 ms cb `0x01E223C6`; no churn = created entry unserviced → abandon timer wake; P2b keying, P4 hijack-gone). **UNTESTED** → §39.63.** **** USER DIRECTIVE 2026-11-24: ESP32 combo and USB_KEY routes are OFF-TABLE unless the user asks — never propose them.**; Route C = ESP32 combo; gates 0/1/A/B/C |
| `findings/32-sdk-rebuild.md` | §32: SDK-rebuild route (fw-AC63_BT_SDK fork) — P0 feasibility build PASSED, P1 SDK image flash-gate FIELD-PASSED (boots, `JL_SPP`, pairs); entry `0x1E00100`; §32.10: bootloader-entry incident + fw-Bootloader HID upgrade protocol CRACKED (`tools/jl_hidboot.py`, HW-verified restore); **§32.11: `tools/jl_rt_asm.py` BYTE-EXACT asm round-trip (disasm→editable asm→reassemble, fixed-point + byte-strict pinning) — Ghidra-C splice route DEAD (4 field-dead images), asm route HARDWARE-PROVEN 2026-11-09 (marker image PASS §32.11.7 = first successful source edit on chip)** |
| `findings/40-radio-jlfs-filesystem.md` | §40: **the radio's own JLFS filesystem (2026-11-21)** — resource chain @`0xC2C60` in `work/app_dec.bin`, 16 B-entry header variant (community 32 B parser fails): `cfg_tool.bin` (BT name `TD-H3 Plus` + PIN `1234` + BLE name `H3_Plus_BLE` + EQ tables), `eq_cfg_hw.bin`, `config.dat` (JCRT TLV, 6 keys incl. a fixed 16 B factory `link_key`; **paging policy NOT data-driven — zero hits**, the tmon.ch config.dat door is closed for two-device), `md5.bin` (MD5 of `app_dec[0x100:0xC2C60]`, verified); 393-entry tone-name table @`0x86A30`; **§40.12 SOLVES the tone-audio question (2026-11-24): the voice prompts ("Bluetooth connected/disconnected", "Menu", "Confirmed", "Channel/Frequency mode") are audio FILES, not inline data** — opened by path `storage/res_nor/C/tone/<name>.*` from the per-event pointer table @`0x01E9F1C4`..`0x01E9F294` (39 channel_m · 40 frequency_m · 41 confirm · 45 menu · 47 bt_conn · 48 bt_dconn + digits — 53-slot scheme corrected in ch. 42), runner `FUN_01e5e4e2`; the `res_nor` volume is backed by a **SECOND (external) SPI NOR at flash [0x100000, 0x300000)** (device table @`0x01E24734`: res_nor class `1` vs fat_nor = internal 1 MiB class `0x200`) — never dumpable via the 1-MiB-masked uboot, hence absent from every dump; language menu changes UI text only (fixed English base names). Tool: `tools/jl_jlfs.py` |
| `findings/43-usb-cdc-serial-hello.md` | §43: **`--serial-hello` — press-to-print over `/dev/ttyACM0` (2026-12-02, BUILT + FIELD PARTIAL)** — realizes the ch. 41 patched-CDC-writer route: TX primitive = app `cdc_write_data`-equivalent @`0x01E5BEF2` (handle `[0x102F0+0x168]` + `bmTransceiver` `b[0x1AF88]&0x12` host-open gates → silent safe no-op when the port is closed; `usb_g_ep_write` @`0x01E5BDD2`; USB SFR base **`0x1E1800`** per `br23.h`); 111 B cave @`0x01EA7722` (`work/ch43/serial.S`, li+call r3 — `call.xl` forbidden) fired from the BT-PTT2 handler tail (flag-before-clear ⇒ `Hello BT-PTT`/`Hello BT-PTT2`) and the `TAIL_VFO` @`0x01E75E50` redirect (`Hello` + 6 B replay); image `work/ch43_hello.bin` `3331a76e…` = S1 + 141 B, sectors `0x07A000`+`0x0AC000`, uboot equal; stage `work/ch43_hello.sh` + card `work/ch43_hello_c.sh`; oracle/sim 7/7/objdump/suites green — field §43.7 **PARTIAL**: plain `Hello` HARDWARE-CONFIRMED, every BT-PTT/BT-PTT2/TID-PTT press **locks the radio** (blocking cdc call in the key-0x2A TX-start context; v1 must not ship; v2 = press-body emit + deferred pending-byte drain); **CDC debug-logger how-to §43.9 — emit idiom `0x01E5BEF2` + CONTEXT RULE (never call from RF/TX-start paths). v2 FIELD-PASSED 2026-12-02 (§43.11): emit moved to the standby TX-start entry `0x01E794A2` (`serialhook` 4 B hook + 123 B cave `work/ch43/serial2.S`), all four press paths print, zero locks — image `work/ch43_hello2.bin` `8d73c0e0…` on the radio; stock-CDC (what the OEM app sends/accepts on the port) investigated in §43.12; chains to ch. 44 `--nor-dump`** |
| `findings/44-cdc-nor-dump.md` | §44: **`--nor-dump` — 2 MiB res_nor dump over `/dev/ttyACM0` on a main-PTT press (v1 FIELD-PARTIAL FAIL 2026-12-04; v2 FIELD-FAIL; v3 FIELD: `ERR` fast = device-not-open ROOT CAUSE; v4 FIELD: `ERR` fast AGAIN; v5 FIELD: `E` 0x02 = mutex_post result — driver returns post result not status; v6 FIELD 2026-12-06: header then **CRASH/reboot at press** = open failed, NULL-handle read fault; **v7 STATE-BLOCK PROBE BUILT+STAGED 2026-12-06 UNTESTED**)** — requires `--serial-hello`; v3 wire `NORDUMP 100000 200000\n` + 8192×256 B, `ERR\n` on read fail (footer dropped); read primitive `_norflash_read` @`0x01E4C386` (`r0=addr,r1=buf,r2=len,r3=cache=0`, `r0==0` ok — **v3 static pass CONFIRMED the form via vendor objdump + SDK `norflash.c:355` + wrapper callers `0x01E4C5D8` r3=1/`0x01E4CAF0` r3=0; driver proven working at runtime = tone files read res_nor through it**); res_nor = external NOR `[0x100000,0x300000)`; device table = `{name,OPS,PRIV}` — res_nor @`0x01E24740` ops `0x01E934A4` priv `0x01E93604`; ctrl block RAM `0x66C0` (`[0x66C8]` spi handle — NULL ⇒ crash); chained from the v2 `serial_ptt` tail via 4 B `goto32` @`0x01EA7774` (replace only 4 B — 6 B shifts absolute string VAs); ★ §44.4a: fire path = plain-PTT-action (`TAIL_VFO` `0x01E75E50`) ⇒ build `--PTT=PTT` FROM STOCK (remapped base never reverts); **v1 (168 B cave, guard RAM `0x1C030` one/boot): 'Hello' prints, stream never starts — guard tripped by cold-RAM garbage, hardware-confirmed**; **v2 (§44.9): guard REMOVED, every press dumps inline; FIELD 2026-12-05 = header emits on every press (guard fix + chain + re-arm PROVEN) but ZERO payload bytes + no footer, radio alive between presses = first read returned non-zero → silent err bail**; **v3 (§44.10): self-diagnosing — preflight `[0x66C8]!=0` + `ERR\n` marker on read fail; cave 154 B; patcher v3 native + v2/v1 legacy states (composite teach loop at END of `build_patches` — all site dicts incl. ch. 45 `concave` must exist first); image `work/ch44_nordump3.bin` `3905c9b7…`, stage `work/ch44_nordump3.sh` + card `work/ch44_nordump3_c.sh`; §44.11 FIELD 2026-12-05: `ERR` FIRED FAST, no reboot ⇒ ROOT CAUSE FOUND — `[0x66C8]==0` = norflash device NOT OPEN at press time (`_norflash_read` has no open check; tone path opens per file access; v3 preflight vindicated). Open/close located via 13-site `0x66C0`-user scan: `_norflash_open` @`0x01E4C478` (arg ignored, refcounted `open_cnt` RAM `0x66D3`, full init at 0: JEDEC id/capacity/spi handle/cache; r0 0/−14/−19) + `_norflash_close` @`0x01E4C972` (teardown only at 0); boot-init thunk `0x01E4CABE` DO NOT call (partition ASSERTs)**; **v4 (§44.12): open/close wrapped around the dump loop, preflight dropped, `ERR` kept; cave 168 B @`0x01EA779E`; patcher v4 native + `nordump_v3` legacy; image `work/ch44_nordump4.bin` `d0902aad…` = v3 image + 146 B sector `0x0AC000` ONLY; §44.13 FIELD 2026-12-05: `ERR` FAST AGAIN, no reboot — open-fail OR read-fail, code invisible (top suspect open `-19` JEDEC in press ctx)**; **v5 (§44.13): ERROR-CODE DIAGNOSTIC — err path emits 2 B `E`(0x45)+failing r0 low byte (RAM `0x1C040/41`, read with `xxd`; `ED`=open -19, `F2`=open -14 half-init, other=read refused); read-fail close dropped; cave 162 B @`0x01EA779E` (11 B spare, oracle-clean, jl_sim 6/6); patcher v5 native + `nordump_v4`/`serialhello_nordump_v4` legacy states; suites 0/0, `--show` clean ×6; image `work/ch44_nordump5.bin` `23ef5f18…` = v4 image + 62 B sector `0x0AC000` ONLY, uboot equal; §44.14 FIELD 2026-12-05: after header EXACTLY `E`+0x02, radio alive — NOT a documented fail code ⇒ STATIC RE-PROOF: `_norflash_read` tail = `r0=r9(&mutex 0x66D8); pop; goto mutex_post` ⇒ **RETURN = mutex_post RESULT, not a status** (SPI path fully executes before the tail; tone wrapper `norfs_dev_read` `0x01E4CAF0` maps non-zero→-14 and tones work ⇒ tone-context post returns 0, ours 2) ⇒ **v4/v5 `!=0` checks BAILED ON SUCCESS** — the reads were likely fine all along**; **v6 (§44.14): IGNORE ALL DRIVER RETURNS — pure streamer: hdr → open → 8192×(read + TX 256 B) → close → tail, NO err path/markers (the stream is the verdict; host-verify via `tools/jl_jlfs.py` JLFS header, ch. 40); cave 130 B @`0x01EA779E` ends `0x01EA7820` (25 B spare, oracle-clean, jl_sim 6/6); patcher v6 native + `nordump_v5`/`serialhello_nordump_v5` legacy (+ `--show` fix: v2/v3 states ljust→`[:_nd_w]` slices); suites 0/0, `--show` clean ×7; image `work/ch44_nordump6.bin` `cf53070c…` = v5 image + 133 B sector `0x0AC000` ONLY, uboot equal; stage `work/ch44_nordump6.sh` + card `work/ch44_nordump6_c.sh`; **§44.15 FIELD 2026-12-06: header emitted, ZERO payload, radio CRASHED/rebooted at press (dmesg USB disconnect + hub re-enumeration) — open failed (v5 `E` 0x02 was open's return), v6 ignored it → NULL `[0x66C8]` handle → read faulted in spi helpers**; **v7 (§44.15): STATE-BLOCK PROBE — cave 126 B @`0x01EA779E` ends `0x01EA781C` (43 B spare, oracle-clean, jl_sim 6/6): header + 16 B RAW ctrl block RAM `0x66C0` (flash_id|capacity|spi handle|spi_num|r_width|pad|open_cnt) + ONE 256 B read of `0x100000` + tail; open r0 ignored; no loop/close/err; verdict: 28 B+reboot=open faulted / 44 B+reboot=read faulted ⇒ device-framework open lever (res_nor ops `0x01E934A4`, priv `0x01E93604`) / 300 B alive=all primitives work ⇒ v6 loop died (watchdog) → v8 per-press slices**; patcher v7 native + `nordump_v6`/`serialhello_nordump_v6` legacy; suites 0/0, `--show` clean ×8; image `work/ch44_nordump7.bin` `2cebaf93…` = v6 image + 121 B sector `0x0AC000` ONLY, uboot equal; stage `work/ch44_nordump7.sh` + card `work/ch44_nordump7_c.sh` UNTESTED — flash `sudo bash work/ch44_nordump7.sh`** |
| `findings/45-usb-cdc-debug-console.md` | §45: **`--serial-console` — full-duplex debug console over `/dev/ttyACM0` (2026-12-04, v3b FIELD-PASSED — the console WORKS)** — §43.13 ideas 1+3 merged into one option (remote peek = the console): binary frames `r`+addr4+len4 → raw read (1..0x400, RAM/XIP), `n` → 44 B BT-name capture block (name[32] | BD_ADDR[6] @32 | mode @41 @RAM `0x1C000`), `t` → `OK\n` liveness, else `E\n`; chunks starting `0x5A` = stock protocol hands-off; ★ §45.1d ROOT CAUSE of v2 silence (CONFIRMED-flashed, zero replies, healthy radio, no dmesg events — user's guess): normal USB mode installs notification cb `0x01E71816` (sets `b[0xB2DC]`) + polling-loop task `FUN_01e71734` reading `cdc_read_data` @`0x01E717D0` — the scanner (hook A `0x01E5C0C6`) is never invoked; v3 taps BOTH (hook B `0x01E717D4` `01174221`→`c1eabfaf` resume `0x01E717D8`; buf=r5/256 B; task ctx = hello2-safe emit class) and DROPS `w` (write) for the 295 B cave budget; ★ §45.1e v3 FIELD 2026-12-04 = FIRST console reply ever (`test` → "console alive") but exactly ONE command/boot — stub `r7` stash clobbered the loop flag pointer (loaded once @`0x01E717A6`, loop head `0x01E717AC`); v3b stashes `r8` + consumed frames jump loop head skipping stock 5AAA5 processor `0x01E716CC`; **v3b FIELD 2026-12-04 (`work/logs/ch45_card_20261204_151529.txt`): T0t=y + T0t2=y = TWO consecutive replies, r7 fix HARDWARE-CONFIRMED, multi-command console operational; T0/T4/R1/R2/R3=y; T1 crash = CARD BUG (read `9b810` = unmapped CPU addr → CPU fault → reboot; correct VA `1e9b810`; READ-ANYWHERE hazard confirmed, helper now guards RAM `<0x55000`/XIP `0x01E00000..0x01ECFFFF`, override `CH45_FORCE=1`); T3 name empty after auto-reconnect AND after fresh Delete+re-pair (run #2 `work/logs/ch45_card_20261204_160224.txt`) = incoming joins never classify (§30.14.19) — decisive retest = radio-dial (headset off → Paired→Connect → on) + `read b464 1` routing-byte discriminator**; name capture = classifier store hook `0x01E7EC98` (event buffer transient — capture is the only way); 293 B compiled-C cave `work/ch45/console.c` @`0x01EA7722` (oracle 0 `???`, jl_sim 16/16, objdump splice 4 regions 0 bad, suites 0/0); image `work/ch45_console.bin` `b0f04024…` = S1 + 4 sectors `0x61000`+`0x76000`+`0x83000`+`0xAC000` (279 B, uboot equal); stage `work/ch45_console.sh` + card `work/ch45_consolec.sh` (T0 = `test` twice — T0t/T0t2) + host helper `work/ch45_console.py` (`read`/`name`/`test`/`raw`); trial = read connected BT device name from Linux |
| `tools/Tools.md` | Reference for every script in `tools/` (§1 patcher, §3 crypto, §4 static analysis, §6 BT rig, §7 test suites) |
| `tools/isa/pi32v2.md` | The pi32v2 instruction-set notes; `pi32dis.py` parses it at runtime |
| `BIN/ FW/ Dumps/ work/` | User artifacts (firmware, dumps, scratch) — see `ARTIFACTS.md` |
| `disassembled/` | Generated full disassembly + decompilation tree (`tools/disassemble_app.py`) — gitignored, never publish |

When adding findings: create a new numbered chapter in `findings/`, add a row to the
index table in `findings/Findings.md`, and cross-link from `18-open-questions-next-steps.md`
when relevant. GitHub anchor slugs: lowercase, punctuation dropped, spaces → dashes.

## Non-negotiable technical facts (verified — do not re-derive)

- **Chip key `0xF181`**; 1 MiB SPI NOR; app flash `0x5000`–`0xC8FE0`;
  **VA base `0x01E00000` = app offset 0 = flash `0x5000`** (so `VA − 0x01E00000 = file
  offset` in `work/app_dec.bin`, and `flash = offset + 0x5000`).
- **Two independent cipher layers.** UBOOT (`0x0000–0x4FFF`): LFSR stream, poly
  `0x1021`, phase 32591 (`.bin`) / 31567 (`.fw`) → `tools/jl_decrypt.py`.
  App region: SFC/ENC per-32-byte-line scrambler, `key = chipkey ^ (addr >> 2)`,
  base 0 relative to app start → `tools/jl_sfcenc.py` (symmetric — also re-encrypts).
- **App-decrypt recipe:** `python tools/jl_sfcenc.py BIN/<file>.bin <out>` with
  defaults. Feed it the RAW `.bin` — never an LFSR `.dec` file (that yields garbage,
  entropy 8.0). Good app plaintext has entropy ≈ 6.92.
- **Option syntax:** `jl_sfcenc.py` (and friends) require the EQUALS form
  `--key=0xF181`; the space form crashes with `ValueError`.
- **VM area** plaintext @`0x0C9000` (magic `55 AA AA 55`, dual-bank @`0x0C9490`,
  append-only): BT names + 16-byte link keys. **32 device-specific bytes @`0x0C8FE0`**
  — a full-image reflash of a stock `.bin` destroys them; splice from the user's dump
  or use `--sectors` (see `ARTIFACTS.md` §4).
- **Erased flash `0x0CA000–0x0FC000`** (~208 KiB of 0xFF) exists beyond the app end;
  no code references it. Trampoline target for future code, pending an SFC-mapping test.
- **Single global BT device struct at RAM `0x102F0`** (809 refs): the app models ONE
  remote BT device. Routing-mode byte at RAM `0xB464` (`b[0xB390+0xD4]`). Classifier
  `0x01E7EC28` (name → mode 1–4) is reached only via ops-table `[0xBF48+0x4]`.
  Details: findings ch. 22 (§9B).
- **BT protocol:** PTT events are `+SPP=P`/`+SPP=R` (NUL-terminated) over SPP
  RFCOMM ch 2; HFP AG is ch 6; the radio *sends* `AT+MPTT=1/0` as an RX-squelch
  notification (it is not an inbound command). Radio doesn't answer SDP.
- **pi32v2 encodings:** 32-bit call/goto `target = addr + 4 + sign_extend_23(A:B<<1)`;
  `if (r0==N) goto`: word0=`00 f8`, word1=`(N<<9)|disp9`; PF tbb table entries at
  `0x01E75DDC` encode `(target − 0x01E75DDC)/2`. Full notes: `tools/isa/pi32v2.md`,
  findings §9A.26/§9A.50. **Validated against the official LLVM objdump (`-mcpu=r3`):
  12,786 common branch targets, 0 mismatches** (ch. 24 §24.5). ELF machine 0xF1.
  **Re-confirmed 2026-11-10 against the open oracle-verified table
  [`jvitkauskas/pi32v2-isa`](https://github.com/jvitkauskas/pi32v2-isa) (ch. 34): every
  H3+ patch-site encoding correct, 0 length mismatches over 327,211 decoded words;
  length rule = first word `<0xE000` → 2 B, `0xFF00–0xFFEF` → 6 B, else → 4 B.
  One spelling corrected: `00 23 80 00` (`--no-l2cap-disconnect` entry no-op) is
  `r0 = [sp+12]; rts` (early return, garbage r0 — callers ignore it), NOT
  `mov r0,#0; rts`; true `mov r0,#0; rts` = `40 20 80 00`.**
- **Ecosystem (ch. 24):** correct SDK is `fw-AC63_BT_SDK` `cpu/br23` (= AC635N; the
  AC630N SDK is q32s/bd29 — wrong core). SFCENC regs @`0x1F0C00` (`KEY` u16 +
  `UNENC/LENC_ADRH/L`). Full flash map: `app.bin` @`0x5100`, VM @`0xC9000` size
  `0x34000` (**the "erased" 0xCA000–0xFC000 span is VM-reserved**), BTIF @`0xFD000`,
  EXIF @`0xFE000`, key_mac @`0xFF000`. The btstack API supports 1拖2 multipoint
  (`__set_user_ctrl_conn_num`, `__set_hfp_switch/restore`) — single-device is app-layer.
  `.ufw` table = 0x40 hdr + N×0x50 entries (LFSR key 0xFFFF, CRC16-verified); the
  `JL_FW` trailer is its `tail.bin` entry.

## The main tool

`tools/patch_h3plus_firmware_bluetooth.py` (pure stdlib Python):

```
python tools/patch_h3plus_firmware_bluetooth.py <src> [<dst>] [--show]
    [--bluetooth-mode|--bt|-b 1-6]   # default 4 (duplex, HW-confirmed)
    [--PTT=BT-PTT|PTT] [--PTT2=...] [--OD-PTT=...]   # 20 action pairs build directly
    #   actions: PTT PTT2 BT-PTT BT-PTT2 OD-PTT (BT-PTT2 = BT mic forced to VFO B, HW-confirmed)
    [--conn-num=1|2]   # user_ctrl_conn_num gate, 1 byte; HW-tested insufficient (ch.22 §9B.10.2/§9B.11)
    [--no-kick]        # NOP the app disconnect kick @0x01E5B22A (r0=3; rts); Option A = with --conn-num=2 (ch.26 §26.7)
    [--force-page-scan] # NOP page-scan disable branch @0x01E18B0E (nop;nop) — radio stays connectable while connected; Option A2 (ch.26 §26.9)
    [--force-role-keep] # ACL accept role -> 0xAA keep-role (goto 0x01E1A4C8) instead of stock 1 become-master; experiment E4 (ch.27 §27.8)
    [--no-disconnect-13] # NOP app disconnect executor @0x01E178CE (call 0x01E07B08); E6 — E3 proved the incumbent-kill on radio-initiated joins is app-level (ch.27 §27.10)
    [--no-pairing-kick] # NOP reason-0x16 pairing kick @0x01E21DE4 (disconnect-ALL loop) + @0x01E21EC4 (single) via thunk 0x01E19492; E7 field-FAILED 2026-10-09 for accessory incumbent (ch.27 §27.12/§27.13)
    [--no-cleanup-kick] # NOP the three remaining 0x13-capable wrapper callers @0x01E19AD0/0x01E19B14/0x01E20AB2; E8 HW 2026-10-19 PARTIAL SUCCESS — HCI-level eviction fully dead (ch.27 §27.14/§27.15)
    [--no-l2cap-teardown] # NOP the two user_send_cmd_prepare(0x4a) L2CAP-teardown posts @0x01E61E22 (Paired->Connect UI) / 0x01E60188 (mode setter); E9 field-FAILED 2026-10-20 (close persisted) (ch.27 §27.15/§27.16)
    [--no-spp-close]     # no-op spp_channel_disconnect() entry after push-rets @0x01E173EE (r0=0; pc=[sp++] -> return 0) — E10 field-FAILED 2026-10-20 (all-channel walk bypasses it) (ch.27 §27.16/§27.17)
    [--no-l2cap-disconnect] # NOP je r11,#0x4a dispatch branch @0x01E17974 + entry-no-op l2cap_disconnect() @0x01E173D0 (early return `r0=[sp+12]; rts` — r0 garbage, callers ignore; ch.34 correction); E11 HW 2026-10-20 EVICTOR DEAD — new walls = pairing lockup + single-SPP-session (ch.27 §27.17/§27.18)
    [--incoming-mode3] # R3 FIELD-FAILED: force routing byte 3 at incoming tbh (ch.30 §30.14.18-23)
    [--incoming-hfp]   # R4 FIELD-FAILED: replay user_send_cmd_prepare(1,6,joining-addr) at tbh hook 0x01E61270 + cmd-1 is_1t2 bail NOP 0x01E17A2A (ch.30 §30.14.26-28)
    [--incoming-redial] # R5 FIELD-FAILED (goal) 2026-11-03: at tbh hook 0x01E61270, byte==1 && 2 conn recs inused -> arm re-dial mailbox 0x1A5F1=joiner (byte-wise) + HCI-Disc the incoming ACL -> stack epilogue re-dials with profiles; teardown 0xF0+match -> byte:=3. Field: two-device STABLE, ZERO freezes, audio never bound to Jabra (ch.30 §30.14.29-33)
    [--redial-bind] # R6a FIELD-FAILED 2026-11-04: requires --incoming-redial; ONE cave byte (+73 0x41->0x44) retargets the loop-guard RET->DONE = stamps routing byte 3 at our redial's connect-complete. Field: stamp EXECUTED (clean teardown) but audio never bound (mode-3 = state path, not a bind); S5 repair-press regression (ch.30 SS30.14.35-36)
    [--redial-current] # R6b FIELD-FAILED 2026-11-04: requires --incoming-redial; exclusive --redial-bind/--d1-target-wait. Guard branch cave +72 70 41->10 52 -> 90 B CUR window @0x01EA77D0: zero mailbox 0x1A5F1 + write stack current-device record (0xBF41..46 + b[0xBF3A]|=0x40) + post cmd 6 READ_REMOTE_NAME -> classifier 0x01E7EC28 self-stamps byte 3. Field: 5th identical goal-miss + S4 press-freeze + S5 TX-dead => byte/command tbh route DEAD (ch.30 SS30.14.37-39)
    [--redial-bind2] # R7 FIELD-FAILED 2026-11-06: requires --incoming-redial; exclusive --redial-bind/--redial-current/--d1-target-wait. Same CUR window @0x01EA77D0, new tail: R6b prefix (zero mailbox + current-device write) then byte:=3 + synth [sp+12]/[sp+16] payload + DIRECT goto bind block 0x01E61292 (bt-task loop FUN_01e60e44 case 0xB; is_current_device gate satisfied by the write; block posts cmd 0x1E SCO start). Phase A decoded the bind (ch.30 SS30.14.41-42); image work/ch30_r7.bin 575e593d. Field (SS30.14.43): 6th identical goal-miss (TX TID-PTT mic + RX silence) + S5 both-kick/TX-dead regression persists => IN-IMAGE BIND EMULATION DEAD; must not ship
    [--led-probe]      # ch. 36 LED debug probe: paints the LED state bytes RAM 0xB301..0xB307 all-ON
                       # and calls the vendor renderer 0x01EB70CE (RAM-blob lib, §36.8) at EVERY key-0x2A
                       # TX start (PTT/PTT2/BT-PTT), then resumes the stock TX start; requires a BT-PTT2
                       # action, exclusive with incoming_*/cmd5_target/gate_close/r1_*/d1_target_wait
                       # (cave overlap); 44 B @0x01EA7722 (ends 0x01EA774E) + 4 B handler-tail redirect;
                       # v1-v3 field 2026-11-12/13 = NO visible effect => verdict IMPRACTICAL, probe
                       # DROPPED 2026-11-13 (SS36.10); option kept marked dropped - no v4
    [--bind-c]         # ch. 37 compiled-C bind routine v4 (SS37.16): DIAL stamp 4 B hook at the
                       # dial wrapper 0x01E600B4 records every radio-dialed BD_ADDR (RAM 0x1C000);
                       # tbh hook 0x01E61270 + 290 B cave @0x01EA7722 (256 B body + 26 B stamp tramp @0x01EA782A):
                       # incoming join byte==1 + both records live + DIAL matches exactly one ->
                       # target = OTHER record (last-dialed NEVER kickable), 500 ms TMRADD tick
                       # kicks it (FIND 0x01E17420/KDISC 0x01E07B08 h,0x13), gone -> b[0x10E00]|=0x40
                       # direct (no setter) + USP(1,6,addr) DIRECT @0x01E1792E (v4: wrapper call dropped - its 0x4A preamble = l2cap_disconnect_all_channel = incumbent-SPP killer) + inchfpbail NOP @0x01E17A2A (is_1t2 bail silently dropped cmd 1); 0xF0
                       # teardown re-arms (self-heal); statics RAM 0x1C000..13; exclusive
                       # incoming_*/redial_*/cmd5_target/gate_close/r1_*/d1_target_wait/led_probe;
                       # oracle + jl_sim 11/11 PASS; v1 FIELD-FAILED SS37.7; v3 FIELD-FAILED SS37.12 (mid-instruction resume 0x01E600B8 broke every dial); v3b 1-byte fix resume 0x01E600BA SS37.13; v3b FIELD SS37.14: connectivity FIXED but 9th goal-miss + SPP dies post-engage; v4 BUILT SS37.16 (image work/ch37e_bindc.bin b91b3535…, 274 B, 4 sectors, jl_sim 12/12); v4 FIELD-FAILED SS37.17: goal-miss #10 + reboot crash + SPP keying dead => IN-IMAGE BIND ROUTE CLOSED, option kept marked dropped - no v5; NEXT SS37.18 free reverse-order test on S1 (Jabra first)
    [--sectors=PREFIX] [--only SITE]
```

- Understands both `.bin` and `.fw` containers; does the SFC/ENC crypto internally.
- `--show` reports per-site state (stock / patched / partly modified) — run it first.
- Direct-rewrite model (§9A.50): the tbb table is NEVER touched; bodies at
  `0x01E75E38`/`0x01E75E42` and the release window at `0x01E75E78` are rewritten.
- Legacy swap images (tbb bytes `332e`) are detected and refused — do not "fix" this.
- **After ANY change to this tool, run both suites and require 0 failures:**
  `python tools/verify_actions.py` and `python tools/verify_cli.py`.
  SystemExit messages go to stderr — check both streams.

## Static-analysis workflow (decrypted app)

- **Before re-deriving anything:** check [findings/29](../findings/29-static-analysis-reference-map.md)
  first — it is the single lookup table of every SDK function VA, RAM structure and patch
  site already located (btstack/controller/app layers + wire facts).

- **Open ISA reference (2026-11-10, [findings/34](../findings/34-pi32v2-isa-open-reference.md)):**
  [`jvitkauskas/pi32v2-isa`](https://github.com/jvitkauskas/pi32v2-isa) is a CC0,
  oracle-verified pi32v2 table (1165 forms, 1079 hardware-confirmed on AC791N,
  `-mcpu=r3` — our CPU model). It resolves nearly all `???` entries of
  `tools/isa/pi32v2.md` (6-byte `FF00–FFEF` compare-branches, `if (...) {` blocks,
  hw `div.u/s.rrr`, 32-bit stack ld/st, SFR `rmw.*`, named DSP group). Cross-check
  with `python3 tools/isa_xcheck.py work/app_dec.bin`; decode the gaps with
  `tools/pi32dis.py --upstream=../pi32v2-isa` (additive fallback, marked `;upstream`).
  Caveat: hardware facts are AC791N, unmeasured on our BR23 die.

- **MANDATORY SECOND OPINION (user directive, 2026-11-10):** every NEW cave body,
  trampoline, patch encoding or hand-written instruction sequence must be verified
  against the upstream oracle table BEFORE flashing - run the bytes through
  `python3 -m pi32v2isa disasm <hex>` (or `tools/pi32dis.py --upstream=../pi32v2-isa`
  on a staged image) and confirm the decode matches intent, instruction lengths and
  re-entry alignment. Reason: our hand spec has ~23k-word decode gaps and 6-byte
  `FF00-FFEF` forms that desynced old listings and silently corrupted xref
  conclusions ([findings/34 SS34.2, SS34.12](../findings/34-pi32v2-isa-open-reference.md));
  a cave that lands on a form our table misses decodes as garbage in `work/full.lst`
   yet runs fine - only the upstream table shows the truth. Additionally run `tools/jl_sim.py` pre-flash on every cave - `--patch VA:HEX` overlay + `--expect rN=VAL` assertions execute the patched code on the AC791N hardware-fitted CPU model (ch. 35; sim PASS = logic evidence, flashing stays the final authority) - and, once the pinned toolchain is fetched (`tools/jl_oracle.py fetch`), `tools/jl_oracle.py site VA:HEX` for the JieLi-authority decode/length/re-entry verdict ([findings/35](../findings/35-pre-flash-simulation-and-pinned-oracle.md)).

- `work/full.lst` (user-generated, 19.5 MB) is the v1.0.50 disassembly; format:
  `01E00000  3e 58  [005000]  mnemonic`. Regenerate with `tools/pi32dis.py`.
- `tools/xref.py <img> <VA>` decodes call/goto xrefs; **callback functions have zero
  direct xrefs** — always follow up with `tools/findva.py <img> <VA>` which finds
  32-bit LE pointer-table entries (that's how the classifier was found at file
  `0x018450`).
- `tools/freespace.py` verifies zero-run candidates; trust the cross-version ALLZERO
  column, NOT the `code=` flag (`0x0000` decodes as `nop`). Even ALLZERO blocks need a
  pointer scan (every 2-byte-aligned LE word) before use — one candidate died as a
  runtime draw buffer.
- Verdict on free code space inside the app: **no zero-run with code alongside**, but
  verified ALLZERO caves do exist — the 364 B run @`0x01EA76DE` (ALLZERO in v44/v45/v50,
  pointer-scan clean) carries the BT-PTT2 code (ch. 23). Larger space: the erased flash
  beyond `0xC8FE0` via trampolines, or an SDK rebuild.

## Platform independence (mandatory)

**This project is platform-independent by design — do not tie new code, scripts, or
docs to any single OS.** There are no PowerShell (`.ps1`) or batch (`.bat`/`.cmd`)
scripts here, and none should be added.

- **Every tool is pure Python 3, stdlib-first** (`numpy` only for `jl_phasemap.py`),
  and must run unchanged on Windows, Linux and macOS. Invoke with `python`
  (`python3` in the Linux BT rig); inside Python, spawn sub-processes with
  `sys.executable`, never a hard-coded interpreter name.
- **Always use forward slashes in paths** — Python accepts them on Windows too. Never
  build paths by concatenating `\\`; use `os.path.join()` / `pathlib` in code, and
  `../tools/...` style relative paths in docs.
- **No OS-specific system calls, drive letters, `%VAR%`/`$env:` expansions, or
  shell-only utilities** in the tools. Read/write files as UTF-8 explicitly
  (`open(..., encoding="utf-8")`) so behaviour doesn't drift with the platform's
  locale or default newline translation.
- **The one deliberate exception:** the Bluetooth test rig (`tools/bt_*.sh`, and the
  root-requiring `tools/bt_*.py`) needs **Linux/BlueZ** (WSL works if the BT adapter is
  passed through) — the radio must usually initiate the connection. Keep that
  limitation where it is; do not spread OS coupling into the firmware/crypto/analysis
  tools.
- **Documentation examples are shell-neutral:** mark command blocks
  <code>```bash</code> (never <code>```powershell</code>) and write them so they work
  in bash, pwsh and zsh alike. The historical Windows/PowerShell gotchas are preserved
  as a record in `findings/17-tooling-index.md` only — the tooling no longer depends
  on them.
- The two `work/` helper scripts (`add_license_headers.py`, `split_findings.py`) are
  the Python ports of the former `.ps1` one-offs; `tools/verify_cli.py` is the Python
  port of `verify_cli.ps1`. Prefer extending these over reintroducing shell scripts.

## Environment notes

- Developed on both Windows and Linux; the tooling is verified to run on either.
  Python 3.13+ recommended; tools are stdlib-only except `jl_phasemap.py` (numpy).
- Bluetooth test rig (`tools/bt_*.py|sh`) runs on **Linux/BlueZ only** (WSL works if
  the BT adapter is passed through). The radio must usually initiate the connection.
- `work/` is scratch — regenerate, don't curate. Key files: `work/app_dec.bin`
  (v50 app plaintext), `work/decrypted/v44_app_dec.bin`, `v45_app_dec.bin`.

## Editing conventions in this workspace

- **Write findings down IMMEDIATELY (user directive, 2026-10-29).** The moment anything
  is discovered, executed, or created, record it in the findings documents — do not
  batch documentation to the end of a session. Analysis results → the relevant chapter
  (new §number as needed); builds/flashes/experiment runs → the ch. 30 ledger + the
  chapter under test; tool changes → `tools/Tools.md` + `findings/17`. The repo is the
  durable memory: any interruption must leave it current enough to recover from.
- **Use `replace_string_in_file` / `multi_replace_string_in_file` for `.md` edits.**
  `insert_edit_into_file` has silently no-opped twice on `Findings.md` in this repo.
- **NEVER open a CRLF file with `newline="\r\n"` and write it back the same way**
  (incident 2026-11-03: this appended a stray `\r` to every line on each write and
  eventually duplicated whole sections of this file). Correct pattern: read and write
  with `newline=""` (no translation), or restore from git and re-apply edits.
- Keep chapter cross-references as relative links with correct GitHub anchor slugs;
  when renaming a heading, update every link to it.
- Documentation voice: factual, evidence-first. Mark UNTESTED claims explicitly.
  Distinguish "statically inferred" from "hardware-confirmed".
- New tools: Python stdlib-first, SPDX MIT header after the docstring, document in
  `tools/Tools.md` (TOC + section) AND the table in `findings/17-tooling-index.md`.
- Never run `git push`, flashing commands, or destructive disk operations autonomously.
  Flashing is the user's action; print the exact `jl-uboot-tool` commands instead
  (`--sectors` route preferred; always `read` back and compare after `write`).
  **Sector-level writes additionally verify the whole starting point:** after writing,
  `read 0x00000000 0x100000` and byte-compare the strict region `0x0000–0x0C8FDF`
  (bootloader + app) against the expected image — excluding the 32 device-specific
  bytes @`0x0C8FE0` and the VM/metadata region @`0x0C9000+` (pairing data legitimately
  differs). Any mismatch outside those is a STOP (see `findings/30` §30.3).
  **And remember the absolute rule above: the stock uboot `0x0000-0x4FFF` must be
  present in every image — `tools/jl_hidboot.py` (PTT+1+power-on HID) is the ultimate
  fallback and only exists while that region is intact.**
- **Never produce rollback material of any kind (user directives 2026-11-03 + 2026-11-11).**
  No `*rb.sh` rollback scripts, and — new 2026-11-11 — do not even record rollback
  **recipes** in findings or reply text: the user restores or builds any image they want
  themselves. Omit rollback sections entirely; spend the effort on the experiment instead.

## Current state & open frontiers (as of 2026-11-10)

**2026-11-17 — two-device effort re-planned in [Ch. 39](../findings/39-two-device-master-plan.md)
(master plan of record).** Baseline: radio now holds `Dumps/dump_internal.bin`
`bf86a705…` = full-chip restore of **unpatched stock v1.0.50** (app region
byte-identical to `work/app_dec.bin`; uboot asserted equal) — clean for Phase 0,
S1 needed for Phase 1.2/2.5. Phase 0.2 contradiction (§38.7 vs §9A.19/20) **RESOLVED
2026-11-18**: bench runs A/B (ch39 §39.11) — bonded AND unbonded PC-originated ch-2
sessions BOTH stream `+SPP=P/R`; bond hypothesis REFUTED; §38.7's "no events" =
capture artifact (its `rfcomm connect … | head` under `timeout` never read the socket
— §38.24). Button channel map: **ch 2** = SPP PTT events, **ch 4** = HF-role SLC
(`AT+BRSF=671` unanswered), **ch 10** = mute unknown; all other channels refused
(§39.4.1). Next: Phase 1 observability (HFP stand-in + TID-PTT emulator
`tools/bt_ptt_emulator.py` BUILT + audio-truth rig; needs S1 on the radio) → Route A
(PTT pages via USB_KEY dongle, ch39 §39.6) in parallel with scoped Route B designs
(ch39 §39.7).

**2026-11-17 correction — PTT boot entry:** findings/38 §38.21 supersedes §38.9's
claim that RCSP E3 enters USB boot mode. Inspected SDK selects Bluetooth/dual-bank
OTA, not USB; PTT RCSP support and USB-HID entry remain UNVERIFIED. E2 can start
loader download on single-bank builds: do not call E1/E2 probes categorically
harmless. Vendor advertises a radio-programming cable, so the port's pinout and
native USB capability remain unknown, not proven charging-only.
**Cable-image follow-up (§38.22):** vendor image shows a radio-programming data
path, not a visible CH340. Distinguish USB-host cable from direct UART pinout;
identify cable/capture working ODmaster traffic. SDK UART_UPDATA exists, but PTT
boot access and own-flash readback remain UNVERIFIED.

Done: both ciphers broken · classifier decoded · routing modes 1–6 mapped · key-remap
patches HW-confirmed (BT-mic PTT, duplex) · patch tool + 2 test suites green ·
multipoint architecture mapped (ch. 22) · **BT-PTT2 hardware-confirmed** (ch. 23:
`--PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT` works with and without a headset; normal
PTT unaffected, no `gp+0xC7` flag leak) · **ecosystem sweep: right SDK found (`fw-AC63_BT_SDK`
`cpu/br23` = AC635N), `.ufw` table located, official objdump validated our disassembler
(12,786 targets, 0 mismatches), stack API proves 1-to-2 multipoint** (ch. 24) ·
**multipoint gate `user_ctrl_conn_num` located + `--conn-num=2` patch built**
(ch. 22 §9B.10.2) — **hardware-tested 2026-10-03: eviction persists** (ch. 22 §9B.11 —
its "`[1 x conn_info]` data model" root cause was **corrected 2026-10-06**: our build
has 2 conn slots; the wall is the controller library, ch. 27) · **eviction decision located 2026-10-04** (ch. 26): app-level
kick `0x01E5B22A` posts cmd 5 to the controller-queue relay `0x01E22890` (sole
HCI-Disconnect executor `0x01E074DE`, reason 19); the stack never evicts; 4-byte
kick-NOP experiment + options analysis in ch. 26 §26.7 · **open ISA reference adopted
2026-11-10** (ch. 34): [`jvitkauskas/pi32v2-isa`](https://github.com/jvitkauskas/pi32v2-isa)
CC0 oracle-verified table cross-checked against all our hand encodings (0 length
mismatches over 327,211 words; one `00 23` spelling corrected) + new
`tools/isa_xcheck.py` + `pi32dis.py --upstream` gap fallback; its LLVM fork
(`pi32v2-llvm`, releases `pi32v2-23.1.5-5`, reads JieLi LLVM-4 bitcode 4898/4900)
supercharges the ch. 25 compile route and ch. 28 SDK rebuild.

Open (in priority order):
1. ~~Hardware-validate BT-PTT2~~ ✅ **PASSED 2026-09-30** (ch. 23 §9C.8): flashed
   `--PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT`; works with and without headset, normal
   PTT always works (no `gp+0xC7` leak). Label rendering verified statically for all
   nine menu languages (ch. 23 §9C.9 — stock never localises these labels; all 20 combos
   re-scan clean) and on the display (2026-10-01: `--PTT2=BT-PTT2 --OD-PTT=BT-PTT`
   shows "BT2"/"BT PTT" correctly). BT-PTT2 fully validated; nothing in ch. 23 untested.
2. ~~Run `tools/bt_multipoint_probe.py <mac>` on Linux/hardware~~ ✅ **RUN 2026-10-01**
   (ch. 22 §9B.6.1): profile-level multipoint OK (SPP+HFP concurrent over one ACL, PTT
   keys with both up); a second *physical* device (real headset) **evicts** the first —
   the cap is the app's single-active-device policy, not the stack. Reverse 2-ACL test
   done 2026-10-02: `EHOSTDOWN` — radio not connectable while connected (page-level
   refuse). Policy = one active device; radio-initiated joins evict; incoming refused.
   Gate found in SDK bitcode (ch. 22 §9B.10) and **fully located in our image
   2026-10-02** (ch. 22 §9B.10.2): `user_ctrl_conn_num` = RAM `0xBF39` bits 4–5
   (`_stack_config` base `0xBF24`; blob @`0x01EC2064` +21 = `0x11`, alignment now
   proven); inlined setter `__set_user_ctrl_conn_num(1)` @`0x01E182B0` (single caller
   `0x01E60EB0`); reader @`0x01E1787C`. One-byte patch (`0x24→0x25` @file `0x182DD`)
   shipped as `--conn-num=2`. **HW TEST 2026-10-03: FAILED — eviction persists both
   directions** (byte verified `31 25` in the written image). Root cause found
   (ch. 22 §9B.11): reader `0x01E1787C` is `is_1t2_connection()` (scan-management
   only); the 1拖2 core `multi_bd.c` compiles to ZERO functions in every br23 SDK
   build; and `user_info_t` embeds `[1 x conn_info]` in ALL public btstack.a builds
   (bd29/br23/br25/br30/bd19/br34) — the host stack tracks ONE BR/EDR link. The
   controller (bredr_table, `[4 x ...]` arrays) could do more; the precompiled host
   stack cannot. **Eviction decision LOCATED 2026-10-04 (ch. 26):** app kick
   `0x01E5B22A` (handle @`0x102F0+0x82`) → cmd 5 → queue `0x1A688` → relay
   `0x01E22890` case 5 (`0x01E22996`, sole executor) → `0x01E074DE` (reason 19);
   callers = BT on/off toggle `0x01E6076C(0)`, power API `0x01E83D84(1)`, command
   table @`0x01E9C9DC` entry[1]. Stack never evicts (op 4 never posted; incoming
   accepted blindly; `create_bt_new_conn` NULL when slot held — the kick frees the
   slot). **Option A implemented 2026-10-04** as `--no-kick` in the patch tool
   (kick early-return `0x01E5B22A: 75 04 c5 ff → 40 23 80 00` = `r0=3; rts`; both
   test suites green). **HW round 1 2026-10-05: kick-NOP CONFIRMED** — incoming
   attempts no longer evict the headset (readback-verified NOP), but the radio
   answers no pages while connected (btmon `Page Timeout`; scan policy re-enables
   page scan only when `is_1t2_connection()` false, vendor `multi_bd.c` compiled
   EMPTY). **Option A2 shipped 2026-10-06** as `--force-page-scan` (NOP the
   page-scan disable branch `0x01E18B0E: 80 41 24 16 → 00 00 00 00`; every setter
   call enables page scan; suites green). **NEXT: hardware test** Option A2
   (`--conn-num=2 --no-kick --force-page-scan`): PC/PTT pages the radio while the
   headset holds HFP — does the ACL + SPP come up without eviction? If SPP is
   refused, next gate = app single-device SPP/profile binding (struct `0x102F0`).
   (Side effects to expect: BT-off/menu-disconnect no longer release the link;
   radio always connectable.)
   **COURSE CORRECTION 2026-10-06 (ch. 27): the firmware already has 2 `conn_info`
   slots** — stride `0x1C`, array `0x1A5B8`–`0x1A5F0`, inused bit29 of word `+0xE`;
   pools vendor-widened (2 `rfcomm_multiplexer`s, 18 l2cap_service, 20 l2cap_channel,
   6 rfcomm_service/channel vs SDK defaults 4/5/1/3/3). §9B.11's `[1 x]` was the SDK
   default layout, not ours — **widening `conn_info` is unnecessary**. All 13 HCI-
   Disconnect (0x406) sites enumerated: kick (dead under `--no-kick`), reason-0xF
   timeout path, wrapper `0x01E07B08` (reason-0x13 callers are explicit disconnect
   commands only). Round-2 capture decode (`btmon -r`): second link dies at LL level
   ~644 ms after the page (Connect Complete 0x13, no success-then-disconnect) — the
   radio's **controller** terminates it; the host Connection Request handler
   (`FUN_01e19e44` case 4) always accepts incoming ACLs (role 1, or 0xAA if
   `DAT_0000c02b & 8`). **The wall is the prebuilt controller library.**
   **NEXT: experiments E1–E5 (ch. 27 §27.8)** — E2 (headset + outgoing page to
   TID-PTT) is the cheapest decisive test. **E4 SHIPPED 2026-10-07** as
   `--force-role-keep`: the case-4 ACL role test at `0x01E1A03A` (`lb.z
   r0,[r9+0x107]` + `jmnz`, flag = RAM `0xC02B` bit 3, init `0x00` → stock role
   1) becomes an unconditional `goto 0x01E1A4C8` (the `mov r1,#0xaa` keep-role
   load) + nops; SCO/eSCO/reject branch away earlier so they are unaffected;
   both suites green. E4 build = `--conn-num=2 --no-kick --force-page-scan
   --force-role-keep`. **E4 image BUILT 2026-10-07** (`work/e4_twodev.bin` +
   `work/e4_01F000.bin`, from the user's dump): A2→E4 is a **single 4 KiB sector
   write @flash `0x01F000`** — every other patch sector byte-identical to the radio
   (A2 rebuild reproduces the 10 flashed sectors exactly; radio readback `rb_060000`
   matches the E4 `0x060000` sector); all 4 patch bytes verified in the decrypted
   image. **E4 HW-tested 2026-10-07: FAILED** — the flashed image is byte-identical
   to `work/e4_twodev.bin`; E1 OK, but the incoming second link still dies at LL
   (~722 ms, 0x13) with the PC even offering role switch; and a radio-initiated
   headset join killed the PC's SPP link despite `--no-kick` (second eviction path:
   disconnect-current wrapper `0x01E07B08` / dispatcher cmd 8/10, or the
   controller). **E3 RUN + LOCATED 2026-10-08 (ch. 27 §27.10): the incumbent-kill is
   APP-LEVEL** — btmon shows a graceful L2CAP Disconnection Request/Response then
   Disconnect Complete `0x13` (handle 1) ~15 s into the headset join; executor =
   the `disconnect(handle,0x13)` call @`0x01E178CE` (find-conn `0x01E17420` modes
   0/2 → wrapper `0x01E07B08`), reached from dispatcher `0x01E1792E` case `0x4A`
   ("disconnect current": mode-set `0x01E60188`, BT-task UI "connect selected
   device" `0x01E61E22`) + stack dispatcher `0x01E21AF8` cases 8/10. **E6 SHIPPED
   2026-10-08** as `--no-disconnect-13` (NOP @`0x01E178CE`; suites green); E6 image
   `work/e6_twodev.bin` built — diff vs flashed E4 is 4 bytes in ONE sector,
   flash `0x01C000`. **E6 HW-TESTED 2026-10-08: PASSED (ch. 27 §27.11) —
   MULTIPOINT ACHIEVED radio-initiated.** PC SPP incumbent SURVIVED a
   radio-initiated Jabra headset join; both links stayed up (only Disconnect
   in the capture = the user's power-cycle, reason 0x08), SPP PTT keyed the
   radio with both devices connected, normal PTT unaffected. The
   "controller wall" is therefore **incoming-pages-only** (a second device
   paging the radio still dies at LL ~700 ms, 0x13); outgoing joins work.
   **Side effect:** after a second device joins, the radio's AT+MPTT
   squelch notifications arrive malformed on the first device's SPP channel
   (cr-bit flipped, "+MP" fragments; +SPP=P/R echo path unaffected) —
   root-cause = open static item. **NEXT:** user trialing the TID-PTT button
   as third device (pools are 2-slot — cap expected); confirm HFP audio to
   the headset; root-cause the malformed notifications; E5 (SCO scheduling)
   stays secondary.
   **E6 FIELD OBSERVATIONS + E7 SHIPPED 2026-10-09 (ch. 27 §27.12):** user
   reports (a) mic audio on the headset speakers during BT-PTT TX = the SCO
   downlink is live in the 2-link state (first HFP-audio evidence in
   multipoint), (b) pairing mode / Connect-on-new-device **still kicks** the
   incumbent — a THIRD executor: reason-`0x16` disconnect-ALL in stack
   dispatcher `0x01E21AF8` (sites `0x01E21DE4` loop + `0x01E21EC4` single,
   both via thunk `0x01E19492` → wrapper `0x01E07B08`; E6 only NOP'd the
   `0x13` one), and (c) power-cycle reconnects the last device = expected
   single-device reconnect flow (struct `0x102F0`). Shipped
   `--no-pairing-kick` (8-byte NOP, both sites; suites green); E7 image
   `work/e7_twodev.bin` = E6 + NOPs — one sector write @flash `0x026000`,
   pairings survive. **E7 FIELD TEST 2026-10-09: FAILED for the accessory-incumbent
   case (ch. 27 §27.13)** — with the TID-PTT button as incumbent, Paired→Jabra→Connect
   still kicks it instantly, while the same flow with a **PC** incumbent stays clean
   (E6): the surviving kick is **device-class-dependent** through an executor NOT yet
   located (all known `0x13`/`0x16`/kick sites NOP'd or action-gated; `0x01E20AB2` and
   the `FUN_01e1792e` jumptable probes negative). `0x026000` flash readback pending.
   Also confirmed from the field: **SCO stays open after BT-PTT release** (radio-mic
   sidetone to the headset; press → headset mic = BT-PTT working) = first end-to-end
   HFP-audio-in-multipoint evidence; **Pairable is gated while connected**; **Delete
   leaves the link up** (our NOPs) and wedges pairing until power-cycle. Multipoint
   stands as **confirmed with a PC-class incumbent only**. **NEXT:** readback, then
   V2a (PC incumbent + Jabra Connect regression) and V2b (PC incumbent + TID-PTT
   Connect under `btmon -w`) to pin the kick's reason code; a third ACL stays
   impossible (2-slot pools).
   **V2b RUN + E8 SHIPPED 2026-10-19 (ch. 27 §27.14):** readback **clean**; V2b evicted the
   **PC** (graceful L2CAP + HCI `0x13`) when the accessory was the connect target → shipped
   `--no-cleanup-kick` (NOPs the three remaining 0x13-capable wrapper callers
   `0x01E19AD0`/`0x01E19B14`/`0x01E20AB2`; E8 image = two sectors `0x01E000`+`0x025000`).
   **E8 HW-TESTED 2026-10-19: PARTIAL SUCCESS (ch. 27 §27.15)** — behavior changed exactly as
   designed: the radio sent **no HCI Disconnect at all** (PC bluetoothd dropped the ACL
   locally, 0x16/MGMT 0x02, after the radio closed only the RFCOMM channel: L2CAP
   Disconnection Request ident 17 DCID 64 SCID 67). HCI-level eviction fully dead. Closer =
   app **L2CAP channel-close** `user_send_cmd_prepare(0x4a)` = `l2cap_disconnect_all_channel()`
   (`l2cap_run` state `0xd` sends the L2CAP Disconnect Request), posted **unconditionally** by
   the Paired→Connect UI `0x01E61E22` + routing-mode setter `0x01E60188`; **no class check
   exists** — the class-dependence was a flow artifact (fresh-pairing posts no `0x4a`; PC
   keeps the ACL on a channel-only close; SPP-only accessories drop their ACL instantly).
   **E9 SHIPPED as `--no-l2cap-teardown`** (NOPs both posters; 8 bytes; two sectors
   `0x065000`+`0x066000`; pairings survive; suites green, all twelve sites verified).
   **NEXT: E9 HW test** T1 = repeat V2b under btmon (expect NO L2CAP Disconnection Request,
   PC alive; watch whether the TID-PTT SPP binds — single-SPP-session `0x1A740` = candidate
   next wall) + T2 (E7 scenario); E10 fallback = je-NOP dispatcher branch `0x01E17974`.
   **E9 HW-TESTED 2026-10-20: FAILED (ch. 27 §27.16)** — with both `0x4a` posters NOP'd
   (readback-verified) the radio still sent the L2CAP Disconnection Request identically
   (ident 20, DCID 64, SCID 69; closing channel SPP-confirmed). **Closer root-caused:**
   `spp_channel_disconnect()` `0x01E173EC` (SPP control block `0x1A740`, live CID `[cb+2]`
   → `l2cap_disconnect` `0x01E173D0` → state `0xd` → `l2cap_run`) — reached press-time via
   the `spp_connect` **single-SPP-session chokepoint** (`0x01E1750c`, busy-path `0x01E1751E`:
   close incumbent, return −2, retry) + the `0xB` DISCONN_SDP_MASTER path
   (`0x01E20BD2`/`0x01E20E92` → `FUN_01e21af8` case `0xB` → `0x01E1786C`). The dependence is
   on target **profile**, not class (SPP targets close the incumbent's SPP channel; HFP never
   touches it — E6); `0x4a` was a co-actor. **E10 SHIPPED as `--no-spp-close`** (entry no-op
   `r0=0; pc=[sp++]` @`0x01E173EE` (after `push rets` -> return 0); 4 bytes; **ONE sector `0x01C000`**; pairings survive;
   suites green, all thirteen sites verified). **NEXT: E10 HW test** T1 = repeat V2b under
   btmon (expect NO L2CAP Disconnection Request, PC alive; TID-PTT SPP bind = candidate next
   wall, single-SPP-session `0x1A740`); E11 fallback = NOP the 4 SPP-SM `FUN_01e173d0` calls
   (`0x01E235B8`/`0x01E2376A`/`0x01E23A50`/`0x01E23BF4`) or the `l2cap_disconnect` entry.
   **E10 HW-TESTED 2026-10-20: FAILED (ch. 27 §27.17)** — with `spp_channel_disconnect` NOP'd
   (readback-verified) the radio still closed the PC link with **TWO** L2CAP Disconnection
   Requests (idents 6/7, CIDs 65/64) = the `l2cap_disconnect_all_channel` walk bypassing the
   SPP primitive; E9 had only NOP'd the two `0x4a` posters, not the dispatcher branch
   `0x01E17974` nor the four direct `l2cap_disconnect` callers. (TID-PTT did pair+join but its
   key-presses never arrived = the single-SPP-session wall `0x1A740` already visible.)
   **E11 SHIPPED as `--no-l2cap-disconnect`** (NOP je-branch `0x01E17974` + entry-no-op
   `l2cap_disconnect()` `0x01E173D0` `r0=[sp+12]; rts` early return (r0 garbage, callers ignore — ch. 34 correction); 8 bytes; **ONE sector `0x01C000`**;
   pairings survive; suites green, all fifteen sites verified). **NEXT: E11 HW test** T1 =
   repeat V2b under btmon (expect NO L2CAP Disconnection Request at all, PC alive; TID-PTT
   SPP bind = candidate next wall); E12 fallback = gate the `l2cap_run` state-`0xd` send.
   **E11 HW-TESTED 2026-10-20: THE EVICTOR IS DEAD (ch. 27 §27.18)** — full-capture btmon
   shows **zero** radio-originated L2CAP Disconnection Requests and zero HCI Disconnects;
   the PC held its SPP session through an accessory pairing attempt for the first time (only
   teardown = power-cycle 0x08 timeout). Two NEW architectural walls: (1) pairing an SPP
   accessory while the PC holds SPP now **locks the radio up** (the app's connect flow waits
   on the blocked channel-close completion); (2) with two SPP devices connected, PC frames
   come back **echoed verbatim, no keying**, and the button's events don't key either —
   single SPP session `0x1A740` (last-connection-wins) vs current-device command routing
   (struct `0x102F0`). NOPs cannot fix this layer; **E12 deprioritized**. Remaining routes
   for two-SPP: code-cave SPP multi-session rewrite (ch. 23 cave + ch. 25 compile route),
   SDK rebuild, or the ESP32 combo-device workaround. **E11 FOLLOW-UPS 2026-10-20 late
   (ch. 27 §27.19): the Connect-press deadlock is GENERIC** (HFP/Jabra target deadlocks
   the app task too whenever a live SPP session exists — stack task alive, app wedged);
   sequential pairing avoids the lockup **but E11 corrupts normal operation from the
   first connect** (doubled `+SPP` echo, zero `AT+MPTT`, button keys nothing; reboot +
   re-pair no help). **Verdict: blocking closes → deadlock, allowing closes → eviction —
   NOP route EXHAUSTED, E12 deprioritized. Rollback to E7 prepared** (`work/e7rb_*.bin`;
   E11→E7 = 32 B across five sectors `0x01C000`/`0x01E000`/`0x025000`/`0x065000`/`0x066000`).
   Two-SPP = **rewrite** routes only: code-cave SPP multi-session (ch. 23/25), SDK rebuild
   (fork survey done, ch. 28), ESP32 combo device.
   **Ch. 30 R-series (2026-10-26/29):** F3-v3 = known-best base (full-image sha
   `1a1eaca1`); R1-a/b/c all field-FAILED with the identical Connect freeze;
   **R2 static analysis DONE 2026-10-28 → [Ch. 31](../findings/31-bluetooth-10-connect-press-flow.md):**
   the freeze is the **same-address page guard** `0x01E16824` (call @`0x01E21E76`), not an
   any-link wait (the loops read *transitional* controller links); press = settings handler
   `FUN_01e6ec9e`, cmd-5 post `call 0x01E1792E` @`0x01E6ECDA`; D1 = GO (optional R1-f),
   D2 = NO-GO. The **R1-e design** (press-store + target-aware cmd-5 kill on F3-v3) is
   specified in ch. 30 §30.14.11 — `--cmd5-target` implemented 2026-10-30, **R1-e/e2/e3
   all FIELD-FAILED** (hard freeze; async-kill-race model busted as sole cause; BISECT
   §30.14.12: **F3-v3 itself freezes on the Connect press** ⇒ R1-e innocent of the freeze;
   freeze onset correlates 1:1 with blocking channel closes across the E/F series).
   **R2-a = E7 recipe + `--cmd5-target --d1-target-wait`: FIELD-FAILED** (froze on every
   press; root cause `0x0001A5F1` = btstack dispatcher RE-PAGE MAILBOX poisoned by the
   presst cave). **R2-b = E7 + `--cmd5-handle` only: FIELD-FAILED** (same freeze). **BYTE
   PROOF + BISECT VERDICT 2026-11-01 (§30.14.15-16): `work/ch30_e7ref.bin` (`90bec320…`) =
   exact E7 rebuild, never freezes, press = stock kick ⇒ incumbent SURVIVAL under cmd 5
   for mask==0 accessory records itself deadlocks the app press flow — targeted-kill-on-
   manual-press DEAD on the stock app.** **§30.14.17: STABLE press-free TWO-DEVICE state
   on E7-ref** (TID-PTT first, Jabra pages in at its own power-on; crippling = app audio
   routing bound to first device). **§30.14.18-19: routing chain FULLY DECODED**
   (classifier `0x01E7EC28` name-only; teardown 0xF0 sentinel; connect-complete mode tbh
   @`0x01E61270` mode-1 NO-OP = the crippling). **§30.14.20: P6 PASS (Jabra-alone audio
   healthy); P7 incoming join accepted only ONCE per radio boot.** **R3
   `--incoming-mode3` BUILT + FLASHED + FIELD-FAILED 2026-11-02 (§30.14.21-25)** (forced
   mode-3 binds nothing — no HFP/SCO to incoming device; echo latched until reboot;
   teardown restores mic/speaker enables but NOT the RX-source). **§30.14.24 static
   correction: ch. 11 identities recovered (`0x50398`/`0x503CA` = local mic/speaker
   enablers, flags `0xB476`/`0xB477`) + tbh table off-by-one FIXED (mode1→`0x614A0`,
   mode3/5→`0x6128C` — state paths, not binds).** **R4 STATIC 2026-11-03 (§30.14.26):
   outgoing connect = `user_send_cmd_prepare(1, 6, addr)` (START_CONNEC_VIA_ADDR)
   @`0x01E60114` — profiles/SCO ride on it; incoming joins never post it.**
   **R4 BUILT + FLASHED + FIELD-FAILED 2026-11-03 (§30.14.27-28): `--incoming-hfp` = tbh
   hook `0x01E61270` + 58 B cave `0x01EA77F6` posting cmd 1 for the joining addr `[sp+20]`
   (routing byte UNCHANGED) + cmd-1 `is_1t2` bail NOP `0x01E17A2A`; image `work/ch30_r4.bin`
   `9168ac96…` = E7-ref + 3 sectors `0x01C000`+`0x066000`+`0x0AC000` (56 B). FIELD: Jabra
   paged in but TX stayed TID-PTT mic + RX SILENT — the replay fires (S4a SCO disturbance
   with incumbent) but opens no HFP/SCO to an already-connected ACL (cmd 1 is a DIAL
   command; same-address guard `0x01E16824` no-ops it); echo at first RX after Jabra-off ⇒
   worse than E7-ref. NEXT: R5 static — profile-start command family (far-path 12/14/18/74,
   NEVER 5) replayed at incoming tbh.** **R5 BUILT 2026-11-03 (§30.14.29–32): the
   kick+redial route — static rounds located the stack re-dial mailbox `0x1A5F1` (ODD,
   byte-wise) folded by dispatcher epilogue `0x01E2232E` → cmd 1 at `0x01E21E46`;
   `--incoming-redial` = tbh hook `0x01E61270` + 174 B cave `0x01EA7722` (ends exactly
   `0x01EA77D0`): arm mailbox with the joiner's BD_ADDR + HCI-Disconnect the incoming
   ACL → stack re-dials it = radio-originated dial, the E6/P6-proven profile path; loop
   guard + teardown `0xF0`+match → byte:=3; NO cmd-1 bail NOP; objdump + both suites green;
   image `work/ch30_r5.bin` `dc4b2704…` = E7-ref + sectors `0x066000`+`0x0AC000`
   (158 B); stage `work/ch30_r5.sh` + card `work/ch30_r5c.sh` ready (no rollback script
   per directive 2026-11-03 — recipe: 2 sectors from E7-ref). FLASHED 2026-11-03; card run —
   + card; verdict §30.14.33.** **R6a `--redial-bind` BUILT + FLASHED + FIELD-FAILED 2026-11-04 (§30.14.35–36): stamp EXECUTED (clean teardown, no echo) yet audio never bound — mode-3 at redial connect-complete is a state path, not a bind; S5 repair-press regression ⇒ R6a must not ship. Wall CONFIRMED = app current-device struct `0x102F0`.** **R6b `--redial-current` BUILT 2026-11-04 (§30.14.37–38): at OUR redial's connect-complete, branch to a 90 B CUR window @`0x01EA77D0` — zero re-dial mailbox, write the stack current-device record (`0xBF41..46` + `b[0xBF3A]|=0x40`), post cmd 6 READ_REMOTE_NAME → classifier `0x01E7EC28` self-stamps byte 3; objdump + both suites green; image `work/ch30_r6b.bin` `7f2af259…` = E7-ref + sectors `0x066000`+`0x0AC000` (237 B); stage `work/ch30_r6b.sh` + card `work/ch30_r6bc.sh` ready; **R6b FLASHED + FIELD-FAILED 2026-11-04 (§30.14.39): 5th identical goal-miss signature (TX TID-PTT mic + RX silence; CUR firing unconfirmed, P7 self-heal dead) + NEW regressions S4 menu-Connect freeze + S5 repair-press TX-dead ⇒ R6b must not ship; byte/command-level tbh route DEAD FOR GOOD (five levers exhausted — app bind needs the full app-originated connect flow writing struct `0x102F0`). NEXT = user's escalation choice: SDK rebuild (ch. 28) / ch. 25 decompile⇒compile route / ESP32 combo device.** **ROUTE CHOSEN = ch. 25 decompile⇒compile (§30.14.40). R7 BUILT + STAGED 2026-11-04 (§30.14.41–42): Phase A decoded the bind — bt-task main loop `FUN_01e60e44`, event case `0xB` = bind block @`0x01E61292` (`is_current_device` gate + state `|=5` + cmd `0x1E` SCO start; poster in precompiled btstack); `--redial-bind2` = CUR window @`0x01EA77D0`, R6b prefix then byte:=3 + payload synth + DIRECT `goto 0x01E61292` (stock bind runs in-task); objdump pixel-perfect + both suites green; image `work/ch30_r7.bin` `575e593d…` = E7-ref + sectors `0x066000`+`0x0AC000` (238 B); stage `work/ch30_r7.sh` + card `work/ch30_r7c.sh`. UNTESTED — verdict §30.14.43; if goal-miss ⇒ in-image bind emulation dead ⇒ SDK rebuild (ch. 28).** **R7 FLASHED + FIELD-FAILED 2026-11-06 (§30.14.43): flash clean (after fixing the stage script's stale 237 B assert — image innocent); S1 GOAL FAIL — 6th identical signature (TX TID-PTT mic + RX silence; bind2 firing unconfirmed); S4 no freeze (R6b's did not reproduce) but S5 both-kick + TX-dead regression persists; S3c P7 self-heal dead. ⇒ IN-IMAGE BIND EMULATION DEAD — the bind needs the app-originated dial flow setting struct `0x102F0` state before connect-complete; six levers exhausted. R7 must not ship.** Radio currently on **`work/ch30_r8.bin` `4bb75a2c…`** (R8 field card 2026-11-10 late — §30.14.49 GOAL FAIL, restore S1 via `sudo bash work/ch32_bt_e7.sh`; earlier same day on **`work/ch33_p9.bin` `6c9c94218e4b3385`** (ch. 33 P9 = S1 + dial-eviction NOPs — FIELD-FAILED 2026-11-10: menu Connect locks the radio with a link up, the NOPped posts are load-bearing; restore S1 via `sudo bash work/ch32_bt_e7.sh`, Card P10 = findings/33 §33.9). S1 was **`work/ch32_bt_e7.bin` `d7a29a3eaeffbe67`** ( clean stock v1.0.50 via the asm route + FULL E7 feature set (`--bt 4 --PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT` + kick-NOPs + conn-num=2, 172 B / 13 sectors) + `-BT` postfix — FIELD-PASSED 2026-11-10: boots, BT-PTT, two-device stable (Jabra joins, both stay connected), BT-PTT2 works; RX audio still bound to first device = the S2 target; daily-driver rollback = sectors from E7-ref `90bec320`). Ch. 32: P0 build PASSED, P1 SDK image FIELD-PASSED, HID re-flash path hardware-verified; **Ghidra-C splice route DEAD (P2/P2b/P2c/P2d all field-DEAD, §32.6)**; **BYTE-EXACT ASM ROUND-TRIP ROUTE HARDWARE-PROVEN 2026-11-09** (`tools/jl_rt_asm.py`; e7ref lossless §32.11.5, marker edit PASS §32.11.7 — 10-byte string edit, boots, all functions normal). **NEXT: user directs development on the asm route.** **UPDATE 2026-11-14: development moved to the compiled-C splice route (ch. 37); `--bind-c` v1 BUILT + FLASHED + FIELD-FAILED (§37.7, goal-miss + TID-PTT crippling regression); v3 BUILT (§37.10/§37.11) + FLASHED + FIELD-FAILED 2026-11-15 (§37.12: the DIAL stamp resumed mid-instruction at `0x01E600B8` — prologue = 2 B push + 4 B imm — killing every dial path: no auto-join, no menu Connect, no pairing Connect); v3b BUILT (§37.13: 1-byte fix resume `0x01E600BA`; image `work/ch37d_bindc.bin` `73b6747b…`, stage `work/ch37d_bindc.sh` + card `work/ch37d_bindcc.sh`, oracle + jl_sim end-to-end PASS, UNTESTED — verdict §37.14); v3b FLASHED + FIELD-RAN 2026-11-15 (§37.14): dial-break FIXED (all connect paths work, zero freezes, both devices stay connected, TID-PTT keys at the join moment) but 9th goal-miss — TX silent both-up (no live SCO on the re-dialed Jabra; bind-fire unconfirmed) + TID-PTT SPP dies post-engage + Jabra re-join refused (stock P7); §37.15 DECISION POINT: v4 profile-start replay (USP 17/18/5 + setter(1) profile state) / SDK rebuild (ch. 28) / ESP32 combo (§9B.6.1); radio currently on v3b `work/ch37d_bindc.bin` `73b6747b…` (connects fine; not a daily driver while the bind engages). **v4 BUILT 2026-11-15 (§37.16) + FIELD-FAILED 2026-11-15 (§37.17): goal-miss #10 (TX silent both-up) + FIRST CRASH of the series (reboot on Jabra auto-join) + TID-PTT SPP keying dead all card ⇒ v4 must not ship; IN-IMAGE BIND ROUTE CLOSED (R3–R8 + ch. 37 v1–v4, 12 levers). §37.18: FREE reverse-order test on S1 — Jabra first (audio binds natively), TID-PTT second (sole SPP) — card O1–O6 in findings/37 §37.18. **§37.19 2026-11-15 field intel: order test WITHDRAWN — the TID-PTT never pages (pure peripheral; radio's single last-device register dials it or nobody does); the Jabra pages its remembered host and the radio always accepts. Mirror door opened: make the radio remember the Jabra (audio binds natively) + get the TID-PTT to PAGE = sole missing piece ⇒ TID-PTT-side firmware patch (if flashable — ask user what it is) / ESP32 combo (§9B.6.1) / stop at S1.** Radio currently on v4 `work/ch37e_bindc.bin` `b91b3535…` (not a daily driver; the S1 installer is `sudo bash work/ch32_bt_e7.sh`).
3. ~~Ghidra + quarkslab/ghidra-jieli on Linux~~ ✅ **HARDWARE-VALIDATED 2026-10-03**
   (ch. 25): Ghidra 12.1.4 + ghidra-jieli (unmodified) decompiles
   `work/app_dec.bin` at `0x01E00000` headless (`tools/ghidra/` import recipe +
   pointer-scan seeding, 6558 functions); decompiles confirm
   `is_1t2_connection`/conn_num setter/classifier; JieLi clang
   (`-target pi32v2 -mcpu=r3 -Oz`) recompiles the decompiled logic to the same
   instruction forms, splices, and re-decompiles to byte-identical C (fixed
   point). The "unchanged" image `work/roundtrip/rt_test.bin` was **flashed and
   passed** (BT connects, BT-PTT works, normal PTT works) — the
   decompile⇒alter⇒compile route is live. `tools/disassemble_app.py` generates
   the full tree (every function decompiled + asm + indexes) under
   **`disassembled/` — gitignored, never publish**. ~~Next: find the eviction
   decision site~~ ✅ **DONE 2026-10-04** — found via the decompilation tree +
   `findva.py` (ch. 26).
4. ~~AC635N/BR23 JieLi SDK acquisition~~ ✅ `fw-AC63_BT_SDK` `cpu/br23` (ch. 24 §24.1);
   next: feasibility build of `apps/spp_and_le` for br23 with the Linux toolchain
   (`-mcpu=r3`, `ulimit -n 8192`).
5. ~~Route B (erased flash beyond `0xC8FE0`)~~ **deprioritized**: the JLFS entry list shows
   `0xC9000–0xFD000` is the VM region — writing there risks VM collisions (ch. 24 §24.6).
   SFCENC `UNENC_ADRH/L` unencrypted windows are the better hardware experiment.
6. "BT Int Mic" menu item exists in firmware but is untested on hardware.

When continuing this work, update `findings/18-open-questions-next-steps.md`, the
relevant chapter, and this section.
