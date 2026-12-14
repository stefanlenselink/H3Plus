# 39 — Two-device master plan (ch39)

Started 2026-11-17. This chapter is the single authoritative plan for the
two-simultaneous-BT-devices goal. It consolidates the goal (§30.0), the dead-lever
register (E/F/P/R/ch37 series), and the three remaining routes into one phased plan
with observability FIRST. Chapters 30–38 remain the evidence ledger; this chapter
decides what runs next and in what order.

## §39.1 Goal (authoritative — never rescope, restated from §30.0)

Exactly two devices connected at the same time:

- **A = Jabra Evolve 65** `74:5C:4B:E2:73:34`, HFP/SCO bidirectional: radio RX →
  earphones, BT-PTT TX ← headset mic.
- **B = TID-PTT** `6F:E5:E7:FB:12:4F`, SPP RFCOMM ch2: `+SPP=P`/`+SPP=R` key the radio.

PASS requires ALL of:

1. Both devices up at the same time; **both orders** work (A then B, B then A).
2. B keys TX, and the **Jabra mic** is what gets transmitted.
3. **RX audio plays in the Jabra.**
4. Radio PTT / BT-PTT / BT-PTT2 / OD keys all still work.
5. No echo/sidetone after release (SCO closes or is muted, §27.13).
6. Survives a cold boot and a 10-min soak.

## §39.2 Baseline record (Phase 0.1, 2026-11-17)

User reports the radio currently holds `Dumps/dump_internal.bin`:

| Field | Value |
|---|---|
| File | `Dumps/dump_internal.bin` (1 MiB full-chip image, dated 2026-09-15) |
| sha256 | `bf86a705ae07c1558874a024b83f12e698eccc8bf9cfa31f91d7c40e311a5216` |
| uboot `0x0000–0x4FFF` | **byte-equal to `Dumps/dump_pre_ch30.bin`** (stock, asserted) |
| app region | decrypted (`work/di_app_dec.bin`) **byte-identical to `work/app_dec.bin`** = clean stock v1.0.50, 0 differing bytes over 802,784 |
| device-specific bytes `0x0C8FE0` | present (`0400…7800`) |
| patch state | **UNPATCHED stock** — no BT-PTT, no E7 kick-NOPs, no `-BT` name postfix |

Consequences:

- This is a CLEAN baseline — good for Phase 0.2 (PC↔button only, radio not involved)
  and for any future full-image reflash protocol (§30.3).
- It is NOT S1 (`work/ch32_bt_e7.bin` `d7a29a3e…`): BT-PTT, BT-PTT2 and the E7
  kick-NOPs are absent. **Phase 1.2 emulator validation and Phase 2.5 radio cards
  require S1**; flashing S1 is a user action queued at those steps.
- Sector exports for later cards must be re-derived against whatever image is on the
  radio at that moment (mission rule: verify current-image hash before exporting).

## §39.3 Dead-lever register (do NOT repeat without a genuinely new experiment)

| Lever | Series | Outcome |
|---|---|---|
| Global NOP of 0x4A posters `0x01E61E22`, `0x01E60188`, `0x01E600EC` | E9–E11, F3, P9 | lockup/freeze — posts are load-bearing |
| Global NOP `is_1t2` bail `0x01E17A2A` | v4 (§37.16) | reboot crash — removed stock cmd-1 safety check |
| Force routing byte 3 at incoming tbh | R3 | binds nothing, echo latch |
| Replay cmd 1 (START_CONNEC_VIA_ADDR) at tbh | R4 | no-ops on already-connected ACL (same-address guard `0x01E16824`) |
| Kick+redial via mailbox `0x1A5F1` | R5 | two-device stable, audio never bound |
| Stamp byte 3 at redial connect-complete | R6a | state path, not a bind |
| Current-device write + cmd 6 name replay | R6b | goal-miss + press-freeze + TX-dead |
| Direct `goto` bind block `0x01E61292` | R7 | goal-miss — bind needs app dial state BEFORE connect-complete |
| App-slot swap (`h[0x10372]`) + bind tail | R8 | goal-miss — wall is the app-originated HFP/SCO channel |
| Compiled-C bind v1–v4 (§37) | v1–v4 | 8th–10th identical goal-miss + regressions; IN-IMAGE BIND ROUTE CLOSED (12 levers) |
| LED execution probe (§36) | v1–v3 | impractical (RAM-blob render race) — dropped |

Common signature of all bind attempts: both up → TX on TID-PTT path/silence, RX
silent. Root cause (§37.5, §30.14.49): the audio bind ONLY happens through the
app-originated dial flow writing struct `0x102F0` state before connect-complete.

## §39.4 Phase 0.2 — the §38.7 vs §9A.19/20 contradiction (analysis + re-test)

**Contradiction.** §38.7 concluded "events only flow on PTT-originated links".
§9A.19/§9A.20 (2026-09) captured `+SPP=P/R` from the button over a **PC-originated**
link (`bt_ag_capture.py --connect`). Both cannot be right.

**Record comparison (static, 2026-11-17):** the two runs differed in every variable
that matters —

| Variable | §9A.19/20 (events ✅) | §38.7 (no events ❌) |
|---|---|---|
| Tool | `bt_ag_capture.py --connect` (full AG SLC: BRSF/CIND/CHLD/codec answers) | raw `rfcomm connect` — **no AG handshake** |
| Channel selection | brute-force 1–30, first opener | pinned ch2 (SDP returned nothing: `HFP=? SPP=?`) |
| Bonding | `bluetoothctl pair && trust` first | unpaired, button in pairing-blink |
| Link security | bonded → encrypted/authenticated | blink link, no bond |
| Radio state | off | off (same) |

**Hypothesis (UNTESTED until re-test returns):** the discriminator is the **link
security/bond state** (and possibly the AG SLC), NOT the connection direction. The
§38.7 conclusion "PTT-originated only" conflated direction with these variables.
§9A.20's own table says the button needs "no handshake at all" on the SPP channel —
consistent with events flowing once the LINK is right, regardless of who dials.

**Re-test card** = card `P0.2` below in §39.11 (issued to user 2026-11-17; rig ready).
It isolates: channel that accepts, bond state (paired vs blink), AG SLC (yes/no),
btmon security events. Verdict goes here when results return.

**Run A result (2026-11-17, field): PASS — §9A.19/20 reproduced.** Bonded + trusted
button, PC-originated `bt_ag_capture.py --connect`: `+SPP=P`/double `+SPP=R` streams
freely (16 presses logged, raw `2b 53 50 50 3d 50 00` …). Channel: **2** on the clean
run. Two new observations:
1. **State-dependent channel:** while the button was still in pairing-blink (red/green)
   the first probe opened **channel 10** instead (no events logged there — user
   interrupted before pressing; blink state may expose a second SPP-like service,
   OTA/DFU candidate). After the blink ended (idle/bonded) channel 1 refused and
   **channel 2** opened immediately — the PTT service.
2. **No HF/SLC traffic at all:** the button never sent `AT+CIND`/`AT+BRSF` — it only
   streams raw `+SPP=` frames once the channel is open. Confirms §9A.20 "no handshake
   at all"; predicts Run C (raw rfcomm, bonded, no AG) will also PASS → SLC irrelevant,
   bond state = the discriminator. §38.7's failure = unbonded blink link + no SLC
   combined; the ACL even survived the tool's Ctrl-C (`Connected: yes` in the next
   snapshot) — the button keeps an idle bonded ACL up.
**Run A security evidence (btmon, 2026-11-17):** stored **Link Key Request/Reply**
(key `8f4c9672…`, bond reuse — no new pairing on the data link) followed by
**Encryption Change** → the event-carrying link was **authenticated + encrypted**.
One transient `MGMT Authentication Failed` at +13.6 s during the initial probe storm
(recovered on retry — the button rejects some auth attempts while settling). Bond-state
discriminator: CONFIRMED for Run A (encrypted bonded link = events; §38.7's unencrypted
blink link = silence).

**Follow-up idea (user, 2026-11-17):** `bt_ag_capture` stops probing at the FIRST open
channel — the button's full channel map (esp. the blink-state ch-10 service) is
unenumerated. New tool `tools/bt_ptt_channel_probe.py` (BUILT 2026-11-17): probes all
channels, **keeps every opener connected**, holds N s while the user presses, then
reports per-channel status + event counts; closes all at once (a single close could
trigger the button's ACL-drop quirk mid-test).

### §39.4.1 Full channel map + corrected button state model (2026-11-18, field)

**User correction of the button's state machine** (supersedes my "idle vs blink" split —
the two probe runs are therefore the SAME state, and the Run A "state-dependent channel"
observation above was WRONG): the puck has ONE button. Long-press (>1 s) = POWER ON →
the button boots straight into **pairing/advertising mode** and stays there while no
link exists; on connect it leaves pairing mode; on link loss it returns to pairing mode.
There is no separate idle-unconnected state. Run A's first invocation hitting ch 10 was
just probe-order luck (transient Host-down/timeout on 2/4 while the link kept
re-forming between attempts), not a mode difference.

**Channel map (bonded, unconnected, `bt_ptt_channel_probe.py --hold 15`, runs identical
2026-11-18 08:43 and 08:44):** channels **2, 4, 10 OPEN; 1, 3, 5–9, 11–30 all REFUSED**.

| Ch | Verdict | Evidence |
|---|---|---|
| 2 | **PTT SPP service** — carries `+SPP=P`/double `+SPP=R` (15 + 21 events across the two runs) | raw `2b 53 50 50 3d 50 00` … |
| 4 | **HFP HF-role control channel** — on connect the button immediately sends `AT+BRSF=671\r` (`41 54 2b 42 52 53 46 3d 36 37 31 0d`) = SLC initiation as HF device, feature bits `0x671`; went silent when unanswered; 0 PTT events | new discovery |
| 10 | **Unknown service — accepts, mute** (0 bytes both runs, no press response) | identity TBD |

**Implications:**
1. **Run C is implicitly PASSED**: the prober is a raw-socket client with NO AG
   handshake, bonded link → events flowed on ch 2. SLC is irrelevant to PTT events;
   the button's HF SLC lives on its own ch 4 and the PTT data does not wait for it.
   §38.7's failure = **unbonded link** (bond state = sole discriminator so far;
   Run B still confirms).
2. §9A.20's "no handshake at all" REFINED: the button DOES want an AG on ch 4
   (sends `AT+BRSF=671` unprompted) — that is likely what the RADIO connects to when
   it dials the button (and what `bt_ag_capture` should drive with `--channel 4`);
   PTT events ride ch 2 regardless.
3. ch 10 = candidate vendor/OTA service (JieLi RCSP-style) — needs an identity probe
   (see card P0.2b below/§39.11).

### §39.4.2 Run B result (2026-11-18, field): hypothesis REFUTED — bond is NOT the discriminator

`bluetoothctl remove` + power-cycle (fresh unbonded advertising) + full 1–30 sweep:
**channels 2, 4, 10 OPEN exactly as bonded** — and **`+SPP=P/R` events flowed on ch 2
(15 events)** with no bond on the PC side at all. LED observation confirms the state
model: red/green blink before → solid (connected) while the prober held the links →
red/green again after all sockets closed.

**Corrected conclusions (2026-11-18):**
1. **Bond state: irrelevant.** Direction: irrelevant (already disproved). AG SLC:
   irrelevant (prober is raw). The button streams PTT events to ANY host that holds a
   live RFCOMM session on ch 2, paired or not, encrypted or not.
2. **§38.7's "no events" is now the anomaly to explain, and its script shows how.**
   Section 5 was `timeout 18 rfcomm connect /dev/rfcomm8 $PTTB 2 2>&1 | head -30`:
   `rfcomm connect` binds the node (data visibility on stdout is BlueZ-version
   dependent — a reader on `/dev/rfcomm8` was never opened), and the `| head` +
   `timeout` kill discards any buffered stdout. Prime suspect: **the events arrived and
   were never printed.** Secondary confound: sections 2–3 had earlier touched the LE
   identity (GATT) and forced an SDP page storm on the same single-link device.
3. §9A.20 (bonded, working) and P0.2 Run A/B (bonded AND unbonded, working) are now
   consistent: the link was never the problem — §38.7's *capture method* was.
4. **Confirmation test issued (card P0.2c, §39.11):** re-run §38.7 section 5 verbatim
   (expect silence = artifact reproduced), then the same command WITHOUT the pipe
   (expect live `+SPP=` = artifact confirmed).

### §39.4.3 Ch 10 REVISITED (2026-11-18, field): NOT mute — live device-originated ASCII console

Run E (`sudo rfcomm bind 0 6F:E5:E7:FB:12:4F 10` + `timeout 30 cat /dev/rfcomm0 |
hexdump -C`) returned **~4.3 KB in 30 s, entirely device-initiated** (nothing had been
sent — the `printf 'AT\r'` step was never executed):

- Repeating `41 54 0a` = `"AT\n"` prompt lines.
- Runs of literal `5e 4a` = the two characters `"^J"` (caret + J), **growing by one per
  cycle and never resetting** within the capture — a console echoing line-feed in caret
  notation / timeout-tick spam, not binary protocol.

**Anomaly vs earlier runs:** the 1–30 prober twice logged ch 10 as 0 bytes (mute).
Two candidate explanations, to be separated: (a) the prober's ch-10 socket read path
missed data (same class of capture bug as §38.7 — now twice in one day), or (b) the
stream is STATE-dependent: it began after the ch-4 probes left the button's HF/AT
engine retrying an unanswered SLC — ch 10 may be a debug console LOGGING that retry
loop. Fresh-power-cycle + immediate ch-10 bind (before any ch-4 touch) settles it.

**Significance for Route A:** if ch 10 is an interactive console, the puck exposes a
diagnostic path over Bluetooth — potentially chip/log info without opening the case,
and a way to observe the patched connect policy live. Card P0.2d (§39.11) probes it
interactively with harmless AT queries only (no flash-ish commands).

### §39.4.4 Ch 10 = INTERACTIVE echo console (2026-11-18, field, card P0.2d D1)

Sent `AT\r`, `ATI\r`, `AT+GMR\r` while capturing (`/tmp/p02_d1.log`). Results:

1. **Echo CONFIRMED — the channel is bidirectional.** `ATI` (offset 0x18d) and
   `AT+GMR` (0x311) appear in the received stream, CR echoed as LF.
2. **History redraw:** each sent line then repeats in EVERY subsequent periodic frame
   (`ATI` recurs ~once/cycle) — the console re-displays its accumulated line buffer per
   tick. The growing `^J` runs are that buffer's empty lines; occasional `J^` byte-pair
   misalignment = the redraw window sliding byte-wise.
3. **No modem semantics:** no `OK`/`ERROR`/version reply to `ATI`/`AT+GMR`. This is a
   debug-style echo console, not an AT interpreter with a result-code layer.

**Route A significance:** the puck exposes an interactive console over Bluetooth. If it
parses ANY commands (vendor dialect), it may yield identity/log info — and later, a
live observation point for the patched connect policy. Vocabulary unknown; next probe
tries the standard discovery forms (`AT+?`, `AT+HELP`, `AT+CMD`) — all safe read-only
queries. **Still UNVERIFIED whether anything executes at all (pure echo remains
possible).**

### §39.4.5 Ch 10 VERDICT (2026-11-18, field, card P0.2d D1b): self-feeding ECHO loopback — CLOSED

Sent `AT+?`, `AT+HELP`, `AT+CMD`, `ATV1` (`/tmp/p02_d1b.log`): **no command list, no
result codes, no banner, no format change.** Every sent line simply joins the per-tick
history redraw and circulates forever (e.g. `AT+?` and `AT+HELP` both repeat in every
subsequent frame). The console executes NOTHING.

**Root-cause model of the original "mute→spam" mystery — self-feeding loopback:** the
device emits an `AT\n` prompt whose own output re-enters its input path (factory-style
UART/RFCOMM loopback); each pass escapes the LF as literal `^J` and re-prints, adding
one more `^J` per cycle — exactly the observed monotonic growth from boot, with no
external input required. Our commands just enter the circulating buffer.

**Consequences:**
1. Ch 10 = **test/loopback channel, no diagnostic value** as a command interface.
   Route A stays on the USB_KEY dongle plan (§39.6); ch 10 investigation CLOSED.
2. It DOES confirm: the puck accepts RFCOMM on a factory-test channel from any host,
   unencrypted — consistent with the overall zero-security accessory profile.
3. Earlier "0 bytes" prober readings on ch 10: the loopback oscillation may start
   slowly (one `^J` per tick) — a 15 s hold with late bind can legitimately see
   near-zero data. Prober read-path NOT proven buggy; anomaly downgraded.
4. D2 (virgin-boot stream test) demoted to optional — the loopback model already
   predicts the observed startup signature (`AT\n AT\n` then growth).

**Second correction (record fact, no test needed):** §38.8's "CHIPSET VERDICT =
JieLi (mfr 1494, LMP 5.3 subver 0x22bb)" was **already in the record** — §9A.20's
peer-identity snapshot (2026-09) lists "Manufacturer: Zhuhai Jieli Technology (1494),
LMP 5.3, subversion `0x22bb`". §38.8 re-derived it from `hcitool info` after the
round-3 log review missed the ch09 table. Dated correction added to ch38 §38.8.

## §39.5 Phase 1 — Observability FIRST

The R-series failed partly because patch firing was never confirmed on hardware
(§36 probe dropped). Before ANY new radio-side image, the rig must be able to SEE:

- **1.1 HFP stand-in** — PC as "Jabra": `tools/bt_hf_sim.py` / `tools/bt_be_headset.sh`
  + `btmon -w`. Answers per card: does the radio open HFP RFCOMM/SLC/SCO toward the
  audio device, and when does 0x4A tear things down.
- **1.2 TID-PTT emulator** — **BUILT 2026-11-17** as `tools/bt_ptt_emulator.py`
  (documented in `tools/Tools.md` §6.9): PC/BlueZ
  RFCOMM server reproducing the button's quirks: ch2 server, CoD `0x240404`, name
  `TID-PTT…`, never pages, drops ACL when SPP closes, sends `+SPP=P/R` (NUL-term.,
  double-release) on key/timer. Validated against the real button on S1 (kick + rejoin
  signature identical on btmon).
- **1.3 Audio truth** — second radio or RTL-SDR + signal source; reusable checklist to
  verify TX carries the Jabra mic and RX reaches the Jabra (the PASS criteria 2+3
  cannot be graded by btmon alone).
- **1.4 Radio telemetry** — investigate only (K-plug serial / BLE GATT ff00-ae00 /
  tone-LCD indicator) to expose RAM: handle `0x10372`, routing byte `0xB464`, SPP cell
  `0x1A740`, conn slots `0x1A5B8`/`0x1A5D4`. Build only if cheap+safe.

**Gate 1:** 1.1 + 1.2 working before any new radio-side image goes to the user.

## §39.6 Phase 2 — Route A (primary): make the TID-PTT page the radio

Rationale (§37.19, §38): if B pages in while A holds the app's current-device/audio
binding, the radio never runs a dial for B → no 0x4A, no rebind. SPP RX
(`FUN_01e5b2f4`) has no current-device gate → B still keys the radio. Remaining
obstacle = the P8 wall (incoming pages refused while HFP is up) → §39.6 step 2.5.

- **2.1 ROM loader without opening the puck** — JieLi **USB_KEY** boot mode
  (kagaimiq/jielie `isp/usb/usb-key.md`): at power-on, bit-bang 16-bit `0x16EF`
  MSB-first, D+ = clock (rising-edge latch, ~50 kHz), D− = data; chip ACKs by pulling
  both lines low 1–2 ms (pull-up ≤ 4.7 kΩ); then hand lines to PC USB (isolated xHCI
  or SOF-generating dongle); talk with jl-uboot-tool. Dongle: RP2040/CH552/Arduino +
  analog switch. Wiring doc + `tools/` script = deliverables. Fallbacks: UART_KEY,
  ISP_KEY. NOTE §38.21: earlier "USB-boot probe negative" only tested device-mode
  enumeration WITHOUT the USB_KEY handshake — this is genuinely new.
- **2.2 Identify chip + flash size; check read-protect; full dump; back it up TWICE,
  hash both; prove write-back before any patch.**
- **2.3 Decrypt + lay out the app** (chip key / jielie tooling): connection policy
  (reconnect-on-power-up, page scan, remembered-host table), SPP server setup,
  SPP-close→ACL-drop path. Reference: `fw-AC63_BT_SDK` app structure.
- **2.4 Patch, in preference order:** (a) page remembered host at boot + on
  disconnect; (b) keep ACL when SPP closes; (c) optionally act as SPP client to the
  radio's ch2. Verify on emulator/PC host first, then field-test against S1.
- **2.5 Radio card set against S1 with patched button** (each scenario ×5):
  1. Jabra first (holds HFP), button pages in → P8 wall, expect refusal.
  2. Button first, Jabra pages in → S1 behaviour; does audio stay bound to button?
  3. Cold boot with both remembered.
  - If (1) refused → scoped radio-side patch: keep page scan / accept second incoming
    ACL while HFP is up, gated on **second slot free only** (study `is_1t2` scan
    management, `--force-page-scan`, P7 once-per-boot). NO global NOPs (dead levers).
  - If (2) binds audio to button → classifier/0x3e-sink skip for SPP-only links, or
    app dial of the Jabra after button joins (safe iff 2.4b done).

**Gate A:** all §39.1 criteria → Phase 5 (§39.9). Chip read-protected/unflashable →
UART_KEY / ISP_KEY; opening the puck only as last resort with explicit user OK.

## §39.7 Phase 3 — Route B (parallel, radio-side; only with Phase 1 observability)

Pipeline per design: statics → `jl_sim` → `jl_oracle` → emulator card (btmon) →
real-device card.

- **3.1 Run card P10 "dial seesaw"** (§33.9, never run): does dialling B kick A and
  vice versa, on the CURRENT baseline.
- **3.2 §37.9 v2 "restore-after-rebind"** (designed, never built): snapshot
  current-device struct + handle + `0xB464` while Jabra is current; let B dial
  happen; restore Jabra as current once SPP is up. FIRST answer via btmon on the
  stand-in: does 0x4A close the Jabra's HFP RFCOMM?
- **3.3 Targeted 0x4A scope**: in the wrapper `0x01E600EC` path, skip/redirect 0x4A
  ONLY when dial target is the TID-PTT and another handle is the Jabra — conditional
  splice in the cave, all other paths stock.
- **3.4 Stack-level button dial**: open B without app dial flow — HCI create-link +
  `spp_connect` `0x01E1750C` to ch2 from the correct task context; app handle/current
  device stays on the Jabra. Trigger from auto-reconnect `FUN_01e66ef8` or a key.
- **3.5 Dual auto-reconnect**: app-path dial of the Jabra, then bare-path (3.4) dial
  of the button; retry whichever device is missing (covers both orders).

**Gate B:** whichever design passes ALL §39.1 criteria on emulator AND real devices wins.

## §39.8 Phase 4 — Route C fallback: ESP32 bridge

§9B.6.1 proves one ACL carrying SPP+HFP is the stock happy path. ESP32 presents to
the radio as ONE device with SPP+HFP; bridges SPP client → TID-PTT and HFP-AG →
Jabra (SCO bridge). Deliverable = design doc (latency, SCO bridging, power, BOM);
build only if Routes A and B are both blocked.

## §39.9 Phase 5 — Polish and acceptance

- **Echo (mandatory):** close SCO or mute mic path after BT-PTT release in the
  2-link state (§27.13).
- **Full matrix:** both pairing orders · power-cycle each device separately · radio
  cold boot · out-of-range/return · 10-min soak with periodic TX/RX · every radio key
  (PTT, BT-PTT, BT-PTT2, OD) with 0/1/2 devices up.
- Promote winner to daily driver: sha + patch-tool flags + tests in the suites.
- Docs: §39 verdict, README, Findings index, copilot-instructions current-state,
  user-facing how-to (pairing order + recovery: PTT+1+power-on → `tools/jl_hidboot.py`).

## §39.10 Decision gates (summary)

| Gate | Condition | Next |
|---|---|---|
| 0 | baseline recorded + §38.7 contradiction resolved by P0.2 re-test | Phase 1 |
| 1 | HFP stand-in + PT emulator working (btmon-validated vs real button on S1) | Phase 2/3 cards allowed |
| A | Route A meets all §39.1 criteria | Phase 5 |
| A′ | PTT chip read-protected | UART_KEY/ISP_KEY, then open-puck only with user OK |
| B | a Route B design passes emulator + real devices | Phase 5 |
| C | A and B both blocked | ESP32 design doc → build |

## §39.11 Cards issued from this chapter

- **P0.2** (2026-11-17, no radio needed — keep it OFF): TID-PTT link-mode capture.
  Isolates channel / bond state / AG-SLC as the §38.7-vs-§9A.20 discriminator.

  Run A — reproduce §9A.19/20 (bonded + AG SLC + brute-force channel):
  ```bash
  systemctl --user stop pipewire pipewire-pulse wireplumber
  bluetoothctl scan on          # wait for "TID-PTT0cd28a-B", then scan off
  bluetoothctl remove 6F:E5:E7:FB:12:4F   # clear stale bond if any
  bluetoothctl pair 6F:E5:E7:FB:12:4F     # blink the button if asked
  bluetoothctl trust 6F:E5:E7:FB:12:4F
  sudo btmon -w /tmp/p02_a.pcap &
  sudo python3 tools/bt_ag_capture.py --connect 6F:E5:E7:FB:12:4F
  # press the button 3x when it says NOW PRESS THE PTT BUTTON
  sudo pkill -f "btmon -w"
  sudo btmon -r /tmp/p02_a.pcap | grep -iE "encryption|authentic|link key|pairing" | head -40
  ```

  Run B — no bond, pairing-blink, same AG tool (isolates BOND):
  ```bash
  bluetoothctl remove 6F:E5:E7:FB:12:4F
  # blink the button (hold >= 1 s)
  sudo btmon -w /tmp/p02_b.pcap &
  sudo python3 tools/bt_ag_capture.py --connect 6F:E5:E7:FB:12:4F   # press 3x
  sudo pkill -f "btmon -w"
  ```

  Run C — bonded, NO AG handshake, raw rfcomm on the channel found in A
  (isolates SLC; reproduces §38.7 method on a good link):
  ```bash
  bluetoothctl pair 6F:E5:E7:FB:12:4F && bluetoothctl trust 6F:E5:E7:FB:12:4F
  sudo rfcomm bind 8 6F:E5:E7:FB:12:4F <chA>
  timeout 15 cat /dev/rfcomm8 | hexdump -C    # press 3x
  sudo rfcomm release 8
  ```

  Report per run: channel that opened; `+SPP=P/R` bytes seen?; btmon security lines;
  whether the button needed a blink to accept. Verdict matrix:
  A✅ B❌ → bond/security is the discriminator (hypothesis confirmed, §38.7 fixed);
  C✅ → SLC irrelevant (matches §9A.20 "no handshake"); A❌ → §9A.20 not
  reproducible — escalate (remembered-host binding?). Result recorded in §39.4.

- **P0.2b** (2026-11-18, follow-ups from §39.4.1; radio stays OFF):

  Run B — NO bond (last open leg of the hypothesis; the only remaining variable):
  ```bash
  bluetoothctl remove 6F:E5:E7:FB:12:4F
  # power-cycle the button (long-press >1 s) so it advertises fresh
  sudo python3 tools/bt_ptt_channel_probe.py 6F:E5:E7:FB:12:4F --only 1-12 --hold 15
  # press repeatedly at the prompt; then re-pair+trust to restore yesterday's state
  bluetoothctl pair 6F:E5:E7:FB:12:4F && bluetoothctl trust 6F:E5:E7:FB:12:4F
  ```
  Expect: channels refuse, or open but MUTE → bond state confirmed as THE
  discriminator. If events flow UNBONDED too → security is not it; escalate.

  Run D — ch 4 as a real AG (complete the HF SLC, see what the button is):
  ```bash
  sudo btmon -w /tmp/p02_d.pcap &
  sudo python3 tools/bt_ag_capture.py --connect 6F:E5:E7:FB:12:4F --channel 4
  # press 3x, watch which channel the events take; then pkill btmon
  ```
  Expect: `AT+BRSF=671` then the tool's SLC answers; learn whether the button then
  also wants `AT+CIND`/`AT+CMER` (and whether PTT events move to ch 4 or stay ch 2).
  This is likely the exact conversation the RADIO has with the button.

  Run E — ch 10 identity, PASSIVE ONLY (unknown service — do NOT send firmware-ish
  bytes; no writes beyond a plain `AT\r` probe):
  ```bash
  exec 3<>/dev/rfcomm0  # after: sudo rfcomm bind 0 6F:E5:E7:FB:12:4F 10
  ```
  i.e. `sudo rfcomm bind 0 6F:E5:E7:FB:12:4F 10`, `cat /dev/rfcomm0` for 30 s
  (expect silence), then optionally `printf 'AT\r' > /dev/rfcomm0` and watch for any
  reply; `sudo rfcomm release 0`. Record: any bytes at all. Deeper probing (RCSP
  discovery) only after we decide it's safe.

- **P0.2c** (2026-11-18, from §39.4.2 — §38.7 capture-artifact confirmation; radio OFF,
  button state does not matter — bonded or not, both work):

  E1 — §38.7 section 5 VERBATIM (expect: NO output = the artifact reproduces):
  ```bash
  timeout 18 rfcomm connect /dev/rfcomm8 6F:E5:E7:FB:12:4F 2 2>&1 | head -30
  # press the button 3x during the window; then:
  sudo rfcomm release 8
  ```

  E2 — same WITHOUT pipe (expect: live `+SPP=P`/`+SPP=R` text = artifact CONFIRMED):
  ```bash
  timeout 18 rfcomm connect /dev/rfcomm8 6F:E5:E7:FB:12:4F 2
  # press 3x; watch for live output; Ctrl-C to end, then:
  sudo rfcomm release 8
  ```
  If E1 silent + E2 live → §38.7 conclusion formally dead (capture bug, not link
  policy). If E2 also silent → `rfcomm connect` never displays received data on this
  BlueZ → even stronger artifact (nobody ever read the socket). Either way §38.7's
  "events only on PTT-originated links" is replaced by: events flow on ANY live ch-2
  session. Record both outputs verbatim.

- **P0.2d** (2026-11-18, from §39.4.3 — ch 10 console probe; SAFE queries only: plain
  AT commands, no flash/OTA-ish verbs). Node 0 is already bound to ch 10.

  D1 — interactive query (does it answer?):
  ```bash
  sudo timeout 60 cat /dev/rfcomm0 > /tmp/p02_d1.log 2>&1 &
  sleep 2; printf 'AT\r'      > /dev/rfcomm0; sleep 3
  printf 'ATI\r'     > /dev/rfcomm0; sleep 3
  printf 'AT+GMR\r'  > /dev/rfcomm0; sleep 3   # unknown-command probe → expect ERROR-style reply
  wait
  hexdump -C /tmp/p02_d1.log | head -60
  ```
  Record: any reply to OUR commands (OK / ERROR / version / prompt change), and whether
  the `AT`/`^J` spam pattern changes after input (echo? reset of the `^J` counter?).

  D2 — state-dependence of the stream (separates explanations (a)/(b) of §39.4.3):
  power-cycle the button fresh, bind ch 10 IMMEDIATELY (no ch-4 touch this boot):
  ```bash
  sudo rfcomm release 0
  # power-cycle the button (>1 s press), then at once:
  sudo rfcomm bind 0 6F:E5:E7:FB:12:4F 10
  timeout 20 cat /dev/rfcomm0 | hexdump -C | head -20
  ```
  Stream present on a virgin boot → ch 10 always spams (prober read-path was the bug).
  Silent on virgin boot but returns after a ch-4 probe → the console logs the HF/AT
  engine (then Run D becomes doubly interesting).
  Finally: `sudo rfcomm release 0`.

## §39.12 Stack command executor decoded (2026-11-18, static, stock v1.0.50)

Opportunistic statics while awaiting the S1 decision. The vendor/HCI command executor
is **`FUN_01e195bc` @`0x01E195BC`** (app VA; decompiled
`disassembled/decompiled/01e195bc/FUN_01e195bc.c`): a param-length switch over BOTH
vendor cmds `0x2001–0x2012` and HCI-direct subcodes `0x0C03–0x0C37`, dispatching via a
32-bit jump table @`0x01E19756`; default branch `goto 0x01E197C2` (no-op, return
`0x1004` @`0x01E197CE`). HCI commands reach the controller through senders
`0x01E07474(op, …)` (1–2 params), `0x01E07498(op, len, …)` (param blob),
`0x01E07900` (variant).

Key handlers (all statically inferred, UNTESTED):

| Subcode | Handler | Action |
|---|---|---|
| `0x0C05` | `0x01E197D2` | **HCI_Write_Scan_Enable `0x0C1A`**: `r1 = DAT_0000c02b & 0xff00; r1 |= b[0xBF3C]` → `call 0x01E07474(0xc1a, r1)` — scan-enable byte = stack-config RAM `0xBF3C` (blob base `0xBF24`, +0x18; NOT the `0xBF39` conn-num byte) |
| `0x0C13` | `0x01E197E6` | HCI_Write_Page_Scan_Activity `0x0C1C`: `(0xc1c, h[0xBF3E], h[0xBF40])` — interval/window = blob +0x1A/+0x1C |
| `0x0C14` | `0x01E19810` | HCI_Write_Inquiry_Scan_Activity `0x0C1E` (same pattern) |
| `0x0C17` | `0x01E19856` | HCI_Write_Page_Timeout `0x0C18`: `(0xc18, b[0xBF38])` — page-timeout byte = blob +0x14 |
| `0x0C18` | `0x01E19890` | `call 0x01e07900(…)` + `b[0xBF24] |= 0x40` |
| `0x2001` | `0x01E19AA4` | **HCI_Create_Connection `0x0409` (THE DIAL)**: `call 0x01E07498(0x409, 7, [sp+12], r2, r3)` — 7-byte params (BD_ADDR + pkttype + reserved + allow_role_switch) |
| `0x2002` | `0x01E19AC2` | HCI_Accept_Connection_Request `0x040F` (role byte `[sp+12]`) |
| `0x2003` | `0x01E19AE0` | HCI_Reject_Connection_Request `0x040C` (reason) |
| `0x2004` | `0x01E19AF4` | HCI_Link_Key_Request_Reply `0x040B` (23-byte params) |
| `0x2005` | `0x01E19B0E` | HCI_Link_Key_Request_Negative_Reply |
| `0x2006` | `0x01E19B1E` | HCI_PIN_Code_Request_Reply `0x040D` |
| `0x2007` | `0x01E19B2E` | HCI_PIN_Code_Request_Negative_Reply `0x040E` |
| `0x2008` | `0x01E19B3E` | HCI_Authentication_Requested `0x0411` |
| `0x2009` | `0x01E19B54` | HCI_Set_Connection_Encryption `0x0413` |
| `0x200A–0x200D` | `0x01E19B6E/7E/92/A4` | not yet decoded |

Param sizes (from the C): `0x2001/2/3/5/7`→7 B, `0x2004/6`→23 B, `0x0C05`→1,
`0x0C13`→5, `0x0C17/18`→2, `0x0C19`→10, `0x0C1A`→2, `0x0C1F`→3, `0x0C20`→5,
`0x0C22`→1, `0x0C24/25/27/28`→7, `0x0C31`→2, `0x0C33`→7, `0x0C35`→1, `0x0C36/37`→2.

**Relevance:**
1. Route B 3.4 (stack-level button dial): the dial executor is cmd `0x2001` →
   `0x01E07498(0x0409, 7, …)` @`0x01E19AA4`. A cave can post `0x2001` (or call the
   sender directly) with a BD_ADDR blob — the same primitive the radio uses for its
   own dials, without touching the app `0x102F0` state.
2. Scan policy: Write_Scan_Enable reads the 1-byte cell `0xBF3C` at EXECUTE time; the
   stock `--force-page-scan` patch (`0x01E18B0E`, ch. 26 §26.9) gates the bit WRITERS,
   not this executor — consistent with E4/E7 field results (forced scan still died at
   LL: the controller, not the scan byte, refuses the 2nd incoming ACL).
3. `0x0409` sender has exactly ONE caller (`0x01E19AA4`) — every radio-originated dial
   funnels through cmd `0x2001` on this executor.

Open: who posts `0x2001` (xref pending); relation to the R5 re-dial mailbox `0x1A5F1`
(epilogue `0x01E2232E`→`0x01E21E46` posts cmd 1); handlers `0x200A–0x200D`,
`0x0C19/1A/1F/20/22/24/25/27/28/31/33/35/36/37`.

**Correction (late 2026-11-18, §39.14): the `0x2001` framing above is DISPUTED and
partly wrong.** Full-tree grep finds NO literal `0x2001` post and no `|0x2000`/`+0x2000`
construction anywhere; `0x01E19AA4` lies inside `FUN_01e19a78` case 5
(Create-Connection-COMPLETE cleanup walk), not a dial-posting handler; and upstream-clean
disasm shows `0x01E195BC–0x01E196D6` is the tail of a conn-record-walking function, not a
vendor-cmd executor. The real dial chain is decoded in §39.14. Re-verify any §39.12
handler-table claim with `pi32dis.py --upstream=../pi32v2-isa` before using it in a
Route B design. The scan-policy rows (`0xBF3C` read at execute time, page-timeout
`0xBF38`, scan activity `0xBF3E/0xBF40`) are unaffected.

## §39.14 USP command relay fully decoded — the dial chain (2026-11-18, static, stock v1.0.50)

Source: `disassembled/decompiled_all.c` (Ghidra 12 tree, 6491 functions). Closes the two
Route B open items from §39.12 (who posts `0x2001`; the `0x200A–0x200D` handlers).

**1. Sole stack-command post primitive:** `FUN_01e029de(target, nargs, cmd, args...)`
(line 2157). Targets: `0x400002` = controller HCI sender, `0x400006` = vendor controller
task. HCI Create Connection wrapper: **`FUN_01e07988` @`0x01E07988`** =
`FUN_01e029de(0x400002, 7, 0x405, addr6, pkttype, 0, 0, param_3)`; its ONLY caller is
**`FUN_01e16f60` @`0x01E16F60`** — the DIAL EXECUTOR (walks pending conn records; also the
tail call of the HCI event dispatcher, so it fires after every event round).

