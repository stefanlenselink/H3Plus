# §47 — Console-integrated experiment harness (Variant A)

> **Status: IN PROGRESS 2026-12-12.** Static verification complete (all facts below
> VERIFIED from image bytes / disassembly this session); logger stubs + patcher
> integration + image build pending. Everything hardware-side is **UNTESTED** until a
> card verdict exists.
>
> Decision source: user 2026-12-11/12 — *"I think it's wise to do a redesign with the
> console inside. The BT-PTT2 handler takes some bytes which temporary, while we
> experiment, can be left out. The minimum is the BT-PTT button option to be able to
> test the operation of the radio and TX of headset."* + display-buffer-top reuse
> approval (*"the only thing that can happen is a distored image...which is fine during
> testing"*), then *"A + REGION 4 BT-name cache"* = build **Variant A** (harness-only:
> console + ring event logger, **no fold engine**).

## §47.1 Purpose

After JK-19 (GOAL FAIL #16, §39.63 — 4th dead timer, timer-wake route abandoned), the
two-device effort pivots from LED-guessing to **instrumented experiments**:

1. **ch.45 console** (`--serial-console`, v4 FIELD-PASSED 2026-12-11) baked into the
   experiment image → PC reads/writes radio RAM live (`work/ch45_console.py`):
   mailbox `0x1A5F1`, state cells, conn records `0x1A5CA/0x1A5E6`, SPP cb `0x1A740`,
   and the new logger ring — all directly readable from the field card.
2. **NEW ring event logger** (this chapter) → the radio pushes a timestamp-free event
   trace (arm/classify/dial events) into a RAM ring; the card reads it via the console.
   No blocking TX anywhere (ch.43 §43.9 CONTEXT RULE respected — emits happen only from
   the polling/BT-task contexts where the console itself already runs safe).
3. **No engine** (Variant A): observe the stock two-device flow with full traces;
   de-risk console v4 + logger before any goal attempt. Variant B (harness + engine)
   is the follow-up if A passes.

## §47.2 Space budget (ch.46 facts, re-verified on the harness base)

| Zone | Range | Size | Status on base |
|---|---|---|---|
| freed BT-PTT2 slot | `0x01EA76DE..0x01EA7722` | 68 B | **ALL ZERO** ✓ (base has no `--PTT2=BT-PTT2`) |
| true-free window | `0x01EA7722..0x01EA77A0` | 126 B | ALL ZERO ✓ |
| console v4 cave | `0x01EA7722..0x01EA77F1` | 207 B | ends `0x01EA77F1` ✓ (zeros after) |
| buffer-top spill | `0x01EA77F2..0x01EA7849` | 87 B | zero rows ✓ (user-approved) |
| f8 sea | `0x01EA784A..` | — | stock `f800f800` intact — NOT touched |

Logger stubs: freed bottom 68 B first, spill into buffer-top if needed (total free
155 B after console). Estimated 3 stubs × 20–40 B = 60–120 B → fits.

## §47.3 Minimal base recipe (VERIFIED)

`BIN/TD-H3-PlusV1.0.50.bin` (clean stock v1.0.50) + `--bt 4 --PTT=BT-PTT` =
**3 plaintext bytes**: `0x01E52401`, `0x01E524BF` (label/action remaps) +
`0x01E7EC87` (the `--bt 4` mode immediate: stock `41 23`=`r1=0x3` → `41 24`=`r1=0x4`,
one branch of the classifier selector — **downstream** of the CLS hook site, no
interference; Jabra still classifies mode 3 under `--bt 4`, field-proven by all
S1-based JK runs). Sectors `{0x57000, 0x83000}`.

## §47.4 Console-on-base (VERIFIED — builds as ONE invocation)

`--bt 4 --PTT=BT-PTT --serial-console` = 201 B total (no exclusion conflict):
base 3 B + hookA 4 B `c2ea2c5b` @`0x01E5C0C6` + rxhook 4 B `c1eab0af` @`0x01E717D4`
+ console cave 190 B payload @`0x01EA7722` (ends `0x01EA77F0`).
Sectors `{0x57000, 0x61000, 0x76000, 0x83000, 0xAC000}`.

## §47.5 Logger design

**Hook sites (3, all 4 B exact displacements, decoded with `pi32dis --upstream`):**

| Tag | Site | Displaced insn | Resume | Logged param |
|---|---|---|---|---|
| `0x01` CLS | `0x01E7EC98` | `52 ee 54 1d` = `b[r5+0xD4]=r1` | `0x01E7EC9C` | r1 = routing mode |
| `0x02` TBH | `0x01E61270` | `50 ee 64 0d` = `r0=b[r6+0xD4]` | `0x01E61274` | r0 = routing byte |
| `0x03` USP | `0x01E1793A` | `2a 16 16 16` = `r10=r2; r6=r1` | `0x01E1793E` | r0=cmd, r1=len |

- **USP hooks at `0x01E1793A`, NOT at entry `0x01E1792E`**: the entry prologue is
  `7c 04` (2 B push `[--sp]={r12-r4}`) + `c9 ff 1c bf 00 00` (6 B `mov r9,#0xBF1C`)
  — a 4 B hook at the entry would strand half a 6 B mov. At `+0xC` both moves are
  exactly 4 B and r0=cmd/r1=len/r2=addr are all live (prologue preserved them).
  The stub replicates both moves.
- **FOLD epilogue `0x01E2232E` SKIPPED for v1**: displacement is messy (2 B + side
  -effectful 4 B `r1=b[++r0]`); the mailbox `0x1A5F1` is console-readable anytime and
  the fold's `USP(1,6,…)` shows up in the USP log anyway.
- CLS/TBH are the JK-3/JK-10/JK-16/JK-17-proven hook points (same displacements the
  JK series used; resume semantics known).

**Record format (4 B uniform):** `[tag u8][param_lo u8][param_hi u8][0x00]`.
CLS: param=mode. TBH: param=routing byte (incl. `0xF0` teardown sentinel).
USP: lo=cmd, hi=len. The dial target addr is readable via console (mailbox `0x1A5F1`,
boot record `0x1A4C9`) — not packed into the record.

**Ring RAM (VERIFIED free):** ring = **`0x1C100..0x1C200`** (256 B = 64 records),
write index u16 = **`0x1C200`** (total records written; card computes ring position
`(idx mod 64)*4` and fullness `min(idx,64)`). Stock-app scan: **ZERO references** to
`0x1C042..0x1C3FF` (full.lst regex 0 hits; 32-bit LE immediate scan = 1 hit
`0x1E4A24B`→`0x1c100` = **FALSE POSITIVE** — unaligned u32 read straddling a stride-4
data/jump table slot (`XX YY 00 00` entries, monotonic 16-bit values) at
`0x01E4A238..`; no real pointer). Cells `0x1C000..0x1C041` = experiment-proven unused.

**Stub rules:** preserve every site-live register (vendor push form `[--sp]={rN-rM}`
or hand-picked provably-dead scratch); append = load ring ptr, store 4 B, ptr+=4 wrap
at ring end, index+=1; tail-jump resume via the patcher's `encode_goto32` (jkhook
pattern). Stub placement: `0x01EA76DE` upward, spill `0x01EA77F2..` if needed.