**2. USP relay = the decoder ring.** `FUN_01e22890` @`0x01E22890` (ch. 26's known
controller-queue relay) drains the USP queue at RAM `0x1A694` (record: word[8] = cmd,
word[3] = arg0, payload at +0x28; read via RAM-code `func_0x02003bba/func_0x02003bf2`)
and switches on the **small-integer USP cmd** (the `user_send_cmd_prepare` family):

| USP cmd | Relay action | HCI post |
|---|---|---|
| **1** START_CONNEC_VIA_ADDR | `FUN_01e07386(arg0)` | vendor **`0x200A`** (1 arg) — the DIAL request R4 replayed |
| 2 / 0x11 | shared tail → `FUN_01e07398(a,b,c)` | wrapper, HCI word TBD |
| 3 | `FUN_01e073f4(a,b)` | wrapper TBD |
| 4 | `FUN_01e07440(a,b)` | wrapper TBD |
| **5** KICK | `FUN_01e074de(h)` | **`0x0406` Disconnect(h, 0x13)** — ch. 26 ✓ |
| 6 | store callback `_DAT_0001a738` | — (falls into 7) |
| 7,9,0xd,0xe,0x14,0x18,0x19,0x1a | no-op in relay | consumed elsewhere |
| 8 | `FUN_01e1651a(); FUN_01e22772(payload+0xc)` | — |
| 0xb | conn-param fill rec+0x1a..0x20, rec+0x14=1, then `FUN_01e16f60()` | → DIAL executor |
| 0xc | = case 0x16 body (payload=1) | `0x200C` |
| 0xf | `FUN_01e074fc(arg0+6)` | wrapper TBD |
| 0x10 | `FUN_01e075b6()` | vendor **`0x200E`** (0 args) |
| 0x12 | `FUN_01e075c6(a, b&0xff)` | wrapper TBD |
| 0x13 | `FUN_01e075e6(a, b&0xffff)` | wrapper TBD |
| 0x15 | scan-config: 2-bit/slot into RAM `DAT_0000c54c` | — (no HCI) |
| 0x16 | `FUN_01e074be(a, b&0xff)` | vendor **`0x200C`** (2 args) |
| 0x17 | `thunk_FUN_01e24090()` | — |
| 0x1b | `FUN_01e22772(a, b&0xffff)` | — |
| 0x82 | `FUN_01e07350(a,b,c,d)` | vendor **`0x2013`** (8 args) |

Relay tail second block (`code_r0x01e22a90`): link-supervision walk over conn records at
`_DAT_0001a684` → `FUN_01e22814(handle, u16>>12, u16, +0xac)` per record.

**3. Answers:** (a) "who posts `0x2001`" — NOBODY; the vendor `0x200x` words are what the
RELAY posts to the controller, not app-level commands. (b) `0x200A` = dial (via USP 1),
`0x200C` = via USP 0xc/0x16, `0x200E` = via USP 0x10, `0x2013` = via USP 0x82; `0x200D`
wrapper ~`0x01E075xx` (0 args) called outside the relay (caller open). The actual ACL
page = conn record → `FUN_01e16f60` → `FUN_01e07988` → HCI `0x0405`.

**4. Relevance to Route B / R-series:** R4's `--incoming-hfp` replayed USP 1 → relay case
1 → `0x200A` — consistent with §30.14.28 (no-ops on the already-connected same-address
guard: `0x200A` is a vendor *request*, the controller ignores it for a live same-addr
link). **B3.4 (stack-level button dial) now has a clean primitive: create/seed a conn
record and call `FUN_01e16f60` (or post USP 0xb which ends there), bypassing app
`0x102F0` entirely.** Event side: `FUN_01e19a78` router (type 2 → event dispatcher
`FUN_01e196d8`; type 4 → cmd-complete: case 3 stores the created handle into the record,
case 5 cleanup, teardown via event case 5 reason 0x13 → `FUN_01e5af40`); pending-cmd list
`FUN_01e19496` (max 3 entries, `_DAT_0001a4e0+0xc`, count +0x24). All UNTESTED.


## §39.13 USB_KEY dongle design (2026-11-18, Route A step 2.1 — static, UNTESTED)

Firmware for the RP2040 dongle: **`tools/jl_usbkey_dongle.py`** (MicroPython,
`main.py`). Protocol authority: kagaimiq/jielie `isp/usb/usb-key.md` (fetched
2026-11-18). **Line assignment CORRECTED: D+ = CLOCK (chip latches D− on the clock
RISING edge), D− = DATA** — ch. 32 §32.10 had these swapped (dated fix applied there).

Protocol facts (from the authoritative doc):
- Key = 16-bit `0x16EF`, MSB-first, ~50 kHz; no strict timing (chip RX is software
  with a timer catching clock rising edges).
- Stream the key REPEATEDLY until the chip ACKs by pulling BOTH lines low ~1–2 ms.
- ACK sensing requires EXTERNAL pull-ups ≤4.7 kΩ: during key RX the chip enables its
  15 kΩ USB pulldowns; MCU-internal ~20 kΩ pull-ups would form a false-ACK divider,
  and a directly-attached PC adds another 15 kΩ (→ 7.5 kΩ effective pulldown).
- After ACK the chip inhibits key RX, then BEFORE USB init pulls D+ high and measures
  falling-edge periods to calibrate its PLL/reference clock (expects 1 ms SOF pulses;
  cannot distinguish SOF from noise — other FS/LS devices on the same hub corrupt it →
  wrong clock → watchdog reset into flash app).
- Mitigation (adopted): after ACK the dongle pulses D+ low ~10 µs every 1 ms until D+
  is held low ≥2 ms (chip finished calibration), THEN connects the PC side.

Architecture (in-line dongle, RP2040 Zero/Pico):

| Signal | RP2040 | Target side (puck) |
|---|---|---|
| CLK (D+) | GP0, open-drain | 4.7 kΩ pull-up to 3V3; to puck USB-C D+ via analog switch |
| DATA (D−) | GP1, open-drain | 4.7 kΩ pull-up to 3V3; to puck D− via analog switch |
| SW_EN | GP2 | gate on 2× SPST analog switch (TS5A3166 / DG411 / D74CBTLV3126 class, normally open) |
| LED | GP25 | blink = key streaming, solid = PC bus connected |
| GND | GND | common with puck + PC |

PC side = USB-A receptacle (D+/D− through the switches; VBUS pass-through — puck is
battery-powered, VBUS only charges). Puck POR is the USER's >1 s power-button press
while the key streams (no VBUS trick needed).

State machine (`jl_usbkey_dongle.py`): `KEY_STREAM` (packet, 2 ms idle gap, release
both lines and sense ≥800 µs sustained both-low = ACK) → `SOF_PULSE` (10 µs low every
1 ms, exit on D+ held low ≥2 ms, 300 ms timeout → re-stream) → `CONNECT` (GP2=1, LED
solid, forever). Design notes: manual hot-plug is impractical (chip calibration window
is short, watchdog on failure) hence the switch; 4.7 kΩ pull-up || chip 1.5 kΩ FS
pulldown during enumeration = 1.13 kΩ Theveny deviation — out of spec, works in
practice per JieLi community designs, **UNTESTED**; CH552 variant possible but needs
SDCC 8051 toolchain + open-drain care — RP2040 recommended.

**Card P2.1 (first contact — hardware build required; UNTESTED; user runs when
equipped):**
1. Flash `jl_usbkey_dongle.py` to the RP2040 as `main.py`; verify LED blink.
2. Wire per table; leave puck UNPOWERED; PC `dmesg -W` + `watch -n1 lsusb` running.
3. Power the puck (>1 s button) while the dongle streams.
4. Record: does enumeration happen? VID:PID + descriptor dump (`lsusb -v`). The puck
   MaskROM face is UNKNOWN — do NOT expect `4c4a:4155` (that is the radio's
   fw-Bootloader app face, ch. 32 §32.10.1).
5. If enumerated: try `sudo python3 tools/jl_hidboot.py info`, then
   `jl-uboot-tool` against the face (read-only `info`/dump first — §38.3 propose-
   don't-flash; full dump backed up TWICE with hashes before ANY write).
6. Abort criteria: EPROTO/error-71 loop (key not ACKed or calibration corrupted) →
   retry on a dedicated hub with ONLY the puck; no ACK ever → verify pull-ups,
   line swap, GP0/GP1 open-drain config.

**Field-report addendum (2026-11-21, findings/38 §38.26 — tmon.ch BR28 hack
independently proved this exact route).** Deltas adopted here:
(a) **preferred simpler build = SWITCHLESS** — PC permanently parallel with the MCU
on D+/D− (issue-#12 diagram), no analog switch, no SOF injection; after ACK the MCU
releases and the host's real SOFs calibrate the chip. MANDATORY ordering: PC attached
BEFORE the target reset. `jl_usbkey_dongle.py` gained a `SWITCHLESS = True` config
flag for this; the switched design above stays as the isolated-bus fallback.
(b) Card step 4 expectation refined: a BR28-generation ROM face is a **fake
mass-storage device driven by custom SCSI commands** (`jl-uboot-tool` uploads a RAM
loader → flash shell); `dmesg` prints `<FAMILY>UBOOT<ver>` = free family ID.
(c) At the shell: **read the chip key + flash ID** (trailing ID byte = log2 size;
beyond-capacity reads wrap/repeat) — then decrypt with `tools/jl_sfcenc.py` using
that key. (d) Recovery: ROM UBOOT survives ANY flash wreck, and a non-booting flash
auto-enters download mode — but only after our FIRST successful entry + pristine
dump does that become our safety net (§38.26-4). (e) If the PTT board exposes **PB1**,
holding it low 8 s is the SDK-default clean reset to re-enter the ROM window
(battery boards otherwise hide whether a reset really happened). (f) Look for
labeled **DP/DM test pads** by the SoC (JieLi reference flashing points; never 5 V on
VBAT, VBAT < 4.5 V while flashing).

## §39.15 B3.4 `--jabra-keep` — FIRST radio-hardware experiment with the UNMODIFIED button (2026-11-19, built, UNTESTED)

**Concept.** Keep the native Jabra-first audio bind untouched and add ONE thing:
after the Jabra is up, the radio *dials the button itself* (radio-originated
second link — the E6-proven direction), then **restores the app current-device
handle** so audio stays on the Jabra while the button's SPP ch2 session keys the
radio (SPP RX `FUN_01e5b2f4` has no current-device gate; single SPP cell
`0x1A740` is free because the Jabra is HFP ch6). This is NOT a bind attempt —
every dead lever in §39.3 tried to *force* a bind; this one *preserves* the
native bind and only repairs a handle around our own dial.

**Why the handle needs restoring.** The 0x3e connect-complete sink
`FUN_01e5af40` rewrites `_DAT_00010372` (app current-device handle,
`0x102F0+0x82`) **unconditionally** on any successful connect-complete —
including our radio-originated button dial — so without repair the audio bind
would follow the dial onto the button (the mirror of the old problem). The
cave saves the handle before the dial and restores it when the dial lands.
Static decode of the sink: §39.14 + this session (event 0x3e success ⇒
`_DAT_00010372 = FUN_01e17d2c(ev,4)`; teardown event 5 zeroes it on ANY
disconnect — the §30.14.25 echo-latch root — hence the second restore below).

**Patch (patcher option `--jabra-keep`)** — base S1 `work/ch32_bt_e7.bin`
(`d7a29a3e…`), two sites, 200 B changed, sectors `0x066000` + `0x0AC000` only:
- tbh hook `0x01E61270`: `50 ee 64 0d` (`r0 = b[r6+212]`, routing byte RAM
  `0xB464`) → `call 0x01EA7722` (`82 ea 57 32`) — the R3–R8-proven
  connect-complete hook; joiner BD_ADDR ptr at `[sp+20]`; teardown sentinel
  byte `0xF0`.
- cave `0x01EA7722` (218 B of the 295 B window): 8 B thunk (`r0=[sp+20]`,
  call body, rts) + 208 B **compiled-C** body @`0x01EA772C`
  (source `work/ch39/jk_c.c`; clang `--target=pi32v2-unknown-unknown
  -mcpu=r3 -Oz -mllvm -pi32v2-large-program`, linked at fixed VA, ZERO
  relocations; symbol landed `0x01EA772C`).

**State machine** (RAM statics: state u32 `0x1C010` magic `0x4A4B…`, saved
handle u16 `0x1C014`, BTN addr scratch `0x1C018`; power-on garbage-tolerant —
only the exact magics act):
1. byte==1 && state==0 && joiner ≠ BTN(`6F:E5:E7:FB:12:4F`) ⇒ Jabra (or any
   non-button) connected: save `_DAT_00010372` → `0x1C014`, state:=`ST_DIAL`,
   post `USP(1, 6, &BTN)` **DIRECT** via dispatcher `0x01E1792E` — NEVER the
   dial wrapper `0x01E600B4` (its `0x4A` preamble = incumbent-SPP killer,
   §37.16). With conn-num=2 + 1 active link, `is_1t2_connection` is FALSE so
   cmd 1 PROCEEDS — no bail NOP (the v4 crash lever is untouched).
2. byte==1 && state==`ST_DIAL` && joiner == BTN ⇒ our dial landed; the 0x3e
   sink has just rewritten `_DAT_00010372` to the button handle: restore
   `_DAT_00010372` = saved (Jabra), state:=`ST_DONE`. Stock tbh path opens the
   button's SPP ch2 (mode-1 path); keys then work device-ungated.
3. byte==`0xF0` && joiner == BTN (button teardown): `ST_DIAL`→0 (re-arm
   retry); `ST_DONE`→restore handle again (echo-latch repair per §30.14.25).
4. Button-first joins at state 0 = pure stock passthrough (daily driver
   behaviour unchanged). Routing byte always returned unchanged.

**Evidence trail (all pre-flash gates).** llvm-objdump `-d --triple=pi32v2`
clean, zero relocs; upstream pi32v2-isa oracle decode of the whole cave stream
(thunk+gap+body) clean, hook resumes on instruction boundary; `jl_sim`
hardware-fitted CPU model **5/5 PASS** — T1 save+dial post (r0=1 r1=6 r2=0x1C018
at USP entry, state→ST_DIAL, handle saved, BTN const written), T2 restore +
ST_DONE, T3a re-arm, T3b teardown-restore, T4 passthrough; `verify_actions.py`
+ `verify_cli.py` **0 failures** (jkcave taught to recognize the gate-close
stub window + bind-c window — mutually exclusive payloads, recognition-only);
image `work/ch39_jk.bin` **sha256 220c500b34be6024e4f504faaca6118f3a0bae02c8242d6de98e9c0d623f0c42**
— plaintext-verified post-build (decrypt: hook `82ea5732` @app `0x61270`, cave
bytes @app `0xA7722`), uboot `0x0000–0x4FFF` byte-equal to
`Dumps/dump_pre_ch30.bin`, diff vs S1 = sectors `0x066000`+`0x0AC000` only.

**Risks / observations wanted (UNTESTED until field).** BTN byte-order at
`[sp+20]` assumed air order (R5 CMP6 precedent) — if reversed, the state
machine treats Jabra as "non-BTN" twice and never restores: symptom = audio
follows the button (old signature) — card S4a distinguishes this. 1–2 s audio
steal window while the button connects (S3a). Stale saved handle if the Jabra
drops before the button (S7/S8). USP cmd-1 SCO side-paths toward the button:
none expected (no HFP on button). P7 once-per-boot wall does NOT apply — the
dial is radio-originated (E6-proven direction).

**Field run.** Stage `work/ch39_jk.sh` (flash 2 sectors, PRECHECK + `WRITE`
gate + full readback + uboot assert + boot check). Card `work/ch39_jkc.sh`
(S0–S9, PASS per §39.1 goal). Verdict → new §39.16 dated record. Recovery if
needed: PTT+1+power-on → `sudo python3 tools/jl_hidboot.py` (stock uboot
intact).

## §39.16 JK-1 FIELD VERDICT: FAIL — catastrophic connect break (2026-11-19, field + static root-cause)

**Field report (user, bench).** Flashed `work/ch39_jk.bin` (`220c500b…`,
clean flash + readback). Result: **unable to connect or pair ANY device**.
The pairing menu still listed the two known devices but pressing Connect
timed out; selecting a device from *Paired devices* → **radio FREEZES HARD**
(restarting the TID-PTT does not unfreeze it). With the Jabra in pairing
mode (repeating "to connect the Jabra, go to the bluetooth menu…" voice
clip + music), pressing Connect on the Paired-devices menu made the clip
**stop instantly** (silence — something fired), the radio locked up, and the
headset also locked (normally "Mobile connected" is announced — not this
time). ⇒ JK-1 = connect-path killer, worse than a goal-miss. Not a daily
driver; must not ship.

**Root cause (static, same day).** The tbh byte load at `0x01E61270` is
reached from BT-task main-loop (`FUN_01e60e44`) **event cases 6 AND 7**
(case 7 falls through to `LAB_01e6123c`, case 6 `goto LAB_01e6123c` —
upstream disassembly `0x01E61240–0x01E612B8` + decompiled tree), i.e. on
*mode re-evaluations*, not only connect-complete. On those events `[sp+20]`
is **not** a BD_ADDR pointer. The compiled JK-1 body dereferenced the joiner
pointer **unconditionally at entry** (`r1 = h[r0+4]` + `r0 = [r0+0]` before
any routing-byte check — confirmed in its objdump) → wild/odd load → BT-task
fault/hang on real hardware. R5's field-proven cave read `[sp+20]` only
*under* the byte==1/0xF0 gates (zero freezes anywhere in the R5 field run);
bind-c v3 never dereferenced r0 at all (DIAL-stamp discriminator). Our
unconditional deref was the only never-field-validated behavior in the
design and it explains every symptom: freeze on Paired→Connect (events fire
while byte==0, before connect-complete), pairing timeouts, dead audio path
(clip silence), missing "Mobile connected" (HFP SLC never completes because
the BT task hung), and why restarting the button did not help.
`jl_sim` cannot reproduce it (the sim tolerates odd loads — byte=0 with
joiner=0x1 simply returned r0=0); hardware is the authority.

**LESSON (add to every future cave contract):** any consumer of the
`0x01E61270` tbh hook MUST gate on the routing byte (or event identity)
*before* touching `[sp+20]` or any frame slot beyond the displaced
instruction. The hook fires on more events than connect-complete.

## §39.17 JK-2 BUILT — gate-order fix (2026-11-19, UNTESTED)

One-cause fix in `work/ch39/jk_c.c`: early gate inserted immediately after
the routing-byte read —

```c
c = *b;
if (c != 1 && c != 0xF0)
    return c;   /* never touch the joiner pointer outside byte 1/0xF0 (R5 order) */
```

so every tbh event other than connect-complete/teardown returns the byte
unchanged without dereferencing anything (§39.16 lesson). Rebuilt with the
ch. 37 recipe: body 208 → **216 B**, symbol `jk` still @`0x01EA772C`, zero
relocations; objdump order verified (byte load → `if(r4==0xF0)` →
`if(r4!=1)` exit → *then* the `h[r0+4]`/`[r0+0]` derefs). Cave total = 8 B
thunk + 2 B gap + 216 B = **226 B** @`0x01EA7722..0x01EA7804` (≤ 295 B
budget).

**Gates (all green 2026-11-19).** Upstream pi32v2-isa oracle decode of the
full 226 B cave stream clean (no `???`, branch targets resolve, epilogue at
stream EOF); `jl_sim` **8/8 PASS** — T1 save+dial post, T2 restore+ST_DONE,
T3a re-arm, T3b teardown-restore, T4 passthrough, NEW **T5a/b/c** garbage-
pointer passthrough (byte 0/2/5 with joiner `0x1`/`0xFFFFFFFF`/`0x0` →
returns the byte, fast exit ≤40 steps); patcher `JK_BODY_BYTES` replaced +
asserts updated (216/226) + labels/CLI text; `verify_actions.py` PASS,
`verify_cli.py` **0 failures**.

**Image.** `work/ch39_jk2.bin` sha256
`ab68cf262ac187a36be16e66de41f1b559b3c26736270154330056cbc863204b` = S1
(`d7a29a3e…`) + `--jabra-keep`, 208 B changed in sectors `0x066000`+`0x0AC000`
ONLY; plaintext-verified post-build (hook `82ea5732` @app `0x61270`, cave
bytes @app `0xA7722`); uboot `0x0000–0x4FFF` byte-equal to
`Dumps/dump_pre_ch30.bin`.

**Field run.** Stage `work/ch39_jk2.sh` + card `work/ch39_jk2c.sh` — the
card adds **R1, the connect-regression gate FIRST** (Paired→Jabra Connect
and Paired→button Connect must work without freeze; fail = STOP, the
§39.16 bug is not fixed), then the JK-1 S2–S9 observation ladder (auto-dial,
TX mic source, RX location, keys, echo, button re-power, soak, second cold
boot). Verdict → §39.18. Radio currently holds JK-1 `220c500b…` (broken);
the stage PRECHECK skips the two written sectors, so flashing JK-2 from the
JK-1 state passes. Recovery if needed: PTT+1+power-on →
`sudo python3 tools/jl_hidboot.py` (stock uboot intact).

## §39.18 JK-2 FIELD VERDICT: PARTIAL — §39.16 freeze FIXED; button symptoms re-point AT THE DIAL WORKING (2026-11-19/20, field + static)

**Field report (user, bench).** Flashed `work/ch39_jk2.bin` (`ab68cf26…`,
clean). **"Better than JK-1"** — the connect paths are alive again:
- Jabra pairs fine via the radio's Pairing option + Jabra pairing mode.
- Jabra auto-joins after its power-off/on. ✅ (the §39.16 break is gone)
- **TID-PTT could NOT be paired "in any way"** — radio restarts, late power-on
  while the radio was connecting, pairing mode, direct Connect: nothing.
- **Pairable scan shows the Jabra but NOT the button** ("strange").
- Pressing Connect on already-paired devices: the red/green LED goes OFF
  ("connecting"), returns a few seconds later, ~10 s later goes off again and
  comes back — a repeated-attempt cadence. **Full freeze on the Connect press
  in MOST attempts.**

**Static corroboration (2026-11-19, `work/full.lst` + decompiled
`FUN_01e60e44`).** The routing byte `0xB464` has exactly ONE direct store in
the app: `0x01E61C88 b[r6+0xD4] = r12`, reached via the event-jump table at
`0x01E61C04..1E`; the `0xF0` sentinel is written by BT-task **event cases 9/10
(disconnect)** at decompiled line 96365 (`DAT_0000b464 = 0xf0`), and those
cases **break — they do NOT execute the mode tbh**. Consequences:
1. The cave sees `0xF0` only on a SUBSEQUENT event 6/7 (that is how R5's
   teardown branch worked too — consistent, field-proven).
2. Event 6/7 re-fires repeatedly while the byte stays `1`, and the cave's
   `0xF0`+BTN re-arm (ST_DIAL→0) can therefore close a **re-dial loop** with
   disconnect churn — matching the observed ~10 s LED dance.

**ALTERNATIVE (and preferred) hypothesis — the auto-dial FIRES and the button
CONNECTS SILENTLY.** It explains every button symptom without a loop bug:
- A connected peripheral leaves page/inquiry scan ⇒ **button invisible in
  Pairable** while the (disconnected, pairing-mode) Jabra shows. ✅
- The radio UI tracks only the current device (Jabra) ⇒ nothing on screen
  indicates the second link. ✅
- Pressing Connect on an ALREADY-CONNECTED device hits the stock same-address
  page guard `0x01E16824` — the §31 freeze mechanism ⇒ **freeze on MOST
  Connect presses** (the user was pressing exactly those entries). ✅
- Fresh pairing of the button is impossible while it is connected (it is not
  discoverable) ⇒ "unable to pair in any way". ✅
The card's decisive question — **does the button LED go SOLID on its own
~1–2 s after the Jabra joins?** (S3) — was not answered; the run went off-card
into pairing attempts. Also open: whether the cave's ST_DIAL→restore branch
fires at all (if the classifier stamps the button connect-complete with a byte
≠ 1, the early gate returns without restoring ⇒ `_DAT_00010372` stays on the
button ⇒ audio would follow the button path — must be observed via the TX mic
source).

**NEXT (no reflash — free discriminator, card `work/ch39_jk2d.sh`):** clean
state observation: power-cycle radio, button ON idle (blinking), Jabra ON →
watch the button LED (SOLID on its own = dial fired and landed), then button
PTT keying + mic source + RX location WITHOUT touching any menu. Verdict
branch: button solid + keys ⇒ JK is functionally close (fix = UX/freeze
surface + re-arm churn); button never solid ⇒ the dial/page path itself is the
suspect (next static pass: dispatcher cmd-1 bail state with 1 active link,
§39.14 re-check). JK-3 design (one-shot terminal state, no `0xF0` re-arm,
conn-record guard on ARM) is prepared but NOT built until D1/D2 discriminate.

## §39.19 JK-3 BUILT — classifier-store hook, one-shot terminal state (2026-11-20, UNTESTED)

**Why the hook moved.** The §39.18 analysis showed the tbh load at
`0x01E61270` (what JK-1/JK-2 hooked) fires on BT-task loop events **6 AND 7**
— *mode re-evaluations* — so the routing byte it reads can be stale with
respect to the connect flow being armed on. The **classifier store
`0x01E7EC98`** (`52 ee 54 1d` = `b[r5+0xD4] = r1`, `r5` = `0xB390`, inside
`FUN_01e7ec28`) is the single authoritative point where the routing byte
`b[0xB464]` is *decided and written* (name → mode, ch. 30 §30.14.18/24).
Hooking the store arms the machine exactly when a mode is assigned — under
BOTH §39.18 hypotheses (dial-never-fired and dial-fired-silently): if the
dial never fired, the correct trigger moment is now; if it fired and the
button connected silently, the one-shot terminal state + conn-record guard
eliminate the re-arm churn and the handle restore lands on the classifier's
own mode-1 write.

**Design (`work/ch39/jk3_c.c`, symbol `jkc` @`0x01EA7730`).** Cave
`0x01EA7722` = 14 B preamble (`7904 0516 1016 80ea0200 5016 5904`:
push `{rets, r9-r4}` — pairs with the classifier epilogue `59 04` =
`{pc,r9-r4}=[sp++]`; stash the classifier's saved `b[0x102F0+0x278]` in `r5`,
pass `r1` (the mode) as `arg0`, call body, restore `r0`, return) + 136 B
compiled-C body. Body logic:
1. `*b = (u8)mode` FIRST — replicates the stock store for *every* mode
   (behaviour-identical when not engaging; the hook replaces only the `0x98`
   store, the transient `5`-store @`0x01E7EC50` is untouched).
2. `mode==3 && state==0 && exactly one conn record inuse`
   (`((r[0x12]^r[0x2E]) & 0x20)` — slots `0x1A5B8`/`0x1A5D4`, stride `0x1C`,
   inused = bit `0x20` of byte `+0x12`; ch. 27 §27.1) → save
   `_DAT_00010372` → `0x1C014`, state := `0x4A4B0001` (ST_DIAL), stage BTN
   `6F:E5:E7:FB:12:4F` at `0x1C018`/`0x1C01C`, post `USP(1,6,BTN)` **DIRECT**
   @`0x01E1792E` (never the dial wrapper — `0x4A` preamble kills SPP,
   §37.16; no NOPs anywhere).
3. `mode==1 && state==ST_DIAL` (the button's own connect-complete) → restore
   `_DAT_00010372`, state := `0x4A4B0002` (ST_DONE, **terminal**).
4. Everything else: passthrough. **No `0xF0` handling, no re-arm** — a
   re-dial loop is structurally impossible. **Known gap:** no teardown
   repair; echo behaviour after a Jabra power-off is stock-unpatched (card
   S7 observes).

**Gates (all green 2026-11-20).** Body 136 B, zero relocations, objdump
order verified (store before branches; `r0=1 r1=6 r2=0x1C018 c3 00` call at
the dial site). Upstream pi32v2-isa oracle: 150 B cave stream decodes with
**0 `???`** (ends `0x01EA77B8` ≤ `0x01EA7849` budget). `jl_sim` **11/11
PASS** — T1 (mode-3 arm: dial posted with the FULL BTN address at `0x1C018`,
handle saved, `b[0xB464]=3`), T1b/T1c (both-slots / none-slot → no dial),
T2 (mode-1 restore + ST_DONE), T3–T6 (passthrough + one-shot guards: no
re-arm on mode-3 while ST_DIAL, no re-dial after ST_DONE), T7 (slot-1
variant), T8/T9 (mode-2/mode-6 store-only). Two sim-test bugs were found
and fixed on the way (`--seed` writes raw hex bytes, not LE words; `jkc` is
void — assert `--expect-mem`, not `r0`) and one REAL bug: the BTN u16 tail
was staged at `0x1A5C01A`, clobbering the u32 — fixed to `0x1C01C` (sim T1
now proves `6f e5 e7 fb 12 4f`).

**Patcher suite regression + fix (lesson).** The reworked `jkcave` site
(150 B ctx window) broke `find_app_start()` recognition for every
R5/R6a/R8/R1-e/LED-probe image (17 `verify_actions` failures): the ctx check
requires *some* state to match the whole window, and those images carry
other options' cave payloads there. Fixed with a recognition-only mirror
loop that slices every `inchrdlcave` state to 150 B into `jkcave.states`.
**General rule: any new site sharing the `0x01EA7722` cave run MUST mirror
the sibling options' states or image readback (`--show`, patching) breaks.**
After the fix: `verify_actions.py` + `verify_cli.py` **0 failures**.

**Image.** `work/ch39_jk3.bin` sha256
`66415d781536155526bc7e0c66a27f222e815887fa8a87168ba1c0ead3613ff7` = S1
(`d7a29a3e…`) + `--jabra-keep`, **141 B** changed in sectors `0x083000`
(classifier hook, flash `0x83C98`) + `0x0AC000` (cave) ONLY; plaintext
verified post-build (hook `81ea4345` @app `0x7EC98`, cave bytes @app
`0xA7722`); uboot `0x0000–0x4FFF` byte-equal to `Dumps/dump_pre_ch30.bin`.
The tbh site `0x01E61270` is **stock** again on JK-3 (`50ee640d`).

**Field run.** Stage `work/ch39_jk3.sh` (PRECHECK skips the written sectors
— passes from the JK-2 state) + card `work/ch39_jk3c.sh` (visible echoed
questions, answers tee'd to `work/logs/`). Decisive observations: **S3**
button LED solid on its own after the Jabra joins, **S3b** button ABSENT
from Pairable while connected (= dial landed), **S4a** TX mic source,
**S5** RX location, **S7** echo (known gap), **S8** one-shot behaviour on
button re-power. Verdict → §39.20. Radio currently holds JK-2 `ab68cf26…`.
Recovery if needed: PTT+1+power-on → `sudo python3 tools/jl_hidboot.py`
(stock uboot intact).

## §39.20 JK-3 FIELD VERDICT: PARTIAL — BREAKTHROUGH, the auto-dial fired (2026-11-20, field + static root-cause)

**Field report (user, bench).** Verbatim: *"TID-PTT auto-joined! … I had
the Jabra first paired and connected, after a TX the sideloop was Radio Mic
=> jabra headset, then I turned on the TID-PTT and it auto joined and the
radio said 'bluetooth connected' (through the radio speaker); after that
moment the sideloop echo loop was Jabra Mic => Radio speaker, and when doing
first TX the 'original' echo loop returned Radio mic => Jabra earphones. The
TID-PTT was all the time connected but never able to trigger TX … I tried to
power the radio then connect the TID-PTT and have the Jabra auto-connect —
was unable to do so."*

**What WORKED (first in the whole two-device effort):**
- **The classifier hook armed and the radio DIALLED the button by itself.**
  The TID-PTT is a pure peripheral that never pages (§37.19) — its join after
  the Jabra connected can only be our `USP(1,6,BTN)` post fired from the
  classifier store hook at mode-3. **B3.4 dial mechanism = LIVE on hardware.**
- Two ACLs up simultaneously, Jabra paired + auto-joined natively, no freeze
  in the main (Jabra-first) test, no reboot, pairings survived.

**What FAILED:**
1. **Button keying dead** — connected the whole time, never triggered TX.
2. **Audio sideloop transients around the join**: pre-join `Radio Mic →
   Jabra earphones` (normal duplex mode 4); at the BTN connect-complete the
   "bluetooth connected" announcement played on the SPEAKER and the loop
   became `Jabra Mic → Radio speaker`; the FIRST TX restored the original
   loop. (The stock mode-1 connect-complete machinery still ran for the
   button — local routing flip + announce — and self-recovered on TX.)
3. **Reverse order** (button first, Jabra second) could not be made to work.

**Root cause of the dead keying (static, same day) — the missing SPP
session.** A raw `USP(1,6,addr)` cmd-1 dial brings up the **ACL only** (+ the
name read that feeds the classifier). The **app** opens the SPP ch-2 session
*separately* on its own connect event: `FUN_01e17e62` (app BT event router,
gate `_DAT_0000bf1c != 0 && b[0xBF3B]&8`) **event code 3** @`0x01E17ED6`:
`if (FUN_01e16878(1) != 0) FUN_01e1782c(0, 0x1101)` — and `FUN_01e16878(1)`
@`0x01E16878` is the conn-record finder (walks `0x1A5B8..0x1A5EF` stride
`0x1C`: inused bit `0x20` of byte `+0x12`, handle `u16@+6 != 0`,
`u16@+8 & 0x2080 == 0`). Our stack-level dial never generated that app event
⇒ no rfcomm ch-2 session ⇒ no `+SPP=P/R` frames ⇒ the ungated key injector
`FUN_01e5b2f4` never ran ⇒ dead button. (Same signature as R5: ACL up,
profiles never bound — ch. 30.)

**Exact ABIs recovered (upstream-oracle disassembly, authoritative):**
- `FUN_01e1782C(r0, r1, r2)`: `r3 = _DAT_0001a740` (SPP cb; `==0` →
  return −1); `b[cb+6] != 0` → return −2 (pending); **r1 = mode**:
  `0` = open → `r1 = r2.l` then `spp_connect(r0, r2.l)` — **r0 passes
  through untouched**; `1` = close → `FUN_01e173ec`; `2` = reopen →
  `spp_connect(0x1200)` or `FUN_01e17702(cid,0x1200,0)`.
- `FUN_01e1750C` = **spp_connect(r0 = ptr to 6-byte BD_ADDR, r1 = u16
  service class)** (0x1101 = SPP, 0x1200 = HID): if `h[cb+2]` (CID) != 0 →
  `FUN_01e173ec` + return −2; `b[cb+6] = 1`;
  `FUN_01e1744C(0x01E2356E/*callback*/, r0/*addr ptr*/, 1, 0xFFFF)`;
  `h[cb+4] = class`; return 0.
- `FUN_01e1744C(callback, addr ptr, …)`: allocates the l2cap channel struct,
  handle lookup by BD_ADDR (`thunk_FUN_01e079ca(addr,1)`), **copies the 6
  addr bytes to `chan+0x16`**, then `FUN_01e16F60()` = the §39.14 dial
  executor. ⇒ the event-3 caller passed **r0 = the conn-record pointer =
  BD_ADDR at record+0..5** as the target address.

**JK-4 design (locked from this decode).** Keep the classifier hook +
preamble unchanged. (a) In the `mode==1 && st==ST_DIAL` branch (our dial's
connect-complete — the stock moment event 3 would fire while the new device
is current): call `FUN_01e1782C(0x1C018 /*BTN addr scratch*/, 0, 0x1101)`
**before** restoring `_DAT_00010372` — exact stock SPP-open replay with a
deterministic target (no record-walk ambiguity); its internal guards make it
a harmless −1/−2 no-op if the SPP cb is missing or busy. (b) Reverse-order
guard at arm: if the sole inused conn record's `BD_ADDR@rec+0..5` equals the
BTN (`6F:E5:E7:FB:12:4F`), SKIP the dial (never re-dial a connected device —
same-address page guard `0x01E16824` freeze, ch. 31). Cave budget: JK-3 uses
150 B of the 295 B run; additions ≈ 60 B fit. No new hooks, no NOPs.
Verdict → §39.22 after the JK-4 field run (§39.21 = build record).

## §39.21 JK-4 BUILT — SPP session open at connect-complete + reverse-order guard (2026-11-21, UNTESTED at build time)

**Design** (`work/ch39/jk4_c.c`, body 218 B @`0x01EA7730`, cave 232 B
`0x01EA7722..0x01EA780A`): JK-3's classifier-store hook and state machine kept
verbatim, plus the two §39.20 fixes:

1. **SPP open at mode-1 ST_DIAL** — the §39.20 keying-dead fix. Before restoring
   `_DAT_00010372`, replay the stock event-3 SPP-session open:
   `FUN_01e1782C(0x1C018, 0, 0x1101)` (r0 = BTN BD_ADDR scratch, r1 = 0,
   r2 = 0x1101 class — the exact args of the stock caller path
   `FUN_01e17e62` event 3 @`0x01E17ED6` → `FUN_01e16878(1)` → `FUN_01e1782c` →
   `spp_connect` `FUN_01e1750C` → `FUN_01e1744C` 6-byte addr copy → dial
   executor `FUN_01e16F60`). The raw `USP(1,6,addr)` cmd-1 dial brings the ACL +
   name read only; without an rfcomm ch-2 session no `+SPP=P/R` frames flow and
   the ungated key injector `FUN_01e5b2f4` never runs. Ordering: the SPP open
   runs BEFORE the handle restore so the session target resolves while the app
   record still points at the joiner; the SPP control block `_DAT_0001a740`
   alloc/idle guards return −1/−2 harmlessly if busy (Jabra-first leaves it idle
   — Jabra is HFP, never SPP).
2. **Reverse-order guard at arm** — if the sole inused conn record's
   `BD_ADDR@rec+0..5` equals the BTN (`6F:E5:E7:FB:12:4F`), SKIP the arm+dial
   (button-first = stock passthrough; never re-dial a connected device,
   same-address page guard `0x01E16824` freeze, ch. 31).

**Gates (all green)**: body 218 B, zero relocs; objdump shows the SPP-open
sequence `c0 ff 18 c0 01 00` / `c3 ff 2c 78 e1 01` / `41 20` / `42 e0 01 11` /
`c3 00` in order before the handle restore; cave 232 B ends `0x01EA780A` ≤
`0x01EA7849`; upstream oracle (`pi32dis.py --off=0 --upstream=pi32v2-isa`) 0
`???`; `jl_sim` 14/14 — T1 arm+dial (slot 0, stop `0x01E1792E`
r0=1/r1=6/r2=0x1C018, `0xB464`=3, ST_DIAL, saved handle), T1b both-inuse no-arm,
T1c none-inuse no-arm, T1d/T1e reverse-guard slot0/slot1 (sole record == BTN →
state stays 0), T2 full-run executing the REAL `FUN_01e1782C`
(`_DAT_0001a740`=0 → −1 harmless) + restore + ST_DONE asserts, T2b stop
`0x01E1782C` arg check r0=0x1C018/r1=0/r2=0x1101, T3/T4 mode-1 passthroughs,
T5/T6 one-shot (no re-arm under ST_DIAL/ST_DONE), T7 slot-1 dial, T8/T9
mode-2/mode-6 store-only; patcher asserts (len 218/232, presence `124f` /
`2e79e101` / `2c78e101`, end ≤ `0x01EA7849`); `verify_actions.py` +
`verify_cli.py` 0 failures.

**Image** `work/ch39_jk4.bin` sha256 `5f3e3de9959552293a464bc3fadd70b88428616ea37b9a4f23dffed511fc7d3a`
= S1 (`work/ch32_bt_e7.bin` `d7a29a3e…`) + sectors `0x083000`+`0x0AC000` ONLY
(217 B changed); hook `81ea4345` @app `0x7EC98` and cave plaintext-verified via
`jl_sfcenc.py`; uboot `0x0000–0x4FFF` == `Dumps/dump_pre_ch30.bin`. Stage
`work/ch39_jk4.sh` (EXPECT_SHA `5f3e3de9…`, diff-assert n=217, PRECHECK passes
from JK-3 state) + card `work/ch39_jk4c.sh` (S4 decisive keying, S4a mic
source, S10 reverse guard) on disk, `bash -n` OK.

**Process lesson (recorded per directive)**: two earlier "JK-4 built" claims
silently shipped **stale JK-3 bytes** (136 B; shas `66415d78…`/`08908562…`) —
caught only by sha comparison. Rule reinforced: after EVERY build, re-verify
image sha AND plaintext cave bytes AND grep `.md` edits on disk before claiming
done.

## §39.22 JK-4 FIELD VERDICT: PARTIAL — BREAKTHROUGH #2, keying works; NEW wall = Jabra drops after first TX (2026-11-21, field + static root-cause)

**User report (verbatim)**: "Radio works great, TX works with good audio, but
after TX the jabra disconnects. Power on radio, connect jabra, audio was routed
through radio speaker and mic, connected the TID-PTT, after first TX the audio
was routed to TID-PTT and then the jabra disconnected."

**Reading**:

- **S4 keying = PASS with good audio — first time in the entire two-device
  effort.** The §39.20 SPP-open fix is CONFIRMED live: the auto-dial +
  `FUN_01e1782C` session open makes the TID-PTT button key the radio.
- No freezes anywhere; connect paths, pairing, menu all normal (R1 gate clean).
- **NEW WALL**: after the FIRST TX the audio re-routes to the TID-PTT and the
  Jabra then disconnects. This matches the stock single-audio-policy signature
  observed in §39.18 D3 — the app tears down the HFP device when the SPP device
  becomes the active audio path — so it is the underlying wall surfacing, not a
  JK-4 connect regression.

**Root cause (high confidence, static)**: the `0x3e` connect-complete sink
`FUN_01e5af40` (`disassembled/decompiled_all.c` ~89203) rewrites the **whole**
app device record `0x102F0` on every connect-complete: `b[0x102F0]=0`,
`h[0x10372]=0` first, then `b[0x102F0]=1`, `h[0x10372]=new handle`,
addr → `0x102F1..6`, clears `0x10314..0x10337`, name memcpy → `0x10302..`,
`b[0x103C4..]`, `b[0x10E00]=0x40`, calls `FUN_01e59f64`/`FUN_01e508b0`,
`0x10356/0x1035A`, `b[0x10E01]`, `b[0x10339]=0x64`. JK-4 restored ONLY
`h[0x10372]` → the record ends up **BTN-addr + Jabra-handle = inconsistent**;
on the first TX the stock single-audio policy resolves the mismatch by
following the button (addr says TID-PTT) and tearing the Jabra. The TX-start
fn `FUN_01e5b174` (~91025) posts cmd `0xb` ONLY when handle==0 (not the drop
mechanism); the key handler ~91125 swallows 0x2A/0x2B when
`FUN_01e5b174()==1`; `+SPP`/`AT+MPTT` RX injector `FUN_01e5b2f4` ungated and
clean.

**JK-5 DESIGN (locked)** — keep everything in JK-4, add record-consistency:

1. At ARM, capture the sole inused record's BD_ADDR (`rec+0..5`) → RAM
   `0x1C020` (u32) + `0x1C024` (u16).
2. At mode-1 ST_DIAL restore, AFTER `*hd = *sv`, also rewrite the record addr:
   `*(volatile u32*)0x102F1 = *(volatile u32*)0x1C020;`
   `*(volatile u16*)0x102F5 = *(volatile u16*)0x1C024;`
   → handle AND address both point at the Jabra again; the app's current-device
   is fully consistent and the single-audio policy has no mismatch to resolve.

Budget: 63 B headroom (cave ends `0x01EA780A`, limit `0x01EA7849`); additions
≈ 30–40 B fit. Known residual risk: the sink-written name/profile-state bytes
(`0x10302..`, `0x10314..0x10337`) stay the BTN's — if the Jabra still drops,
extend the restore window or accept the stock single-audio policy
(escalation: targeted suppress vs Route A accessory-side patch vs Route C
ESP32 combo). Build record → §39.23; field verdict → §39.24.

## §39.23 JK-5 BUILT — record-consistency restore (2026-11-21, UNTESTED)

**Design** (`work/ch39/jk5_c.c`, body 238 B @`0x01EA7730`, cave 252 B
`0x01EA7722..0x01EA781E`): JK-4's classifier-store hook and state machine kept
verbatim; the §39.22 fix adds **record consistency**:

1. **At ARM** (mode-3, after saving `_DAT_00010372`): capture the sole inused
   conn record's BD_ADDR (`rec+0..5`) → RAM `0x1C020` (u32) + `0x1C024` (u16).
2. **At mode-1 ST_DIAL restore**, AFTER `h[0x10372] = saved`: rewrite the app
   device-record address too — `*(u32*)0x102F1 = [0x1C020]`,
   `*(u16*)0x102F5 = [0x1C024]` — so handle AND address both point at the
   Jabra again; the stock single-audio policy has no BTN-addr/Jabra-handle
   mismatch left to resolve (§39.22 root cause: the `0x3e` sink
   `FUN_01e5af40` rewrites the WHOLE record `0x102F0` on every
   connect-complete). SPP open `FUN_01e1782C(0x1C018, 0, 0x1101)` still runs
   BEFORE the restores; state then `ST_DONE` (terminal one-shot).

Hook unchanged: classifier `FUN_01e7ec28` routing-byte store `0x01E7EC98`
(`52ee541d` → `81ea4345`); cave = 14 B preamble + body `jkc`; tbh `0x01E61270`
stock; no NOPs; reverse-order guard + exactly-one-inuse gate intact.

**Gates (all green)**: body 238 B, zero relocs; objdump order confirmed
(capture precedes ST_DIAL; SPP-open → handle restore → addr rewrite → ST_DONE);
upstream oracle on the 252 B preamble+body stream: 0 `???`, decode ends exactly
at byte 252; `jl_sim` **14/14** (`work/ch39/jk5_sim.sh`) — T1/T7 arm capture
asserts `0x1C020:11223344`/`0x1C024:5566`, T2 full-run executing the real
`FUN_01e1782C` + restore asserts `0x102F1:11223344`+`0x102F5:5566`+
`0x10372:0700`+ST_DONE, T2b SPP-call args, T1b–T1e/T3–T6/T8/T9 as JK-4.

**Patcher + legacy-window resolver fix**: the patcher carries the JK-5 bytes
(JK_BODY_BYTES 238 B byte-exact == `work/ch39/jk5_c.bin`, cave 252 B, asserts
fire on import). Growing the `jkcave` window 150→232→252 B had orphaned the
legacy payloads that sit at NONZERO offsets inside the run (R1/R1B @54,
CMD5T @134, PRESST @174, D1_THUNK @206, INCMODE3/INCHFP @212): no strict
state/ctx-variant matched → `find_app_start` RC=1 "could not locate a
recognised app region" → **25 `verify_actions` failures** (the JK-4-era suites
were silently stale — the 232 B window already broke them). Fix: a static
payload registry `_jk_reg` + dynamic overlap loop `_jk_ov` + `_jk_resolve(cur)`
(overlay composition with a final `base == cur` check) attached to `jkcave`
with a `legacy` label, and resolve-acceptance wired into `show()`,
`apply_patch()`, `find_app_start()` and `check_context()`. Result:
`verify_actions.py` AND `verify_cli.py` **0 failures, RC=0**.

**Image** `work/ch39_jk5.bin` sha256
`614e4e01cb7906f8cd5cc9c97dcbc6b317bdf77631f22404067f3326618e2d75` = S1
(`work/ch32_bt_e7.bin` `d7a29a3e…`) + sectors `0x083000` (4 B hook) + `0xAC000`
(233 B) = **237 B changed**, plaintext-verified (hook `81ea4345` @app
`0x7EC98`, cave == `JK_CAVE_BYTES` @app `0xA7722` via `jl_sfcenc.py
--key=0xF181`), uboot `0x0000–0x4FFF` == `Dumps/dump_pre_ch30.bin`. Stage
`work/ch39_jk5.sh` (EXPECT_SHA `614e4e01…`, raw-sector PRECHECK → passes from
the JK-4 state on the radio) + card `work/ch39_jk5c.sh` (decisive **S4b**:
Jabra stays connected through 3 consecutive TX with audio staying in the
Jabra) on disk, `bash -n` OK.

**Correction (silent-claim class)**: §39.21 recorded stage `work/ch39_jk4.sh`
as on disk — it never existed; the JK-5 stage script was cloned from
`work/ch39_jk3.sh` (card cloned from the existing `work/ch39_jk4c.sh`).

Radio still on JK-4 `5f3e3de9…` — flash JK-5 + run the card; verdict → §39.24.

**2026-11-21 update:** radio flashed and RUNNING JK-5 `614e4e01…` (boot OK, user
confirmed). CARD BUG found + fixed same day: `ask()` echoed its question to
stdout while being called as `a=$(ask …)` — command substitution captured the
Q/A text instead of letting it reach the screen, so the question never printed
and `a` (containing `"Q: …"`) never equalled `y` ⇒ the card instantly took the
S0 STOP branch ("boot broken") on a perfectly healthy radio. The identical
latent bug existed in the JK-4 card (never caught because JK-4's verdict came in
free-form chat, not via the card). Fix = Q/A visible echo via
`tee -a "$LOG" >&2` (answer alone still returned on stdout); smoke-tested
(piped answers flow S0→R1a→R1b and branch correctly; log file captures all
Q/A). Re-run `bash work/ch39_jk5c.sh` and answer the printed questions;
verdict → §39.24.

**Card mode change + first field data (2026-11-21, user directive "make the card
'record and continue'")**: `work/ch39_jk5c.sh` converted to record-and-continue —
all four early-exit gates (S0/R1a/R1b/S2) now print `NOTED — …` and the card runs
through to VERDICT, which lists `FAILED GATES:`. `bash -n` OK; piped smoke run
with a failing R1b reaches VERDICT with `FAILED GATES: R1b`; no `exit 0`/STOP
branches remain. **R1b observation on JK-5 (user verbatim)**: "I powered off the
Jabra. On the radio selecteded connect. Than directly I powered on the Jabra and
the connect timed out. Also repeatative connects wont work. Powercycling the
Jabra have it connect again (auto-join) but as long as the Connect... progress
screen show this does not work." Reading: the page was launched while the Jabra
was OFF → page timeout (stock controller behavior, ch. 27); while the
"Connect…" progress screen is up, repeat Connect presses are refused; the
Jabra's own power-cycle auto-join then lands fine. S0 = y (boot healthy),
R1a = y (auto-join + audio in headset). NOT yet a JK-5 regression call — the
decisive steps (S3 auto-dial, S4 keying, S4b Jabra survival) had not run;
full-card pass in progress, verdict → §39.24.

## §39.24 JK-5 FIELD VERDICT: GOAL FAIL — but the JK-4 survival wall is FIXED; remaining wall = the case-7 audio bind (2026-11-24, field + ch. 42 anchors)

**Run**: card `work/ch39_jk5c.sh` (record-and-continue mode), log
`work/logs/ch39_jk5_card_20261124_131727.txt`, radio on JK-5
`work/ch39_jk5.bin` `614e4e01…`.

**Per-step**: S0 y (boot healthy). **R1a y** (Jabra auto-join, audio in headset).
**R1b "y all ok"** — connect works, no freeze; the 11-21 page-timeout oddity did
NOT reproduce. (The log's `FAILED GATES: R1b` line is a **matcher artifact**: the
gate requires exact `y`, the answer was affirmative free text — R1 is CLEAN.)
S2 y. **S3 "unclear" + auto-dial LANDED**: user turned the TID-PTT on, after a
few seconds heard "bluetooth connected" on the radio — "the TID-PTT dialed in by
itself"; button LEDs stayed OFF; the radio-mic→headset loop disappeared,
replaced by a radio-mic→radio-speaker echo loop (feeling = audio stolen from the
Jabra). **S4 KEYING DEAD this run**: pressing the TID-PTT button caused no TX,
its red LED did not light (no AT response) — a regression vs JK-4 where keying
worked (but see S9b). S4a: the RADIO PTT (BT-PTT) still worked and **used the
HEADSET mic** — the audio bind to the Jabra is alive; two cross-coupled echo
loops while idle (headset mic→radio speaker AND radio mic→headset speaker) =
enabler pair left inconsistent. **S4b y / S4b2 y / S4b3 "jabra all the time"** —
★ **THE JK-4 WALL IS FIXED: the Jabra survives 3 consecutive TX with the mic
source staying on it. The record-consistency restore (capture Jabra BD_ADDR →
`0x1C020..25`, rewrite `0x102F1..6` after the handle restore) WORKS.**
S5 **n** — RX went to the RADIO SPEAKER, not the Jabra (goal requires y); after
RX the echo loops went silent. S6 y / S6b n (no freezes anywhere). S7: TX →
dual echo returned; Jabra off → "bluetooth disconnected", NO echo latch
(cleaner teardown than R3/R5 — the §39.23 known gap did not bite); S7b RX =
radio speaker. S8: TID-PTT still connected, button still no TX, but on radio TX
the **TID-PTT red LED LIGHTS** → the radio's AT/`+SPP` downlink frames ARE
arriving (SPP session alive, downlink) while the uplink key does nothing;
accessory note: "the TID-PTT CAN NOT poweroff once connected" (needs the radio
off first) → S8b untestable. S9: same behavior over the 10-min soak, links
stable. **S9b y** — second cold boot: auto-dial + keying + Jabra survives 3 TX
(user affirmed; partially contradicts S4 — keying may recover after reboot;
field noise, not concluded). S10 y button-first connect fine (reverse guard
works); S10b "stable no loop". User chat supplement for S10 (verbatim): "Mic
source of the TX was TID-PTT and RX was fully silent. After poweroff jabra, mic
source on TX switched to radio no echoloop. on RX the radio speaker received but
directly after rx the echoloop TID-PTT mic => radio speaker starts and when
doing a TX the echoloop stops again. TID-PTT stayed connected and all the time
was able to trigger TX using the TID-PTT button." = the familiar goal-miss
signature in REVERSE order (first device keeps everything), and in this order
the button keys fine all along.

**Verdict: GOAL FAIL — but the wall MOVED decisively.** Fixed vs JK-4: Jabra
survival through TX (S4b y/y/jabra — the §39.22 wall), no freezes anywhere,
clean teardown (S7, no echo latch), stable 10-min soak + cold-boot repeatability
(S9/S9b), reverse-order guard intact (S10). Still failing: (a) **S5 RX not
routed to the Jabra** once the button has joined (stays on the speaker);
(b) **S4 button keying dead after the auto-dial** this run (downlink alive per
S8 red-LED, uplink `+SPP=P` produces no key; S9b=y muddies it — possibly
one-shot/`ST_DONE`-adjacent or an SPP session half-open state; UNRESOLVED,
needs a repeat run); (c) cross echo loops in the both-up idle state (mic+speaker
enablers left partially active on both paths).

**Reading via ch. 42 (§42.3/§42.5/§42.7 — code-level anchors)**: the app's
audio bind is the enabler pair `FUN_01e50398` (mic path `FUN_01e001ba(0x20)`,
mirror `DAT_0000b476`) / `FUN_01e503ca` (speaker path `FUN_01e001ba(0)`, mirror
`DAT_0000b477`) fired in the BT-task loop `FUN_01e60e44` **case 7** keyed on
`DAT_0000c094` (modes 5/6 → mic(1)+speaker(1); mode 3 → mic(1)+speaker(0)),
guarded by `FUN_01e17cc4() == 5`; teardown = cases 9/10, `DAT_0000b464 = 0xf0`
sentinel. Case 7 takes its device context from the SINGLE app struct `0x102F0` —
the second device never gets its own enable pair. That is exactly what the field
shows: JK-5 made the record CONSISTENT (survival fixed) but never RE-RAN the
case-7 bind for the incumbent after the second device landed → RX stays on the
speaker path and the enabler pair drifts into the cross-echo state; the
keying-dead axis is separate (SPP uplink, not audio enablers).

**Next candidate (JK-6, design sketch — UNTESTED, not built)**: at the JK-5
restore point (mode-1 ST_DIAL, after handle + record-addr restore) ALSO re-run
the bind the app would have run for the incumbent: call `FUN_01e50398(1)` +
`FUN_01e503ca(1)` (modes-5/6 pattern) directly from the cave — ~12 B of compiled
C, fits the remaining cave headroom (`0x01EA781E`→`0x01EA7849` = 43 B).
Independently: repeat-run the card to separate the S4 keying regression (S9b
contradiction) — if keying is flaky only after auto-dial, suspect the one-shot
`ST_DONE` vs SPP session lifecycle, NOT the audio path. Escalation ladder if
JK-6 misses: targeted case-7 replay via `DAT_0000c094` manipulation → Route A
(accessory-side PTT page patch, ch. 38/39 §39.13 + §38.26 field-proven USB_KEY
dump route) → Route C ESP32 combo (§9B.6.1).

## §39.25 JK-6 BUILT — case-7 enabler re-run at the restore point (2026-11-24, UNTESTED)

**User route directive (2026-11-24, verbatim)**: "a I never want to go for ESP32
combo, don't ask I'll know it's possble I'll ask for that route if I want to, and
I also don't want to make (spend time) on the USB_KEY route." ⇒ **Route C (ESP32
combo) and Route A/USB_KEY (accessory-side) are OFF-TABLE permanently unless the
user asks** — they are removed from all next-step ladders below (the §39.24
ladder's Route A/C mentions are superseded by this directive). The radio-side
`--jabra-keep` line continues.

**Environment incident (2026-11-24)**: a shell-python edit of
`tools/patch_h3plus_firmware_bluetooth.py` reported success and verified in-line
but the file ROLLED BACK to its committed state minutes later (sandbox revert of
shell writes under `tools/`). Re-applied every change with the edit tool
(persists; re-verified). `work/` writes were unaffected.

**Design (ch. 42 §42.3/§42.7 anchors)**: the app's audio bind = the mic/speaker
enabler pair `FUN_01e50398` (path 0x20, mirror `DAT_0000b476`) / `FUN_01e503ca`
(path 0, mirror `DAT_0000b477`) fired in the BT-task loop `FUN_01e60e44` case 7
keyed on `DAT_0000c094` (modes 5/6 → mic(1)+speaker(1); mode 3 → mic(1)+
speaker(0)), guarded `FUN_01e17cc4() == 5`; device context = the SINGLE struct
`0x102F0`. Case 7 runs once per device at its own connect-complete → after the
button lands second the Jabra's speaker-enable is revoked and never
re-asserted = the §39.24 S5-n + cross-echo signature. **JK-6 = at the mode-1
ST_DIAL restore point, AFTER handle + record-addr restore (struct `0x102F0` now
fully = Jabra) and BEFORE `ST_DONE`, call `FUN_01e50398(1)` + `FUN_01e503ca(1)`
directly** = re-run of the stock mode-5/6 bind for the incumbent while the
button keeps its SPP keying session. Hook/arm/restore unchanged from JK-3/4/5.

**Build**: `work/ch39/jk6_c.c` = `jk5_c.c` + the two enabler calls. Compiled
with the pinned toolchain (`-target pi32v2 -mcpu=r3 -Oz`, linked at
`0x01EA7730` via `jk3.ld`): **body 258 B, cave 272 B @`0x01EA7722..0x01EA7832`**
(23 B headroom left), zero relocations; objdump order-verified (SPP-open →
handle restore → addr rewrite → `call 0x01E50398(1)` → `call 0x01E503CA(1)` →
ST_DONE); upstream pi32v2-isa oracle decode of the 272 B stream **0 `???`**,
ends exactly at cave end. **jl_sim 16/16 PASS** (`work/ch39/jk6_sim.sh`: all 14
JK-5 tests — T2 full-run executes the REAL enablers without halting and still
asserts handle/addr/state/byte — plus NEW **T2c/T2d** stop-at-enabler-entry
arg checks r0=1).

**Patcher**: `--jabra-keep` now builds JK-6 (literal byte-exact vs
`work/ch39/jk6_c.bin`, asserts 258/272; header/labels/CLI help updated). New
`JK5_LEGACY_CAVE_BYTES` (252 B) registered in `_jk_reg` so `--show` still
recognises a radio carrying JK-5. `verify_actions.py` + `verify_cli.py`:
**0 failures / 0 failures**.

**Image**: `work/ch39_jk6.bin` sha256
`a2860e62e901c4fad165ea0fba679de239bad7f2badf14caf4bdd31668809e78` = S1
`work/ch32_bt_e7.bin` + sectors `0x83000` (4 B hook) + `0xAC000` (251 B) =
**255 B changed**; plaintext-verified (hook `81ea4345` @app `0x7EC98`, cave ==
`JK_CAVE_BYTES` @app `0xA7722`); **uboot `0x0000-0x4FFF` byte-identical to
`Dumps/dump_pre_ch30.bin`**. Stage `work/ch39_jk6.sh` (EXPECT_SHA pinned,
255 B diff assert, raw-sector PRECHECK passes from the JK-5 state, full-flash
verify) + card `work/ch39_jk6c.sh` (record-and-continue + stderr `ask()`
preserved; NEW prefix-`y` gate matcher — the §39.24 R1b artifact; **S5 = THE
JK-6 TARGET**; keying probed at 3 moments S4/S4k/S9b to settle the §39.24
S4-n-vs-S9b-y contradiction; S4b survival must STAY passing).

**UNTESTED on hardware** — field card run establishes the verdict → §39.26.
GOAL PASS = R1 y,y + S3 y + S4 y + S4a jabra + S4b y,y,jabra + S5 y + S6 y +
S7 n + S9 stable. If S5 passes and keying is stable, the two-device goal is met
on the radio side with the unmodified TID-PTT. If S5 still fails with the
enablers verifiably called, the bind is not (only) the enabler pair — next radio-side
suspects: the `DAT_0000c094` mode value itself at re-run time, and the
sink-written name/profile bytes (`0x10302../0x10314..0x10337`) staying the
BTN's (§39.23 residual).

## §39.26 JK-6 FIELD VERDICT: INCONCLUSIVE — the auto-dial never landed, so the enabler tail was never exercised (2026-11-24, field)

**Run**: card `work/ch39_jk6c.sh`, log
`work/logs/ch39_jk6_card_20261124_201258.txt`, radio on JK-6
`work/ch39_jk6.bin` `a2860e62…`. User headline (verbatim): *"on no way I was
able to get the TID-PTT autoconntect/page in"*.

**Per-step**: S0 y. **R1a y** with full stock-healthy detail (verbatim):
"after auto-join no echoloop, After first TX (using radio BT-PTT) echo loop
radio mic => headset earphones. TX mic => Jabra. RX=> headset earphones. After
RX the echoloop stays/continues". **R1b y** (menu Connect, no freeze). S2 y
(Jabra-first join, audio routed). **S3 — AUTO-DIAL DID NOT LAND** (verbatim):
"I tried everything but the TID-PTT did not auto-dail not sure this ever worked
repeatably or it was just luck. I observed the following. Radio off => Radio On
=> TID-PTT on -> no autojoin than Menu->Paired devices->Connect. TID-PTT works
fine. As TID-PTT is unable to poweroff (by nature) => Radio off. wait 10+
seconds till TID-PTT goes red/green blink than turn radio on and it 'autojoined'
but when doing the same procedure (off, wait, on) the TID-PTT never joined again
it seems to only join once. Also noticed that TID-PTT did not apprear when
searching for paired devices on the radio…". S4 (verbatim): "I cloud only
connect TID-PTT FIRST than autojoin the jabra => TX => TID-PTT mic, TID-PTT
button is Txing. RX => Silence"; S4a mic = TID-PTT. **S5 n** ("see above").
S4k y. S4b y / S4b2 y / S4b3 "TX mic stays TID-PTT Rx still silence". S6 y /
S6b n. S7 n; S7b correction (verbatim): "sorry the previous answers must have
been y it was not that loud.the TID-PTT mic -> radio speaker after a first RX.
RX = radio speaker Tx = Radio Mic". S8b y. S9 y (10-min soak stable). S10 "see
above as this was the only experiment possible" (button-first), S10b stable.
**FAILED GATES: S3, S4, S5, S10 — all trace back to S3.**

**Verdict: INCONCLUSIVE for JK-6.** The only code JK-6 added is the mode-1
ST_DIAL enabler tail, and it runs only when the BUTTON's connect-complete lands
while `ST_DIAL` is armed — which requires the auto-dial to have paged the button
successfully. That never happened this run, so the enabler re-run was **never
exercised in a clean Jabra-first state**; the S4/S5 signatures are the
reverse-order (button-first) stock passthrough — the familiar goal-miss the
reverse guard intentionally produces. **No regressions vs JK-5**: all connect
paths alive, Jabra survival holds, zero freezes, soak stable, teardown clean.

**Miss model (why the dial didn't land)**: the arm fires ONCE at the Jabra's
connect-complete and posts `USP(1,6,BTN)` with no retry. The TID-PTT is a pure
peripheral (§37.19) reachable **only while advertising** (red/green blink after
link loss or fresh power-on; it also does not appear in the radio's device
search when not advertising — new field intel). If the button is off / not
advertising at dial time, the page is wasted and the cave sits in `ST_DIAL`
armed-but-pending. The user's own judgement — "not sure this ever worked
repeatably or it was just luck" — is plausible: the §39.24 JK-5 landing likely
caught the button inside its advertising window. The "only joins once"
observation is consistent with the radio's single last-device reconnect register
(`0x102F0`) pointing at the Jabra after our restore (reboot re-dials the Jabra,
not the button); recorded as observation, not concluded.

**★ DECISIVE MANUAL PROCEDURE (runnable NOW on the flashed JK-6 — no reflash,
tests the enabler tail without the auto-dial)**: `ST_DIAL` stays armed after a
wasted dial, and ANY TID-PTT name-result while armed — including a MANUAL
menu→Paired devices→Connect — enters the mode-1 ST_DIAL branch (SPP-open +
handle/addr restore + **enabler re-run** + ST_DONE). Steps:
1. Radio OFF, TID-PTT OFF. Power the Jabra ON.
2. Radio ON → let the Jabra join (arm fires; its dial is wasted — expected).
3. Power the TID-PTT ON (red/green blink = advertising).
4. Menu → Paired devices → TID-PTT → Connect.
5. Both up, Jabra-first, tail just ran. Test: **TX mic source? RX in the Jabra
   or the speaker?** (then S4b survival + S7 echo as usual.)
Outcome map: **RX in the Jabra** → the JK-6 enabler re-run WORKS — the only
remaining problem is dial timing → JK-7 = dial-RETRY design (re-post
`USP(1,6,BTN)` while `ST_DIAL` is still pending — timer precedent: ch. 37 v3
TMRADD 500 ms tick — or re-arm on a periodic event). **RX still speaker /
silent** → the enabler re-run is a dud at this hook → next suspects:
`DAT_0000c094` mode value at re-run time (case-7 switch input) and the
sink-written name/profile bytes (`0x10302../0x10314..0x10337`) staying the
BTN's (§39.23 residual).

## §39.27 JK-6 MANUAL-PROCEDURE FIELD RESULT: menu-Connect evicts the incumbent (stock 0x4A all-channel walk, E9–E11 wall) — tail still unproven; auto-dial retry is the only path (2026-11-24, field)

**Run**: the §39.26 decisive manual procedure, run by the user on the flashed
JK-6 `a2860e62…` (no reflash). Verbatim result:

> "executed the steps 1 till 4 all succesfull. 5: TX mic source => TID-PTT.
> RX => Radio speaker. The Jabra got kicked at 4. Directly when pressing
> Connect I heared bluetooth disconnected and mobile disconnected."

**What happened**: steps 1–4 as specified (radio on → Jabra joined → button
powered → Menu→Paired devices→TID-PTT→Connect). The **Jabra was evicted the
instant the Connect press was made**.

**Eviction chain (fully mapped in ch. 27 — this is the E9/E10/E11 wall, not a
JK-6 bug)**: the Paired→Connect UI `0x01E61E22` + routing-mode setter
`0x01E60188` post `user_send_cmd_prepare(0x4A)` =
`l2cap_disconnect_all_channel()`. §27.16 established the **target-profile
dependence**: an SPP target closes the incumbent's channels via the all-channel
walk; an HFP target never touches them — which is exactly why E6's
radio-originated Jabra join kept the incumbent alive, while a menu-Connect to
the SPP button kills the Jabra. The NOP fixes (E9/E10/E11) were all
field-FAILED (deadlock/corruption) and are **dead levers — never re-propose**.

**Tail verdict: UNPROVEN (second time).** The state was armed (`ST_DIAL`) at
step 2, so the mode-1 ST_DIAL tail most likely DID execute at the button's
connect-complete — but the Jabra was already gone: the handle restore wrote a
DEAD handle, the record-addr rewrite pointed at the departed device, the
enablers enabled a dead path → audio fell back exactly as observed (TX mic =
TID-PTT — the accessory carries its own HFP mic path, §39.4.1 ch-4 SLC
`AT+BRSF=671`; RX = radio speaker). "Tail ran against a dead incumbent" and
"tail never ran" are field-indistinguishable here.

**★ KEY LEARNING — only the cave's DIRECT USP dial preserves the incumbent.**
The auto-dial posts `USP(1,6,BTN)` DIRECT @`0x01E1792E` from the cave,
bypassing the UI/setter `0x4A` posters entirely — which is why every JK-3/4/5
auto-dial LANDING kept both devices up (incl. JK-5 S4b survival). The manual
menu path therefore can NEVER test the tail. **The only route to the
two-device-with-tail state is making the auto-dial land.**

**⇒ JK-7 = dial-RETRY is the critical path** (design sketch, UNTESTED): while
`state == ST_DIAL` is pending, re-post `USP(1,6,BTN)` until it lands (capped,
e.g. ~10 tries / 30–60 s window) so the page catches the button's advertising
window whenever it opens (fresh power-on or the link-loss red/green blink).
Never re-post after `ST_DONE` (terminal); keep the reverse guard. Timer
precedents: ch. 37 v3 TMRADD 500 ms tick posted from the cave; the app's own
100 ms self-re-arming poll `FUN_01e607b2`→`FUN_01e7ed4c` (ch. 42 §42.3).
**Constraint**: the cave has only **23 B headroom** left (`0x01EA7832`→
`0x01EA7849`; total run 295 B, 272 used) — the retry needs a **design pass**
first (e.g. a second cave entry reached from a timer callback, or hooking a
periodic event; the `0x01EA76DE..0x01EA7722` window is occupied by the
BT-PTT2 handler).

**Zero-build alternative** (tests auto-dial timing directly, no new image):
radio on → Jabra joins (arm fires, dial wasted) → **power-cycle the Jabra** so
its RE-join fires a FRESH arm while the button sits powered and advertising →
the retry-free dial now has a live page target. Caution: do NOT power the radio
while the button is advertising unless intending the button-first order (that
order is the stock goal-miss, §39.24 S10).

## §39.28 JK-7 BUILT — dial-RETRY via hand-assembled cave (first full hand-asm body; 2026-11-25, UNTESTED)

**Directive** (user, 2026-11-24, verbatim): "I already tested b and, as I
suspected this might work but it did not work unfortunately so go ahead and
build option a" — the zero-build re-arm test (b) failed in the field; build
JK-7 = dial-retry. Option (b) was **structurally dead**: the arm requires
state == 0, and a wasted page never clears `ST_DIAL` (no page-failure
detection in the cave), so a Jabra power-cycle re-join hits mode 3 with state
armed → guard blocks → no fresh dial; only a radio reboot clears it — and
rebooting while the button advertises risks the stock last-device reconnect
dialing the BUTTON first = button-first = stock goal-miss (§39.24 S10). The
stuck-`ST_DIAL` had to be fixed regardless: JK-7's retry window EXHAUSTS into
state := 0 (re-armable).

**Mechanism**: while `ST_DIAL` is pending, a 500 ms one-shot self-re-posting
timer re-posts `USP(1,6,BTN)` DIRECT @`0x01E1792E` (the only dial form that
preserves the incumbent — §39.27) so the page catches the button's transient
advertising window. Timer API = **TMRADD `0x01E249CE(r0=0, r1=callback VA,
r2=ms)`** — extracted from the ch. 37 v3 `--bind-c` cave (≤10 ticks there,
callback = raw cave-internal VA; patch tool `BINDC_CAVE_BYTES`). Window =
60 ticks × 500 ms = **30 s**; landing runs the JK-6 tail unchanged and
`ST_DONE` stops the tick; exhaustion writes state 0 → the next Jabra
connect-complete re-arms.

**Why hand assembly**: the compiled-C version (`work/ch39/jk7_c.c`, reference
only on disk) = 330 B body → cave 344 B > **295 B budget**
(`0x01EA7722..0x01EA7849`). A second code cave was searched and REJECTED:
every `tools/freespace.py` candidate in `0x01E938xx..0x01EA6Bxx` is NONZERO in
v44 and/or v45 (version-specific padding — fails the ch. 23 cross-version
ALLZERO rule); `0x01EA76DE` remains the only verified run; erased flash
`0xCA000+` is VM-reserved (§24.6). The body was therefore hand-written in
pi32v2 asm (`work/ch39/jk7_a.S`) and assembled with the **upstream oracle
assembler** (`PYTHONPATH=/home/stefan/h3plus/pi32v2-isa python3 -m pi32v2isa
as/ld`, `-Ttext=0x01EA7730`) — the first full hand-assembled cave in this
project (the asm route itself is hardware-proven, §32.11). Trims: attempts
PACKED into the state word (`0x4A4Bnn01`, byte 1 = countdown, `if (--r1 != 0)`
4 B form — no separate counter cell); handle captured via the conn record
`+6` inside the existing u32 store `[rec+4] → 0x1C024` (lands
addr[4..5]@`0x1C024..25` + handle@`0x1C026`; the JK-6 `sv` cell `0x1C014` is
now unused); tail entry gate `if ((r1 & 1) == 0)` replaces the 10 B u32
compare; record-select via `r6 = 28; r5 = r5 + r6`.

**Form audit discovery (important, repeatable)**: the 6-byte absolute call
`80 ff imm32` decodes as an absolute call in BOTH LLVM objdump and the oracle
table — but the vendor compiler NEVER emits it (2 hits app-wide in
`work/full.lst`, both obvious data), and `tools/jl_sim.py` EXECUTES it as
`P+6+imm` (trace: `call 31553580` → pc `03CBEF8C`). Hardware semantics
unproven → REJECTED; all five call sites rewritten to the proven
`rX = imm32` (`cX ff`) + `call rX` (`cX 00`) form (+2 B each). `d5 1d`
(`r5 = r5 + r6`) has 0 exact vendor hits but the add family is ubiquitous in
the field-proven JK-6 body + oracle table + sim executes it correctly (T7) →
kept.

**Layout** (`0x01EA7730`): `jkc` entry (store-first `b[0xB464]=mode`; mode 3
→ arm, mode 1 → tail, else return) → tail (bit-0 gate; SPP open
`FUN_01e1782C(0x1C018,0,0x1101)`; restore `h[0x10372]=h[0x1C026]`; rewrite
`0x102F1..6 := 0x1C020/0x1C024`; enablers `FUN_01e50398(1)` +
`FUN_01e503ca(1)`; `ST_DONE`) → arm (state==0 gate; exactly-one-inused XOR
`b[0x1A5CA]^b[0x1A5E6]&32`; reverse guard vs BTN `6F:E5:E7:FB:12:4F`; capture
`[rec]/[rec+4]` → `0x1C020/0x1C024`; state := `0x4A4B3C01`; BTN →
`0x1C018/1C`; `call dial`) → `dial` (USP + TMRADD(0,`jkt`,500)) → `jkt` @
`0x01EA7820` (dedicated timer-task entry — can never alias a classifier mode;
idle/DONE → stop; decrement; keep → `goto dial`; exhausted → `[0x1C010]=0`).

**Gates (all green 2026-11-25)**: body **272 B** (cave 286 B
`0x01EA7722..0x01EA7840`, 9 B spare), zero relocs; `llvm-objdump` 0 `???`,
order verified; upstream-oracle stream decode (14 B preamble + 272 B = 286 B,
143 words) 0 `???` exact-end; **jl_sim 21/21 PASS** (`work/ch39/jk7_sim.sh` —
16 JK-6 tests updated for the packed state + rec+6 handle capture, PLUS T1t
arm-posts-timer (`r1=0x01EA7820`, `r2=500` at the TMRADD entry), TT1 tick
n=30→2F + USP re-post, TT2 `ST_DONE` → no dial, TT3 idle → no dial, TT4
exhaust n=1 → state := 0, no dial).

**RAM map (JK-7)**: `0x1C010` packed state (0 | `0x4A4Bnn01` ST_DIAL+attempts
| `0x4A4B0002` ST_DONE), `0x1C014` unused, `0x1C018/1C` BTN
`6F:E5:E7:FB:12:4F`, `0x1C020..25` saved Jabra BD_ADDR, `0x1C026..27` saved
Jabra handle, `0x1C028` unused.

**UNTESTED on hardware.** Build record (image, stage, card) → §39.29; field
verdict → §39.30.

## §39.29 JK-7 BUILD RECORD — image, stage, card (2026-11-25, UNTESTED)

**Image** `work/ch39_jk7.bin` — sha256
`099f315076f5723a3a555d4dd15757806084f1e0f57f0d53822797f4f79a65cc`
(≠ JK-6 `a2860e62…`, ≠ JK-5 `614e4e01…`). Built from S1 `work/ch32_bt_e7.bin`
with `--jabra-keep` (patcher = JK-7 final, §39.28). Verified on disk:
plaintext (via `tools/jl_sfcenc.py --key=0xF181`) shows the classifier hook
`81ea4345` @app `0x7EC98` and the full 286 B cave == `JK_CAVE_BYTES`
@app `0xA7722`; **uboot `0x0000–0x4FFF` byte-identical to
`Dumps/dump_pre_ch30.bin`**; sector diff vs S1 = `{0x83000: 4 B, 0xAC000:
262 B}` = **266 B** total, no other sector touched (VM untouched — pairings
survive).

**Stage** `work/ch39_jk7.sh` (9919 B, `bash -n` clean, executable): sha-assert
`099f3150…`, uboot double-assert (vs S1 and vs stock dump), sector-diff assert
(266 B), full-read PRECHECK of the strict region `0x0000–0x0C8FDF` skipping the
two written sectors (passes from the JK-6 state — everything outside them is
S1-identical), `WRITE` confirmation, per-sector erase+write+readback ×2
attempts, full-flash verify, boot check Q1/Q2, ledger row. Bootloader entry:
radio OFF, hold PTT + 3 (alt: 8), plug USB-C side port. Log
`work/logs/ch39_JK7_<ts>.log`.

**Card** `work/ch39_jk7c.sh` (9676 B, `bash -n` clean, executable) —
record-and-continue + stderr `ask()` + prefix-`y` matcher preserved. Steps:
S0 boot; R1a/R1b connect regression; S2 Jabra-first join (button deliberately
powered ON ~5–10 s AFTER the Jabra connects — the exact late-advertising case
that missed on JK-6 §39.26); **S3 ★ retry-dial gate: button lands SOLID within
30 s** (+ S3a seconds-to-land, S3c advertising-at-land); S4 keying probe 1/3 +
S4a mic source; **S5 ★ RX-in-Jabra = the enabler re-run judgement** (never yet
seen pass); S4k keying probe 2/3; S4b/S4b2/S4b3 survival (must stay passing);
S6/S6b keys/freeze; S7/S7b teardown echo (known no-0xF0-repair gap); **S8/S8b
NEW exhaustion+re-arm test** (40 s no-answer window closes; Jabra power-cycle
re-join re-arms and the still-advertising button lands ≤30 s — the
stuck-ST_DIAL fix exercised); S9 soak + S9b cold-boot keying probe 3/3;
S10/S10b/S10c reverse-order guard. GOAL PASS = R1 y,y + S3 y + S4 y +
S4a jabra + S4b y,y,jabra + S5 y + S6 y + S7 n + S9 stable. Verdict →
`work/logs/ch39_jk7_card_<ts>.txt` → §39.30.

**Gates at build time (all green, §39.28)**: hand-asm body 272 B zero relocs;
llvm-objdump 0 `???`; upstream pi32v2-isa oracle stream (14 B preamble + body =
286 B) 0 `???` exact-end; jl_sim **21/21 PASS** (`work/ch39/jk7_sim.sh` —
T1/T1t/T1b–T1e arm+timer+guards, T2/T2b–T2d tail+SPP+enabler args, T3–T9
passthrough/no-re-arm, TT1 tick re-dial, TT2 DONE / TT3 idle no-dial, TT4
exhaust→state 0); `verify_actions.py` + `verify_cli.py` **0 failures**;
import byte-exact `JK_BODY_BYTES` == `work/ch39/jk7_a.bin`;
`JK6_LEGACY_CAVE_BYTES` + `JK5_LEGACY_CAVE_BYTES` registered (—show recognises
flashed JK-5/JK-6 images).

**Status: UNTESTED on hardware.** Radio currently holds JK-6 `a2860e62…`
(healthy). Flash when ready: `sudo bash work/ch39_jk7.sh`, then
`bash work/ch39_jk7c.sh`.

## §39.30 JK-7 FIELD VERDICT: GOAL FAIL + HARD REGRESSION — BT-task FREEZE when the button connects; but the retry DIAL LANDED (2026-11-25, field)

**Run**: radio flashed JK-7 `work/ch39_jk7.bin` `099f3150…` (stage clean); card
NOT run to completion — the radio froze before the gates could be answered.

**User report (verbatim)**: "I flashed sudo bash work/ch39_jk7.sh the Jabra
joins automaticly. Than the radio is still operating ok, but when I turn on the
TID-PTT the radio freeses. One time It did it with the menu on, one time I
tried it was in the main screen and one time with the display off and the green
breath-leds on top stayed on... the operation of the TID-PTT sometimes whent
from red/green to no led and after 10 seconds back to red/green again but also
sometimes it did not connect/stayed red/green all the time. Only connecting the
Jabra works as before, with the echoloop as always. Also turning the TID-PTT on
after 2 minutes (afte the jabra joined) freesed the radio"

**Verdict: GOAL FAIL + hard regression — JK-7 must NOT ship.** New symptom:
BT-task freeze (display dead, breathing LEDs stuck) on 3/3 button power-ons at
any UI state, including 2 min after the Jabra joined. Radio recovers only by
power-cycle. JK-6 never froze.

**★ The breakthrough inside the failure**: the retry WORKED as a mechanism —
the button's LED transitions (red/green → off → back after ~10 s) show queued
pages COMPLETING connects to the button while the Jabra was up: the first
time in the whole JK series the dial landed repeatably. The freeze coincides
with the connect — i.e. with the mode-1 tail executing for the FIRST TIME LIVE
(JK-6's tail never ran against a live two-device state, §39.26).

**Suspect ranking (static, UNCONFIRMED)**:
1. **The case-7 enabler pair** `FUN_01e50398(1)`+`FUN_01e503ca(1)` called from
   our hook NESTED inside the btstack dispatcher (name-result) context. The
   app itself NEVER touches the audio path from a dispatcher callback: its own
   connect-complete audio announce defers via a 100 ms self-re-arming timer
   polling `FUN_01e5feb6()` (audio-busy) before acting (ch. 42 §42.3 —
   `FUN_01e607b2`→`FUN_01e7ed4c`). Calling the enablers (→`FUN_01e001ba`)
   synchronously at connect-complete, with the Jabra SCO live, is exactly the
   pattern the vendor codes around. Everything else in the tail (SPP-open,
   handle/addr restore) ran live on JK-4/JK-5 with NO freeze — the enablers
   are the only tail code seeing first live execution here.
2. **Page-queue flood**: 500 ms ticks post `USP(1,6,BTN)` directly (bypasses
   the dial-wrapper same-address guard); each page to a non-advertising device
   occupies the controller ~10 s (page timeout — matches the button's ~10 s
   LED drop). 60 posts ⇒ the radio serially chews a page backlog for ~10 MIN
   after the 30 s tick window. This explains the 2-minute freeze (a queued
   page completed when the button finally powered on) and means the retry
   period must match the page timeout, not 500 ms.
3. Handle-from-`rec+6` (`0x1C026`) vs JK-5's `_DAT_00010372` snapshot — LOW
   risk (sim-verified mechanics, bindc used `+6` as the controller handle),
   kept but noted.

**JK-8 design (decided 2026-11-25, build next)**: keep the retry (it lands —
that is the one thing every earlier build lacked) but (a) **period 10 000 ms ×
cap 6** (60 s window, ≤6 queued pages — spacing ≈ page timeout kills the
flood); (b) **move the enablers OUT of the tail**: tail = JK-5-proven body
(SPP-open + handle/addr restore) then state BYTE := 3 (ST_BIND); the tick
dispatches on state byte0: 1 = dial-retry, 3 = call MIC(1)+SPK(1) at TOP-LEVEL
timer context (the app's own deferral pattern, minus the audio-busy poll —
budget) then byte := 2 (ST_DONE); 0/2 = stop; exhausted → word := 0 stays
RE-ARMABLE. Byte budget tight (~280/281): ST_DONE/ST_BIND via byte stores.
Information per flash: no-freeze+S5-pass = win; no-freeze+S5-fail = enablers
safe but insufficient (next suspects `DAT_0000c094` mode value + sink name/
profile bytes); freeze = enablers inherently unsafe in-image → in-image audio
bind abandoned for this hook.

**Radio state**: holds JK-7 `099f3150…` — FREEZE image, not a daily driver;
power-cycle to recover. Next flash: JK-8 (this section → build record §39.31,
verdict → §39.32).

## §39.31 JK-8 BUILD RECORD — retry 10 s × 6 + deferred audio bind (2026-11-25, UNTESTED)

**Design deltas vs JK-7 (§39.28/§39.30)** — two changes, both aimed at the §39.30
freeze suspects:

1. **Retry pacing: 10 000 ms × 6 = 60 s window** (was 500 ms × 60 = 30 s). The
   controller page timeout is ~10 s (LED-drop evidence, §39.30); 500 ms re-posts
   queued ~60 pages ≈ a 10-min backlog — the plausible freeze amplifier. 10 s
   spacing lets each page complete or time out before the next; 6 attempts ≈ the
   old coverage window at the page-timeout quantum. Exhaustion still writes word 0
   → state IDLE **re-armable** (a later Jabra re-join re-arms; §39.28 kept).
2. **Audio enablers MOVED OUT of the connect-complete tail.** The JK-7/6 tail ran
   `FUN_01e50398(1)` + `FUN_01e503CA(1)` (mic/speaker enablers) nested inside the
   btstack name-result dispatcher context — suspect #1 for the freeze (the app
   itself defers every audio-path op via timers, ch. 42 §42.3). JK-8 tail instead
   sets **ST_BIND (state byte0 = 3)**; the **top-level TMRADD tick** (`jkt`
   callback, timer context like the app's own deferrals) sees ST_BIND, runs
   MIC(1)+SPK(1), then stamps **ST_DONE (byte0 = 2)** and clears bit0. The tail's
   guard is now double: `bit0 set && byte0 != 3` before engaging (ST_BIND passes
   through the dial path untouched).

**State machine (RAM `0x1C010`)**: `0` idle → `0x4A4B0601` ST_DIAL + attempts
byte1 seed 6 → (button lands, tail runs) → byte0 `3` ST_BIND → (tick runs
enablers) → byte0 `2` ST_DONE with bit0 cleared → `0` reachable again via
teardown `0xF0` re-arm. Exhaustion → word 0.

**Build gates (all green, 2026-11-25)**:

- Hand-asm body `work/ch39/jk8_a.S` → `jk8_a.bin` = **280 B, zero relocs**
  (pi32v2-isa oracle assembler; same proven forms as §39.28 — `rX=imm32` `cX ff`
  + `call rX` `cX 00`; abs-call `80 ff` still rejected). Cave = 14 B preamble +
  280 B = **294 B @`0x01EA7722..0x01EA7848`** (budget end `0x01EA7849`, 1 B slack).
  Landmarks: `jkc` @`0x01EA7730`, dial block @`0x01EA77E2`, `jkt` tick @
  `0x01EA780C`.
- **objdump** (`-mcpu=r3`) + **upstream oracle stream decode**: 0 `???`, exact
  294 B end, re-entry aligned.
- **jl_sim** `work/ch39/jk8_sim.sh`: **23/23 PASS** — incl. T1t tick re-post
  (`r1=0x01EA780C`, `r2=0x2710` = 10 000 ms), TB1/TB2 tick-bind enabler args
  (MIC/SPK called with 1 from the tick), TB3 full bind run → `0x1C010` =
  `0x02064b4a` (ST_DONE byte0 2 + attempts), T4b ST_BIND passthrough on the dial
  path, TT1 attempt decrement 6→5 + re-dial, TT4 exhaustion → word 0.
- **Patcher** `tools/patch_h3plus_firmware_bluetooth.py`: `--jabra-keep` payload
  = byte-exact import of `jk8_a.bin` (labels/CLI text → JK-8); `JK7_LEGACY_CAVE_
  BYTES` (286 B) registered alongside JK-6 (272 B) + JK-5 (252 B) legacy windows
  so `--show` recognizes older images. **Both suites 0 failures**
  (`verify_actions.py`, `verify_cli.py`).
- **Image** `work/ch39_jk8.bin` sha256
  `88c0c0503c56bf6dc0f4975c2e9e69697d543a4842d22637dda0f54b1b61e6f4` = S1
  `work/ch32_bt_e7.bin` + `--jabra-keep`. Plaintext-verified: hook `81ea4345`
  @app `0x7EC98`, cave == `JK_CAVE_BYTES` 294 B @app `0xA7722`; **uboot
  `0x0000–0x4FFF` byte-equal to `Dumps/dump_pre_ch30.bin`**; sector diff vs S1 =
  `{0x83000: 4 B, 0xac000: 272 B}` = **276 B total** (cave spans one sector
  boundary at `0xAC7BE`).
- **Stage** `work/ch39_jk8.sh` (`EXPECT_SHA 88c0c050…` ×2 + `n == 276` asserts,
  `bash -n` clean, executable) + **card** `work/ch39_jk8c.sh` (S3 lands ≤60 s;
  **S3d freeze check** — 30 s hands-off after the connect tone; S5 = THE target,
  wait ~15 s post-tone for the bind tick; S8/S8b exhaustion at 75+ s + re-arm).

**Environment note (2026-11-25)**: two silent file REVERTS this session — the
patcher JK-8 batch rolled back once (caught by the image build emitting JK-7
bytes `099f3150…`; re-applied, persistence re-verified, image rebuilt) and the
stage sha fill once (re-applied). Rule applied: grep-re-verify every file
immediately before relying on it. JK-7 field run #2 also reported: Jabra fine,
no landing, **no freeze** — consistent with the §39.30 model (freeze requires
the tail = button landing).

**Verdict gate → §39.32 (UNTESTED)**: information-per-flash — no-freeze + S5
pass = **WIN**; no-freeze + S5 fail = enablers safe but insufficient (next
suspects: `DAT_0000c094` mode at bind time + sink name/profile bytes
`0x10302..`/`0x10314..0x10337`, §39.23 residual); freeze again = enablers
inherently unsafe in-image → in-image audio bind abandoned for this hook.

**Radio state**: still holds JK-7 `099f3150…` (FREEZE image; power-cycle to
recover). Flash JK-8 with `sudo bash work/ch39_jk8.sh`, run
`bash work/ch39_jk8c.sh`.

## §39.32 JK-8 FIELD VERDICT: ZERO freezes but the 10 s × 6 retry NEVER landed — regression vs the JK-7 flood; static: TMRADD has no max clamp, density (apparently) lands the page (2026-11-26, field)

> NOTE 2026-11-26: this section and §39.33 were first written and grep-verified
> earlier today, then the environment REVERTED `findings/39` to its §39.31 end
> (same revert class seen in the patcher and stage files this session). Both are
> re-applied here together with §39.34; content unchanged except this note.

**Image**: `work/ch39_jk8.bin` `88c0c050…` (§39.31). **Log**:
`work/logs/ch39_jk8_card_20261126_204139.txt`.

**Card answers**: S0 y; R1a y/y; R1b y; S2 y (Jabra-first join, audio routed).
**S3 FAIL — button NEVER landed**: "TID-PTT did not join. I waited 10+ minues
and the led is still blinking red/green". S3d y (no freeze — moot, tail never
ran). S4/S4k n/a (button not connected). S4a: radio PTT → headset mic, then
echo loop radio mic → headset earphones. S5: "rx is on jabra headset (keep in
mind TID-PTT not connected still)" = native Jabra bind only. S4b y/y/jabra
(radio PTT ×3, Jabra healthy). S6 y, S6b n — **ZERO freezes**. S7 n (no echo,
Jabra off, button never up), S7b speaker. S8: no land after exhaustion; S8b n
(re-arm never lands). S9 Jabra healthy 10-min soak, TID-PTT never joined; S9b
"only Jabra functional". S10 y reverse-order button-first fine; S10b Jabra
joined second OK via auto-join. S10c user verbatim: "powering off the jabra RX
on radio speaker and a echoloop started TID-PTT mic => radio speaker. After TX
(both radio PTT as TID-PTT trigger as TX) the audio mic source is Radio mic.
After TX the echoloop is silent. On RX the echoloop starts again." (= the known
no-teardown-repair gap, matches §30.14.22/§30.14.25: teardown restores
mic/speaker enables but not the RX-source.)

**FAILED GATES**: S3, S4, S5, S4k, S8b, S9 ⇒ **GOAL FAIL**.

**Verdict**: the deferred-bind design produced ZERO freezes across the whole
card (good), but the 10 s × 6 retry NEVER landed the dial — a REGRESSION vs
JK-7 which landed 3/3 (§39.30). The deferred-bind tail itself remains UNTESTED
(it only runs once the button connects).

**Static round (this session)**: `diff work/ch39/jk7_a.S work/ch39/jk8_a.S` —
arm path BYTE-IDENTICAL except seed `0x4A4B3C01`→`0x4A4B0601` (60→6), interval
`r2=500`→`10000`, + the tail/tick changes. TMRADD thunk `0x01E249CE` clamps
only `r2 <= 3 → 3`; **no max clamp**; app call sites post up to 80 000 ms
(@`0x01E85174`; 38 sites, range 10..0x13880) ⇒ "timer never fires at 10 s"
hypothesis REFUTED. Conclusion AT THE TIME: dense 500 ms re-posts are what make
the page LAND (queued/overlapping pages = continuous coverage of the button's
transient advertising window); sparse 10 s posts never catch it. → JK-9 (§39.33)
= restore the flood, keep the deferred bind. (The JK-9 field run §39.34 then
FALSIFIES the density model — see there.)

## §39.33 JK-9 BUILD RECORD — 2-constant revert: JK-7 flood restored (500 ms × 60), deferred bind kept (2026-11-26, UNTESTED)

**Design** (per §39.32): revert ONLY the two retry constants to the JK-7 values
while KEEPING the JK-8 deferred-bind tail (ST_BIND `byte0=3` → top-level tick
runs MIC `0x01E50398(1)` + SPK `0x01E503CA(1)` → ST_DONE `byte0=2`) and the
exhausted→word-0 re-armable close. Separates the variables: landing = flood
(proven in JK-7), freeze = deferred enablers (prime suspect).

**Asm**: `work/ch39/jk9_a.S` = `jk8_a.S` with seed `0x4A4B0601`→`0x4A4B3C01`
(line 80) and `r2 = 10000`→`500` (line 97). Built with the oracle package's own
as/ld (`python3 -m pi32v2isa as/ld -Ttext=0x01EA7730` + `llvm-objcopy -O binary
--only-section=.text`): **280 B, zero relocs**; symbols jkc `0x01EA7730`, dial
`0x01EA77E2`, jkt `0x01EA780C`. `cmp -l jk8_a.bin jk9_a.bin` = **exactly 3
bytes** (156: `06`→`3C`; 209/210: `1027`→`F401` LE). objdump `-mcpu=r3` and
upstream oracle stream: **0 `???`**, exact end `0x01EA7848` (cave 294 B).

**Sim**: `work/ch39/jk9_sim.sh` (clone of jk8_sim.sh, constant expectations
updated: `013c4b4a` seed word, `r2=0x1F4`, TT1 60→59) — **23/23 PASS**
(T1/T1t/T1b-e/T2/T2b/TB1-3/T3/T4/T4b/T5-T9/TT1-4).

**Patcher**: `JK_BODY_BYTES` replaced byte-exact; new `JK8_LEGACY_CAVE_BYTES`
(294 B) registered in `_jk_reg` — SAME LENGTH as the JK-9 cave, so legacy
recognition matches by CONTENT. Labels/CLI → JK-9. Suites
`verify_actions.py` + `verify_cli.py`: **0/0**. (Incident: two literal
replacements dropped the closing `)` of `bytes.fromhex(...)` → SyntaxError,
each caught by immediate module-import check and fixed; lesson recorded.)

**Image**: `work/ch39_jk9.bin` sha256
`a04d0d819485c1aad9878523ae5f96ad09aa2fe9aab65cc63583967d9208ea96` = S1
`work/ch32_bt_e7.bin` + `--jabra-keep`. Verified on the decrypted image: hook
`81ea4345` @app `0x7EC98`; cave == `JK_CAVE_BYTES` (294 B) @app `0xA7722`;
uboot `0x0000–0x4FFF` == `Dumps/dump_pre_ch30.bin`; sector diff vs S1 =
{`0x83000`: 4 B, `0xac000`: 272 B} = 276 B.

**Stage + card**: `work/ch39_jk9.sh` (EXPECT_SHA ×2 `a04d0d81…`, `n == 276`,
fresh accurate JK-9 header) + `work/ch39_jk9c.sh` (S3 lands ≤30 s; **S3d freeze
check = THE decisive probe** — JK-7 froze 3/3 at landing WITH inline enablers,
JK-9 lands (if it does) with DEFERRED enablers; S5 = RX-in-Jabra target, bind
tick runs within ~1 s of landing; S8/S8b exhaustion + re-arm at 40+ s).

**Information-per-flash**: no-freeze + S5 pass = WIN. No-freeze + S5 fail =
enablers safe-but-insufficient → next suspects `DAT_0000c094` mode at bind time
+ sink name/profile bytes `0x10302..`/`0x10314..0x10337` (§39.23 residual).
Freeze again = the flood backlog itself was the JK-7 cause → abandon in-image
audio bind at this hook. **UNTESTED — verdict → §39.34.**

## §39.34 JK-9 FIELD VERDICT: identical to JK-8 — flood did NOT land either; DENSITY HYPOTHESIS FALSIFIED; per-boot arm-gate flakiness is the new prime model (2026-11-26, field)

**Image**: `work/ch39_jk9.bin` `a04d0d81…` (§39.33). **Log**:
`work/logs/ch39_jk9_card_20261126_224458.txt`. User summary verbatim:
"identical to previous".

**Card answers**: S0 y; R1a y; R1b y; S2 y (Jabra-first join + audio routed =
classifier mode-3 fired natively). **S3 n — button NEVER landed** (S3a "never",
S3c unsure); S3d y (no freeze). S4 y but contaminated ("TID-PTT not connected!
so Radio PTT button used mic is Jabra"); S5 "Rx Headphone" = RX in the Jabra =
NATIVE bind, button never up; S4k "TID-PTT not connected"; S4b y/y/jabra (radio
PTT ×3, Jabra healthy); S6 y, S6b n **ZERO freezes**; S7 n/S7b speaker; S8
"TID-PTT not connected after attempt"; S8b "nope did not work"; S9 "jabra still
connected" (button never); S9b "same as before"; S10 ok (button-first); S10b
stable; S10c "mic: tid-ptt, rx: silent" — NO echo loop this time (unlike JK-8
S10c; teardown state differs run-to-run).

**FAILED GATES**: S3, S5, S4k, S8b, S9, S10 ⇒ **GOAL FAIL — signature identical
to JK-8** (§39.32).

### §39.34.1 Density falsified

JK-9's dial+arm+retry machinery is **functionally identical to JK-7** (the
3-byte diff vs JK-8 = seed 6→60 + interval 10000→500 ⇒ vs JK-7 the constants
are EQUAL; verified by `cmp` + full source diff). Same flood, opposite outcome
(JK-7 landed 3/3 once, JK-9 never). **Landing ≠ density.** §39.32's conclusion
is dead.

### §39.34.2 Re-reading "JK-7 landed 3/3"

The §39.30 verbatim user quote: "the TID-PTT sometimes went from red/green to
no led and after 10 seconds back to red/green again but also sometimes it did
not connect/stayed red/green all the time" = **page TIMEOUTS** (LED churn =
pages REACHED the button — arm fired — but the ACL never completed), NOT
landings. Plus the recorded **JK-7 field run #2** (same binary): NO landing, NO
freeze. Same-binary inconsistency ⇒ **environment/state variance per boot**,
not code.

### §39.34.3 Arm-gate byte-identity + the two-way ambiguity

Re-read of `work/ch39/jk9_a.S` lines 28-67 confirms the arm gate exactly:
`arm: if (r1 != 0) goto ret` (state word `[0x1C010]` must be **0**) +
exactly-one-inused check `b[0x1A5CA] ^ b[0x1A5CA+28]` bit `0x20` + reverse guard
vs BTN addr. The new tail guards sit AFTER `if (r0==3) goto arm` ⇒ arm path
unaffected. So JK-9's silence means either:
- **(a) arm never fired** — RAM scratch `0x1C010` is OURS, not zeroed by app
  startup; stale non-zero garbage (or a sticky `ST_DONE`/`ST_DIAL` from a
  previous boot — ch. 37 used `0x1C000`/`0x1C008` as a sticky sentinel, region
  persistence across soft reboots unknown) would silently block arm for a whole
  boot. Prime suspect.
- **(b) arm fired but pages never completed** — button-side/controller wall
  (JK-7's LED churn shows pages CAN reach the button).

Historical anchor: **JK-4/JK-5 landed repeatedly** with the same
state-word==0 gate (§39.22 keying worked; §39.24 S4b survival with the button
up) ⇒ state==0 at boot IS achievable; per-boot flakiness remains the prime
model.

### §39.34.4 Freeze model update

JK-7 run-1 froze WITH flood + inline enablers; JK-9 ran the same flood with
DEFERRED enablers and never froze — but the tail never ran and arm firing is
UNCONFIRMED (no LED churn seen). The flood alone is exonerated only if arm
fired in JK-9, which is unproven; the enabler-context suspect (app defers all
audio-path ops via timers, ch. 42 §42.3) stands.

### §39.34.5 Decision — zero-flash discriminator BEFORE any JK-10

Diagnostic card `work/ch39_jk9d.sh` (NO flashing; radio stays on JK-9):
- **D1** — cold-boot radio with the BUTTON ON FIRST (blinking), then power the
  Jabra; when it joins, does the button land within ~2 s (pages land instantly
  if the button is already scanning)? **repeat ×3 cold boots** (tests the
  per-boot RAM-garbage theory directly).
- **D2** — Jabra-first window with the button ON: watch the button LED for ANY
  flicker/off during the 30 s flood = pages going out (arm fired).
- **D3** — with the Jabra up, menu Paired→TID-PTT→Connect: does the button
  connect at all (Jabra eviction expected = stock 0x4A)? Proves the button
  accepts radio pages in the multipoint ACL state.

Interpretation matrix: D1 lands sometimes → RAM-garbage arm gate → **JK-10 =
self-healing arm gate** (arm when `(r1 & 3) == 0` instead of `r1 == 0` — 2-3
byte change, magic overwrite). D1 never + D3 connects → dial path dead deeper.
D2 churn without landing → page-completion wall (button/controller).

**Radio state**: holds JK-9 `a04d0d81…` (connects fine, zero freezes, dial
never lands — not a daily driver). Run `bash work/ch39_jk9d.sh` — verdict →
§39.35.

## §39.35 JK-9d D-CARD VERDICT — the arm NEVER fires on auto-join: unified "incoming joins never classify" model (2026-11-27)

Zero-flash diagnostic `work/ch39_jk9d.sh` RUN 2026-11-27, log
`work/logs/ch39_jk9d_20261127_081250.txt`, radio on JK-9 `a04d0d81…`.

**Answers**: **D1** (button ON first, cold-boot ×3, Jabra auto-joins):
**n / n / n** — button never landed, Jabra stayed connected every round.
**D2** (Jabra-first, button ON, 40 s LED stare): **n** — LED steady red/green,
ZERO churn = not one page ever reached the button. **D3** (Jabra up → menu
Paired→TID-PTT→Connect): **y**, **D3b** keying **y** — the button answers
radio pages and keys perfectly on the stock path (Jabra evicted, expected).

**★ UNIFIED MODEL — this resolves the entire JK-7↔JK-8/9 contradiction**:
our hook sits on the **classifier routing-byte store** `0x01E7EC98`, and the
classifier is reached ONLY via a remote-NAME result — a fact already established
in §30.14.18-19: **"incoming join never classifies (H-name)"**. A bonded device
paging IN (the Jabra's power-on auto-join = every real Jabra-first scenario)
never triggers name resolution ⇒ the classifier store never runs ⇒ **our arm
never fires ⇒ no dial, no page, steady LED**. Re-reading the ledger through this
lens, every data point fits:

- **JK-8 + JK-9 cards**: Jabra joined by INCOMING auto-join → hook silent → arm
  never fired → "never lands", LED steady (§39.32 S3 description matches D1/D2
  exactly). **The §39.32 DENSITY conclusion is VOID** — it compared a flood run
  against a sparse run in which the dial never even fired; and the §39.34
  per-boot-variance model is **SUPERSEDED**: the variance is FLOW, not boot state.
- **JK-7 run-1 churn** (§39.30): that session included radio-DIALED Jabra
  connects (menu-Connect / pairing flows during the card) → name resolved →
  hook fired → the flood paged out → LED churn (pages REACHED the button, ACL
  never completed under the flood). **JK-7 run-2**: auto-join only → nothing.
  Same binary, different flows.
- **JK-3/4/5 successes** (§39.20-§39.24 — dial fired, button landed, keying
  worked): all in pairing/Connect-driven sessions where the radio dialed and
  the name resolved. Consistent.
- **D3 y**: the button is dialable and keys fine when the radio pages it out
  (stock path evicted the Jabra first, so no second-ACL question here).

**Remaining sub-question** (what the arm does when it DOES fire under the flood
— land vs JK-7-style churn): decided by a new zero-flash discriminator **D4**
(`work/ch39_jk9d2.sh`): force a RADIO-DIALED, name-resolved Jabra connect
(fresh pairing flow) while the button is advertising, and watch the button LED:

- **D4 LANDS** → flood is fine; JK-10 = **pure trigger move**: fire the arm on
  INCOMING connect-complete at the tbh site `0x01E61270` (joining BD_ADDR
  `[sp+20]` compared against BTN `0x1C018` — addr != BTN → arm; addr == BTN →
  tail), name-resolution-independent. Cave budget note: 294/295 B used — the
  second hook entry shares the cave via a rewritten body (design pass).
- **D4 churns but never lands** → same trigger move **plus drop the flood** —
  one-shot dial (the JK-4/JK-5 proven form, §39.22/§39.24).
- **D4 steady both rounds** → arm gate dead even on outgoing → the state-word
  self-heal (`(r1&3)==0` + boot-zero scratch) is ALSO needed.

Bonus capture in D4: if the button lands, the card immediately probes TX mic
source + RX destination = the first live test of the JK-8/9 DEFERRED BIND
(ST_BIND tick) which has still never executed on hardware.

**Radio state**: holds JK-9 `a04d0d81…`. Run `bash work/ch39_jk9d2.sh` —
verdict → §39.36.

## §39.36 D4 FIELD VERDICT — arm FIRES on radio-dialed connects; flood churns but NEVER lands ⇒ JK-10 = trigger-move + one-shot dial (2026-11-27)

Log: `work/logs/ch39_jk9d2_20261127_092011.txt` (zero-flash card `work/ch39_jk9d2.sh`, radio on
JK-9 `a04d0d81…`). P0 y; P1 pairing-delete y + power-cycle done.

**Answers**
- **D4-1 = steady** (Jabra connected y, freeze n) — but the round was **contaminated**, user
  verbatim: "one note even after deleting and rebooting the radio the jabra autojoined directly.
  Once I put it in pairing mode the radio shouted bluetooth disconnected". The connect seen was
  the **incoming auto-join path** (never classifies, §39.35) ⇒ arm never fired ⇒ steady LED.
  Fully consistent with the model; not evidence against the arm.
- **D4-2 = churn** (Jabra connected y, freeze n) — clean round: radio-dialed fresh pairing →
  classifier mode-3 → **arm FIRED** (first positive field evidence that the arm fires at all) →
  500 ms flood paged out → button LED churn in ~10 s bursts = **pages REACHED the button** →
  ACL **never completed** under the flood.

**Verdict (card matrix, "churn but never lands" branch)**
1. The §39.35 model stands: the classifier hook works exactly when the connect is
   radio-originated (name-resolved); the real Jabra-first flow (incoming bonded auto-join)
   never classifies ⇒ JK-8/JK-9 never armed. Density was never the variable (§39.32 void,
   §39.34 superseded — now also by direct evidence).
2. The 500 ms flood **churns but does not land** — confirms the corrected JK-7 reading
   (§39.34.2: LED churn = page timeouts, not landings). The **one-shot** dial is the
   field-PROVEN landing form (JK-4 §39.22 keying worked; JK-5 §39.24 S4b with the button up).
3. Deferred bind (ST_BIND tick) remains **UNTESTED** — no landing, bonus mic/RX asks not reached.

**JK-10 DECISION — TRIGGER MOVE + ONE-SHOT dial**
- New arm site: **tbh `0x01E61270`** (connect-complete, bt-task loop `FUN_01e60e44` case 0xB
  region — hook mechanics + joining addr `[sp+20]` both proven by the R3–R8 series at this
  exact site). Gate: state word `0x1C010 == 0` **&&** joiner `[sp+20]` != BTN `0x1C018`
  (button-first reverse guard) **&&** exactly-one conn record inuse → capture joiner
  addr+handle → `0x1C020..26`, seed ST_DIAL, **ONE** `USP(1,6,BTN)` @`0x01E1792E`.
- Classifier hook `0x01E7EC98` **stays** for the mode-1 tail (SPP open `0x01E1782C(0x1C018,0,0x1101)`
  + handle/addr restore + `ST_BIND` byte0=3) — unchanged JK-8/9 design.
- `jkt` tick **simplified**: ST_BIND → MIC `0x01E50398(1)` + SPK `0x01E503CA(1)` → ST_DONE
  byte0=2. Retry countdown + re-post machinery **dropped** (flood dead per this verdict) —
  frees cave budget for the second hook entry (cave 294/295 B used; restructure required).
- State-word self-heal **NOT** taken (D4-2 proves the word reads 0 in the field); keep `r1==0`.
- Expected full flow: Jabra auto-joins (incoming, tbh fires, joiner=Jabra, arm) → one-shot
  page to BTN → button lands (JK-4/5-proven) → name resolves → classifier mode-1 → tail:
  SPP session + record restore + ST_BIND → tick binds audio → **deferred bind gets its first
  live test**.

**Radio state**: holds JK-9 `a04d0d81…`. Next: JK-10 design pass (dual-entry cave within
`0x01EA7722..0x01EA7848`) → build → §39.37.

## §39.37 JK-10 BUILD RECORD — dual-entry cave: tbh one-shot ARM hook + classifier tail hook (2026-11-27, UNTESTED)

Per the §39.36 decision. Hand-assembled (`work/ch39/jk10_a.S`, oracle assembler), body **272 B**
@`0x01EA7730`; cave = 14 B preamble + body = **286 B** @`0x01EA7722..0x01EA7840` (9 B slack).
Symbols: `jkc` @`0x01EA7730` (classifier tail entry), `jkt` @`0x01EA7794` (timer cb),
`jkb` @`0x01EA77C0` (tbh arm entry).

**Two hooks**: classifier store `0x01E7EC98` `52ee541d`→`81ea4345` (unchanged since JK-3) and
NEW tbh connect-complete `0x01E61270` `50ee640d`→`82eaa632` = `call 0x01EA77C0` (hook mechanics +
`r6=0xB390` + resume `0x01E61274` proven by R3–R8 at this exact site).

**entry_b (`jkb`, arm)**: state `0x1C010==0` gate (one-shot per boot) → exactly-one-conn-record
(`b[0x1A5CA]^b[0x1A5E6]` bit `0x20`) → sole-record reverse guard (addr lo/hi vs BTN
`0xFBE7E56F`/`0x4F12` — button-first flows never arm) → capture sole record addr+handle →
`0x1C020..27`, write BTN const → `0x1C018..1D`, state := `0x4A4B0001` ST_DIAL → ONE-SHOT
`USP(1,6,0x1C018)` @`0x01E1792E` → return routing byte UNCHANGED (`r6=0x0000B390;
r0=b[r6+212]`, no cross-call risk). **entry_a (`jkc`, tail)**: store-first, `mode!=1 → ret`
(mode-3 now pure passthrough — arm MOVED OUT), ST_DIAL guards, SPP open
`0x01E1782C(0x1C018,0,0x1101)` + handle/addr restore (`0x10372`/`0x102F1..6`) + ST_BIND byte0=3 +
post `TMRADD(0, jkt, 500)` (timer now serves ONLY the deferred bind). **`jkt`**: ST_BIND →
MIC `0x01E50398(1)` + SPK `0x01E503CA(1)` → ST_DONE `0x4A4B0002` terminal; no countdown, no
re-post. Retry/flood machinery DELETED (§39.36: flood churns, never lands).

**★ PREAMBLE SEMANTICS (new finding, cost a full sim cycle)**: the 14 B classifier preamble
`79040516101680ea020050165904` decodes to `[--sp]={rets,r9-r4}; r5=r0; r0=r1; call body; r0=r5;
{pc,r9-r4}=[sp++]` — at the classifier site the MODE IS IN **r1** (r0 = other value, restored
after), and the preamble provides NOTHING else. The first jk10_a.S draft started `jkc` directly
at the gates (no prologue) — silently broken on hardware (r4 garbage); objdump review passed it,
**jl_sim caught it** (A-cases failed, B/C passed). Fix: body must carry its own self-contained
prologue `[--sp]={rets,r4}; r4=0x1C010; r1=[r4+0]; r2=0xB464; b[r2+0]=r0` (+18 B). Assembler
gotchas recorded: `if ((r1&3)!=3)` unsupported → split into two bit tests; `llvm-objdump` needs
`--mcpu=r3` (double dash); oracle disasm takes space-separated hex + `--base`.

**Gates**: body 272 B zero relocs; objdump + oracle stream 0 `???`, exact end `0x01EA783E`
`{pc,r4}=[sp++]`; **jl_sim 24/24** (`work/ch39/jk10_sim.sh`: arm slot0/slot1 + full-run r0=3
routing-reload proof + state/flag/reverse-guard passthroughs + tail restores + tick bind);
patcher `--jabra-keep` = JK-10 FINAL (JK-9 294 B legacy cave content-registered, `jktbh` site +
mutual exclusion wired), suites `verify_actions`/`verify_cli` **0/0**.

**Image**: `work/ch39_jk10.bin` sha256 `68393b8cf6e5d866a8f152629390cd90ccbc5f5b3f3a85b032ab33dab6ef912c`
= S1 + `--jabra-keep`; plaintext-verified hook1 `81ea4345` @app `0x7EC98`, hook2 `82eaa632` @app
`0x61270`, cave == `JK_CAVE_BYTES` 286 B @app `0xA7722`, uboot `0x0000-0x4FFF` ==
`Dumps/dump_pre_ch30.bin`; sector diff vs S1 = {`0x66000`: 4 B, `0x83000`: 4 B, `0xac000`: 264 B}
= **272 B**. Stage `work/ch39_jk10.sh` (EXPECT_SHA ×2, `n == 272`, sectors
`066000/083000/0AC000`) + card `work/ch39_jk10c.sh` (S3 = AUTO-JOIN trigger-move test — button
must land within seconds of the Jabra connect tone; S3d freeze check kept; S5 = deferred-bind
FIRST live test ~1 s post-landing; S8 exhaustion dropped; S10 reverse guard kept).

**Environment incident #4**: the prologue fix + rebuild were reverted once mid-session (nm showed
the 254 B no-prologue layout again); re-applied, rebuilt, all gates re-run on the 272 B build.
Rule stands: grep-re-verify every artifact immediately before use.

**Verdict gate → §39.38** (information-per-flash): S3 lands = trigger-move proven (first ever on
the auto-join flow); S5 RX-in-Jabra = deferred bind WIN; no-freeze + S5-fail = enablers safe but
insufficient → next suspects `DAT_0000c094` mode at bind time + sink name/profile bytes
`0x10302../0x10314..0x10337` (§39.23 residual); freeze = abandon in-image audio bind at this hook.
Known gap unchanged: no teardown repair (S10c echo-latch risk). **UNTESTED.**

**Rebuild note (2026-11-27, environment revert #5)**: the first-built image (`884f777c…`, recorded
292 B diff) and the first card were LOST from `work/` mid-session; the stage sim also reverted to
the stale PRE-concatenated variant (11/13). All re-verified from the surviving byte-exact chain
(`jk10_a.bin` 272 B with prologue + BTN constants + `0x4A4B0001` present; patcher body == bin;
sim fixed → **24/24** again) and REBUILT: image `68393b8c…` (272 B diff: {`0x66000`:4,
`0x83000`:4, `0xAC000`:264} — cave-vs-zero base changed-byte count; hooks + cave + uboot all
re-verified green on the rebuild), stage re-pinned (`EXPECT_SHA=68393b8c…`, `n == 272`), card
rewritten. The §39.37 record above now describes the ON-DISK artifacts.

**Radio state**: holds JK-9 `a04d0d81…`. Flash JK-10 with `sudo bash work/ch39_jk10.sh`, run
`bash work/ch39_jk10c.sh`.

## §39.38 JK-10 FIELD VERDICT — 2026-11-27: GOAL FAIL (S3 n — one-shot dial never landed); tbh hook + deferred-bind design SAFE; reverse guard CONFIRMED

Log: `work/logs/ch39_jk10_card_20261127_201510.txt`. Radio flashed JK-10 `68393b8c…` (stage
VERIFY OK + boot OK).

**Answers**: S0 y. R1a y ("default TX and RX ops as before, same echo loop, no news"). R1b y
(menu Connect no freeze). S2 y (Jabra auto-join, audio routed to it). **S3 n — the button never
connected on its own after the Jabra tone; NO LED churn reported at all** (S3a n/a, S3c unsure).
S3d y (no freeze). S4 n (button never connected — no keying possible). S4a: radio-own-PTT mic =
Jabra (native HFP). S5 y (RX IN THE JABRA — but with the button never landed this is the NATIVE
Jabra-first bind; the deferred bind `jkt` was never reached). S4b y/y/jabra (stock TX, Jabra
survives). S6 y, S6b n (zero freezes all card). S7 n echo, RX → speaker. S9 "same as before,
TID-PTT will not auto connect" (expected — the button is a pure peripheral, only the radio dials
it). S10 y / S10b **stable** / S10c TX mic TID-PTT + RX silent, after Jabra-off TX/RX = radio.
**FAILED GATES: S3, S4, S4k, S9 → GOAL FAIL.**

**Information per flash**:
1. **The trigger move did not land the dial.** Decisive signature difference vs D4-2: there, the
   arm FIRED on the radio-dialed flow and the flood churned the button LED in ~10 s bursts (pages
   reached the button). Here on the AUTO-JOIN flow: **zero churn** — either (a) the arm gates
   failed at tbh time (`state==0` garbage? the joiner's conn-record inused bit not yet set when
   `jkb` runs → exactly-one fails at 0 records? reverse-guard misread?), or (b) the arm fired and
   the SINGLE page never started/was dropped with the live Jabra ACL (one shot, no retry to catch
   the button's window — R4's USP replay from this same context at least produced an audible SCO
   disturbance; nothing was reported here).
2. **tbh hook `0x01E61270` + one-shot USP + deferred bind = ZERO freezes and ZERO regressions** —
   R1 both paths clean, S4b survival clean, menu Connect fine, and **S10b stable proves the
   button-first reverse guard works** (no arm, no re-dial loop, no freeze). The hook machinery
   itself is validated; only the LAND failed.
3. **The deferred bind (`jkt` MIC+SPK at top-level tick) remains UNTESTED in the field** — it
   requires the button to land first. Still the only untested link in the chain.
4. Native Jabra-first bind re-confirmed (S2/S5 = stock path, patch innocent).

**Next — static pass BEFORE any JK-11 build** (two questions, both answerable from `work/app_dec.bin`
/ the disassembly tree, no hardware):
- **Q1 (did the arm fire?)**: verify the conn-record inused flag timing — is bit `0x20` of
  `0x1A5CA`/`0x1A5E6` already set for an INCOMING joiner when the bt-task tbh at `0x01E61270`
  runs, or only later? (R5 armed on BOTH-records-inuse at this same site and R6 static cleared the
  slot reads — but R5's joiner was the SECOND device; here it must be the FIRST. If the first
  connection's record is marked inuse only AFTER the tbh fires, the exactly-one gate reads 0 and
  the arm silently never happens = the whole §39.38 outcome.)
- **Q2 (JK-11 candidate)**: dial via the **dispatcher re-dial mailbox** `0x1A5F1` instead of the
  direct USP call — R5 PROVED the epilogue `0x01E2232E` → cmd 1 `0x01E21E46` dial FIRES and LANDS
  the ACL (that is how R5's re-dial brought the Jabra back). JK-11 = at tbh arm, write the **BTN**
  address into the mailbox (byte-wise, ODD cell) and let the dispatcher's own epilogue dial the
  button — the landing form proven end-to-end on this exact flow. Static prerequisite: does the
  epilogue fold the mailbox on the NEXT dispatcher event, or only after a disconnect event (R5
  paired it with an HCI-Disconnect)? If only after a disconnect, the design needs an event hook
  elsewhere or a benign trigger.

**Radio state**: holds JK-10 `68393b8c…` (connects fine, zero freezes, dial never lands on
auto-join — not a daily driver while the arm is suspect). Next: Q1/Q2 static pass → §39.39.

## §39.39 STATIC PASS — dial drop-point ROOT-CAUSED: the `is_1t2` cmd-1 bail (2026-11-27, static, no flash)

Answers the §39.38 "Next" questions with disassembly (`tools/pi32dis.py work/app_dec.bin
--upstream=…`, scratch `work/ch39/dispatch_21b80.txt`) + the ch. 37 field record.

**Q1 — inused-flag timing at tbh: SET BEFORE the tbh fires.** Proven by field history, not
inference: R5's gate `byte==1 && BOTH conn records inused` evaluated at the SAME tbh site
`0x01E61270` on the JOINER's connect-complete PASSED (R6a heard the redial delay = gate passed),
and the joiner's own record was one of the two. The stack creates the `conn_info` in its HCI
connect-complete handler before posting the app event. ⇒ JK-10's exactly-one XOR arm gate
passes on the auto-join flow ⇒ suspect (a) *arm-gate-fail* is UNLIKELY; the failure is in the
dial post.

**Q2 / drop-point — the USP relay `is_1t2` bail @`0x01E17A2A` silently drops cmd 1 whenever a
link is up.** Full cmd-1 path decoded: relay `0x01E1792E` case 1 → `0x01E17A26 call
is_1t2_connection (0x01E1787C)` → `0x01E17A2A if (r0 != 0) goto 0x01E17BC4` (**the bail**, 4 B
`80 f8 cb 00`) → pass: `0x01E17A2E` case-1 handler (needs `r6==6` ✓ our `USP(1,6,addr)` form) →
copy addr → `0x1A5FD` dial cell → post → ring `0x1A688` → dispatcher `0x01E22890` tbh table
`0x01E228DC` cmd 1 → executor `0x01E2291E` = **UNCONDITIONAL** `call 0x01E07350` (the real
page launcher) — no gates downstream. `is_1t2_connection()` = `(h[0x1A682] & 7) ==
((b[0xBF39] >> 4) & 3)` — §37.16 (authoritative, oracle-decoded) states it is **TRUE in our
conn-num=2 build with a link up** ⇒ every cmd-1 post bails silently. Field proof: **v3b** (no
NOP) never re-dialed; **v4** NOP'd this exact bail → the dial FIRED (§37.16) — and the GLOBAL
NOP caused the series' first CRASH (§37.17 reboot on Jabra auto-join) ⇒ a global NOP is
forbidden; the bypass must be conditional. Counter-proof: R5's mailbox redial LANDED because it
dialed AFTER the kick = zero links ⇒ bail passes naturally. JK-10's one-shot `USP(1,6,BTN)`
posted with the Jabra ACL up ⇒ dropped ⇒ **zero page churn on the card = exactly this** (§39.38
signature).

Supporting map (dispatcher `0x01E21B80` tbh table `0x01E21B98`): event 0 `0x01E21BC4` =
reconnect maintenance (is_1t2 gate, same-addr guard `0x01E16824`, find-conn `0x01E2181C`,
MAILBOX WRITE `0x01E21C3E` 6 B → `0x1A5F1`, starter `call 0x01E2193A`, fail → `0x01E21988`);
event 66 (0x42) `0x01E21D62` = dials the mailbox DIRECTLY `USP(1,6,0x1A5F1|0x1A65A)` (select by
bit `0x20` of `b[r12+0x10]`); case 74 `0x01E21DAE` = pairing-kick disconnect-ALL loop; epilogue
`0x01E222F2` counter `b[0x1A596]`++ cap 9, mailbox OR-fold `0x01E2232E` → dial `0x01E21E46`
reached by fall-through from disconnect-ish cases only. Dispatcher "case 1" `0x01E21E58` is an
EVENT case (drops when find-conn returns 0 — inused-only scan + current-device shortcut), NOT
the USP cmd-1 executor.

**JK-11 = JK-10 + CONDITIONAL BAIL-BYPASS STUB.** The 4 B bail replaced by
`goto32 0x01EA959C` (`c4 ea b7 8d`); stub (28 B, source `work/ch39/jk11_stub.S`, window
`0x01EA959C` len 53 — cross-version ALLZERO v44/v45/v50 + zero inbound pointers; flash
`0xAE59C` → sector `0xAE000`): `if (r0 == 0) goto pass` / `r1 = [0x1C010]` (state) /
`if (r1 != 0x4A4B0001) goto drop` / `pass: goto 0x01E17A2E` / `drop: goto 0x01E17BC4`. r0
(is_1t2 result) preserved; only r1/r2 clobbered (dead after the stock `call is_1t2`). Stock
behavior is byte-equivalent whenever state ≠ ST_DIAL — i.e. always except during our one-shot
dial window ⇒ the v4 global-NOP crash class is structurally excluded. Verified: patcher
`encode_goto32`/`decode_goto32` round-trips; staged image decodes EXACTLY as designed through
the upstream-authority disassembler; **jl_sim stub suite `work/ch39/jk11_stub_sim.sh` 6/6**
(pass r0=0; bypass ST_DIAL; drop idle/ST_DONE/ST_BIND/garbage-state).

Toolchain notes recorded: oracle assembler rejects absolute-target `goto 0xXXXXXXXX` and has no
`.word`; `.byte` padding works — the two terminal `goto32`s are reserved slots patched afterwards
(branch displacements stay valid). `pi32dis` needs a FULL image (staged app_dec copy), not a raw
chunk. `freespace.py --other v44=… --other v45=…` cross-version mode + inbound-pointer scan
mandatory (candidates `0x01ea1694`/`0x01ea183c`/`0x01ea1e98`/`0x01ea2082`/`0x01eaa44a` all
REJECTED).

**Verdict gate → §39.41** (after the §39.40 build): S3 churn+land ≤10 s = bail root-cause
CONFIRMED + first-ever auto-join landing; classifier tail + `jkt` deferred bind then get their
FIRST live test (S5). NEW regression gate S3e: any reboot on auto-join = stub regression (v4
class) — STOP. If land succeeds but S5 fails, the audio-bind suspects per §39.38 remain
(`DAT_0000c094` mode at bind time, sink bytes `0x10302../0x10314..0x10337`).

**Radio state**: holds JK-10 `68393b8c…`. Next: JK-11 build (patcher `jkbail`+`jkstub` sites,
image, stage, card) → §39.40.

## §39.40 JK-11 BUILD RECORD — JK-10 + conditional bail-bypass stub (2026-11-27, UNTESTED)

Per the §39.39 root cause. **JK-11 = JK-10 + the bail bypass ONLY** — arm (`jkb` tbh one-shot
dial), tail (`jkc` classifier mode-1 SPP+restore+ST_BIND) and deferred bind (`jkt` MIC+SPK) are
byte-identical to the JK-10 machinery that ran the whole §39.38 card with ZERO freezes and ZERO
regressions.

**New geometry**: two code windows. (1) the existing cave `0x01EA7722..0x01EA7840` (286 B,
`work/ch39/jk10_a.S` body 272 B, `jkc`/`jkt`/`jkb` unchanged); (2) NEW stub window
`0x01EA959C` (28 B, `work/ch39/jk11_stub.S` + patcher-patched goto32 slots; cross-version ALLZERO
v44/v45/v50 + 0 inbound pointers; flash `0xAE59C`, sector `0xAE000`). Three hooks: classifier
`0x01E7EC98` `52ee541d`→`81ea4345`; tbh connect-complete `0x01E61270` `50ee640d`→`82eaa632`;
**NEW bail `0x01E17A2A` `80f8cb00`→`c4eab78d`** = `goto32 0x01EA959C`.

**Stub semantics** (oracle + `pi32dis` authoritative decode, 0 `???`): `if (r0==0) goto pass`
(is_1t2 false → stock post anyway) / `r1=[0x1C010]` / `if (r1 != 0x4A4B0001) goto drop` /
`pass: goto 0x01E17A2E` (stock case-1 post path) / `drop: goto 0x01E17BC4` (stock drop). r0
preserved; only r1/r2 clobbered (dead after the stock `call is_1t2`). ⇒ the bypass is live ONLY
during our one-shot ST_DIAL window; every other cmd-1 post behaves stock byte-for-byte — the
ch. 37 v4 global-NOP crash class (§37.17) is structurally excluded.

**Patcher**: `--jabra-keep` now = five sites `jkhook+jkcave+jktbh+jkbail+jkstub`; constants
`JK_BAIL_VA/JK_BAIL_STOCK/JK_STUB_VA/JK_STUB_BYTES/JK_BAIL_HOOK` (+ asserts incl. hook ==
`c4eab78d`); `jkbail` recognizes the R4/v4 `inchfpbail` NOP `00000000` at the same VA (mutually
exclusive) and vice versa. ★ Lesson: every new site dict MUST carry `ctx_va/ctx_base/ctx_variant`
or the `find_app_start` candidate scan raises `KeyError`. Suites `verify_actions`+`verify_cli`
**0/0**.

**Gates**: stub sim `work/ch39/jk11_stub_sim.sh` **6/6** (pass r0=0; bypass ST_DIAL; drop
idle/ST_DONE/ST_BIND/garbage); JK-10 body sim re-run 24/24 (unchanged bytes).

**Image**: `work/ch39_jk11.bin` sha256
`cb9ae1d176eb3315c36ccef1836b99abf4a94314dd29e4c357adfce7a02fd9fc` = S1 `work/ch32_bt_e7.bin` +
`--jabra-keep`; plaintext-verified hook1 `81ea4345` @app `0x7EC98`, hook2 `82eaa632` @app
`0x61270`, bail hook `c4eab78d` @app `0x17A2A` (S1 stock there = `80f8cb00` confirmed), stub 28 B
@app `0xA959C`, cave == `JK_CAVE_BYTES` 286 B @app `0xA7722`, uboot `0x0000-0x4FFF` ==
`Dumps/dump_pre_ch30.bin`; sector diff vs S1 = {`0x01C000`:4, `0x066000`:4, `0x083000`:4,
`0x0AC000`:264, `0x0AE000`:25} = **301 B**. Stage `work/ch39_jk11.sh` (EXPECT_SHA ×2, 5 sectors,
`n == 301`) + card `work/ch39_jk11c.sh` (S3 = churn + land ≤10 s NOW EXPECTED = root-cause test;
**NEW S3e = reboot watch within 60 s of the connect tone = stub regression gate, STOP**; S3d
freeze kept; S5 = deferred-bind FIRST live test; S10 guard kept; S8 stays dropped).

**Environment incident #6**: the first JK-11 image/stage/card/§39.40 draft were lost to a revert
BEFORE this record was written; rebuilt from the byte-exact chain (stub file content-asserted,
patcher survived with `JK_BAIL_*` constants, suites re-green, image re-verified end-to-end). The
recomputed sector diff `301 B` supersedes the lost first build's numbers; sha `cb9ae1d1…` is
authoritative.

**Verdict gate → §39.41**: S3 churn+land = §39.39 root cause CONFIRMED + first-ever auto-join
landing; S5 RX-in-Jabra = deferred-bind WIN (goal); land+S5-fail → suspects `DAT_0000c094` mode
at bind time + sink bytes `0x10302../0x10314..0x10337`; S3e reboot = bail stub regression (v4
class) — STOP; no-churn-again (S3 n, zero LED churn) = arm suspect re-opens (state gate or
exactly-one XOR at tbh timing — instrument via a future LED/behaviour probe). Known gap
unchanged: no teardown repair (S7 echo-latch). **UNTESTED.**

**Radio state**: holds JK-10 `68393b8c…`. Flash JK-11 with `sudo bash work/ch39_jk11.sh`, run
`bash work/ch39_jk11c.sh`.

## §39.41 JK-11 FIELD VERDICT — GOAL FAIL, root-cause test INCONCLUSIVE; bail stub SAFETY PASS (2026-11-28)

Card `work/ch39_jk11c.sh` run on JK-11 `cb9ae1d1…` (flashed clean, VERIFY OK). Log:
`work/logs/ch39_jk11_card_20261127_234912.txt`. All statements below are hardware-confirmed from
the card answers unless marked *inferred*.

**Answers**: S0 y. R1a y (Jabra auto-join, audio in headset); R1b y (menu Paired→Jabra→Connect,
no freeze) — regression gate PASS. S2 y. **S3 n — the button did NOT connect on its own within
~10 s of the Jabra auto-join tone, despite the bail bypass; S3a/S3c blank ⇒ NO LED-churn
observation recorded.** S3d y (no freeze). **S3e "radio was stable" — NO reboot ⇒ the bail-stub
regression gate PASSES: the v4 global-NOP crash class (§37.17) did NOT recur** — the conditional
stub is safe on hardware. S4 "TID-PTT not connected so no TX; when using radio TX others hear mic
of jabra" (button absent ⇒ keying untestable; radio-PTT TX = Jabra mic = stock Jabra-first bind
alive). S4a "jabra on radio ptt button". S5 "jabra" — card yes/no matcher false-flagged NOTED;
substance = RX in the Jabra, but with the button absent this is stock Jabra-only routing ⇒ the
deferred bind was **never exercised — INCONCLUSIVE** (not a fail). S4k "-" (absent). S4b y/y/jabra
(Jabra survived 3 consecutive TX). S6 y, S6b n. S7 "no loopback radio stable" (no echo latch —
*inferred*: because the bind never engaged); S7b RX→speaker after Jabra off (stock). S9 y (10-min
soak stable). **S9b y** — "Second cold boot: auto-dial + KEYING + Jabra survives 3 TX + RX in
Jabra?" answered `y`: ⚠ AMBIGUOUS and potentially decisive — if the button truly connected BY
ITSELF on boot 2, the §39.39 bail root cause is CONFIRMED (the bypass lands the page) and boot 1
was a one-shot window miss; a loose compound yes cannot be distinguished from the log alone.
S10 y (button-first via menu Connect OK); S10b stable (reverse guard held — no freeze, no dial);
S10c "while jabra connected TX: tid-ptt mic, RX: silence; Jabra off: TX radio mic, RX speaker +
without PTT pressed echo-loop TID-PTT mic→radio speaker" = the classic R-series goal-miss
signature in the reverse order + the known no-teardown-repair echo gap re-confirmed.

**Verdict**: **GOAL FAIL #11 — INCONCLUSIVE on the §39.39 root-cause test.** What IS established
hardware-confirmed: (1) the bail-bypass stub is SAFE — zero freezes, zero reboots, every stock
path intact (R1/S2/S4b/S6/S7/S9 all clean, reverse guard S10b stable); (2) the radio on JK-11 is
a healthy Jabra-first daily driver (native bind intact — RX/TX in the Jabra, no echo this run);
(3) the deferred bind (`jkt`) and classifier tail (`jkc`) remain UNEXERCISED live (they only run
after a landing). Open question: did `jkb` arm + post the dial at all on boot 1 (churn?) — the
card recorded no LED observation, and S9b=y hints the dial MAY have landed on boot 2.

**Next gate → §39.42 — NO-FLASH clarification run** (mini-card `work/ch39_jk11d.sh`, observation
only): D1 boot 1 — watch the button LED for 15 s after the Jabra connect tone: churn bursts /
solid-on / dead (churn = arm fired + bypass passed the page; dead = arm suspect re-opens per
§39.38); D2 was the button powered + advertising BEFORE the Jabra tone (one-shot per boot — a
missed window explains S3 n with a fired arm); D3 boot 2 (repeat of S9b): did the button connect
BY ITSELF (LED solid + 'bluetooth connected' tone)? D4 if yes: keying via the BUTTON + RX in the
Jabra with both up = GOAL. Discrimination: churn+land on some boot ⇒ §39.39 CONFIRMED, proceed to
the deferred-bind judgement (S5); churn-no-land ⇒ page timing/button-side; dead-no-churn ⇒ arm
gate investigation at tbh (state/exactly-one XOR/BTN guard).

**Radio state**: HOLDS JK-11 `cb9ae1d1…` — stable Jabra-first daily driver; the two-device bind
never engaged (dial unconfirmed). Run `bash work/ch39_jk11d.sh` (no flash) → §39.42.

## §39.42 JK-11d CLARIFICATION RUN — bail root cause CONFIRMED + first-ever landing + freeze wall (2026-11-28, hardware)

Log `work/logs/ch39_jk11d_card_20261128_134901.txt` (no flash; radio on JK-11 `cb9ae1d1…`).
Answers (substance; the card's literal matcher false-flagged the free-text D2 as DEAD — read the
log text):

- **D1 CONTROL** (button OFF at the Jabra tone, switched ON after): **"churn"** — the page goes
  OUT at the connect-complete and reaches the button (LED bursts). Arm + bail bypass FIRING.
- **D2 MAIN** (button advertising FIRST, radio powered after; repeated several times): *"most of
  the times it's churn. 1 attempt it went connected at exactly the same moment the Jabra connected
  — radio announced 'bluetooth connected', Jabra announced 'Mobile connected', the TID-PTT
  red/green LED went off (= connected) — but the radio FROZE and REBOOTED automatically."*
- D4 repeats: same pattern (churn; boot-4 churn, no land). **D5: y once** — the instability is
  exactly the landing boot (freeze + auto-reboot at the connect instant). All non-landing boots:
  stable.

**Established (hardware-confirmed):**

1. **§39.39 ROOT CAUSE CONFIRMED.** The `is_1t2` bail @`0x01E17A2A` was exactly the drop point:
   with the conditional stub, the radio PAGES THE BUTTON at the Jabra auto-join connect-complete —
   visible LED churn on essentially every armed boot (JK-8/9/10 era: ZERO churn). The dial now
   leaves the relay.
2. **FIRST-EVER AUTO-JOIN LANDING.** One attempt reached the two-device state spontaneously:
   button connected by itself (LED off, 'bluetooth connected' tone) alongside the Jabra.
3. **NEW WALL = freeze + watchdog reboot AT the landing instant.** This is the FIRST live
   execution of the classifier mode-1 tail `jkc` @`0x01EA7730` (SPP open `0x01E1782C(0x1C018,0,
   0x1101)` + app-record handle/addr restore + ST_BIND + TMRADD tick) and possibly `jkt` deferred
   bind (MIC `0x01E50398(1)` + SPK `0x01E503CA(1)`) — §39.41 proved these never ran live before;
   the first run crashed the radio. The bail stub itself stays innocent (non-landing boots stable;
   the stub only redirects 4 B).
4. **Secondary: churn-without-land on MOST attempts** — page on air, button responds (LED bursts),
   ACL does not complete; one-shot per boot = no retry. Land-rate work is deliberately deferred
   until the freeze is root-caused (safety first; flood retry stays a dead lever §39.38).
5. §39.41 S9b ambiguity now resolves consistently: that boot-2 "y" was very likely the same
   landing+freeze class.

**Next = static pass of the landing path (§39.43)**: re-read `work/ch39/jk10_a.S` `jkc`/`jkt`
bodies against the exact landing sequence — (i) Jabra connect-complete → `jkb` arms ST_DIAL +
posts dial; (ii) BTN page lands → BTN connect-complete → tbh fires AGAIN (`jkb` re-arm guard must
skip); (iii) BTN name-result → `jkc` tail in CLASSIFIER context. Crash candidates: tail work
executed in classifier context vs the proven timer-deferred form; restore writes
(`0x10372`/`0x102F1..6`) racing the simultaneous Jabra connect-complete; `jkt` MIC/SPK enablers
without a live SCO; SPP open vs session `0x1A740` state. JK-12 = tail hardening (likely: defer
ALL tail side-effects to the top-level tick like `jkt`, keep the classifier hook read-only).

**Radio state**: HOLDS JK-11 `cb9ae1d1…` — stable Jabra-first daily driver EXCEPT the rare
landing boot auto-reboots at the connect instant. Next: §39.43 static pass → JK-12 design.

## §39.43 STATIC PASS — landing-boot freeze dissected from the body source; JK-12 = TAIL-FREE DIAG (2026-11-28, static, no flash)

Full re-read of the live cave source `work/ch39/jk10_a.S` (272 B body; jkc @`0x01EA7730`,
jkt @`0x01EA7794`, jkb @`0x01EA77C0`) against the §39.42 landing sequence.

**Landing-boot walk** (hardware sequence from §39.42 vs code):
(i) Jabra connect-complete → tbh `0x01E61270` → `jkb`: state==0 ✓, exactly-one-record XOR ✓,
    reverse guard (sole record ≠ BTN) ✓ → capture Jabra addr+handle → `0x1C020..27`, BTN addr →
    `0x1C018`, state:=ST_DIAL, `USP(1,6,BTN)` → bail stub bypasses (state==ST_DIAL) → page.
    **Runs every armed boot with zero instability (D1/D2/D4 churn boots) ⇒ jkb + stub + dial are
    field-SAFE.**
(ii) BTN page lands → BTN connect-complete → tbh fires AGAIN → `jkb` state!=0 → `goto ret_b` ✓
    (the one-shot guard doubles as the re-arm guard — correct).
(iii) BTN name-result → classifier hook → `jkc` tail: store-first `b[0xB464]=1`, gates pass
    (state==ST_DIAL) → **SPP open `0x01E1782C(0x1C018,0,0x1101)` → restore
    `h[0x10372]=h[0x1C026]` + `[0x102F1]=[0x1C020]` + `h[0x102F5]=h[0x1C024]` → ST_BIND →
    TMRADD(0, jkt, 500)** — FIRST live execution (§39.41 established the tail never ran before).
(iv) 500 ms later `jkt`: MIC `0x01E50398(1)` + SPK `0x01E503CA(1)` → ST_DONE.
The freeze+watchdog reboot happens in (iii)/(iv).

**Field-precedent triage of the (iii)/(iv) elements**:
- SPP open from classifier context: **field-proven SAFE** — JK-4 ran exactly
  `0x01E1782C(0x1C018,0,0x1101)` at a mode-1 name-result and keying worked with good audio
  (§39.22). Lowest suspect.
- Restore writes (handle + 6 B addr): JK-5-era ran handle+addr restore live without a crash
  (its failure mode was Jabra eviction/state, §39.23/24, not a reboot). BUT now they race the
  `0x3e` sink `FUN_01e5af40` which rewrites the WHOLE app record `0x102F0` at the BTN
  connect-complete — and on the landing boot the Jabra connect-complete + BTN connect-complete
  hit at the SAME instant (user: 'exactly the same moment'). Three non-atomic writes from the
  btstack task vs the app task's sink = torn-state window. Mid suspect.
- TMRADD post from classifier context + `jkt` callback contract (`{pc,r4}=[sp++]` return form vs
  vendor timer expectation) and MIC/SPK enablers called with **no live SCO/audio path**: NEVER
  live-tested end-to-end (in the JK-8/9 deferred-bind era the tail never ran, so `jkt` always
  exited at its state gates). Highest suspects.

**JK-12 = TAIL-FREE DIAGNOSTIC (localize before fixing)**: `jkc` reduced to store-first
passthrough (`b[0xB464]=r0` then return — byte-equivalent to stock classifier behavior), `jkt`
reduced to immediate return; `jkb` arm+dial + bail stub + hooks **byte-identical to JK-11**.
Card = repeated cold boots (button advertising FIRST) until a landing occurs, then 60 s stability
+ Jabra-audio watch. Discrimination:
- landing **STABLE** ⇒ the crash is OUR (iii)/(iv) side-effects ⇒ JK-13 re-enables stepwise,
  design direction = defer ALL side-effects to the top-level tick (classifier hook only records
  'mode-1 seen while ST_DIAL'; the tick does SPP open + restore + enablers in app-loop context).
- landing **STILL FREEZES** ⇒ the stock simultaneous dual-connect path itself is the wall (tail
  hardening moot) — though §30.14.17 (E7-ref stable press-free two-device state) argues against.
Known side effect of the DIAG build: with no SPP open the button keys NOTHING (expected, not a
failure) and state never leaves ST_DIAL — the bail bypass stays armed per one-shot window as on
JK-11 (state==ST_DIAL is what jkb sets; the stub keys on it; unchanged).

**Radio state**: HOLDS JK-11 `cb9ae1d1…`. Next: JK-12 DIAG build (§39.44) — card decides whose
crash it is.

## §39.44 JK-12 BUILD RECORD — TAIL-FREE DIAG (2026-11-28, UNTESTED)

Per the §39.43 decision. **JK-12 = JK-11 with the classifier tail side-effects DISABLED** — a
pure localization step for the §39.42 freeze-at-landing.

**Body geometry** (cave layout unchanged, 14 B preamble @`0x01EA7722` + 272 B body @`0x01EA7730`,
window `0x01EA7722..0x01EA7849`): `jkc12` = 12 B store-first passthrough
(`7404 c2ff 64b4 0000 a840 5404` = push frame; `b[0xB464] = r0`; pop-ret — NO gates, NO SPP open,
NO app-record restore, NO ST_BIND, NO TMRADD; sources `work/ch39/jk12_c.S`), zeros `body[12:100]`,
`jkt12` = 4 B dead stub (`7404 5404`, `work/ch39/jk12_t.S`; never posted since jkc12 posts
nothing), zeros `body[104:144]`, `jkb` = **JK-11 bytes VERBATIM** `body[144:272]` (arm + one-shot
dial + reverse guard — field-validated §39.42: churns on every armed boot). Bail stub + three
hooks byte-identical to JK-11.

**Patcher**: `JK_BODY_BYTES` literal replaced (count-asserted python); asserts kept `124f` +
`2e79e101` (jkb content), dropped the three dead JK-11 ones (`2c78e101` SPP / `ce49e201` TMRADD /
`9477ea01` jkt-VA), added jkc12/jkt12 content + zero-run + not-in-prefix asserts (marker
`JK-12 (findings/39 SS39.43)`). Suites `verify_actions` + `verify_cli` **0/0**.

**Sim**: `work/ch39/jk12_sim.sh` **14/14** — T1/T2/T2b jkc12 store-only (`0xB464` written = mode;
state `0x1C010` UNCHANGED = no ST_BIND ever, incl. mode==1 at ST_DIAL); T3 jkt12 dead-stub clean
return; B1..B6b jkb cases cloned VERBATIM from `jk10_sim.sh` (arm gates, capture, dial post
`USP(1,6,0x1C018)`, no-re-arm at ST_DIAL/ST_BIND/ST_DONE, reverse guard) — all pass on the new
body.

**Image**: `work/ch39_jk12.bin` sha256
`2a6443decc296b5e424ecab322710cb19f873afce5eac2a7356b4c5fd2b5523f` = S1 `work/ch32_bt_e7.bin` +
`--jabra-keep`; plaintext-verified hook1 `81ea4345` @app `0x7EC98`, hook2 `82eaa632` @app
`0x61270`, bail hook `c4eab78d` @app `0x17A2A`, stub 28 B @app `0xA959C`, cave == `JK_CAVE_BYTES`
@app `0xA7722`, uboot `0x0000-0x4FFF` == `Dumps/dump_pre_ch30.bin`; sector diff vs S1 =
{`0x01C000`:4, `0x066000`:4, `0x083000`:4, `0x0AC000`:147, `0x0AE000`:25} = **184 B** (vs JK-11's
301 — the zeroed tail now matches the erased base). Stage `work/ch39_jk12.sh` (EXPECT_SHA ×2, 5
sectors, `n == 184`) + card `work/ch39_jk12c.sh`.

**Card** (`work/ch39_jk12c.sh`, no flash): E1 cold boot button-advertising-first → solid/churn/
dead; **E2 ★ DECISIVE — responsive 60 s after a landing** (y ⇒ OUR tail/jkt caused the JK-11
freeze ⇒ JK-13 defer-to-tick; n ⇒ stock simultaneous dual-connect path itself = deep wall); E2a
reboot watch; E3 Jabra audio; E4 informational (button keys NOTHING = EXPECTED, no SPP open —
never a failure on this build); E5 repeat boots until a landing (land-rate data for the retry
question); E6 freeze/reboot on NON-landing boots = unexpected STOP.

**Decision rule → §39.45**: landing + STABLE = tail guilty → JK-13 re-enables stepwise with ALL
side-effects deferred to the top-level tick (classifier hook only records "mode-1 name-result seen
while ST_DIAL"; tick does SPP open + restore + enablers in app-loop context). Landing + FREEZE
tail-free = the stock simultaneous dual-connect itself is the wall (E7-ref §30.14.17 stable
two-device state argues against — if hit, re-examine the simultaneity: our dial landing WHILE the
Jabra connect-complete flow is still mid-flight). No landing after many boots = arm suspect
re-opens (unexpected: jkb unchanged from the churn-validated JK-11). **UNTESTED.**

**Radio state**: HOLDS JK-11 `cb9ae1d1…` (stable Jabra-first daily driver). Flash JK-12 with
`sudo bash work/ch39_jk12.sh`, run `bash work/ch39_jk12c.sh`.

## §39.45 JK-12 DIAG CARD — 0/5 landings: land RATE is the wall; attribution confound; JK-13 bounded-retry decision (2026-11-29)

Card `work/ch39_jk12c.sh` run on JK-12 (log `work/logs/ch39_jk12c_card_20261129_003236.txt`).
**Answers (hardware-confirmed)**: E0 y. E1 boot 1: **churn** (page reaches the button, no ACL).
E5 boots 2-5: **churn, churn, churn, churn**. Totals **LANDED=0 STABLE=0** over five cold boots
(button ON advertising before every power-on). E6 **n** — zero freeze/reboot on any boot.

**What this settles and what it does not:**
1. **E2's decisive branch (landing+STABLE vs landing+FREEZE tail-free) stays UNRESOLVED** — no
   landing occurred to judge. The tail-free build is confirmed harmless (churn without consequence,
   zero freezes), but the crash-attribution question needs a *landing*.
2. **Land RATE is now the hard wall.** One-shot page at the Jabra connect-complete lands ~1 in
   5-6 boots (JK-11 era) and 0 in 5 here. Even a perfect freeze-fix is unusable at this rate —
   the ACL page simply rarely completes while the radio is busy with the fresh Jabra link
   (HFP/SCO setup contends the controller; page timeout ~10 s, one shot, no retry).
3. **Landing-attribution confound (inferred)**: the ONE JK-11 D2 landing happened *"at exactly the
   same moment the Jabra connected"* — a page we fire AT the Jabra connect-complete cannot land
   instantly (pages take seconds). Alternative reading: the radio's STOCK boot-reconnect dialed
   the button (the button was the VM last-device after the jk11c card ended with the button
   connected) and THAT landed = stock dial + incoming Jabra simultaneously — then the freeze =
   the stock simultaneous dual-connect path, not our tail. Some observed churn may likewise be
   stock reconnect pages. UNRESOLVED either way; but it weakens the with-tail attribution
   (4/4 with-tail landings froze — JK-7 3/3 + JK-11 1/1 — yet **zero tail-free landings have
   ever been observed**, so the tail is not yet proven guilty OR innocent).

**JK-13 DECISION — TAIL-FREE + BOUNDED RETRY + LANDING DETECTION** (one variable at a time;
still no dangerous tail calls):
- New RAM static `0x1C028` = retry counter (byte); new state value `0x1C010 = 0x4A4B0004`
  ST_LANDED.
- `jkb` (tbh arm): gates unchanged (state!=0 return / exactly-one-record XOR / BTN reverse guard
  / capture / ST_DIAL / `USP(1,6,0x1C018)` first dial — bail stub passes it) + NEW: post
  `TMRADD(0, jkt, 1000)` after the dial to schedule retries.
- `jkt` (timer cb): state==ST_DIAL → counter++ ; counter<6 → re-post `USP(1,6,0x1C018)` +
  re-arm `TMRADD(0, jkt, 1000)`; counter==6 → state:=ST_DONE (give up AND release the bail
  bypass = stock protection restored). Any other state → silent return (no reschedule).
- `jkc` (classifier): store-first `b[0xB464]=r0` + NEW landing detector: state==ST_DIAL →
  state:=ST_LANDED (pure RAM write — a name-result only exists after the ACL completed; caveat
  *inferred*: a Jabra name-resolve during ST_DIAL could false-flip — acceptable for a DIAG).
  Still NO SPP open / restore / enablers — tail stays disabled.
- Bail stub unchanged: bypass live only while ST_DIAL ⇒ every retry passes; stock returns at
  landing/give-up.
- **Retry discipline vs the dead flood lever**: JK-7's 500 ms flood is DEAD as an
  incumbent-killing design (§39.30/§39.38). JK-13 revives retry ONLY as a bounded landing-rate
  tool on a tail-free build: 6 shots, 1000 ms interval, capped, stopped by landing detection and
  by give-up. Register: the DEAD entry stays; this is a different, documented use.
- Geometry: jkb grows (TMRADD post ~20 B) ⇒ new body layout inside the SAME cave window:
  `jkc @0x01EA7730`, `jkt @0x01EA7758`, `jkb @0x01EA77A0` (ends ≤ `0x01EA7840`). Patchers:
  `JK_TBH_CAVE_VA` moves `0x01EA77C0`→`0x01EA77A0` and the tbh hook recomputes; same sectors.

**Verdict gate → §39.46**: within ~8 s of the Jabra tone expect repeated churn (retry visible)
then LAND or give-up silence. ★ DECISIVE = responsive 60 s after a landing: y ⇒ tail guilty
(JK-14 = re-enable the tail DEFERRED to the tick after ST_LANDED: SPP open + restore + MIC/SPK);
n ⇒ stock simultaneous dual-connect wall even tail-free. If ~10 boots land NOTHING despite 6-shot
retry ⇒ our page fundamentally cannot complete with the Jabra up ⇒ dial-while-connected route
dead. **UNTESTED.**

**Radio state**: HOLDS JK-12 `2a6443de…` (stable daily driver; churns harmlessly, never lands).
Next: build JK-13 (§39.46) — tail-free + bounded retry + landing detection.

## §39.46 JK-13 BUILD RECORD — bounded retry + landing detection (2026-11-29, UNTESTED)

Per the §39.45 decision. **JK-13 = JK-12 + BOUNDED RETRY + ST_LANDED detector**; the tail
(SPP open / app-record restore / MIC+SPK enablers) **stays disabled** — one variable at a time.

**Body geometry** (`work/ch39/jk13_a.S`, hand-assembled with proven forms only; 280 B body @
`0x01EA7730`, + 14 B preamble = 294 B cave `0x01EA7722..0x01EA7848`, window end `0x01EA7849`
respected): `jkc` @`0x01EA7730` (38 B) = store-first `b[0xB464]=r0` + landing detector
(state==ST_DIAL → `0x4A4B0004` ST_LANDED — pure RAM write; caveat: a Jabra name-resolve during
ST_DIAL could false-flip, accepted for a DIAG); `jkt` @`0x01EA7756` (88 B) = timer cb:
ST_DIAL → counter `0x1C028`++ → `<6` re-post `USP(1,6,0x1C018)` + re-arm `TMRADD(0,jkt,1000)`;
`==6` → ST_DONE (give up **and release the bail bypass** = stock protection restored); any other
state silent return; `jkb` @`0x01EA77B0` (156 B) = JK-10/11/12 gates verbatim + counter zero at
arm + first dial + **NEW** `TMRADD(0, jkt, 1000)` schedule. **Retry discipline**: 6 shots over
~6 s, capped, landing-stopped — the bounded landing-rate tool of §39.45, NOT the dead JK-7 flood
(the DEAD register entry stands; documented distinct use).

**Patcher**: `JK_BODY_BYTES` literal replaced (280 B, 4×140-hex lines); `JK_TBH_CAVE_VA`
`0x01EA77C0`→`0x01EA77B0`; **tbh hook recomputed `82eaa632`→`82ea9e32`** (encode_call +
roundtrip assert; no hardcoded old value anywhere — all states use the constant); JK-13 assert
block (marker `JK-13 (findings/39 SS39.45)`): body head `7404c2ff64b40000a840`, `04004b4a`
(ST_LANDED imm) in `body[:38]`, `body[38:40]`/`body[128:130]` = `7404` entry sanity, exactly 2×
`ce49e201` (TMRADD VA — jkt+jkb), 2× `2e79e101` (USP VA — jkt+jkb), 2× `5677ea01` (jkt VA imm),
`2c78e101` (SPP VA) absent. Suites `verify_actions` + `verify_cli` **0/0**.

**Verification**: oracle disasm of the full 280 B body — every branch resolves (next-PC
relative), label `jkt` imm `5677ea01`, `r2=1000` = `42 e0 e8 03`, ret_b = `c6ff 90b3 0000` +
`50ee 640d` (stock routing-byte reload) + `5404`; `llvm-objdump --mcpu=r3` 0 `???`.
**jl_sim `work/ch39/jk13_sim.sh` 20/20**: T1-T3b jkc store+flip cases (ST_DIAL→ST_LANDED, idle/
ST_DONE/ST_LANDED no-flip); T4-T7 jkt (counter++ + re-dial stop-va USP `r0=1 r1=6 r2=0x1C018`;
counter 4→5 re-arm stop-va TMRADD `r1=0x01EA7756 r2=0x3e8`; counter 5→6 → ST_DONE no dial;
ST_LANDED/idle silent) — uses `--patch 0x01E1792E:8000`/`0x01E249CE:8000` rts stubs to run past
callees; B1-B6b jkb arm/capture/gates at the NEW VA + B1t TMRADD post + B1f full-run `r0=3`.

**Image**: `work/ch39_jk13.bin` sha256
`d2b20cc636ef08d5541aba58babd625c6655d5379abbb69a5c1bd965bd1c9c46` = S1 `work/ch32_bt_e7.bin` +
`--jabra-keep`; 5 sites jkhook/jkcave/jktbh/jkbail/jkstub; decrypt-verified hook1 `81ea4345`
@app `0x7EC98`, hook2 `82ea9e32` @app `0x61270`, bail `c4eab78d` @app `0x17A2A`, stub 28 B @app
`0xA959C`, cave == `JK_CAVE_BYTES` @app `0xA7722`, uboot `0x0000-0x4FFF` == stock; sector diff
vs S1 = {`0x01C000`:4, `0x066000`:4, `0x083000`:4, `0x0AC000`:271, `0x0AE000`:25} = **308 B**.
Stage `work/ch39_jk13.sh` (EXPECT_SHA ×2, `n == 308`) + card `work/ch39_jk13c.sh`.

**Card** (`work/ch39_jk13c.sh`, no flash): E1 cold boot button-advertising-first — expect
**repeated churn bursts (~6 over ~6 s)** then LAND or give-up silence (land/bursts/dead + burst
count); **E2 ★ DECISIVE — responsive 60 s after a landing** (y ⇒ OUR tail/jkt caused the JK-11
freeze ⇒ JK-14 re-enables the tail DEFERRED to the tick; n ⇒ stock simultaneous dual-connect
wall); E2a reboot watch; E3 Jabra audio (record-only); E4 informational keying (expected n — no
SPP open, NEVER a failure); E5 repeat boots to 10 (land-rate WITH retry — 10 boots zero landings
= our page fundamentally cannot complete with the Jabra up ⇒ dial-while-connected route dead);
E6 freeze on non-landing boots = STOP. **UNTESTED.**

**Radio state**: HOLDS JK-12 `2a6443de…` (stable daily driver). Flash JK-13 with
`sudo bash work/ch39_jk13.sh`, run `bash work/ch39_jk13c.sh`.

## §39.47 JK-13 CARD — 0/10 landings: dial-while-connected route DEAD; static recon finds the SDK boot-reconnect knob (2026-11-29)

Card `work/ch39_jk13c.sh` run on JK-13 (log `work/logs/ch39_jk13c_card_20261129_105049.txt`).
**Answers (hardware-confirmed)**: E0 y. E1: churned, no land. E5 boots 2-10: button stayed
**red/green blinking (advertising) the whole time — never landed** (the card's literal matcher
logged these as "dead"; substance = page never completes, button never connects). Totals
**LANDED=0 STABLE=0 over TEN cold boots with the 6-shot/6 s retry armed** (button ON advertising
before every power-on). E6 **n** — zero freeze/reboot: the retry machinery is harmless.

**The §39.46 pre-registered gate is HIT: dial-while-connected route DEAD.** Evidence chain:
0/10 with bounded retry + ~1/6 one-shot (JK-11 era) and that single landing is now attributed to
the STOCK boot-reconnect (§39.45 confound), not our cave. User field repro (hardware, on the
JK-13 image): at boot with the button as the VM last-device the radio's **stock** reconnect dials
the button and it **lands reliably**; once the Jabra is up the button is never dialed at all
(stock = single VM last-device target). So the SAME page command lands with no link up and never
lands while the Jabra link is up.

**Why E6 landed but JK never does (inferred, unresolved)**: E6's second join was also an outgoing
radio dial over the same USP cmd-1 relay — but UI-driven through the FULL app connect flow
(state prep, its own pacing), and seconds-to-minutes later, not AT the Jabra connect-complete
during HFP SLC/SCO setup. Candidates: (i) the prebuilt controller drops outgoing pages while a
link is up unless the stock flow's state is set; (ii) the button's page-scan latency exceeds our
6 s window (stock boot reconnect may be far more patient); (iii) both.

**STATIC RECON (2026-11-29) — the SDK has a purpose-built knob we never touched**:
`fw-AC630N_BT_SDK/include_lib/btstack/avctp_user.h:411`
`extern void __set_auto_conn_device_num(u8 num);` — comment translates: *"this interface sets the
number of devices the power-on reconnect searches IN SEQUENCE"*; the SDK demo apps ship
`__set_auto_conn_device_num(2)` (`apps/hid/app_mouse.c:389`, `app_keyboard.c:262`,
`app_keyfob.c:467`, `spp_and_le/app_spp_and_le.c:70`) alongside
`__set_user_ctrl_conn_num(TCFG_BD_NUM)`. Our boot init runs the constant-folded config setters at
`0x01E60EB0..0x01E60ECE` (family `0x01E182B0`/`2E2`/`310`/`340`… all RMW the `_stack_config` byte
at RAM `0xBF39` = blob `0x01EC2064`+21, stock `0x11`). `__set_super_timeout_value(u16 ms)`
(reconnect timeout) exists too. **Exact bit layout of `0xBF39` (auto_conn vs conn_num nibbles)
NOT yet pinned** — the `--conn-num=2` patch edits the folded OR immediate `0x24→0x25` @file
`0x182DD` (VA `0x01E182DC` `r1 |= 0x24`), so the value bits ride that immediate; a JK-15 static
pass must resolve which bits `__set_auto_conn_device_num` owns before touching anything.

**OPTIONS (user decision — ESP32-combo and USB_KEY routes permanently off-table per directive)**:
- **(a) JK-14 PATIENCE TEST (recommended first, cheapest)**: same cave, widen retry to ~12 shots
  over ~60 s with the FIRST shot delayed ~5 s after the Jabra connect-complete (let HFP setup
  settle). Lands ⇒ latency/storm hypothesis true ⇒ proceed to tail re-enable (deferred bind on
  ST_LANDED tick). Still 0/10 ⇒ outgoing pages fundamentally cannot complete while connected ⇒
  route dead-dead, (b) is the only radio-side idea left.
- **(b) JK-15 BOOT-WINDOW STOCK TWO-DIAL**: bump `auto_conn_device_num` so the STOCK power-on
  reconnect sequentially dials BOTH stored devices (no link up for dial #1; dial #2 rides the
  stock machinery that E6 proved can land an outgoing second join). Bind rides the native
  connect-complete flow. Needs: bit-layout static pass + VM pair-order control (which device is
  dialed first). This is the mirror of §37.19's door — the radio dials the button itself, at the
  moment dialing works.
- **(c) STOP at S1/JK-13 daily driver**: Jabra-first audio works natively; the button works only
  when the Jabra is absent.

**Radio state**: HOLDS JK-13 `d2b20cc6…` (stable daily driver; retries fire harmlessly, never
land, zero freezes). Next: user picks (a)/(b)/(c) → §39.48.
## §39.48 JK-15 design: BOOT-DIAL REDIRECT (option (b), 2026-11-29, static)

User picked **(b)** from §39.47: exploit the asymmetry that the **stock boot
reconnect dial lands reliably** (user hardware repro: radio powers on, dials the
VM last-device, the link comes up every time) while dial-while-connected targeting
the button is dead (0/15, §39.45/46). E6 (§27.11) proved a **radio-dialed
outgoing second join** lands with a quiet SPP incumbent and binds audio natively.
JK-15 therefore: at boot, let the stock reconnect dial fire but **redirect it to
the button** (no link up yet ⇒ the reliable landing class); once the button is
up, **dial the Jabra second** in the same E6 form — its radio-originated
connect-complete classifies mode 3 and binds RX/TX audio NATIVELY. No bind hacks.

**Static pass (this section)**:
- Stock boot reconnect = **single-record** mailbox `0x1A4C0`: flag byte
  `0x1A4C8` (bit `0x10` = pending gate; cleared `&= 0x24` after firing), BD_ADDR
  at `0x1A4C9..CE` (**ODD**-aligned — byte access only). The dial itself is
  `user_send_cmd_prepare(1, 6, 0x1A4C9)` issued in dispatcher `0x01E19E44`; the
  address-setup instruction is **`r2 = r14 + 0x9` = `02 e1 09 e0` @`0x01E19EEC`**
  (4 B; r14 = `0x1A4C0`), followed by `0x01E19EF0` (`40 21` = `r0 = 1`) and the
  USP call. (Earlier note said 6 B — corrected: the insn is 4 B, hook =
  4-byte goto32, resume `0x01E19EF0` untouched.)
- The `auto_conn` N-loop (SDK `bt_emit.c`-style multi-device list) is **NOT
  present** in our image: design A (bump the auto-connect list so the stack dials
  both devices itself) has no site to patch — **REJECTED**.
- Free space next to the bail stub (`0x01EA959C` region) is **dirty**: only 25 B
  of zeros before live data @`0xA95D1` — the redirect stub must live in the
  main cave window `0x01EA7722..0x01EA7849`.

**Design B-v2 (three cave entries, one new hook)**:
- **jkr @`0x01EA775C`** (redirect stub; hook = goto32 replacing
  `02 e1 09 e0` @`0x01E19EEC`, resume `0x01E19EF0`): if state word
  (`RAM 0x1C010`) == 0 (first reconnect dial since boot) → stamp
  `ST_WAIT_BTN` (`0x4A4B0005`) and set `r2 = 0x1C018` (BTN buffer
  `6F:E5:E7:FB:12:4F`) so the stock `r0=1/r1=6/call USP` sequence dials **the
  BUTTON** instead; the record `0x1A4C9` keeps the Jabra addr **UNTOUCHED** for
  the second dial. Any other state → replay `r2 = r14 + 0x9` + goto resume =
  **stock behavior intact**. No frame (clobbers r0/r1/r2 only; dispatcher-held
  r5/r6/r9/r14 preserved).
- **jkb @`0x01EA7780`** (tbh hook `0x01E61270`, fires at every
  connect-complete): state == `ST_WAIT_BTN` && exactly-one conn record inuse
  (XOR `b[0x1A5CA] ^ b[0x1A5E6]` bit `0x20`) && that sole record == BTN (word
  `0xFBE7E56F` + half `0x4F12`) → **GUARD**: is the stock record also BTN
  (spot bytes `b[0x1A4C9] == 0x6F && b[0x1ACE] == 0x4F` — VM-last was the
  button, no Jabra addr known)? Yes → `ST_DONE`, button-only limitation
  (never dial an already-connected device = same-address guard `0x01E16824`
  freeze class). No → stamp `ST_DIAL` + **SINGLE-SHOT**
  `USP(1, 6, 0x1A4C9)` = dial the stored Jabra (E6 form; the bail stub passes
  the post path while `ST_DIAL`). Other states: passthrough (return routing byte
  unchanged via `r6 = 0xB390; r0 = b[r6+212]`, field-proven).
- **jkc @`0x01EA7730`** (classifier hook `0x01E7EC98` → 14 B preamble →
  here): STORE-FIRST `b[0xB464] = r0` (stock replication) + landing flip: state
  == `ST_DIAL` && mode == 3 (Jabra name → native bind starting) →
  `ST_DONE` (releases the bail bypass = stock protection restored).
- **Tail STAYS disabled**: no SPP open, no app-record restore, no MIC/SPK
  enablers — the whole point is that the bind is NATIVE on the radio-dialed
  Jabra (§39.35 classifier; E6 §27.11).

**SINGLE-SHOT decision**: the retry timer (jkt) is **DROPPED** for the cave
budget (≤281 B after the 14 B preamble; minimal counter-jkt ≈ 90 B does
not fit alongside jkr + jkb). Justification: E6 landed the radio-dialed Jabra on
the **first try** (UI flow); the 0/15 failure record is for *button* pages under
an HFP link, a different failure class (the page target, not the page itself).
Residual risk (documented): if the Jabra never lands, state stays `ST_DIAL` →
bail bypass stays open until reboot — **the same residual JK-11 shipped**
(field-safe: stub safety verified, zero freezes across the series). A retry
variant is a follow-up only if the card land-rate demands it.

**Risks / protocol notes**: the stub hijacks the **first reconnect dial** while
state == 0 — including right after a FRESH pair (the pair flow's own dial).
Card protocol therefore: **pair BOTH devices first, end with the Jabra as the
last device, then boot-test**. VM-last == button → button-only boot (guard
path; expected, not a failure).

## §39.49 JK-15 BUILT (2026-11-29) — image `work/ch39_jk15.bin`, UNTESTED

Body hand-assembled `work/ch39/jk15_a.S` (proven forms only): **228 B** @
`0x01EA7730..0x01EA7814` (53 B headroom to window end `0x01EA7849`); cave =
14 B preamble + 228 = **242 B**. Entries: **jkc @`0x01EA7730`** (store-first +
mode-3 flip), **jkr @`0x01EA775C`** (redirect stub; both exits
`fb ea bc 93`/`fb ea b8 93` = goto32 `0x01E19EF0` — computed with
`encode_goto32`, NOT `encode_call`; anchor proof
`encode_goto32(0x01EA95B0, 0x01E17A2E) == fbea3d72` = the field-proven bail-stub
goto), **jkb @`0x01EA7780`** (arm gates + guard + single-shot dial).
`llvm-objdump --mcpu=r3`: 0 `???`; upstream oracle disasm: 0 unknown.

**Sim lesson (new standing rule)**: first build used `r2 = b[r1+129]`
(8-bit-displacement byte load, `50 ee 11 28`) to save 6 B — oracle and sim
both RENDER it correctly, but the sim EXECUTES a wrong-address read (B2 guard
seed `0x1ACE:4f` provably intact yet the load missed it). Fixed to explicit
`r1 = 0x0001ACE; r2 = b[r1+0]` (+6 B). Rule: **byte loads with displacement
>127 forbidden in hand-asm**.

**Patcher import** (`--jabra-keep` = **6 sites** now: jkhook/jkcave/jktbh/jkbail/
jkstub/**jkredir**): `JK_BODY_BYTES` = 228 B literal + JK-15 asserts (jkc head
`7404c2ff64b40000a840`; jkr entry @+44 `c2ff`; jkb entry @+80 `7404`;
ST_WAIT_BTN imm `05004b4a` IN; dial replay `02e109e0` IN; ST_LANDED `04004b4a`
OUT; USP `2e79e101` count==1; TMRADD `ce49e201` ABSENT; jkt VA `5677ea01`
ABSENT; SPP open `2c78e101` still ABSENT). `JK_TBH_CAVE_VA` → `0x01EA7780`
(tbh hook `50ee640d` → **`82ea8632**`); NEW `JK_REDIR_VA = 0x01E19EEC`,
`JK_REDIR_STOCK = 02e109e0`, `JK_JKR_VA = 0x01EA775C`, `JK_REDIR_HOOK =
encode_goto32(...)` = **`c4ea366c`** + decode round-trip assert. Classifier hook
`81ea4345` @`0x01E7EC98` and bail stub (`0x01EA959C`, hook `c4eab78d`
@`0x01E17A2A`) UNCHANGED. **`verify_actions` + `verify_cli`: 0 failures.**

**jl_sim** `work/ch39/jk15_sim.sh` (new harness): **18/18 PASS** — R1-R4 jkr
(state 0 → ST_WAIT_BTN; ST_DIAL/ST_DONE/ST_WAIT_BTN → unchanged, exits
land on `0x01E19EF0`), B1/B1b arm + dial (`stop-va 0x01E1792E`, r0=1 r1=6
r2=`0x1A4C9`, ST_DIAL; sole record in slot0/slot1 both select correctly), B2
GUARD VM-last==BTN → ST_DONE NO dial, B3/B4/B5 gate refusals, B6-B8
passthroughs (routing byte returned), C1-C5 jkc store-first + flip-only-in-
ST_DIAL×mode-3.

**Image**: `work/ch39_jk15.bin` = S1 `work/ch32_bt_e7.bin` + `--jabra-keep` —
sha256 **`abb18236aba126c16ef18575a603bc89bda081499738f12c0d4638c4e5cd24b3`**,
**262 B** across **6 flash sectors** {`0x01C000`:4, `0x01E000`:4 **NEW**,
`0x066000`:4, `0x083000`:4, `0x0AC000`:221, `0x0AE000`:25} (plaintext-vs-
plaintext diff). All 7 image verifications green (4 hooks, redir resume `40 21`
intact, stub + cave byte-equal, **uboot `0x0000-0x4FFF` == stock**). Stage
`work/ch39_jk15.sh` + card `work/ch39_jk15c.sh` ready.

**UNTESTED** — hardware verdict → §39.50. Card: P0 pair BOTH + VM-last
== JABRA; P1 cold boot BOTH on → button lands (stock dial redirected) then
Jabra dialed + lands natively; GOAL probes = RX audio in Jabra + keying + mic
source; P2 button-only boot = expected limitation; any freeze = STOP.


## §39.50 JK-15 FIELD-RUN 2026-11-30: GOAL FAIL #12 — the boot-dial RACE model + the bind-direction insight (JK-16)

**Image:** `work/ch39_jk15.bin` `abb18236…` (flash clean, stage script green).
**Log:** `work/logs/ch39_jk15c_card_20261130_202501.txt`. Radio holds JK-15.

**Card answers.** P0 y (both pairings removed; paired TID-PTT FIRST then Jabra;
powered off with Jabra current = VM-last Jabra). P1a **n** — the button did NOT
land on the card boot; P1b y — the Jabra connected shortly after, via **its own
incoming page** (not our dial); P1c n (no freeze). P3a n (no echo), P3b n.
P4 **y** — at least one boot came up button-only. E5 land-rate: **1/4** boots the
button landed. User free-text (2026-11-30, substance preserved): *"when TID-PTT
landed it was a 'race' between TID-PTT and Jabra, when the TID-PTT was connected
the Jabra did not connect until I restarted the Jabra. Also I noticed something:
the words 'Bluetooth Connected' were never finished, always cut off when TID-PTT
was connected; when I pressed the button I heard the 'nnected' part of the
sentence on the other radio, 5 s after boot/join of the TID-PTT — behaviour I
once saw before when developing the BT-PTT option."*

**RACE MODEL (static-inferred; each element field-observed).** The hijacked boot
dial pages the BUTTON (~10 s full page) while the Jabra — which pages its
remembered host actively — races in as an INCOMING page (accepted whenever no
link is up, §39.47 field intel). Whoever wins decides the boot:
- **Jabra wins (~3/4):** its ACL comes up first → the redirected button page
  churns and NEVER completes (outgoing page with a link up = the §39.47 wall,
  reconfirmed). The stock record was consumed by the hijack arm, so nothing ever
  re-dials; net effect = stock-like two-device minus the button.
- **Button wins (1/4):** button lands (hijack worked exactly as designed), `jkb`
  fires the mirror-dial `USP(1,6,0x1A4C9)` with the ST_DIAL bail bypass LIVE —
  and the Jabra dial **never lands (0/1)**: the SAME raw-USP-with-link-up wall,
  now proven in BOTH directions. The Jabra only came up when the user
  RE-POWERED it (incoming join = the E7-ref §30.14.17 accepted path). P4
  button-only boots = mirror fail + Jabra not paging in that session.

**Voice-prompt observation (positive signal).** "Bluetooth connected" was always
CUT OFF at the button connect-complete, and its tail ("nnected") was later heard
on the TX path (other radio) when the button was pressed — the audio route/bind
switched mid-tone at the landing. Same signature the user remembers from the
ch. 23 BT-PTT development. Evidence the connect-complete bind machinery DOES
engage on the hijacked landing; the failure is purely the second dial landing.

**VERDICT: GOAL FAIL #12. JK-15 must NOT ship** — the hijack STEALS the one
reliable dial (stock boot reconnect of VM-last = the Jabra when P0 prep is done)
and spends it on the button; net worse than S1 whenever the Jabra would have
been dialed. The race design is dead at root even with a perfect land-rate: the
FIRST device gets the native bind, so a button-win pins the bind to the button =
the classic RX-on-speaker goal-miss. **Dead levers ADD:** raw USP dial with a
link up NEVER lands (0/15 button + 0/1 Jabra); boot-dial race designs (bind pins
to the race winner).

**KEY INSIGHT → JK-16 (direction inversion).** Stop moving the bind: keep it on
the Jabra (first device = native bind = RX works — S1/P6-proven) and land the
BUTTON **second** — via the ONLY dial form ever field-proven to land with a link
up: the R5 stack re-dial **mailbox `0x1A5F1` + dispatcher epilogue
`0x01E2232E` → cmd-1 `0x01E21E46`** (R5 field §30.14.33: two-device STABLE,
ZERO freezes — the epilogue re-dial LANDED with the TID-PTT link up, no bail NOP
needed; every R-series failure was about binding the SECOND device — JK-16 never
re-binds, the second device only needs SPP keying, and the E6 mirror §27.11
proves SPP keys fine with an HFP incumbent). Sketch: stock boot dial UNCHANGED
(Jabra lands, native bind) + at the Jabra connect-complete (tbh hook
`0x01E61270`) arm mailbox `0x1A5F1` = BTN `6F:E5:E7:FB:12:4F` byte-wise + trigger
the epilogue fold. **Static pass required:** what event folds the mailbox (R5
triggered it via HCI-Disconnect of the joiner; §30.14.34: vendor arm `0x21C3E`
is the only writer, no clear) — find a benign trigger or confirm the next
dispatcher event folds it. If the button lands second: RX-in-Jabra (native) +
button SPP keying = GOAL (exact E6 configuration, roles mirrored).

**Options (user's choice):** (a) **JK-16** epilogue-mailbox button-second static
pass + build [RECOMMENDED — every element individually hardware-proven];
(b) JK-15b race tweak — POINTLESS (a win still pins the bind to the button);
(c) stop at the S1 daily driver (`sudo bash work/ch32_bt_e7.sh` is the S1
installer, not rollback material). User picks → §39.51.


## §39.51 JK-16 STATIC PASS 2026-12-01: the vendor reconnect engine decoded — the dial-landing wall was the TRIGGER TIMING, not the controller

User picked option (a) (JK-16 direction inversion). Official-objdump-authoritative
session on stock `work/app_dec.bin` (pi32dis `--upstream` oracle table). All four
decisions below are STATIC (byte-exact disassembly); the landing claims they enable
are field-tested by the JK-16 card → §39.53.

**1. `is_1t2_connection()` `0x01E1787C` EXACT DECODE.** Builds a dword from RAM
bytes `0xBF39..0xBF3C`; `conn_num = bits 4-5` of that dword; `links = h[0x1A662] & 7`
(btstack task base `0x1A520` + `0x142`); returns `links == conn_num`. S1 ships
`--conn-num=2` ⇒ with ONE Jabra link up the function returns **FALSE** ⇒ every
is_1t2 gate in the dial chain is OPEN with a single incumbent.

**2. ★ CORRECTION to §39.39 (the bail misattribution).** §39.39 read the
`80 f8 cb 00` @`0x01E17A2A` as "the cmd-1 bail that drops every dial while a link is
up". Byte-exact re-dump of the USP `0x01E1792E` head: the head gate is @`0x01E17944`
(`call is_1t2; if (r0 == 0) goto 0x01E17A40` → **post path**). With conn_num=2 +
1 link, is_1t2 is FALSE → the head PASSES and the command is enqueued to queue
`0x1A688` normally. `0x01E17A2A` sits in a different branch (writes `0x1E` — the
cmd-0x1E SCO path), NOT the cmd-1 gate. The JK-8/9/10 "zero churn" therefore was NOT
a silent bail drop; the §39.41 "root-cause confirmation" via the bail-stub boots is
re-interpreted as: the stub was innocent either way (it forwards to the post path
whenever is_1t2 is false — which it already was). The real differentiator between
landing and non-landing across the series is WHERE/HEN the dial was posted (see 4).

**3. The dispatcher event-0 handler `0x01E21BC4` = the VENDOR RECONNECT ENGINE.**
Structure: top gate `call is_1t2; if (r0 != 0) exit` (exits only at FULL links ==
conn_num → SELF-LIMITING once both devices are up); `r1 = h[0x1A662]`; `ifs (b0 < 0)
exit`; if `(r1 & 0x38) == 0` (no transitional link = settled) → **epilogue
`0x01E2232E`**: OR-folds the 6 mailbox bytes `0x1A5F1..F6` (ODD cell, byte-wise);
non-zero → `goto 0x01E21E46` = `USP(1, 6, 0x1A5F1)` = cmd-1 DIAL FROM THE MAILBOX.
Else (transitional bits set = page in flight) the engine builds the transitional
record's address, same-addr guard `0x01E16824`, find-or-claim `0x01E2181C`, ARMS the
mailbox (`0x21C3E`, the only vendor arm writer), dials via starter `0x01E2193A`;
failure → `0x01E21988` re-save + retry counter `b[0x1A520]` ≤ 15 (increments on
failure exits only). **The mailbox has NO clear site anywhere in the image** — by
design it is persistent re-dial intent. Cmd-1 consumer `0x01E21E54`: `r7 = 0x1101`;
is_1t2 gate (FALSE → passes); `r5 = 0x1A5FD` (cmd-1 dial-addr cell); same-addr guard
(dialing a CONNECTED device = the §31 freeze — never do it); claim `0x01E2181C`;
`0x01E21A44(0)`; `0x01E18AFC(0)`; **dial starter `0x01E2193A(r5, 0x1101)`** — the
SAME primitive the reliable stock boot reconnect uses (user hardware repro §39.47).

**4. ★ SYNTHESIS — why JK-16 and not another USP post.** Every dial WE ever posted
from app/bt-task context (tbh hook, classifier tail, raw USP) failed to land with a
link up (0/15 button, 0/1 Jabra, §39.45/46/50); every dial the VENDOR engine posted
lands (stock boot reconnect; R5's epilogue re-dial — R5 field §30.14.33 two-device
STABLE zero freezes, and §30.14.34 proved the epilogue chain fired). The engine
self-times: it folds the mailbox only at a SETTLED moment (`(links & 0x38) == 0`),
re-arms on failure with a vendor-bounded retry, and stops at 2 links. So JK-16 does
NOT dial at all: the cave writes the button address into `0x1A5F1` at the Jabra
connect-complete and the VENDOR stack dials the button itself. Bind stays NATIVE on
the first device (Jabra = RX works, S1/P6-proven); the button only needs SPP keying
(E6 §27.11 mirror: SPP keys fine with an HFP incumbent).

**5. JK-16 design = ARM-MAILBOX-ONLY (tiny).** Single tbh hook `0x01E61270`
(`50ee640d` → `82ea5732` = call `0x01EA7722`) + 122 B cave body (window kept
242 B, zero-padded). Guards: state word `0x1C010 == 0` (one-shot/boot) && exactly-one
conn record inuse (XOR `b[0x1A5CA] ^ b[0x1A5E6]` bit `0x20`) && sole record != BTN
(button-first boot → never arm). Arm = byte-wise write `0x1A5F1..F6` = BTN
`6F:E5:E7:FB:12:4F` + `state := 0x4A4B0001` ST_ARMED (terminal). Passthrough returns
the routing byte unchanged (`r6 = 0xB390; r0 = b[r6+212]`, field-proven tbh form).
Classifier/bail/redirect/stub hooks ALL RETIRED to stock. **Known limitations
(recorded on the card):** (i) event-0 RECURRENCE is the one UNTESTED assumption
(static inference: periodic/recursive — the retry-counter design is meaningless if
one-shot; R1-e poison + R5 folded without an explicit trigger support it); (ii)
mailbox hijack — after a Jabra drop the stack re-dials the BUTTON, not the Jabra
(Jabra self-pages: accepted); (iii) BTN SPP-session on a vendor dial is open
(R5's vendor re-dial carried HFP+SCO natively ⇒ expect SPP; keying-dead fallback =
JK-16b SPP-open `0x01E1782C(0x1C018, 0, 0x1101)`); (iv) menu-disconnect of the button
→ auto re-dial (feature, not bug).

## §39.52 JK-16 BUILT + STAGED 2026-12-01: `work/ch39_jk16.bin` `eedbe862…` (S1 + 2 sectors, 119 B)

**Body.** `work/ch39/jk16_a.S` hand-asm (oracle `pi32v2isa as` + `ld -Ttext=0x01EA7722`,
zero relocs), 122 B `0x01EA7722..0x01EA779C`; `llvm-objdump -d --mcpu=r3` 0 `???`;
upstream oracle disasm 0 unknowns. Hex:
`7404c4ff10c001004160422082e82f10c0ffcaa501000a4050ee0c312b1953e82628c1ffb8a5010052e8022a423c911c1260c3ff6fe5e7fb83e806201a6243e0124f83e801200493c0fff1a501005a2f8a407a258a417a278a427a3b8a4342328a44522f8a45c2ff01004b4ac260c6ff90b3000050ee640d5404`.
tbh hook = `encode_call(0x01E61270, 0x01EA7722)` = `82ea5732`.

**Patcher (`--jabra-keep` rewired to JK-16).** `JK_BODY_BYTES` = 122 B body;
`JK_CAVE_BYTES` = body + zero-pad to 242 (window stable → legacy views unchanged);
`JK_TBH_CAVE_VA` → `0x01EA7722`; asserts rewritten (head `7404c4ff10c001004160`,
IN `f1a50100`/`01004b4a`/`90b30000`/`50ee640d`/`124f`, NOT-IN `2e79e101` — cave
never calls USP — plus ST_WAIT_BTN/`02e109e0`/ST_LANDED/TMRADD/jkt-VA/SPP-open
absent); `--jabra-keep` wanted = `[jkcave, jktbh]` ONLY; the four retired sites
(jkhook/jkbail/jkstub/jkredir) forced STOCK unconditionally (states kept for
recognition); recognition: `jk15legacy` (242 B = `JK_PRE` + old 228 B body) +
`jktbh15` (`82ea8632`) states + **generic teach loop** — every sibling site whose
ctx window overlaps the `0x01EA7722` run or the tbh site gets the JK-15-era slice via
`setdefault` (16 sibling sites; the JK-16 swap had orphaned them — same class as the
JK-5 lesson; `find_app_start` on a JK-15 image failed until this landed).

**Verification.** Both suites 0/0 (`verify_actions.py`, `verify_cli.py`); `--show`
CLEAN on `work/ch39_jk15.bin` (every jk/legacy site reads as superseded-JK-15 state,
no crash) AND on `work/ch32_bt_e7.bin` (all six jk sites stock/native). jl_sim
`work/ch39/jk16_sim.sh` **7/7 PASS** (T1 arm + mailbox bytes + ST_ARMED + routing
byte returned; T2 sole==BTN no-arm; T3 two-inuse; T4 zero-inuse; T5 state!=0
passthrough; T6 sole-slot1 non-BTN arm; T7 halfword-compare lesson: BTN match = dword
`0xFBE7E56F` @rec+0 + halfword `0x4F12` @rec+4 — byte 7 NOT compared).

**Image.** `work/ch39_jk16.bin` sha256
`eedbe862d4f9e107b2ed654602411b524f4afe1d7811f1d2b555bd3131f644af` = S1
`work/ch32_bt_e7.bin` + plaintext diff 119 B over flash sectors
`{0x066000, 0x0AC000}` ONLY; all 8 byte-level checks green (tbh `82ea5732` @`0x61270`,
cave body exact + pad zeros, classifier/redir/bail STOCK, stub zeros, **uboot
`0x0000-0x4FFF` == stock**). Stage `work/ch39_jk16.sh` + card `work/ch39_jk16c.sh`
ready (P1b = event-0 recurrence test; P2b = SPP-session test; P3a/P4 = auto-re-dial
feature; P3c = mailbox-hijack record).

**UNTESTED** — hardware verdict → §39.53. GOAL PASS = P1a y + P1b y + P2a y +
P2b y + P2c y + P2d y + P2e y + P3b n.

**Stage-script incident 2026-12-01 (same class as the R7 §30.14.43 one):** first
`sudo bash work/ch39_jk16.sh` attempt STOPPED at the script's own sector-diff
assert — the sed-clone's expected list said `'AC000'` while the `%06X` formatter
emits `'0AC000'`. The IMAGE was innocent (sha `eedbe862…` OK, uboot assert PASS,
real diff exactly `['066000','0AC000']` 119 B). Script fixed (both sites,
`work/ch39_jk16.sh` lines 88-89) and the corrected assert re-run locally green;
image unchanged. Retry the same command.


## §39.53 JK-16 FIELD-RUN 2026-12-01: GOAL FAIL #13 — event-0 recurrence DEAD, but the GOLD: the fold-dial LANDS with a link up

**Image:** `work/ch39_jk16.bin` `eedbe862…` (flash clean, stage green after the
assert fix). **Log:** `work/logs/ch39_jk16c_card_20261201_093420.txt`. Radio holds JK-16.

**Card answers.** P0 y (both paired, prep ended Jabra-current). P1a **n** — the
Jabra did NOT land natively on the card boot; P1b **n** — the button never
auto-dialed; P1c n (no freeze anywhere); P4 **y** — after a menu-disconnect the
button re-appeared (auto re-dial). E5 = **0/4** boots spontaneous landing. FAILS: P1a, P1b.
User free-text (2026-12-01, substance preserved): *"… I could not get the TID-PTT to
join after Jabra. When Jabra was the last device connected and powercycled the radio the
TID-PTT never joined. I did 10 times a power cycle… So radio on, if not connected go to
menu -> connect then it almost always got connected (sometimes I need to powercycle the
TID-PTT) then radio off. On again and sometimes it auto connected. If it auto connected
then a second attempt (radio off, on) never succeeded. The most important thing I found
out is that when on the Menu -> Paired devices and I select the Jabra and press connect the
TID-PTT connects! so no matter which device was selected once the Connecting... was
displayed it joined."*

**P1a n = hijack artifact, not a stock-dial regression.** Once the mailbox is armed it is
NEVER cleared (vendor design: persistent intent), so the P0-prep menu-Connect (and every
later one) was HIJACKED to the BTN → VM-last became the BUTTON → the stock boot dial
dials the button, not the Jabra. The stock boot-dial path itself is UNTOUCHED by JK-16
(S1-parity stands; the user's "sometimes it auto connected" = stock VM-last reconnect of
the hijacked BTN entry).

**VERDICT: GOAL FAIL #13.** JK-16 must NOT ship as a daily driver: the armed mailbox
hijacks every menu-Connect to the button and poisons VM-last until reboot.

**★★ THE GOLD (first success of the entire series).** Menu → Paired devices → select
JABRA → Connect ⇒ the TID-PTT CONNECTS, "no matter which device was selected once the
Connecting... was displayed it joined", and the P4 session ran with BOTH devices up.
That proves, end-to-end on hardware:
1. the armed mailbox `0x1A5F1` is AUTHORITATIVE — the vendor epilogue `0x01E2232E`
   folds it and the fold-dial `USP(1,6,mailbox)` dials the BTN;
2. the fold-dial **LANDS THE BUTTON WITH THE JABRA ACL UP** — the with-link-up
   outgoing-dial problem that killed 15+1 raw-USP attempts (§39.45/46/50) is SOLVED
   via mailbox + dispatcher wake;
3. the audio bind stayed NATIVE on the Jabra (first device) — the direction inversion
   of §39.50/51 is correct.

**What died:** event-0 does NOT fire spontaneously on an idle link (P1b n ×10 boots +
E5 0/4). The dispatcher only wakes when events flow (connect/teardown/menu activity) —
P4's re-dial after the disconnect and the menu-Connect folds are the same mechanism.

**→ JK-17 (option (a)):** keep the mailbox arm EXACTLY as proven, add (i) a benign
TIMER WAKE while state==ST_ARMED — TMRADD `0x01E249CE(0,cb,ms)` ~2 s tick posting a
harmless USP command (candidate cmd 6 READ_REMOTE_NAME for the BTN addr, R6b precedent)
so the dispatcher wakes → epilogue folds → vendor dial lands the button (the
field-proven path); and (ii) CLEAR on success — at the button connect-complete (tbh
hook fires again; state==ST_ARMED && sole/both records include BTN) zero the mailbox +
state:=ST_DONE terminal + stop the timer ⇒ the hijack window closes and VM-last stays
clean. Static pass first: confirm USP-cmd → dispatcher-wake → epilogue-fold event flow
(`0x01E21B8E` loop structure), timer-context safety (JK-13 tick precedent), cmd-6
benignity (no eviction/disturbance, R6b never froze on it).

**Options (user's choice):** (a) **JK-17** timer-wake + clear-on-success [RECOMMENDED —
the landing path is now hardware-proven, only the wake trigger is new]; (b) stop at the
S1 daily driver (`sudo bash work/ch32_bt_e7.sh` installer). User picks → §39.54.


## §39.54 JK-17 STATIC PASS 2026-12-01: the btstack task dispatcher decoded — DEFER-vs-PROCESS-NOW resolves the whole 0/15 dial-landing series

User picked option (a). Official-objdump + `pi32dis --upstream` session on stock
`work/app_dec.bin`. All structural facts below are byte-exact STATIC; the wake
hypothesis they enable is field-tested by the JK-17 card → §39.56.

**1. The btstack task run function = dispatcher `0x01E21AF8`.** Zero call xrefs;
reached via a task-descriptor pointer @`0x01E18CBE` (registration @`0x01E18CA0`:
`r9=[0xBF1D]` RAM base, blob-init `0x021127B4(r9,0,0x8C,r9)`, OS task create
`0x01E18B22(handle, 0x01E21AF8, ...)`). Structure: pop ONE event from queue A
(head/tail `b[0x1A520]/b[0x1A521]`, entry `[0xBF1C]+head+0x5C`) else queue B
(`b[0x1A596]/b[0x1A597]`, `+0x6C`); empty → idle-exit. `r6` = event code; payload
via `0x01E16878`; secondary chains for codes 0x16-0x30 / 0x41-0x48 / 0x5D-0x69 /
0x81-0x8A; main tbh @`0x01E21B98` events 0-0x15: **event 0 → `0x01E21BC4`**
(link-tick / reconnect engine, §39.51), **event 1 → `0x01E21E58`** = the cmd-1
DIAL CONSUMER (so USP cmd 1 == dispatcher event 1). Re-dispatch loop
`0x01E21CA6: if ([0xBFC4]==0) goto 0x01E21B8E` re-runs the tbh without a pop.

**2. ★★ DEFER-vs-PROCESS-NOW: the USP post path bifurcates on flag
`b[0x1C0A6]` (@`0x01E17A5A` loads `0x1C066+0x40`).** Flag == 0 (caller NOT the
btstack task) → `0x01E17B48` PROCESS-NOW: walk the dial list `0x1A4E0`, call
executor `0x01E16F60` (§39.14 chain → HCI 0x0405) **in caller context**. Flag != 0
(called from INSIDE the btstack task) → DEFER: `0x01E17ADA` `call 0x021127A8`
(RAM-blob event-queue enqueue) → dispatcher event-1 consumer → same-addr guard
`0x01E16824`, claim `0x01E2181C`, dial starter `0x01E2193A(r, 0x1101)`.
**This resolves the entire series:** every dial WE posted from app/bt-task/timer
context (0/15 button + 0/1 Jabra, §39.45/46/50) ran the PROCESS-NOW executor —
churn, never lands with a link up (but freeze-SAFE: 60/60 clean ticks in JK-13).
Every dial that LANDS (stock boot reconnect, the §39.53 fold-dial, R5) was
DEFERRED through the event-1 consumer. The fold lands because the epilogue runs
INSIDE the dispatcher → its `USP(1,6,mailbox)` defers → consumer dials in-task.

**3. Wake model (why menu-Connect dialed the button).** Menu-Connect posts
cmd-1 process-now → churn generates HCI/controller activity → the blob pump
feeds the queues and wakes the btstack task → dispatcher runs → event-0 epilogue
`0x01E2232E` folds the armed mailbox → DEFERRED dial → LANDS. So the wake we need
is simply *any controller activity while the mailbox is armed* — and the JK-13
tick (USP shots from timer context, zero freezes) is exactly a churn generator.

**4. JK-17 design = arm (JK-16 core, UNCHANGED) + TIMER WAKE + CLEAR-ON-SUCCESS.**
`jkb` @`0x01EA7722` behind the tbh hook `82ea5732` @`0x01E61270`: state==0 → JK-16
guards (XOR exactly-one-inuse `b[0x1A5CA]^b[0x1A5E6]` bit 0x20; sole!=BTN via dword
`0xFBE7E56F` @rec+0 + halfword `0x4F12` @rec+4) → mailbox `0x1A5F1..F6` := BTN
byte-wise + ST_ARMED `0x4A4B0001` + start TICK `TMRADD(0, jkt, 3000)`;
state==ST_ARMED && BOTH records inuse (button landed) → `clmbx`: zero mailbox +
ST_DONE `0x4A4B0002` → tick dies at its state guard, HIJACK WINDOW CLOSED, VM-last
clean; else passthrough (`r6=0xB390; r0=b[r6+212]`). `jkt` @`0x01EA77D4`:
state!=ST_ARMED → stop; counter `0x1C028`++, ==20 (~60 s) → clear+DONE (bounded:
no permanent hijack possible); else wake shot `USP(1, 6, 0x1A5F1)` (dials THE
MAILBOX — single source of truth; if the vendor re-armed it with its own intent,
consistent; while BTN already connected the same-addr guard makes it a safe no-op)
+ re-arm TMRADD. **Trims vs design:** sole==BTN clear-case dropped (window bound;
edge covered by the 20-tick cap). **Risks (card-tested):** (i) churn-wake is
field-proven ONLY via menu-Connect — P1b measures whether timer churn wakes the
task too; (ii) BTN SPP-session on the fold-dial open — keying-dead fallback =
JK-17b SPP-open `0x01E1782C(0x1C018,0,0x1101)`; (iii) vendor arm `0x01E21C3E` may
re-write the mailbox with its own target (benign: shots always dial whatever is in
the mailbox); (iv) after success the mailbox is zero — stock VM-last reconnect
governs teardown/rejoin (P3/P4 record).

## §39.55 JK-17 BUILT + STAGED 2026-12-01: `work/ch39_jk17.bin` `0aaf1300…` (S1 + 2 sectors, 279 B)

**Body.** `work/ch39/jk17_a.S` hand-asm (oracle `pi32v2isa as` + `ld
-Ttext=0x01EA7722`), **296 B EXACT** `0x01EA7722..0x01EA7849` — the free window
is HARD-BOUNDED there (`0x01EA784A+` = `f800` padding, not free; earlier notes
said 295/242 — corrected). Symbols `jkb=0x01EA7722`, `jkt=0x01EA77D4`,
`clmbx=0x01EA782C`. `llvm-objdump -d --mcpu=r3` 0 `???`; upstream oracle disasm
0 unknowns. Imm-form wins: `if (r1 != 0) goto` = 2 B `915a`; `if (r0 != 20)`
compares imm directly (`80f8 0528`, no register load).

**Patcher (`--jabra-keep` = JK-17).** `JK_BODY_BYTES` = 296 B; `JK_CAVE_BYTES`
pad formula → 296 (pad 0); window-bound assert → `≤ 0x01EA784A`; asserts flipped
(USP `2e79e101` + TMRADD `ce49e201` + `d477ea01` rX=jkt NOW IN; ST_DONE
`02004b4a` IN; SPP-open `2c78e101` NOT-IN — distinct from present `2c78ea01`
r3=clmbx); tbh hook UNCHANGED `82ea5732`. **Legacy recognition:** new
`JK16_LEGACY_CAVE_BYTES` (122 B JK-16 body) + `jk16legacy` jkcave state + generic
sibling teach loop for sites with `ctx_va` in `[0x01EA7722, +122)` (sites ≥ 122
see all-zero windows on JK-16 disks = native); JK-15 legacy states re-padded
`.ljust(296)`; `_jk_reg` += JK-16 entry. wanted stays `[jkcave, jktbh]`.

**Verification.** Suites 0/0; `--show` CLEAN on `work/ch39_jk15.bin`,
`work/ch39_jk16.bin` (radio's current image: jkcave/jktbh read as superseded
JK-16 states, no partly-modified STOP) and `work/ch32_bt_e7.bin` (all stock).
jl_sim `work/ch39/jk17_sim.sh` **14/14 PASS** (T1/T1b arm + TMRADD args +
mailbox bytes + ST_ARMED + routing byte returned; T2 clear-on-both-inuse;
T3/T4 armed-wait no-clear; T5/T5b tick wake-shot USP(1,6,0x1A5F1) + re-arm
TMRADD(0,jkt,3000); T6/T6b tick silent stop; T7 cap 19→20 clear+DONE no dial;
T8a-d arm guards). USP/TMRADD stop-va/rts-patch pattern copied from
`jk13_sim.sh`.

**Image.** `work/ch39_jk17.bin` sha256
`0aaf1300edd282f30a12da1a1b6b8eeabad59ee1e8abb822b481d288eb807a72` = S1
`work/ch32_bt_e7.bin` + plaintext diff **279 B** over flash sectors
`{0x066000, 0x0AC000}` ONLY; all byte checks green (tbh `82ea5732` @`0x61270`,
cave 296 B exact @`0xA7722`, classifier/redir/bail STOCK, stub zeros, **uboot
`0x0000-0x4FFF` == stock**). Stage `work/ch39_jk17.sh` (asserts fixed-form
`['066000','0AC000']` + n==279 — §39.52 incident lesson applied) + card
`work/ch39_jk17c.sh` (P0 FRESH pairings to kill JK-16 VM-last residue; P1b =
churn-wake test ≤60 s; P4 = hijack-gone test; P3a = no-re-dial-after-success).

**UNTESTED** — hardware verdict → §39.56. GOAL PASS = P1a y + P1b y + P2a y +
P2b y + P2c y + P2d y + P2e y + P3b n.


## §39.56 JK-17 FIELD VERDICT 2026-12-01: strict GOAL FAIL #14 (P1b n) — but the FIRST-EVER GOAL-AUDIO STATE observed: the engine WORKS, the timer wake is DEAD

Card `work/logs/ch39_jk17c_card_20261201_134632.txt` on image `work/ch39_jk17.bin`
`0aaf1300…`. User free-text (verbatim): *"once the TID-PTT landed, TX: jabra mic,
RX: jabra earphones, TID-PTT connected but no PTT action / and no other feedback of
live besides the red/green blinking leds where off."*

**Card answers:** P0 y (deleted both pairings; paired TID-PTT first, then Jabra —
which kicked the PTT — then radio OFF). P1a **y** (Jabra connected on its own =
stock boot reconnect healthy). P1b **n** (button NEVER auto-dialed within 60 s).
P1c n (no freeze/reboot). P2/P3 skipped by the card's P1b gate. P4 = "y only when
the button is turned OFF, otherwise the TID-PTT connects". E5 = 1/4 cold boots the
button landed. Verdict line: FAILS: P1b.

**★★ MILESTONE — goal audio FORM achieved for the first time in the 14-attempt
series.** With both devices up: **TX = Jabra mic, RX = Jabra earphones** (every prior
attempt since ch. 30 = TX TID-PTT mic + RX silence/speaker). The direction inversion
is CONFIRMED on hardware: bind stays NATIVE on the first device (Jabra = stock boot
dial), the button rides in as the SECOND device via the armed-mailbox fold-dial. The
goal ENGINE (arm mailbox `0x1A5F1` + dispatcher wake → fold → deferred dial LANDS
with the Jabra ACL up) is now proven end-to-end for audio; only two things are missing:
(i) a SPONTANEOUS wake, (ii) the button's SPP session (keying).

**Landing mechanism actually used this run:** the JK-16 GOLD path again — a
menu-Connect press churned the controller, the dispatcher woke, the event-0 epilogue
folded the armed mailbox, the DEFERRED dial landed the button. (P4 with the button ON
still hijacked to the PTT = the same armed-mailbox mechanism alive minutes after boot.)

**☠ TIMER WAKE DEAD — triple evidence the 3 s tick NEVER fired:** (1) P1b n across
all E5 boots; (2) no 3 s LED churn ever observed; (3) DECISIVE: the 20-tick cap (~60 s)
would have cleared the mailbox + ST_DONE → the P4 hijack at minutes-after-boot proves
counter `0x1C028` never reached 20 → callback `jkt` never ran → `TMRADD(0,jkt,3000)`
registered at arm NEVER FIRED. The arm itself DID fire (mailbox armed = straight-line
code before the TMRADD call; sim T1 verified program order).
**Context hypothesis:** identical TMRADD form `call 0x01E249CE(0, cb, ms)` DID fire in
JK-7 (armed from the CLASSIFIER hook `0x01E7EC98` = btstack dispatcher task context,
§39.30 field evidence: retry ticks landed repeatedly, ~10 s page-timeout LED drops)
but NEVER from the tbh hook `0x01E61270` (app bt-task `FUN_01e60e44` loop; JK-13's
tick firing was never field-confirmed, JK-17's is now field-DENIED). Timer registration
apparently binds to the calling task's service loop; the app bt task does not pump it.

**Clear-on-success UNCONFIRMED (open ambiguity):** if the P4 test boot is the boot
where the button landed, the mailbox was STILL armed after the landing → the tbh
clear-on-success did NOT fire (candidate cause: the app bt loop's case-0xB connect path
for the SECOND device may bypass `0x01E61270`, or the both-inuse read raced the record
marking). The card's gate ordering leaves the landing-vs-P4 boot sequence ambiguous.
JK-18 removes the dependency: clear moves INTO the tick (self-check every 3 s).

**Keying wall = SPP session (predicted, not new):** TID-PTT ACL connected, no `+SPP`
events = the fold-dial opens ACL only (same as §39.22 JK-4's first wall). Lever ready:
SPP-open `0x01E1782C(0x1C018, 0, 0x1101)` (JK-4 hardware-proven to bring keying up).

**NOT A DAILY DRIVER:** armed mailbox persists (hijack window) until landing/cap; no
keying; radio gives no UI feedback of the second device (LEDs off).

**→ JK-18 design (next):** move ARM + tick to the CLASSIFIER hook `0x01E7EC98`
(JK-7-proven firing context; store-first replication per JK-3; arm guard mode==3 &&
state==0 && exactly-one-inuse && sole!=BTN) — the tick then does BOTH the wake shot
`USP(1,6,mailbox)` AND the success check (both records inuse → SPP-open + clear +
ST_DONE). tbh hook `0x01E61270` returns to STOCK (zero regression surface on the
connect flow). Cave budget: 296 B window, arm moves out of tbh body — sizes to be
worked out in §39.57 static (classifier resume discipline from `work/ch39/jk3_c.c`).


## §39.57 JK-18 STATIC PASS 2026-12-01: classifier store-site mechanics + TMRADD task-context discovery + SPP-open decode

Official-objdump + `pi32dis --upstream` session on stock `work/app_dec.bin`, driven
by the §39.56 verdict (timer armed from the tbh hook NEVER fired; armed from the
classifier hook in JK-7 it DID). All facts byte-exact STATIC unless marked.

**1. ★ TOOLING BUG (record): the upstream-oracle `disasm` invocation used all
session long was broken.** `python3 -m pi32v2isa disasm <hex>` needs
SPACE-SEPARATED byte pairs (`xxd -p -c 1 f.bin | tr '\n' ' '`); a single long hex
token raises `ValueError` and `grep -c '???'` on the empty output = FALSE PASS.
Every prior oracle check (JK-13..JK-17) was vacuous; the LLVM
`objdump -d --mcpu=r3` 0-`???` checks were real. JK-17 (296 B) and JK-18 (294 B)
bodies re-verified with correct spacing: **0 unknowns both** — no decode debt
found, but the class of error is recorded here so it never re-enters the chain.

**2. Classifier store site (routing byte `0xB464`) fully decoded.** Reached ONLY
via the btstack dispatcher case 7 name-result (fires on radio-DIALED connects once
the remote name is read; incoming joins never classify):
```
01E7EC90 40e07802  r0 = 0x278
01E7EC94 d8ee7000  r0 = b[r7 + r0] (u)   ; app current-device byte
01E7EC98 52ee541d  b[r5 + 0xD4] = r1     ; THE STORE (r5=0xB390, r1=mode 1-4) = hook site
01E7EC9C 2055      if (r0 == 0) goto 0x01E7ED48   ; r0 LIVE into +4 - must survive the hook
```
**3. JK_PRE preamble (14 B `79040516101680ea020050165904`, JK-3 field-proven** -
its classifier hook fired and auto-dialed, first ever, §39.20):
`7904 push {rets,r9-r4}` / `0516 r5=r0` (stash LIVE r0) / `1016 r0=r1` (body arg0 =
mode) / `80ea0200 call body@+14` (target fixed at cave+14 - position-dependent) /
`5016 r0=r5` (restore) / `5904 pop {pc,r9-r4}` → resumes `0x01E7EC9C`. The hook is
`encode_call(0x01E7EC98, 0x01EA7722)` = `81ea4345` (link REQUIRED for the pop).
Body may clobber r0-r3; r4-r9 + rets + live r0 are preamble-saved. The body
REPLACES the hooked-out store (writes `b[0xB464]` itself for every mode).

**4. TMRADD `0x01E249CE(0, cb, ms)` internals.** `if (r2 <= 3) r2 = 3` clamp →
`0x01E248EC` node init (`[r0+4]=r1; [r1]=r0; rts`) / ms>3 path `0x01E2482E`: find
entry id==r0 in list head RAM `0xB348`, `b[entry+0x1E]` check, `[entry+24] |=
0x1000000`, tail-call OS post `0x02002DE0(0x1111C, id|0x300000)`; arm/re-arm fn
`0x01E249F2` walks the `0xB348` list (`h[+0x1C]==id`, due `[r0=now]+ms` at `+0x14`,
flags `+0x18/+0x1B`; OS-blob calls `0x02001634`/`0x02003790`/`0x020018BE`/
`0x02002722`). Which task SERVICES the list is not resolvable from the blob
statically - the EMPIRICAL record is decisive: identical `call 0x01E249CE(0, jkt,
ms)` **fired repeatedly in JK-7 armed from the CLASSIFIER hook** (btstack task
context, §39.30) and **never fired in JK-17 armed from the tbh hook** (app bt-task
`FUN_01e60e44`, §39.56 triple evidence). ⇒ register timers from btstack-task
context, full stop.

**5. SPP-open `0x01E1782C(r0=addr, r1, r2)` fully decoded.** `r3=[0x1A740]` SPP
control block; null → return -1; `b[cb+6] != 0` (busy) → return -2; `r1==0` →
`r1 = r2.l` (= `0x1101`) → `0x01E1750C` (`spp_connect` single-session chokepoint
§27.16); `r1==1` → `0x01E173EC` (`spp_channel_disconnect`); `r1==2` → CID →
`0x01E17702(0x1200)`. NO internal locking (not thread-safe). Stock callers are all
in the btstack-dispatcher region (`0x01E179F2`, `0x01E20F16`, `0x01E21460/4A8/5F4`,
`0x01E21F70`, `0x01E22E20`, SPP SM `0x01E2351E`). **No USP command exists for
SPP-open** (relay table: 1/3/4 param writes, 5 disconnect, 8 profile state, 0xb
name→dial, 0x15 LE, 0x16 window, 0x82 create-conn; 7/9/10/13/14/20/24/25/26
no-ops). JK-4 proved the call WORKS from the classifier mode-1 branch (keying with
good audio, §39.22) - JK-18 uses exactly that context.

**6. JK-18 design = arm + success in the classifier, tick as wake generator.**
`jkc` @`0x01EA7722` (JK_PRE + body @`0x01EA7730`): store replica ALL modes;
mode==3 && state==0 && exactly-one-inuse (`(b[0x1A5CA]^b[0x1A5E6]) & 0x20`) →
mailbox `0x1A5F1..F6` := BTN `6F:E5:E7:FB:12:4F` byte-wise + `0x1C018` := BTN
(dword `0xFBE7E56F` + dword `0x4F12` at `+12`; top 2 B = scratch) + ST_ARMED
`0x4A4B0001` + `TMRADD(0, jkt, 3000)`. mode==1 && state==ST_ARMED (= the folded
dial LANDED the button - name result fires on dialed connects, JK-3/4-proven) →
`SPP-open(0x1C018, 0, 0x1101)` + `clmbx` (zero mailbox + ST_DONE `0x4A4B0002`) →
tick dies at its state guard, **hijack window CLOSED, VM-last clean**. `jkt`
@`0x01EA77D2`: state!=ST_ARMED → stop; counter `0x1C028`++ ==20 (~60 s) → clear +
DONE (bounded); else wake shot `USP(1, 6, 0x1A5F1)` + re-arm. **tbh hook RETIRED
- `0x01E61270` back to stock `50ee640d` (zero connect-flow regression surface).**
sole!=BTN guard dropped (mode==3 + exactly-one-inuse ⇒ sole is the Jabra).
**Risks (card-tested):** (i) churn-wake from the timer is UNTESTED - proven class
is menu-Connect churn waking the dispatcher (§39.53 GOLD); (ii) SPP-open at the
mode-1 name result vs JK-4's ST_DIAL timing - same function, same task, earlier by
one event, session-refusal possible; (iii) vendor arm `0x01E21C3E` may re-write the
mailbox with its own target (benign - shots dial whatever is in the mailbox);
(iv) button-off mid-window = page-timeout churn until cap (≤60 s, recorded).

## §39.58 JK-18 BUILT + STAGED 2026-12-01: `work/ch39_jk18.bin` `c38b02e8…` (S1 + 2 sectors, 276 B)

**Body.** `work/ch39/jk18_a.S` hand-asm (oracle `pi32v2isa as` + `ld
-Ttext=0x01EA7722`), **294 B** `0x01EA7722..0x01EA7847` (+2 B zero pad, window
hard end `0x01EA7849`). Symbols `jkc=0x01EA7722`, `jcb=0x01EA7730`,
`jkt=0x01EA77D2`, `clmbx=0x01EA782A`. `llvm-objdump -d --mcpu=r3` 0 `???`;
upstream oracle disasm (correct `-c 1` spacing per §39.57.1) 0 unknowns. Trims
to fit: imm compares `if (r0 != 3)` / `if (r0 != 1)` (`80f8` form, JK-17-proven)
replaced `rX = imm` + reg-compare pairs.

**Patcher (`--jabra-keep` = JK-18).** `JK_BODY_BYTES` = 294 B (cave pad formula
296 - len → 2 B); asserts: JK_PRE head `[0:14]` IN, store replica `64b40000` +
`9840` IN, SPP-open `2c78e101` NOW IN, USP/TMRADD/`d277ea01`/`2a78ea01` IN;
NOT-IN `05004b4a`/`02e109e0`/`04004b4a`/`5677ea01`/`d477ea01` (JK-17 jkt)/
`90b30000` (tbh base gone)/`50ee640d` (tbh passthrough gone)/`82ea5732`.
**Site flips:** `jkhook` target = jabrakeep under `--jabra-keep` AND `new` made
conditional (`JK_HOOK if jabra_keep else JK_CLS_STORE` - BUGFIX: first build
showed `[=] jkhook already at target` with `new` hardcoded stock; lesson: target
flip alone is not enough); `jktbh` `new`/target → stock ALWAYS (hook retired;
`jktbh` state kept taught for legacy recognition). **Legacy teach:** new
`JK17_LEGACY_CAVE_BYTES` (296 B JK-17 body) + `jk17legacy` jkcave state + generic
sibling teach loop + `_jk_reg` entry (radio holds JK-17 - must read clean).
`wanted` = `[jkcave, jkhook]`. CLI `--jabra-keep` help rewritten (v18).

**Verification.** Suites 0/0 (`verify_actions.py` + `verify_cli.py`); `--show`
CLEAN on `work/ch39_jk17.bin` (jkcave = "JK-17 timer-wake cave (superseded)",
jktbh = superseded hook state, jkhook TARGET stock), `work/ch39_jk16.bin`,
`work/ch39_jk15.bin`, `work/ch32_bt_e7.bin` (all stock/native). jl_sim
`work/ch39/jk18_sim.sh` **16/16 PASS** (T1/T1b arm: TMRADD args + store + mailbox
bytes + `0x1C018` + ST_ARMED; T2/T2b mode-1 success: SPP-open args then clear +
ST_DONE; T3/T4 store-only modes 2/4; T5 no re-arm while armed; T6/T7 two/zero
inuse passthrough; T8/T8b mode-1 cold/DONE no-SPP; T9/T9b tick wake-shot +
re-arm; T10/T10b tick silent stops; T11 cap 19→20 clear+DONE).

**Image.** `work/ch39_jk18.bin` sha256
`c38b02e8af412977ba5733195f9dfe6cb09aba44526c0197ce72080d5f999fb3` = S1
`work/ch32_bt_e7.bin` + plaintext diff **276 B** over flash sectors
**`{0x083000, 0x0AC000}`** ONLY (classifier hook 4 B @app `0x7EC98` = `81ea4345`;
cave 294 B @app `0xA7722`; `0x066000` NO LONGER touched - tbh stock again). All
byte checks green (tbh `50ee640d` @`0x61270`, redir/bail STOCK, stub zeros,
**uboot `0x0000-0x4FFF` == stock**). Stage `work/ch39_jk18.sh` (asserts
`['083000','0AC000']` + n==276) + card `work/ch39_jk18c.sh` (P0 FRESH pairings to
kill JK-17 VM-last residue; P1b = classifier-timer churn-wake test ≤60 s; P2b =
SPP-open keying test; P3a = no-re-dial-after-success; P4 = hijack-gone).

**UNTESTED** - hardware verdict → §39.59. GOAL PASS = P1a y + P1b y + P2a y +
P2b y + P2c y + P2d y + P2e y + P3b n.


## §39.59 JK-18 FIELD VERDICT 2026-12-01: strict GOAL FAIL #15 (P1b n, E5 0/4) — classifier arm CONFIRMED again via the P4 hijack; the tick died from BOTH contexts

**Run**: card `work/ch39_jk18c.sh`, log
`work/logs/ch39_jk18c_card_20261201_201856.txt`, radio on JK-18 `c38b02e8…`.
User headline (verbatim): *"Reconning the already connected device give some side
effects (hanging radio) while the button was still flashing red/green turning the
button of resumed the radio seems like it was half-way or partly connected / in
the process of connecting…"*

**Per-step**: P0 y (fresh pairings, VM-last = Jabra). **P1a y** (Jabra connected
natively on boot). **P1b n** — button NEVER auto-dialed ≤60 s (NOTED
"TIMER-WAKE hypothesis FAILS"). P1c n (no freeze/reboot). P2/P3 skipped by card
gates. **P4** (answered n-a but rich free-text, verbatim): *"when button is
powered off it connects the Jabra, while (I only managed to produce it once) when
keeping the button on I got once it stole the link while I tried the menu item for
the Jabra the TID-PTT was connected and the radio was still connecting…and
turning on the jabra restulted in Jabra and TID-PTT connected."* E5 = **0/4**
cold boots landed. Card verdict line: FAILS: P1b.

**Decisive inferences**:
1. **Classifier arm FIRES + engine ALIVE** — the P4 hijack (menu-Connect of the
   Jabra → the BUTTON stole the link = dispatcher wake → event-0 epilogue
   folded the ARMED mailbox → deferred dial landed the button once) proves the
   classifier-mode-3 arm armed the mailbox at boot, exactly as designed, and the
   fold-dial lands (2nd independent confirmation after §39.53). Jabra powered
   on afterwards → **Jabra + TID-PTT BOTH connected** = goal-state form seen a
   2nd time (bind caveat: first device = BTN in that sequence).
2. **TMRADD tick DEAD from the classifier context too** (0/4 auto-landings +
   hijack still alive minutes after boot = the 20-tick cap was NEVER reached =
   `jkt` never ran). Combined with §39.56 (dead from tbh context) the
   per-task-context hypothesis of §39.57 is SUPERSEDED — the same-day root
   cause is §39.60: **TMRADD never binds the callback at all**. The JK-7
   §39.30 "tick fired" attribution is corrected: that landing was the
   single classify-time dial catching the button's advertising window, plus
   vendor retries — not our tick.
3. **Churn-wake was NEVER actually tested** — with the tick dead there were no
   timer-context USP shots at all. The §39.56 conclusion "timer churn does not
   wake the btstack task" must be downgraded to UNTESTED. Likewise the
   process-now-vs-defer model (§39.54) says a tick posted `USP(1,6,mailbox)`
   churns without landing — but a *deferred* post (flag `b[0x1C0A6]` forced)
   from ANY context enqueues event 1 and wakes the task: untested, prime lever.
4. **The "hanging radio" side-effect = the armed-mailbox hijack** (known JK-16
   hazard): menu-Connect of the Jabra → fold dials the BUTTON instead → the
   radio pages the flashing button ~10 s while the app wait-loop stalls; button
   OFF → page fails → resumes. Unbounded in practice because the cap tick is
   dead. **JK-18 must NOT ship.**

**State after run**: the goal engine is proven twice organically; every piece
works EXCEPT a self-sustaining trigger. Next: §39.60 timer-module static
(root cause) → JK-19 = correctly-registered periodic trigger + forced-defer
dial post, no armed mailbox left dangling (bounded arm window + clear-on-success).

## §39.60 STATIC PASS 2026-12-01: TMRADD ROOT CAUSE — `0x01E249CE(id,cb,ms)` NEVER STORES THE CALLBACK: it only (re)starts an EXISTING entry with `id == r0`

Official-objdump + `pi32dis --upstream` on `work/app_dec.bin`. All byte-exact
static; no flash.

1. **Vendor caller arg scan** (`tools/xref.py work/app_dec.bin 0x01E249CE`, ~30
   sites): EVERY vendor caller uses **id = 0** — `0x01E22324` (dispatcher
   event-0 region: `TMRADD(0, 0x01E223C6, 10 ms)` — 6 B before the epilogue
   fold `0x01E2232E`), `0x01E61300` (bind timer `(0, 0x01E7ED80, 500)`),
   `0x01E7EBFA` (INSIDE the classifier fn before the store `(0, 0x01E7E80E,
   500)`), `0x01E23F56` `(0, r8, 1)`. So id=0 matches vendor usage — not an id
   problem. `findva` 0x01E249CE = 0 pointer refs (direct calls only).
2. **Entry decode** `0x01E249CE`: `if (r2 <= 3) { r2 = 3; … goto 0x01E248EC }
   else goto 0x01E2482E` (min-ms clamp). **ms>3 path `0x01E2482E`**: push{r5,r4};
   r4=id; lock `0x02001634`; walk list head RAM `0xB348` (`r5=[head]`; loop:
   `r5==head` → NOT-FOUND; `h[r5+0x1C] != id` → next); **FOUND** path: unlock
   `0x02001650`, sub-loop `0x01E24850` (`call 0x02001836`; `r1=[entry+0x10]`;
   `call 0x021127B8`; …), `if (b[entry+0x1E] != 0)` loop, then
   `0x01E24868: lock; [entry+24] |= 0x1000000` (start flag). **SHARED TAIL
   `0x01E24870`**: unlock; `r5 = 0x01E9BB6C`; `call 0x02001836`; if r0==0
   r0=r5; `r1 = id | 0x300000`; `call 0x02002DE0`; `r0 = 0x1111C`; pop;
   `goto 0x02002722` (OS post).
   ⇒ **The ms>3 path NEVER STORES `r1` (the callback) anywhere.** TMRADD =
   "(re)start the timer ENTRY whose `+0x1C == id`"; with no such entry NOTHING is
   created — just an OS post. Callback binding happens at entry REGISTRATION
   (separate API — §39.61 hunt). Related fns: `0x01E249F2` arm/extend
   (walk id, `[entry+0x14] = now(0x02003790) + r4`, flags `+0x18/+0x1B`),
   `0x01E24898` resume, `0x01E248EC` node-init/list-insert (`[r0+4]=r1; [r1]=r0`),
   `0x01E248D2` unlink.
3. **★★ ROOT CAUSE of every dead tick** (JK-13 unconfirmed, JK-17 tbh-arm,
   JK-18 classifier-arm — consistent REGARDLESS of task context): our
   `TMRADD(0, jkt, 3000)` merely re-started whatever vendor entry owns id 0 (cbs
   `0x01E223C6`/`0x01E7ED80`/`0x01E7E80E` per registration) — **our `jkt` was
   never registered anywhere**. Slot id 0 is a shared vendor slot re-armed
   constantly by app code; our call was a benign no-op-ish poke.
4. **Consequences for the series**: (a) §39.56 "timer churn does not wake the
   task" = UNTESTED (no churn was ever generated); (b) JK-7's landing (§39.30)
   re-attributed to the single classify-time dial + vendor retries; (c) the
   §39.47 "dial-while-connected route DEAD" verdict (JK-13 0/10) actually
   tested SINGLE-SHOT classify-time dials only — the bounded-retry engine never
   ran; (d) the wake problem is still open, but a *working* periodic trigger has
   never existed in any build — finding the registration API (or building the
   timer node ourselves: entry fields `+0x1C id`, `+0x14 due`, `+0x18/+0x1B`
   flags, `+0x1E` busy, `[+24] |= 0x1000000` start, list head `0xB348`, insert via
   `0x01E248EC`) unblocks the whole class. **§39.61 = timer-registration hunt.**


## §39.61 TIMER MODULE FULLY DECODED 2026-12-01: TMRADD NEVER CREATES — CREATE `0x01E248EC` is the only cb-binding primitive (all dead ticks root-caused)

Byte-exact static pass on stock `work/app_dec.bin` (`pi32dis --upstream`, ranges
`0x01E2482E`-`0x01E24A30`). SUPERSEDES the §39.57 task-context hypothesis AND the
§39.30 JK-7 "tick fired" attribution: the tick was never bound in ANY context.

**1. `TMRADD 0x01E249CE(a0=id, a1=cb, a2=ms)`** = `if (r2 <= 3) { r2 = 3; r3 = 1;
goto CREATE } else goto 0x01E2482E`.

**2. `0x01E2482E` (ms>3 path)**: lock `0x02001634`; walk list head RAM `0xB348`
comparing `h[entry+0x1C] == id`. FOUND → busy-drain loop (`b[+0x1E]`; calls
`0x02001836`/`0x021127B8`/`0x02001F82`) then `[entry+24] |= 0x1000000` (start).
NOT FOUND → straight to the shared tail `0x01E24870`. TAIL: unlock;
`r1 = id | 0x300000`; `call 0x02002DE0`; `r0 = 0x1111C`; `goto 0x02002722` (OS
post). **NEITHER branch creates an entry or stores the cb — the ms>3 path NEVER
creates.**

**3. ★★★ ROOT CAUSE of the JK-13/17/18 dead ticks (context-INdependent):** auto-id
creation maps 0→1, so NO list entry can ever hold id 0 → every
`TMRADD(0, jkt, 3000)` was a NOT-FOUND = bare OS post. Our `jkt` was NEVER bound.
One instruction path explains all three field failures; the tbh-vs-classifier
context theory is dead.

**4. `CREATE 0x01E248EC(a0, a1=cb, r2=ms, r3=flag)`** — the ONLY cb-binding
primitive (xref: 0 direct calls; entered only via the TMRADD ms≤3 goto and thunk
`0x01E249DE: r3 = 0; goto CREATE` which DOES have vendor callers
`0x01E0D910`/`0x01E1C2BE`/`0x01E41484`…): lock `0x02001634`; scan STATIC POOL RAM
`0xFFB0` stride `0x20` × 15 slots (free = `b[slot+0x1F]==0`) → claim
(`b[+0x1F]=1`); pool full → malloc `0x01E30F36(0x20)`; `[entry+0xC] = id-arg`,
**`[entry+0x8] = cb`**, `b[+0x1E]=0`, `[+0x18] = (keep top byte)|(ms & ~0xff000000)
| (r3&1)<<25`, `[+0x14] = now(0x020018BE) + ms` (due); `[+0x10] = 0x01E9BB6C` or
blob; **AUTO-ID** `h[entry+0x1C] = h[0x102F0+0xD4/0xD5]` counter (0→1, NOT our
arg), collision walk on `0xB348`; list insert `0x01E248E0`; unlock; OS post
`0x1111C` via `0x02002DE0`/`0x02002722`. Returns r0.

**5. One-shot re-post semantics + vendor precedent:** dispatcher `0x01E22324`
`TMRADD(0, 0x01E223C6, 10)` re-posted from its own region; repeated-CREATE site
`0x01E23F56 TMRADD(0, r8, 1)` (ms≤3 → CREATE every call) — if entries were not
freed after firing, the VENDOR itself would exhaust the 15-slot pool. Blob-side
free assumed (opaque RAM lib, same class as the ch. 36 LED blob).

**6. JK-19 FIX:** call CREATE DIRECTLY: `r0=0; r1=jkt; r2=3000; r3=1` (the only
creation flag TMRADD itself uses) via `r5 = 0x01E248EC; call r5` — ISA
`000000001100XXXX call rX` accepts ANY register (probe-assembled +
`llvm-objdump --mcpu=r3` verified: `c5ff ec48e201` / `4321` / `c500`). Re-post
CREATE every tick (one-shot); the 20-tick cap bounds total creations ≤ 21/boot
even if the blob never frees.

**7. JK-19 = JK-18 body with EXACTLY ONE new variable (the timer creation).** The
wake model is UNCHANGED and was never actually tested (the tick never fired):
process-now churn wakes the dispatcher fold — the menu-Connect that LANDED the
button twice organically IS process-now churn (§39.53/§39.59). The
defer-flag-force trick is DROPPED: churn-wake is the proven class, direct enqueue
would add a second unproven assumption. Counter moved to `[r4+24]` (r4 = 0x1C010
held; same cell 0x1C028) to fund the +4 B of the CREATE call → body 292 B ≤ 296.


## §39.62 JK-19 BUILT + STAGED 2026-12-01: `work/ch39_jk19.bin` `949a8e57…` (S1 + 2 sectors, 275 B) — first correctly-CREATED timer on this chip

**Body.** `work/ch39/jk19_a.S` hand-asm (oracle `pi32v2isa as` + `ld
-Ttext=0x01EA7722`), **292 B** `0x01EA7722..0x01EA7845` (4 B zero pad to the HARD
window end `0x01EA7849`; `0x01EA784A+` = `f800` stock). Symbols
`jkc=0x01EA7722` / `jcb=0x01EA7730` / **`jkt=0x01EA77D4`** (moved +2 vs JK-18) /
**`clmbx=0x01EA7828`**. vs JK-18 exactly three changes: (i) arm timer start =
CREATE `0x01E248EC(r0=0, r1=jkt, r2=3000, r3=1)` DIRECT via `r5`
(`c5ff ec48e201` + `c500`; `4321` = r3=1) instead of the cb-blind TMRADD;
(ii) tick re-post = same CREATE sequence (one-shot semantics, vendor precedent
`0x01E22324`); (iii) tick counter moved to `[r4+24]` (cell `0x1C028`, `4066`/`c066`
short forms) to fund the +4 B. Unchanged: store replica all modes, mode-3 arm
guards (state==0 && XOR-exactly-one-inuse), mailbox `0x1A5F1..F6` + `0x1C018` :=
BTN at arm, mode-1 && ST_ARMED → SPP-open `0x01E1782C(0x1C018,0,0x1101)` +
`clmbx` (zero mailbox + ST_DONE), 20-tick cap, tbh STOCK, NO record restore.
`llvm-objdump -d --mcpu=r3` 0 `???`; upstream oracle disasm (space-separated
bytes) 0 unknowns.

**Patcher (`--jabra-keep` = JK-19).** `JK_BODY_BYTES` 294→292 B (pad formula
→ 4 B); asserts flipped: IN now `c5ffec48e201` + `c500` (CREATE via r5),
`d477ea01` (jkt), `2878ea01` (clmbx); NOT-IN now `ce49e201` (TMRADD gone),
`d277ea01`/`2a78ea01` (JK-18 jkt/clmbx); design comment → JK-19 prose
(SS39.61/62). **Legacy recognition:** new `JK18_LEGACY_CAVE_BYTES` (294 B JK-18
body, FIELD-FAILED goal miss #15 `c38b02e8`) + `jk18legacy` jkcave state + label
+ generic sibling teach loop + `_jk_reg` entry (same pattern as jk15/16/17).
`jkhook` unchanged `81ea4345` (cave VA unchanged); `jktbh` stays forced stock;
wanted `[jkcave, jkhook]`.

**Verification.** Import OK (292/296/294/296); `verify_actions.py` +
`verify_cli.py` FAILURES **0/0**; `--show` CLEAN on `work/ch39_jk18.bin` (radio's
image: jkcave = superseded JK-18 state, jkhook current — identical hook bytes,
jktbh stock), `work/ch39_jk17.bin`, `work/ch39_jk16.bin`, `work/ch39_jk15.bin`,
`work/ch32_bt_e7.bin` (all stock/native) — no partly-modified anywhere.
jl_sim `work/ch39/jk19_sim.sh` **16/16 PASS** (T1/T1b arm: CREATE args
r0=0/r1=`0x01EA77D4`/r2=0xbb8/r3=1 + store + mailbox + `0x1C018` + ST_ARMED;
T2/T2b mode-1 success: SPP-open args then zeros + ST_DONE; T3-T8 guards;
T9/T9b tick: USP(1,6,`0x1A5F1`) + counter bump + CREATE re-post; T10/T10b tick
silent stops; T11 cap 19→20 clear+DONE no dial).

**Image.** `work/ch39_jk19.bin` sha256
`949a8e572f9012d4d09e06f157579c4188f23bb1526c6048005bb31de69ce33b` = S1
`work/ch32_bt_e7.bin` + plaintext diff **275 B** over flash sectors
`{0x083000, 0x0AC000}` ONLY (`0x066000` released — tbh stock again); all byte
checks green (classifier hook `81ea4345` @`0x7EC98`, cave 292 B exact
@`0xA7722`, 4 B pad zeros, `0xA784A` = stock `f800`, tbh STOCK `50ee640d`
@`0x61270`, redir/bail STOCK, stub zeros, **uboot `0x0000-0x4FFF` == stock**).
Stage `work/ch39_jk19.sh` (asserts `['083000','0AC000']` + n==275) + card
`work/ch39_jk19c.sh` (P0 FRESH pairings; **P1b** = CREATE-timer auto-dial
≤60 s; **P1b2** = ~3 s LED-churn evidence question — decisive discriminator
even when P1b n: churn = timer ALIVE but wake model wrong, no churn = created
entry not serviced by the OS blob → next = hook the vendor-alive 10 ms
dispatcher timer `0x01E223C6`; P2b = SPP-open keying; P4 = hijack-gone).

**UNTESTED** — the single new hardware variable is whether a CREATE-created
entry actually fires its callback (blob-side servicing, §39.61). Verdict →
§39.63. GOAL PASS = P1a y + P1b y + P2a y + P2b y + P2c y + P2d y + P2e y +
P3b n.


## §39.63 JK-19 FIELD-RAN 2026-12-11: GOAL FAIL #16 — 4th dead timer; timer-wake route ABANDONED; console-integrated redesign chosen

**Card log:** `work/logs/ch39_jk19c_card_20261211_204927.txt` (radio on JK-19
`949a8e57…`, P0 fresh pairings + VM-last=Jabra).

**Observations.** P0 y. **P1a y** — Jabra landed natively (S1 parity held on the
JK-19 base). **P1b n** — the button NEVER auto-dialed within ~60 s. **P1b2 n** —
ZERO LED churn (no ~3 s blips) = the CREATE-created timer never fired. **P1c n** —
no freeze / no reboot (the CREATE arm + classifier hook + store-first are FIELD-SAFE).
P2/P3 skipped (gated on P1b). **P4 y** — menu-Connect of the Jabra connected the
JABRA. **E5 0/4** boots.

**Verdict: the 4th timer mechanism is dead.** JK-13 (TMRADD, cb never bound),
JK-17 (tbh-armed tick), JK-18 (classifier-armed tick), JK-19 (CREATE-direct
`0x01E248EC(0, jkt, 3000, 1)`) — none produced a single visible tick. Per the
card's own pre-registered gate: **the created timer entry is NOT serviced by the
OS → the timer-wake route is ABANDONED for good.** The wake must come from a
different mechanism (vendor-alive periodic site, or the proven manual
menu-Connect churn).

**★ New ambiguity the LED-only card cannot settle.** P4 y has two readings:
(a) the classifier arm NEVER FIRED (mailbox `0x1A5F1` empty → menu-Connect was
stock); or (b) the arm FIRED and the fold dialed the button, but the button was
OFF → page timeout → the Jabra was unaffected → the user saw "Jabra connected"
and answered y. Reading (b) is quite plausible (the JK-16/17/18 hijack showed
exactly this page-timeout behaviour with the button off). Direct RAM reads —
mailbox `0x1A5F1`, state `0x1C010`, tick counter `0x1C028`, conn records
`0x1A5CA`/`0x1A5E6`, SPP cb `0x1A740` — settle it in seconds. That is precisely
what the ch. 45 console makes possible.

**Decision (user, 2026-12-11): console-integrated experiment redesign.** Bake the
ch. 45 `--serial-console` (PC↔radio RAM read/write) + ch. 43.9-style event
logging into the experiment firmware so every future JK iteration is observed
directly instead of guessed from LEDs. Space plan per ch. 46: the BT-PTT2 handler
(ch. 23, our code) is DROPPED for the experiment window → frees 68 B
`0x01EA76DE..0x01EA7722` (§46.7 option 1); minimum feature set = the BT-PTT
button option (radio operation + headset TX testing); reuse of the display-image
buffer top (`0x01EA77A0+`, §46.2/§46.7 option 4) is USER-APPROVED for the
experiment window ("the only thing that can happen is a distorted image … which
is fine during testing"). JK-19 + ch. 45 console + ch. 44 emitter all collide in
the same window (patcher exclusion `tools/patch_h3plus_firmware_bluetooth.py:6417`)
— the redesign resolves this with a space plan instead of mutual exclusion.

**Radio state:** holds JK-19 `949a8e57…` (field-safe but goal-failed; armed-
mailbox hijack hazard while armed = not a daily driver). Daily driver = S1.

## §39.64 JK-2X design direction DECIDED 2026-12-13: in-image, static-pass-first (post-harness, run-4 data)

After the ch.47 harness FIELD PASS (§47.9b) and the user's route choice (2026-12-13, "in-image JK-2x, static-pass-first"), the next engine is labelled **JK-2x**. ESP32-combo + USB_KEY remain OFF-TABLE (user directive). Design direction:

**Data-locked premises.** The engine's dial/bind machinery is PROVEN (goal-audio state observed ×2 — JK-17/JK-18 P4; fold-dial LANDS with a link up — JK-16 GOLD §39.53). The WAKE is the dead part (4 timer mechanisms, §39.63 — created entries not OS-serviced). The walls: single-device policy (button menu-Connect EVICTS the Jabra, run-4) + audio binds to the CURRENT device (button-current ⇒ mic TID-PTT + RX speaker, run-4 — THE goal wall).

**Design skeleton (JK-2x).** (1) Jabra lands natively (stock boot-reconnect → audio binds to Jabra). (2) Engine arms re-dial mailbox `0x1A5F1` with the button BD_ADDR. (3) WAKE = a genuinely-alive periodic site — candidate: vendor 10 ms dispatcher-timer cb `0x01E223C6` (UNTRIED); fallback = the proven manual menu-Connect churn. (4) Radio-originated fold-dial → the button joins as the SECOND COEXISTING link (E6: radio-originated joins do not evict). (5) SPP-open for keying; audio MUST stay on the Jabra.

**Open design risk (where the difficulty lives).** The current-device / audio-bind wall: struct `0x102F0` "current" drags the audio; "record restore to Jabra as RX fix" is a DEAD LEVER. A real mechanism is needed — keep the Jabra as the audio device / make the button SPP-only-non-current — NOT a byte/command-level tbh trick (R3–R8 closed that).

**Process (user-chosen).** STATIC design pass FIRST — two investigations dispatched 2026-12-13 (explore agents): **A** = a genuinely-alive hookable wake site + the timer-servicing truth (does the OS service ANY timer; what is `0x01E223C6`); **B** = audio-bind / current-device feasibility (can the Jabra stay audio while the button is SPP-only; the concrete obstacle; non-dead hookable levers). Then a byte-level design proposal → user steer → build. **UNTESTED — no patch built yet.** Verdicts → this chapter (§39.65+).


## §39.65 STATIC-PASS RESULTS 2026-12-13 — Agent B audio-bind verdict **CONDITIONAL YES** (incumbent-preservation design); wake-site partial

**Process.** Two explore agents were dispatched for the §39.64 static pass (analysis-only, no flash/build). **Agent B (audio-bind / current-device feasibility) COMPLETED** with the verdict below. **Agent A (wake site) FAILED TWICE** on subagent-infrastructure timeouts ("Timed out waiting for response headers"; sessions `ses_d8fd51d04ffe6tYxC0Y0ErDCGG` then `ses_d8f1ecb1bffee7SK0djQFHeVZs`) — NOT research findings; the wake-site pass is done in-main (partial, below). **UNTESTED — no patch built yet; this is a static-analysis record.**

### Agent B — audio-bind / current-device feasibility: **CONDITIONAL YES**

**One sentence:** nothing in the firmware ties audio to a device *attribute* — audio is bound to the **single current-device flow**, so keeping the incumbent (Jabra) *current* across the button's join should keep audio bound. The obstacle is not a flag to flip; it is **three unconditional re-pointers** that fire on EVERY connect-complete regardless of device class, plus one unresolved keying question.

**THE OBSTACLE — three writers make the last-joiner current, zero class/profile checks (all raw-read in `work/app_dec.bin`):**
1. **0x3e sink `FUN_01E5AF40`** (dec 90858–90956) — called from the stack event pump `FUN_01E196D8` at `0x01E199D2` / `0x01E19A72` (class-4, `payload[2]==1` = connect-complete). Rewrites handle cell `_DAT_00010372`, the whole app record `0x102F0` (addr `0x102F1..6`, name `0x10302..`, state `0x10314..0x10337`, `0x10E00=0x40`), clears per-device state, reallocates the SPP channel object (`0x69B`). An SPP-only button and an HFP headset are processed IDENTICALLY = the JK-4/JK-5 wall (§39.22–23).
2. **Classifier store `0x01E7EC98`** (`b[0xB390+0xD4] := mode`, base load `0x01E7EC44`) — overwrites the single routing byte `0xB464` with the joiner's name-class on every name result.
3. **Case-0xB bind block `0x01E61292`** (BT-task loop `FUN_01E60E44`, dec 96373–96403) — `b[0xB4FA]:=0x78`, addr copy, free `[0x102F0+0x280]`, `b[0x10E00]|=5`, 500 ms timer, post stack cmd `0x1E` (SCO start). Aborts only if `is_current_device(addr)==2` (`FUN_01E184D6`, 6-byte memcmp vs stack record `0xBF41..46`/valid `0xBF3A`) or `b[0x10E00]&1`.

Structures: app device struct `0x102F0` (handle cell `0x10372`), routing byte `0xB464`, enabler mirrors `0xB476`/`0xB477`, stack conn records `0x1A5B8`–`0x1A5F0` (2×`0x1C`, **no profile field decoded — UNCERTAIN what the 16 unaccounted bytes/record hold**), stack current record `0xBF3A`/`0xBF41..46`. Single SPP session chokepoint `0x01E1750C` / cb `0x1A740`. Dialer `FUN_01E600B4`'s Connect-press caller is `0x01E6ECEA` in settings press handler `FUN_01E6EC9E` (setter `FUN_01E60120(1)` @`0x01E6ECBA` → USP 0x11/0x12/5 @`0x01E6ECC6/0x01E6ECD0/0x01E6ECDA` → `call 0x01E600B4` @`0x01E6ECEA`) = the full app-originated connect flow (ch.31/ch.37 §37.5).

**WHY CONDITIONAL, not YES:**
- The goal-audio state was observed once organically (§39.56, JK-17: menu-Connect churn → mailbox fold → deferred dial gave "TX = Jabra mic + RX = Jabra earphones with BOTH devices up") — so "Jabra keeps audio while the button is connected" is physically achievable. But in that run the button keying was DEAD (no SPP session on the fold-dial).
- **The keying half is unproven in the incumbent-audio state.** Whether the app PROCESSES the button's `+SPP=P` events while the button is NOT current is **UNCERTAIN** (E11, ch.27 §27.18: command routing keyed to the current-device struct with two SPP devices; the Jabra is HFP, not an SPP competitor, so the button's SPP session should survive — but processing is unproven). This is the decisive open question and the ONLY thing that can turn the Conditional into a hard NO.

**NON-DEAD HOOKABLE LEVERS** (excluding the dead set: record-restore-to-Jabra, forced byte `0xB464`/dial-replay R3–R8, JK-5 handle-only restore):
- **L1 — Sink-suppression (PRIMARY, never tested).** Hook the sink path (entry `0x01E5AF40` or the two pump call sites `0x01E199D2`/`0x01E19A72`) and SKIP the record rewrite + handle-cell write when the joiner BD_ADDR == the known button address (constant-address match `6F:E5:E7:FB:12:4F`, the JK-16 form §39.52). PREVENTION — categorically different from the dead RESTORE lever (JK-5's failure = torn record BTN-addr+Jabra-handle mismatch → stock policy tore the Jabra; prevention never creates the mismatch). The SPP-session allocation inside the sink must be PRESERVED (the button keeps its session/keying channel). Risk: the sink also does `FUN_01E5AF18`/`FUN_01E240A0`/table re-point side effects — a partial-skip needs a careful field list (the 16 unaccounted conn-record bytes = UNCERTAIN contributor).
- **L2 — Classifier-store suppression (COMPLEMENT, machinery exists).** Hook the store site `0x01E7EC98` (the exact site JK-3/JK-4/JK-18 hooked, `81ea4345`-class encode; proven-safe context = btstack task) and SKIP the store when the joiner is the button. Without this, `0xB464` becomes 1 and the case-7 switch re-fires `mic(0)+spk(1)` = speaker-RX even with the record intact. **L1 alone is insufficient; L1+L2 keep BOTH the record AND the audio byte on the Jabra.**
- **L3 — Case-0xB interaction (watch item, not patched yet).** With L1+L2 the stack still makes the button its current device, so the bind block `0x01E61292` will NOT abort on the is_current_device gate → posts cmd `0x1E` (SCO start) for an SPP-only device. Expected: harmless no-op or brief SCO disturbance on the Jabra link — UNCERTAIN; if field shows Jabra-SCO damage, the secondary lever = goto around the cmd-`0x1E` post at the block tail (`LAB_01e61802` path), gated on joiner==button.
- **L4 — Zero-firmware discriminator FIRST (RECOMMENDED next step).** Before building L1/L2: on the current harness image (ch.47), run the §39.26-style manual procedure (Jabra joins first natively → button joins second) and console-read `0x102F0`, `0x10372`, `0xB464`, the conn records, and whether button keying processes at all in the both-up state. That single run settles the E11 keying-routing UNCERTAIN with NO new image.

**CAVEATS REGISTER:** (a) routing-byte byte-order discrepancy — raw classifier bytes say no-match→3, field says Jabra=0x04; L2's "skip the store" is immune (never needs the value) ⇒ prefer suppression over value-forcing. (b) the `0x01E7EC4A` accessory path (`b[0x10E00]>>6` class check → modes 5/6) branch polarity is oracle-unverified (our table vs the ch.33 read inverted) — no lever depends on it. (c) cave budget: L1+L2 fit the `0x01EA7722..0x01EA7849` window (~295 B, ch.46 §37.6 corrected math) with the harness's 207 B console cave as incumbent — a build plan needs the ch.46 allocation pass.

**BOTTOM LINE:** the firmware has no "audio device" concept to exploit, but its single-current-device model makes *incumbent preservation* a live design: suppress the sink rewrite + classifier store for the known button address, keep the button's SPP allocation, and let the Jabra stay current. The one unproven pillar — button keying while non-current — is testable today with the console harness and zero new firmware logic.

### Wake-site partial (Agent A infra-dead; in-main pass)

- `0x01E223C6` is a **vendor-registered 10 ms timer callback**: the event-0 region does `TMRADD(0, 0x01E223C6, 10 ms)` — 6 B before the epilogue (this chapter ~line 3445; also ~3521 "re-posted from its own region", ~3470 lists `0x01E223C6`/`0x01E7ED80`/`0x01E7E80E` per registration). findva: exactly 1 pointer hit, file `0x022320` (ref VA `0x01E22320`, inside the dispatcher region); xref: 0 direct callers (consistent with a callback invoked via pointer).
- **OPEN (timer contradiction):** §39.60/61 established TMRADD `0x01E249CE` never CREATES an entry and JK-19's CREATE entry never fired, yet the vendor's own `TMRADD(0,0x01E223C6,10)` is the dispatcher's heartbeat. Resolution pending: does the OS service ANY timer, or is `0x01E223C6` driven by a vendor polling loop? Other periodic-site candidates: BT task loop `FUN_01e60e44`, CDC polling task `FUN_01e71734` (loop head `0x01E717AC`), btstack dispatcher `0x01E18CBE`/`0x01E21AF8`/`0x01E21BC4`.
- **VERDICT (wake): PENDING** — no hookable-alive-site confirmation yet. The proven fallback wake remains manual menu-Connect churn (§39.56 achieved goal-audio that way).

### Synthesis / next step

The two halves now have a shape: **audio preservation = L1+L2 incumbent-suppression** (Agent B), **button join = fold-dial armed mailbox `0x1A5F1`** with wake = a living periodic site (pending) or the proven menu-Connect churn. The decisive gate is **L4** (button keying while non-current) — testable TODAY on the harness with zero new firmware. Recommended order: (1) run the L4 discriminator; (2) if keying processes, build L1+L2 (+L3 guard if needed) as the JK-2x image; (3) resolve the wake-site timer question for an automatic wake. Verdicts → this chapter (append-only).


## §39.66 L4 FEASIBILITY VERDICT 2026-12-14 — L4-on-STOCK is INFEASIBLE; the keying-while-non-current pillar can only be settled on a built JK-2x image (option b)

**Question (user option a):** can the §39.26 decisive manual procedure (Jabra joins first natively → button joins second via menu→Paired devices→Connect) reach the state "button joined + Jabra CURRENT" on stock/harness, making the L4 zero-firmware discriminator (does the app PROCESS the button's `+SPP=P` while the button is NOT current) a free check?

**Answer: NO — INFEASIBLE on stock.** The §39.26 procedure was FIELD-RUN on JK-6 (§39.27, verbatim): "The Jabra got kicked at 4. Directly when pressing Connect I heared bluetooth disconnected and mobile disconnected." The button's menu-Connect step posts `user_send_cmd_prepare(0x4A)` = `l2cap_disconnect_all_channel()` (UI `0x01E61E22` + routing-mode setter `0x01E60188`), and the SPP target closes the incumbent's channels via the all-channel walk (target-profile-dependent, §27.16). The E9/E10/E11 NOPs on this are dead levers (deadlock/corruption — never re-propose). Harness run-4 confirmed the same (P2: button connected, stock evicted Jabra; keying worked but with the button CURRENT). So on stock a button join always (a) evicts the Jabra and (b) makes the button current — the state "button joined + Jabra current" is unreachable.

**Consequence:** the L4 discriminator cannot be run on stock. The one unproven pillar — button keying while NOT current (E11) — can only be settled on a built JK-2x image, where L1+L2 suppression + the engine's fold-dial create the both-up / Jabra-current state. **→ option (b): proceed to the byte-level JK-2x design.**

**Design note (scope):** because menu-Connect posts the 0x4A eviction (which L1+L2 do NOT address), the button must join via the engine's radio-originated FOLD-DIAL (coexists per E6, no 0x4A) — so the JK-2x build = engine (mailbox `0x1A5F1` arm + fold-dial) + L1 (sink suppression) + L2 (classifier-store suppression) + L3 guard if needed. OPEN: the wake that triggers the fold-dial must NOT be menu-Connect churn if that churn posts 0x4A (it would evict the Jabra anyway) — the periodic-site wake (`0x01E223C6`, liveness pending) or another non-0x4A event is preferred; resolve during the byte-level design. **UNTESTED — no patch built.**


## §39.67 JK-2x BYTE-LEVEL DESIGN PROPOSAL 2026-12-14 — wake probe + L1/L2/engine (UNTESTED, awaiting user steer; NO patch built)

**Wake probe (in-main, lean — Agent A infra-dead).** `0x01E223C6` decodes to `r0 = 0x6E; r1 = 0; r2 = 0; goto 0x01E1792E` — a stub that posts **USP command 0x6E** through the dispatcher `0x01E1792E`; it is the callback the event-0 region registers via `TMRADD(0, 0x01E223C6, 10 ms)` (the dispatcher's 10 ms heartbeat). Timer-list `0xB348` + timer-pool `0xFFB0` immediate refs ALL live in the timer-management functions `0x01E24836/0x01E248A0/0x01E24990/0x01E249FC/0x01E24BBC` (+ one at `0x01EB990C`) — **no free-running poll/servicing loop found in-main** ⇒ the §39.60/61 timer contradiction (does the OS service ANY timer?) stays OPEN. **Empirical resolution plan:** on the built image, if the button auto-dials within ~10–100 ms of the Jabra join with NO user action, the 10 ms heartbeat is alive and the fold-dial wake is automatic; if it never auto-dials, the heartbeat is dead and an event-driven non-0x4A wake is needed.

**Design (three patch parts + engine).**
- **L1 — sink-suppression (PRIMARY).** Hook the 0x3e-sink entry `FUN_01E5AF40` (or the two pump call sites `0x01E199D2`/`0x01E19A72` in `FUN_01E196D8`); when the joiner BD_ADDR == the button `6F:E5:E7:FB:12:4F` (JK-16 constant-match form), SKIP the app-record `0x102F0` rewrite + handle-cell `0x10372` write (so the Jabra stays current) but PRESERVE the SPP-session allocation (`0x69B`) + the button's SPP channel (so keying survives). PREVENTION, not the dead restore lever. **BUILD-TIME item: extract the exact skip/preserve field-list from the `FUN_01E5AF40` disasm** (the sink also does `FUN_01E5AF18`/`FUN_01E240A0`/table re-point side effects; the 16 unaccounted conn-record bytes are an UNCERTAIN contributor).
- **L2 — classifier-store suppression (COMPLEMENT).** Hook the store site `0x01E7EC98` (`b[0xB390+0xD4] := mode`; the exact JK-3/4/18 site, `81ea4345`-class encode, proven-safe btstack-task context); SKIP the store when the joiner is the button so `0xB464` stays the Jabra's class (else case-7 re-fires mic(0)+spk(1) = speaker-RX). L1 alone is insufficient; L1+L2 keep BOTH record AND audio byte on the Jabra.
- **Engine — fold-dial join.** Arm the re-dial mailbox `0x1A5F1` with the button BD_ADDR at the Jabra connect-complete; the dispatcher epilogue folds it into a radio-originated dial (no 0x4A, coexists per E6) so the button joins as a second link WITHOUT evicting the Jabra (menu-Connect is NOT usable — it posts the 0x4A all-channel walk that evicts).
- **L3 — case-0xB guard (watch item).** With L1+L2 the stack still makes the button its current device, so the bind block `0x01E61292` posts cmd `0x1E` (SCO start) for the SPP-only button; expected harmless/brief — if field shows Jabra-SCO damage, gate the cmd-`0x1E` post on joiner!=button.

**Build-time items:** (a) sink field-list extraction (L1); (b) cave-allocation pass — ch.46 §37.6 window `0x01EA7722..0x01EA7849` ~295 B with the harness console cave 207 B incumbent (L1+L2+engine must fit or the console/logger yields bytes); (c) engine arm-point + fold-dial epilogue specifics. **Decisive gate:** button keying while NON-current (E11) — settled only on the built image (L4-on-stock is infeasible, §39.66). UNTESTED — proposal, awaiting user steer; no patch built.


## §39.68 WAKE/JOIN-TRIGGER STUDY — INTERIM 2026-12-14 (answering "study it"; UNTESTED, no patch built)

**Task.** Study the JK-2x fold-dial WAKE: (a) is the vendor 10 ms dispatcher heartbeat alive (the timer contradiction)? (b) study the stock boot-reconnect dial as a model for a reliable radio-originated trigger.

**Finding (a) — NO app-level timer-poll loop.** All immediate refs to the timer list `0xB348` / pool `0xFFB0` live in the timer-MANAGEMENT functions (`0x01E24836/0x01E248A0/0x01E24990/0x01E249FC/0x01E24BBC`) plus outliers `0x01EB990C` / `0x01E32630`. The `0x01EB990C` outlier sits in a DEVICE-LIST walk (`0x01EB9890`–`0x01EB98DE`: refs app struct `0x102F0`, walks a linked list via `h[r4+0x1C]`, calls `0x01CDA966`/`0x01CDA96A`, sets `r4=0x3E8`/`r6=0x102F0`/`r8=0x185`) — NOT a timer-servicing loop. ⇒ no free-running timer-poll loop in app code ⇒ timer servicing is either in the OS blob (opaque) or absent. The vendor 10 ms `TMRADD` heartbeat (`0x01E223C6` → USP `0x6E`) liveness is **statically UNCONFIRMABLE**.

**Design insight (timer-independent wake candidate).** The engine may SELF-WAKE: arm mailbox `0x1A5F1` = button, then the engine posts a benign USP command; the USP post runs the dispatcher → its epilogue folds the mailbox → radio-originated dial to the button. This sidesteps the unconfirmed heartbeat. UNVERIFIED: (1) it must be distinct from the DEAD "raw-USP process-now lander" lever; (2) the fold-dial must not be dropped by the `is_1t2` bail `0x01E17A2A` while a link is up (§39.39) — reconcile with E6 radio-originated coexistence.

**Finding (b) — boot-reconnect dial path: NOT yet studied** (deep static; deferred).

**Status / resolution path.** The wake cannot be fully resolved statically at reasonable context cost (would need OS-blob analysis or a deep USP-dispatcher trace). The reliable resolution is EMPIRICAL on a built image: if the button auto-dials ~10–100 ms after the Jabra join with NO user action, the heartbeat is alive (or the self-wake works); if it never auto-dials, the wake needs rework. UNTESTED — no patch built.

## §39.69 STAGE 1 BUILT 2026-12-14 — `work/ch48_stage1.bin` `02841974…`: engine arm-mailbox relocated to 0x01EA77F2 + console log-extraction card (UNTESTED hardware)

**Decision (user, 2026-12-14).** Proceed with Stage 1 = reproducible BUTTON JOIN (engine arm-mailbox + menu-Connect wake), instrumented with the serial console for log extraction; build autonomously through to a flashable image + flash script + card. Stage 2 (audio preservation = L1 sink-suppression + L2 classifier-store-suppression, §39.67) follows once the join is reliable.

**Design (Variant A — engine = jkb ONLY, no ltbh chain).** The ch.47 harness console cave occupies 0x01EA7722..0x01EA77EF (207 B) and the freed BT-PTT2 pfcave slot 0x01EA76DE is taken by the btlog logger — but the engine must own the tbh hook (0x01E61270), so --btlog is DROPPED (a logger would be orphaned). Engine = the FIELD-PROVEN JK-16 arm-mailbox body (`JK16_LEGACY_CAVE_BYTES`, 122 B) relocated VERBATIM to VA **0x01EA77F2** (adjacent to the console cave, no overlap; 88 B in the zero display-buffer + 34 B f8-sea overflow @0x784A..0x786B = approved risk class, blit never fires). tbh hook @0x01E61270: stock `50ee640d` → `encode_call(0x01E61270, 0x01EA77F2)` = **`82eabf32`** (4 B). WHY Variant A (not chaining `call ltbh` inside the engine): ltbh's internal `call r3` leaves rets=garbage; the jkb body then pushes garbage and returns to garbage. Variant A avoids it — the hook's `call es` sets rets=0x01E61274, jkb pushes/pops it and returns cleanly. jkb preserves r4, reloads r6=0xB390, returns r0=routing byte; clobbers r1-r3 (JK-16 field-proved the tbh continuation tolerates this). NO clear-on-success (deferred — keeps the body byte-identical to the field-proven JK-16).

**Base image.** `BIN/TD-H3-PlusV1.0.50.bin` + `--bt 4 --PTT=BT-PTT --serial-console` (NO --btlog) = 201 B plaintext (BT-PTT remap 48 2a/48 2b; console cave 207 B; rxhook 0x01E5C0C6 c2ea2c5b; rx2hook 0x01E717D4 c1eab0af) → `work/ch48_stage1_base.bin`.

**Splice (work/ch48_stage1_build.py).** Imports the patcher (encode_call, JK16_LEGACY_CAVE_BYTES, CHIPKEY) + sfc_enc_decrypt. load_app(base) → assert tbh stock → assert engine region zero → write engine @va_to_off(0x01EA77F2) + hook @va_to_off(0x01E61270) → re-encrypt (SYMMETRIC sfc_enc_decrypt) → splice raw[0x5000:+APP_LEN] → `work/ch48_stage1.bin`. **RESULT: sha256 `0284197489fc0daa7ea1ede75171958ff7bd5b1d573be46cf12ef2bcb5a54936`, 120 B changed vs base, sectors 0x066000 (hook) + 0x0AC000 (engine); final image sectors vs stock = 057000/061000/066000/076000/083000/0AC000 (same 6 as the harness). UBOOT ASSERT PASS (image[0:0x5000]==Dumps/dump_pre_ch30.bin).**

**Recognition caveat (KNOWN, worked around).** `load_app` REJECTS the built image ("could not locate a recognised app region") — the spliced hook byte `82eabf32` matches no known site state (tbhlog native=50ee640d / target=82ea3532), so find_app_start validation fails. The image is FUNCTIONALLY VALID — verified by DIRECT descramble (hook=82eabf32, engine[0:122]==JK16, console intact). The flash script + all verification use RAW-SECTOR compare + direct descramble, NOT load_app. Patcher --stage1 recognition integration DEFERRED (only if Stage 1 succeeds + ships).

**Oracle verification (pi32v2isa, PASS).** Hook `82 ea bf 32` @0x01E61270 = call 0x01EA77F2. Engine jkb @0x01EA77F2 (relocated): ALL branches land in-body (goto 94/76→ret_b@0x01EA7860; goto 4→chk@0x01EA7822; goto 12/2→arm@0x01EA783A; goto 38→ret_b); ALL data refs correct (state 0x1C010, records 0x1A5B8/0x1A5CA, BTN 0xFBE7E56F/0x4F12, mailbox 0x1A5F1, ST_ARMED 0x4A4B0001, r6=0xB390, routing b[0xB464], pop {pc,r4}). Relocation clean — relative branches preserved, logic identical to field-proven JK-16 (eedbe862).

**Stage 1 flow (the experiment).** P0 prep VM-last=Jabra → cold boot → Jabra lands natively → tbh fires → engine ARMS (mailbox 0x1A5F1=BTN, state 0x1C010=ST_ARMED) → user menu-Connect the BUTTON (JK-16 field-proven landing form; NO 0x4A) → dispatcher wakes → epilogue 0x01E2232E folds mailbox → fold-dial lands the button WITH the Jabra ACL up. Log extraction = serial console RAM reads (mailbox 0x1A5F1, state 0x1C010, conn records 0x1A5B8/0x1A5D4 + inuse 0x1A5CA/0x1A5E6 bit5, routing 0xB464) — NO ring (logger orphaned).

**Deliverables (all VERIFIED: bash -n OK, sha256 match).** Image `work/ch48_stage1.bin` `02841974…`; build `work/ch48_stage1_build.py`; flash script `work/ch48_stage1.sh` (preflight sha/uboot/plaintext-diff + direct-descramble engine spot-checks → radio readback → uboot cmp → WRITE-SET = union sectors (NEVER VM 0xC9000+/device bytes 0xC8FE0) → operator-typed WRITE → per-sector erase+write+readback → strict-region 0x0000-0x0C8FDF verify → boot check); card `work/ch48_stage1c.sh` (T0 console liveness → T1 baseline → P0 prep → P1 Jabra-lands+engine-arms probe (P1d state=1 AND mailbox=BTN = ARM PROVEN) → P2 menu-Connect fold + keying/mic/RX probes → P3 RAM snapshot (Stage-2 baseline: app record 0x102F0, SPP cb 0x1A740) → P4 daily sanity; verdict ladder: STAGE-1 PASS = T0 ok + P1d yes + P2a 'both' + P4a y).

**Status.** UNTESTED on hardware — image built + oracle-verified + uboot-asserted + scripts syntax-clean. The wake remains EMPIRICAL (§39.68): if the button does NOT auto-dial after the Jabra join, the menu-Connect trigger is the wake (card P2); if the fold never lands, Stage-1b self-wake investigation. NEXT: user flashes `work/ch48_stage1.sh` + runs card `work/ch48_stage1c.sh`; verdict → §39.70.