## §47.6 Verification gauntlet (required before any flash)

- [ ] oracle `pi32v2isa as` + `disasm` (space-separated bytes) on every stub — 0 `???`
- [ ] `llvm-objdump -d --mcpu=r3` on the stub blob — 0 `???`
- [ ] `tools/jl_sim.py` per stub: seeded regs → ring record appended + index bumped +
      displaced insn replicated + resume reached
- [ ] patcher: `verify_actions.py` + `verify_cli.py` = **0/0**; `--show` clean
- [ ] image byte-checks: uboot `0x0000..0x4FFF` == `Dumps/dump_pre_ch30.bin`;
      hook bytes exact; stub bytes exact; f8 sea untouched
- [ ] stage script (sectors + n asserts + readback evidence) + field card
      (console T0 liveness → ring reads → guided two-device flow watching
      CLS/TBH/USP records)

## §47.7 Open follow-ups (recorded, not blocking)

- **REGION 4 cache→RAM mirror** (§40.14.7 follow-up): if firmware mirrors the
  NOR `0x800000` name cache to RAM at boot, a static pass finding the reader + RAM
  target would let the console show remembered devices instantly.
- Ring depth: 64 records may wrap during a long boot; if the card needs deeper
  history, v2 can widen the ring (RAM is free well past `0x1C400`).
- Variant B (engine re-added on the proven harness) — decision after A's field verdict.

## §47.8 BUILT 2026-12-12: `work/ch47_harness.bin` `c23497ba…` — Variant A harness, all gates green, UNTESTED field

**Image.** `python3 tools/patch_h3plus_firmware_bluetooth.py BIN/TD-H3-PlusV1.0.50.bin work/ch47_harness.bin --bt 4 --PTT=BT-PTT --serial-console --btlog` → sha256 `c23497bade8863a89f85639e357076b26f7bd14997466c1d1e8a554f9ed1dc14`, 823296 B, plaintext diff **258 B** over SIX flash sectors `{057000, 061000, 066000, 076000, 083000, 0AC000}` (066000 NEW = tbhlog hook). Byte-checks all pass: uboot `0x0000-0x4FFF` == `Dumps/dump_pre_ch30.bin`; base 3 B (`0x1E52401` 28→2A, `0x1E524BF` 29→2B, `0x1E7EC87` 23→24); hookA `c2ea2c5b` @`0x1E5C0C6`; rxhook `c1eab0af` @`0x1E717D4`; tbhlog `82ea3532` @`0x1E61270` (encode_call = CALL-WITH-LINK, resume site+4); pfcave = logger 58 B + 10 zeros @`0x01EA76DE`; console cave 207 B @`0x01EA7722` (first16 `0516411680ea17005016dce90010c3ff`); f8 sea `f800f800` @`0x01EA784A` intact.

**Logger v1 = TBH-only (decision + rationale).** §47.5's 3-hook design cut to ONE hook: the tbh load @`0x01E61270` is the universal connect-complete marker (every device join/teardown passes it); the CLS-model question (arm-vs-page-timeout from JK-19 P4) is answerable by a console RAM read of `0xB464`; USP/CLS hooks deferred to v2 if the card demands. Stubs in the freed pfcave bottom (ch.46 opt1 — BT-PTT2 dropped): **ltbh 26 B @`0x01EA76DE`** (push `{rets,r9-r1}` — r0 EXCLUDED: the displaced insn clobbers it anyway, and the exclusion lets the RELOADED routing byte survive the pop as the resume value; body = `r4=0xD4`/`r5=r6+r4`/replica-load/`r1=0x02` tag/`call lapp`/reload/pop) + **lapp 32 B @`0x01EA76F8`** (shared append; clobbers r0-r4 only, preserves r5+; `r3=0x1C100`/pointer `b[r3+120]`/odd-garbage `&1` self-heal/`b[r2]=tag`/`b[r2+1]=lo`/advance+byte-truncation wrap/`rts`). **Real ring geometry SUPERSEDES §47.5**: stride-2 records `[tag=0x02][lo=routing byte]`, ring `0x1C100..0x1C177` = 60 slots, pointer u8 @`0x1C178` (offset cell; slot-60 quirk: offsets ≥120 write the pointer cell + padding `0x1C17A..0x1C1FF`, self-limiting — read the ring after each card phase).

**Patcher `--btlog`.** New flag (requires `--serial-console` — the ring's only readout is the console r-command; refuses the resolved BT-PTT2 action — pfcave state collision). pfcave site gains state `btlog` (58+10 B) + target ternary. NEW site `tbhlog` (model = jkhook; states stock/btlog). ★ The `0x01E61270` tbh VA is SHARED by bindchook/incmode3/inchfp/inchrdl/jktbh → two sibling-mirror loops (first suite run: 21 failures → fix → **verify_actions + verify_cli 0/0**): loop A copies every non-stock sibling state into tbhlog.states (recognition-only, truncated [:4]); loop B teaches every sibling the `btlog` state (mutually-exclusive label). `--show` clean: harness/S1/R5/JK-16/JK-17/JK-18 (all exit 0). Rejections verified (btlog w/o console; btlog + `--PTT2=BT-PTT2`).

**Pre-flash gauntlet.** Oracle disasm of the final 58 B `logger.bin`: 0 unknowns (space-separated bytes). jl_sim `work/ch47/logger_sim.sh` **4/4 PASS**: L1 happy (r6-seeded load, record `0203`, pointer 02, sentinels r1-r9 preserved, r0 = reloaded routing byte), L2 odd-pointer heal, L3 wrap (`0xFE`→record@`0x1C1FE`, ptr 00), L4 confinement (garbage pointer stays inside `0x1C100..0x1C1FF`).

**★ Pre-existing recognition gap found (NOT from --btlog; fix DEFERRED).** `--show work/ch39_jk19.bin` fails: "could not locate a recognised app region". Instrumented find_app_start: at the correct start exactly 6 cave-window siblings fail — d1thunk (ctx `0x77F0` len 6), incmode3cave (`0x77F6` 54), inchfpcave (`0x77F6` 58), bindccave (`0x7722` 290), gatecave (`0x7722` 54), ledprobefire (`0x7722` 44) — their exact-state matching has NO window-aware state for the CURRENT jabra_keep payload (292 B); jkcave itself passes via its `_jk_resolve` legacy resolver (JK-15..18 pass because their payloads are taught as legacy states; JK-19 was never `--show`n at build time). Consequence: ANY current `--jabra-keep` image fails plain `--show`. Fix sketch: teach the 6 siblings window-aware `jabrakeep` segment states (like the console teach loop does for `serialconsole`) or extend a resolve hook; then re-run suites 0/0 + re-verify JK-15..19 + S1 + harness. Does NOT block the harness (its --show is clean).

**Stage + card.** `work/ch47_harness.sh` — UNION-write design (radio may hold anything: computes WSET = sectors differing vs the radio readback within `[0, 0xC9000)`, uboot assert vs stock before AND after read, strict-region full-flash verify, 2-attempt sector retry, VM/device-bytes never written). `work/ch47_harnessc.sh` — card: T0 console liveness ×2 + ring baseline; P0 fresh pairings VM-last=Jabra; P1 Jabra native + ★ ring must gain a `02-03` TBH record (LOGGER PROVEN test) + mailbox `0x1A5F1` MUST be zero (no engine); P2 button menu-Connect + keying/mic/RX probes (JK-2x data); P3 RAM snapshot (routing/mailbox/state/conn-recs/SPP-cb/handle); P4 daily sanity. Verdict ladder in-card.

**UNTESTED — field verdict → §47.9.** GOAL of the harness image: prove console v4 in a non-console-only build + prove the TBH ring logger on live connect-complete events, giving the two-device effort a data channel (ring + RAM reads) instead of LED-guessing.


## §47.8a FIELD RUN 2026-12-12 (aborted by a CARD BUG — the radio is FINE): console ALIVE on the harness image = first field proof

User flashed `work/ch47_harness.bin` (`c23497ba…`, union-write stage OK — JK-19 wiped, VM/pairings survive) and ran the card (log `work/logs/ch47_harnessc_card_20261212_204432.txt`). T0 printed the helper's success line — `console alive ('t' -> OK)` — yet the card declared the console dead and STOPped. **ROOT CAUSE = card script bug, not the radio:** the liveness test compared the helper output with an EXACT match `[ "${t,,}" = "ok" ]`, but `work/ch45_console.py test` prints `console alive ('t' -> OK)` on success — the exact match could never fire. Manual `python3 work/ch45_console.py test` confirmed the console ALIVE on the flashed harness image ⇒ **the harness flash + ch.45 v4 console on the new minimal base are FIELD-PROVEN (T0 semantics PASSED; the STOP was a false negative)**. FIX (same day): substring matcher `[[ "${t,,}" == *"console alive"* ]]` at all THREE occurrences (T0a ping 1, T0b ping 2, the dead-gate); `bash -n` OK; matcher unit-tested positive + negative. Card re-run pending → real verdict §47.9.


## §47.8b FIELD RUN 2 2026-12-12: T0 fix VERIFIED + ★ large console reads are a CRASH class — card ring() chunked to 16 B

**Run** (log `work/logs/ch47_harnessc_card_20261212_223832.txt`): the §47.8a substring-matcher fix WORKED — T0 passed ×2 (`console alive ('t' -> OK)`) = console v4 re-proven alive on harness `c23497ba`. Then **T0r died**: `$CON read 0x1C100 0x100` (ONE 256-byte read) → `timeout: got 0 of 256 bytes`, and the next helper call failed `ENOENT /dev/ttyACM0` — the port had VANISHED. dmesg: `usb 1-6: USB disconnect, device number 106` → new device 107 ~220 ms later = **radio-side USB death during the big console TX** (user re-plugged; an earlier identical disconnect preceded the run).

**Root cause (static, exact):** `work/ch45/console.c` line 37 — the `wr()` helper is a SINGLE-SHOT `cdc_write_data(0, a, n)` call (`((void(*)(u,u,u))0x01E5BEF2)(0, a, n)`), and the `r` handler accepts `l <= 0x400` and transmits the whole response in that one call. A 256-byte response = one 256-byte `cdc_write_data` = the **ch.44 §44.17/§44.14 hardware-confirmed crash class** ("256 B chunk + ZLP path = crash class AVOID"; v6/v7 died at 256 B read-or-TX). The console had only ever been field-exercised with tiny responses (T0 `OK`, write `OK`) — this was the first large read. The RX/TX primitives themselves are fine; the failure is response-length-specific.

**Fix applied (card side, no reflash):** `ring()` in `work/ch47_harnessc.sh` now reads the ring in **16 chunks of 16 B** (8×... 16 reads of `0x1C100+off` len 16) + the 1 B pointer read, each with 1 retry, 0.2 s spacing, and a per-chunk `note_fail ringXX` on double failure (`--` marker in the dump so the rest still flows). 16 B sits inside the FIELD-PROVEN safe TX zone (≤24 B: ch.43 hello 22 B strings, ch.44 v8 `TX(0x66C0,24)`); 64 B was the flaky press-context size, 256 B the crash size. P3's RAM snapshot already uses small reads (1–8 B) — unaffected. `bash -n` clean.

**DEFERRED firmware follow-up (console v4.1):** make `wr()` chunk the TX (≤16 B per `cdc_write_data` call, loop until n sent) so ANY read length up to 0x400 is safe from the card/helper side; needs the clang+ld rebuild + oracle + sim + suites + reflash cycle — only worth it if chunked card reads still misbehave or large reads become routine.

**Radio health after the disconnect:** UNVERIFIED — a crash/reboot would likely zero the RAM ring (baseline unaffected: it reads empty either way) and could have disturbed BT state; the re-run card's T0+P1 answers this. The disconnects are NOT cable flake: two independent 256-byte reads each killed the port while 2-byte pings succeeded seconds before = payload-size-dependent, radio-side.


## §47.9 FIELD RUN 3 2026-12-13: ★ HARNESS PASS IN SUBSTANCE — LOGGER PROVEN on hardware; `02 01` button record captured; Jabra routes as 0x04

**Run** (log `work/logs/ch47_harnessc_card_20261213_092107.txt`, 151 lines, harness `c23497ba…` on the radio). User report + log fully analyzed 2026-12-13.

**Results against the card ladder:**
- **T0 PASS ×2** — console v4 field-proven a THIRD time (§47.8a substring fix holding).
- **T0r ring baseline:** region `0x1C100..0x1C1FF` = uninitialized RAM garbage (not FF/00 — the region was verified *unused*, never *zeroed*), **pointer @`0x1C178` = `0x7E` = garbage at boot**. All 16 chunked reads delivered — the §47.8b chunking works (zero chunk failures).
- **P1a = n (card STOP-class, over-strict):** Jabra did NOT connect natively on the radio cold boot; the user power-cycled the JABRA and it then connected. Cause is Jabra-side/external (the Jabra's own page = an incoming join the radio accepts per stock), NOT a harness defect — but the radio's own boot-reconnect landing remains untested this run.
- **P1b:** none (no button auto-connect, no freeze, no reboot — correct for an engine-free image).
- **P1 ring:** pointer `0x7E → 0x80` = **+2 = exactly ONE connect event** (the Jabra join). At garbage offset 126 the record wrote `0x1C17E` — padding, outside the nominal 60-slot window; the pointer advance is the ironclad proof of the write.
- **P1c:** routing `0xB464` = **`0x04`** — ★ NEW CLASSIFIER FACT: the Jabra routes as **0x04**, not the 0x03 the card expected. Mailbox `0x1A5F1` = `34 73 e2 4b 5c 74` = Jabra BD_ADDR `74:5C:4B:E2:73:34` LE — **the card's mailbox-zero check was mis-specified**: the stock stack OWNS `0x1A5F1` (re-dial staging); its content = exactly this boot's dialed/joined device; RAM was power-cycled so no JK-19 residue was possible. Stock-consistent, not a defect.
- **P2 (button menu-Connect):** connected, evicted the Jabra (expected stock single-device policy). Ring: pointer `0x80 → 0x82` = +2 = second event, and ★ **VISIBLE RECORD `02 01` @`0x1C180`** (offset 128) = tag 0x02 + routing 0x01 (accessory/SPP) = **THE BUTTON CONNECT EVENT — LOGGER PROVEN ON HARDWARE**. P2b keying = yes; P2c mic = TID-PTT; P2d RX = radio speaker (all stock-consistent with button-as-current).
- **P3 RAM snapshot:** `0xB464` = `0x01` (button current ✓ matches the `02 01` record); mailbox = Jabra addr (stable); `0x1A5CA` = `0x20` (conn record 1 inuse ✓); `0x1A5E6` = `0x00` (record 2 clear — exactly ONE link up = button, Jabra evicted ✓); SPP cb `0x1A740` = `dc 37 21 00 40 01 00 00` (active); app handle cell `0x10372` = `00 00 0c 00`; `0x1C010` = garbage (no engine state cell on this image — expected).
- **P4: ALL y** — 10 min zero freezes, BT-PTT keys with the Jabra up, normal PTT fine.

**Verdict: HARNESS PASS in substance.** The card's own verdict line said "FAILS: P1a,P1c,P1d" but every flagged item is a card-expectation artifact, not a harness failure: P1a = Jabra-side timing; P1c = records landed at overflow offsets (garbage boot pointer) + expected-routing wrong; P1d (mailbox) = mis-specified check. The harness's actual goals are MET: console v4 field-proven ×3; **the TBH ring logger fires on every connect-complete** (pointer +2 per event, twice); the first live TBH record (`02 01`, the button) is captured and readable; the RAM read/write channel works end-to-end (P3).

**User-reported anomalies, explained:**
1. **Late P1c data** ("data comes after I hit enter on the A: line"): card ask/print ordering — the routing/mailbox reads execute AFTER the prompt is answered; serial buffering makes them look late. Cosmetic; values correct.
2. **One USB reset mid-card, zero effect on any query result:** benign one-off (host xhci hiccup or a one-off radio USB glitch). NO chunk failures logged anywhere = distinct from run-2's payload-size-dependent 256 B crash class (§47.8b). Watch for recurrence.
3. **Records outside the nominal ring:** boot pointer garbage (`0x7E`) ⇒ first records wrote to padding `0x1C17E`/`0x1C180` instead of slots `0x1C100+`. Writes harmless (region unused); the u8 pointer self-wraps (offset 254→0), so after ~65 events records self-correct into the nominal window; the card reads the full `0x1C100..0x1C1FF` so records are always captured — the "unsure" answers were display/recognition issues, not logger failures.

**Known limitations → v2 backlog:**
- (a) Ring/pointer NOT initialized at boot — card-side fix: locate records by pointer or scan for `0x02` tags across the whole window; firmware-side option: guard pointer ≥120/odd → 0 in the ltbh stub if bytes allow.
- (b) Card's mailbox-zero check mis-specified (stock owns `0x1A5F1`) — fix the card line.
- (c) P1a Jabra-native landing still untested (needs a run where the Jabra pages the radio at its own power-on without user intervention, or a radio boot-reconnect observation).
- (d) Expected-routing table: **Jabra = `0x04`** (not 0x03); button = `0x01`; teardown sentinel `0xF0` (unchanged, not yet observed live).

**DATA FOR JK-2x (the harvest this run was FOR):** Jabra routes as **0x04**; button **0x01**; button-connect with the Jabra up evicts stock (single-device policy); keying works with the button as current on the clean base; conn-record layout confirmed live (rec1 inuse bit @`0x1A5CA`=`0x20`, rec2 @`0x1A5E6`). The ring + console now give the two-device effort a real data channel instead of LED-guessing.

## §47.9a CH.47 V2 2026-12-13: card-side ring locator SHIPPED — firmware guard DEFERRED, NO reflash (card runs on `c23497ba`)

**Scope decision (user directive "1 followed by 3", step 1):** v2 = CARD-SIDE ONLY. The run-3 "unsure" class (records landing at overflow offsets the question wording couldn't guide the eye to) is fixed by automatic record location; the optional firmware pointer guard is DEFERRED because it would need a rebuild + bootloader reflash BETWEEN steps 1 and 3 — the user wants to execute the card next, and the card-side locator makes the guard unnecessary for observation.

**New helper `work/ch47/ringread.py`** (stdlib-only, platform-independent): reads the whole ring window `0x1C100..0x1C1FF` in 16×16 B chunks through `work/ch45_console.py` (16 B = the field-safe TX size, §47.8b; 3 tries/chunk, retry spacing, per-chunk failure exit 1), parses the helper's hexdump lines (regex anchored on the address+hex columns, ASCII column never leaks — unit-tested against a REAL run-3 log line), prints its own hexdump + the pointer (window offset 120 = `0x1C178`), and in `--diff` mode reports every changed byte vs a baseline file: changed count, pointer old→new with the event count `((new-old)&0xFF)//2`, and decodes every changed even offset whose new byte == `0x02` as a TBH record (`ROUTE = {0x04: Jabra/HFP, 0x01: accessory/SPP button, 0xF0: teardown}` + absolute VA). `--save` writes the raw 256 B baseline (T0r). Offline unit tests ALL PASS: line parse on the real field-log line (exactly 16 B), short-line parse, hexdump round-trip, and the EXACT run-3 scenario (old ptr `0x7E`; window `+02-04@126`, `+02-01@128`, ptr `0x82`) → "pointer 0x7E -> 0x82 (+4 = 2 event(s))" + both records decoded at `0x1C17E`/`0x1C180`; no-change path → NO CHANGE.

**Card `work/ch47_harnessc.sh` rewired (3 edits, `bash -n` OK):** `RINGREAD` variable + fresh baseline `/tmp/opencode/ch47_ring_base.bin` per run (`rm -f` at start); the old bash 16-chunk `ring()` replaced by `ring_save()` (`--save`, called once at T0r) + `ring()` (`--diff`, called at P1/P2); everything else untouched (T0 substring matcher, P0 prep, P1a/P1b/P1c, mailbox informational, P2 probes, P3 snapshot, P4 sanity, corrected verdict ladder). `ringread.py` compiles clean.

**Firmware guard (deferred, design recorded):** the needed instruction form EXISTS — `tools/isa/pi32v2.md` line 723, `if (rXxx >= imm) goto` (10-bit imm, 9-bit disp, 4 B). A `ptr >= 120 or odd → 0` guard in lapp costs ~4–6 B of the 10 B pfcave-bottom slack (58 B used of 68 B); lapp currently only self-heals ODD pointers (run-3's `0x7E` was even). logger.o = JieLi clang ELF machine 0xF1; the exact build command is not re-derived here — needed only if/when the guard is implemented (next natural rebuild = whenever another firmware change rides along).

**Consequence for step 3:** NO reflash. The user executes `bash work/ch47_harnessc.sh` on the CURRENT harness image `c23497ba`; T0r auto-saves the baseline, P1/P2 print decoded TBH records automatically. Verdict data then feeds step 2 (JK-2x design). UNTESTED (card v2 wiring) → run verdict extends §47.9.

## §47.9b FIELD RUN 4 2026-12-13: ★ HARNESS PASS — LOGGER FULLY PROVEN, v2 locator auto-decoded BOTH events (log `work/logs/ch47_harnessc_card_20261213_142740.txt`)

**The v2 card-side locator (`ringread.py`) delivered exactly what run-3 could not.** T0 PASS ×2. **P1 (Jabra join):** pointer `0x7E→0x80` (+2 = 1 event) + **`TBH RECORD @0x1C17E: 02-04 (Jabra/HFP)`** auto-decoded. **P2 (button menu-Connect):** pointer `→0x82` (+4 = 2 events) + **`TBH RECORD @0x1C17E: 02-04` + `@0x1C180: 02-01 (accessory/SPP button)`** — both connect-complete events captured and labelled automatically. Routing `0xB464` = `0x04` (Jabra) at P1c, mailbox `0x1A5F1` = Jabra BD_ADDR LE (stock-owned). P2b keying **y**, P2c mic **TID-PTT**, P2d RX **radio speaker**. P3 snapshot: `0xB464=0x01` (button current), rec1 inuse `0x20`@`0x1A5CA`, rec2 clear `0x00`@`0x1A5E6` (one link = button), SPP cb `0x1A740=dc 37 21 00 40 01 00 00` active, handle `0x10372=00 00 06 00`. **P4 all y** (10-min soak, zero freezes, BT-PTT keys, normal PTT). **VERDICT: HARNESS PASS — fully proven.**

**The card's `FAILS: P1a,P1b,P1c` line is ALL FALSE (expectation artifacts, not defects):**
- **P1a n** — Jabra did NOT reconnect on radio boot (2nd consecutive run); user power-cycled the JABRA and it then joined (incoming page, radio accepts). Jabra-side reconnect timing, NOT a radio/harness defect (the harness BT stack is untouched stock). Radio's own boot-reconnect landing remains untested while the Jabra's page is slow.
- **P1b false positive** — the user's answer "jabra powercycled than it got autoconnected" hit the card's `*autoconnect*` matcher branch (which means BUTTON auto-connect); it referred to the JABRA. Matcher/wording bug, not a real auto-connect (impossible on an engine-free image).
- **P1c "unsure"** — the user answered unsure even though the tool had JUST printed `pointer 0x7E -> 0x80 (+2 = 1 event(s))` + `TBH RECORD @0x1C17E: 02-04`. Question wording, not a logger failure.

**86-byte diff noise = P0 power-cycle RAM randomization.** The T0r baseline is captured BEFORE the P0 power-cycle (radio off with Jabra up → cold boot for P1); a cold boot re-randomizes unused RAM, so most of the 256 B window differs from baseline. The P1→P2 diff (NO power-cycle between) is clean: only the pointer byte + the 2 record bytes changed. **The signal is the record decode + pointer delta, NOT the raw changed-byte count.** (Card note to add: post-power-cycle changed-count includes RAM randomization.)

**One-off USB drop after the P2 ring read (user observation).** The P2 read+diff COMPLETED fully (all 16 chunks + pointer + both records in the log), then the port dropped once and re-enumerated; everything after (P2b/c/d, all 7 P3 reads, P4) worked; radio healthy (P4 all y). This is the **2nd run with a one-off USB drop** (run-3 also had exactly one, zero effect) — distinct from run-2's REPRODUCIBLE 256 B crash class (§47.8b; all reads here are 16 B chunks, data intact). Verdict: transient host/radio USB hiccup, benign so far, WATCH item. If it recurs: correlate `dmesg` timestamps with the card log + check whether it always follows the heaviest BT-activity window (button connect + Jabra evict).

**Card v3 fix backlog (concrete, for the next card run):** (1) **P1b matcher** — drop the bare `*autoconnect*` branch (it fired on a Jabra answer); use `*button*` for the button-auto-connect case + a `*` unclear-answer fallback; reword the question to `(none/freeze/reboot/button-autoconnect)`. (2) **P1c routing reads ordering** — the `0xB464` + mailbox reads currently run AFTER the `ask` keystroke, so the dump only prints after the user presses Enter (the user's exact confusion: "I only see the dump output when pressing enter"); MOVE the two reads BEFORE the question and reword to "routing 0xB464 above = ? (expect 0x04 Jabra / 0x01 button)". (3) **P1c record question** — reword to "the ring tool above printed 'TBH RECORD' — did it? (yes/no)"; optionally auto-derive P1c from a machine-readable `ringread.py` marker (deferred). (4) Add the power-cycle-diff note to the T0r/P1 section.

**Data locked for step 2 (JK-2x design):** Jabra join = `02-04` @`0x1C17E`; button connect = `02-01` @`0x1C180`; pointer arithmetic `+2`/event confirmed live; button-connect with Jabra up EVICTS the Jabra (stock single-device policy); keying works button-current on the clean base (P2b y, 2nd run); mic = TID-PTT, RX = speaker (the goal wall — audio not bound to Jabra when the button is current); conn-record layout live-confirmed (rec1 inuse `0x20`@`0x1A5CA`, rec2 `0x00`@`0x1A5E6`). UNTESTED→ this run IS the test; harness + logger + console + RAM channel all FIELD-PROVEN.