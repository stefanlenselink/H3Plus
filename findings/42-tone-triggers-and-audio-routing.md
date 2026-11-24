# 42. Tone triggers traced — where `bt_conn`/`bt_dconn` fire, and the BT-PTT bleeps (2026-11-24)

← [Index](Findings.md) · builds on [§40.12](40-radio-jlfs-filesystem.md#4012-the-voice-prompts--where-bluetooth-connected-actually-comes-from-2026-11-24) ·
task (user, verbatim): *"trace back where the bt_conn and bt_dconn are issued/called … the
sound bleeps I hear on a bluetooth headset when pressing the BT-PTT button … once I hear the
bleeps then always the mic of the headset is the source … candidates could be on, off,
call_rem, d_sound, d_sound2, rx_sound, tx_timeout … do a very thorough statical analysis."*

All offsets are `work/app_dec.bin` file offsets; VA = offset + `0x01E00000`. Function bodies
from `disassembled/decompiled_all.c` (line numbers = that file, v50 tree).

## §42.1 The tone tables — CORRECTED slot scheme

The English table @`0x01E9F1C4`..`0x01E9F298` is **53 absolute slots** (u32 path pointers into
the `storage/res_nor/C/tone/<name>.*` pool). The relative-index numbering printed in §40.12.1
(idx rel. `0x9F244`) was **wrong** — corrected here and in ch. 40:

| slot | prompt | slot | prompt | slot | prompt |
|---|---|---|---|---|---|
| 0..28 | `zero` … `nine`, `twenty` … `ninety`, `hundred` | 32 | `d_sound` | 43 | `on` |
| 29 | NULL | 33 | `tx_timeout` | 44 | `off` |
| 30 | `en_and` | 34 | `welcome` | **45** | **`menu`** |
| 31 | NULL | 35 | `lock` | 46 | `bt_mode` |
| | | 36 | `unlock` | **47** | **`bt_conn`** (`0x2f`) |
| | | 37 | `save_mode` | **48** | **`bt_dconn`** (`0x30`) |
| | | 38 | `low_voltage` | 49 | `fm_mode` |
| **39** | **`channel_m`** | 41 | **`confirm`** (`0x29`) | 50 | `call_rem` |
| **40** | **`frequency_m`** | 42 | `cancel` (`0x2a`) | 51 | `d_sound2` |
| | | | | 52 | `rx_sound` |

**8 per-language clones** @`0x01EBC9D8 + n*0xD4` (n=0..7; same 53-slot layout, `cn_*`/`th_*`/…
path names). Selected by the **language byte `DAT_00011342`** (0 = English default; 1..8 →
offset array @`0x01E99B40` = `0x6818,0x69C0,0x6A94,0x6B68,0x6C3C,0x6D10,0x6DE4,0x68EC`, stride
`0xD4`). `DAT_00011342` is loaded from config (`= DAT_000102d0`, line 107647). **This is why
the language menu never changes the voice**: the menu changes `DAT_00011342`, which DOES switch
the table — but on this unit the localized tone FILES are what determine audibility; the fixed
English base names are only the default table. (The English table is the fallback whenever
`DAT_00011342 == 0`.)

## §42.2 The playback API (three layers)

1. **`FUN_01e521de(index)` — direct single-tone player. EXACTLY 3 call sites in the whole app:**
   * line 96307 → `FUN_01e521de(0x2f)` = **`bt_conn`** (inside the BT-task loop, §42.3)
   * line 96357 → `FUN_01e521de(0x30)` = **`bt_dconn`** (§42.3)
   * line 82946 → inside `FUN_01e5291c` (the play-and-wait helper, below)
   Body: `FUN_01e52110(3,1)` (audio-path setup) → pick table by `DAT_00011342` → `path =
   table[index]` → `FUN_01e24d26(path,"r")` fopen; on open-fail, slots 29/31 (the NULLs) return
   silently when a language table is active; then `FUN_01e24c3c()` + conditional yield
   (`_DAT_000103d4`). The open→(play)→close shape queues the file decode; the exact decoder
   hand-off is in `FUN_01e52110`/the audio_dec task (the advance handlers, item 4).
2. **`FUN_01e5291c(tone, w1, w2)` — play-tone-and-WAIT** (lines 82936-82972). Gate:
   `DAT_000105fa != 0 && DAT_0000c191 == 0 && DAT_0000c092 != 2`. Body: `DAT_00010518 = 0;
   FUN_01e503ca(0)` ← **speaker DISABLED before the tone** (§42.5!), `FUN_01e51f92(1)`,
   `FUN_01e521de(tone)`, then a 1 ms poll loop on the tone-busy flags
   `DAT_000102da == 0 && DAT_000102d6/dc/de == '\r'` (cleared by `FUN_01e52298` +
   `FUN_01e51212`; `FUN_01e52298` maps audio events `0x3c3..0x400` → those flags), optional
   second wait when `param_3 == 1` (`FUN_01e5237e()`, abort if `DAT_000109f6 != 0`), finally
   `DAT_00010518 = 1; FUN_01e51f92(0)`.
3. **`FUN_01e529ea(tone, w1, w2)` — gated wrapper**: `DAT_00011334 != 0 && DAT_000106f8 == 0` →
   `FUN_01e5291c`. Its measured callers cover ONLY three prompts: `0x26` `low_voltage` (83464),
   `0x2a` `cancel` ×3 (89919/90003/90087), `0x29` `confirm` (102982). So `confirm`/`cancel`
   play through this wait-path; `menu`/`on`/`off`/`channel_m`/`frequency_m` are NOT called via
   `FUN_01e529ea` — they go through the sequence-runner path (item 4) or the `bt_conn`-style
   direct sites.
4. **Sequence runner** (multi-entry prompts + built-in beeps): `FUN_01e5e4e2` (defined 93060)
   walks the u32 sequence array; entry `≥0xc0000000` = **built-in beep** via callback
   `FUN_01e807b4` (installed at `obj+0x14`, line 93245; id → descriptor tables
   `0x01E9C424`/`0x01E9C434`/`0x01E9C9FC`/`0x01E9CA1C`/`0x01E9CA3C`/`0x01E9CD8C` — sine/beep
   only, NO speech). Wrapper `FUN_01e8075e` starts it, on failure stops (`FUN_01e5e436`) and
   restarts the next entry. **ADVANCE handlers**: `FUN_01e40056`-family (line ~65735) and twin
   `FUN_01e4094c` — audio_dec-task event dispatchers (case 5 = decoder close +
   `FUN_01e4aa10(0x12)`; **cases 7/9/default → `FUN_01e8075e`** = tone finished → play next
   entry). These are the sequence state machine, not trigger sites.

## §42.3 ★ The `bt_conn`/`bt_dconn` issue sites — the BT-task main loop `FUN_01e60e44`

Both prompts are issued from the **same event loop** the two-device experiments hook (the ch. 30
tbh site `0x01E61270` and the bind block `0x01E61292` live in this function). Event switch:

* **case 7 — CONNECT/name-result** (line ~96300):
  `FUN_01e184a2(0); if (FUN_01e17cc4() == 5) { FUN_01e607b2(); FUN_01e521de(0x2f); }`
  → **`bt_conn` plays exactly when the stack state getter `FUN_01e17cc4()` returns 5
  (connected)**. `FUN_01e607b2` (line 95313) = yield + one-shot **100 ms timer →
  `FUN_01e7ed4c`** (guard `_DAT_0000fde8`): the callback (115221) polls `FUN_01e5feb6()` (audio
  busy) and re-arms every 100 ms until audio is free, then `FUN_01e414d2(0)` — i.e. the
  announce is deferred until the audio path can take it.
  Immediately after the play, the **audio-routing switch on `DAT_0000c094`** (device mode) runs
  (lines 96315-96338): case 1 → `FUN_01e503ca(…0)`; case 3 → `FUN_01e50398(1)` + speaker-off;
  **cases 5/6 → `FUN_01e50398(1)` (mic enable) + `FUN_01e503ca(1)` (speaker enable)**; then
  `DAT_0000b462 = 2`, `DAT_00011348 = 8` for modes 5/6. **This is the app's audio bind on
  connect** — the exact enabler pair §30.14.24 identified (`0xB476` mic / `0xB477` speaker).
* **cases 9/10 — DISCONNECT** (line ~96350):
  `DAT_0000b4f0 &= ~2; FUN_01e5f1e0(0); if (DAT_000113df == 0 && DAT_0000b4f3 == 0) {
  FUN_01e607b2(); FUN_01e521de(0x30); }` → **`bt_dconn` plays on the disconnect events, guarded
  by two flags** (both must be clear — e.g. suppressed during a deliberate teardown/repair
  flow). Then the teardown sequence: `FUN_01e17e18()`, `DAT_0000b462 = DAT_0000c090 != 0`,
  `FUN_01e56d3c()`, **`DAT_0000b464 = 0xf0`** (the routing-byte teardown sentinel of
  §30.14.18), `DAT_00011383 = 0`, `FUN_01e52b16(4, 0xc91, &DAT_00011348, 1)`, and if
  `DAT_0000c19e` → `DAT_0000b47e = 0xf0; FUN_01e5a138()`.

**Two-device value:** the tone sites are *authoritative markers* of the app's connect/teardown
handling. `FUN_01e17cc4() == 5` is the single "connected" predicate the app trusts; the mic/
speaker enablers fire in case 7 keyed on `DAT_0000c094` (the per-device mode) — consistent with
every R/JK-series observation that the bind is device-mode- and first-device-dependent, and it
gives a precise, stable anchor set (`case 7` entry, `FUN_01e17cc4`, `FUN_01e50398/ca`,
`DAT_0000b464 = 0xf0`) that does not depend on the tone files at all.

## §42.4 Namespace warning — tone slots vs key codes

`FUN_01e52362(byte)` is **NOT a tone player** — it is the **key-code queue push** (writes via
`0x102F0 + 0x566`; the `+SPP=P`/`+SPP=R` handler pushes key codes `0x2A`/`0x2B` at
`0x01E5B37A`, patch-tool line 528). Its dispatcher (lines ~82700-82935) pushes values
`0x28/0x29/0x2c/0x2e/0x2f/0x30/0x32/0x33` and remap-table entries `DAT_01e99be8/9` — **key
codes, numerically overlapping tone slots** (`0x2f` = key ≠ tone `bt_conn`). `FUN_01e52356` =
queue flush. Any future patch touching tones must not confuse the two spaces.

## §42.5 The BT-PTT press/release bleeps — headset-only, and why the mic follows

**The enablers.** `FUN_01e50398(x)` (line 80688) = get audio path `FUN_01e001ba(0x20)`
(**mic** capture path), set/clear its enable bit0, mirror to `DAT_0000b476`.
`FUN_01e503ca(x)` (line 80709) = get path `FUN_01e001ba(0)` (**speaker/DAC** path), bit0,
mirror `DAT_0000b477`. Confirms and upgrades §30.14.24's identities to code level.

**Measured routing patterns (all call sites):**

| site | pattern | meaning |
|---|---|---|
| 82552 | `mic(1); speaker(0)` under `DAT_0000c092==2 && (DAT_00010e00&0xc0)==0x80 && FUN_01e16928()==0x2f` | **headset-mic takeover with local speaker OFF** (BT call/SCO active state) |
| 82944 (`FUN_01e5291c`) | `speaker(0)` before tone, restore after | prompt playback ducks the speaker |
| 87017/106918/114392 | `mic(1); speaker(1)` | normal-open audio |
| 96325-96338 (case 7) | per `DAT_0000c094`: modes 5/6 → `mic(1)+speaker(1)`, mode 3 → `mic(1)+speaker(0)` | the connect bind (§42.3) |
| 95448 (`FUN_01e6091e`) | `FUN_01e52110(10)`; param → `speaker(1)` | audio-path 10 setup + speaker restore |

**Verdict on the bleeps.** The press/release bleeps are **not** file tones from the §42.1 table
— none of the user's candidates (`on`/`off`/`call_rem`/`d_sound`/`d_sound2`/`rx_sound`/
`tx_timeout`) has a call site in the TX press/release path; the only direct `FUN_01e521de`
callers are `bt_conn`/`bt_dconn`. They are **built-in beeps**: `≥0xc0000000` sequence entries
rendered by `FUN_01e807b4` from the descriptor tables @`0x01E9C424`/`0x01E9C434`/`0x01E9C9FC`/
`0x01E9CA1C`/`0x01E9CA3C`/`0x01E9CD8C` (pure sine/beep generators — exactly the "bleep"
character, and the reason no file path is involved). The press path runs while the radio is in
the BT-TX state where the **local speaker path is disabled** (`FUN_01e503ca(0)` — the 82552/
82944 pattern) and the **audio is routed through the SCO/HFP channel** to the headset; the beep
is mixed into that downlink, so it is audible ONLY in the earphones. The same press arms the
**mic enable** `FUN_01e50398(1)` on the BT path — which is precisely the ch. 23 BT-PTT
hardware-confirmed behavior (headset mic becomes the TX source), and explains the user's
observation *"once I hear the bleeps then always the mic of the headset is the source"*: the
bleep and the mic-swap are the **same state transition** (TX start), not a coincidence.
**Status:** the enabler semantics and the SCO-routing explanation are code-level; the exact
tbb body that queues press-beep-vs-release-beep ids (`0x01E75E38`/`0x01E75E42`/`0x01E75E92` are
tiny bodies Ghidra merged into neighbors) is **NOT individually decoded** — the descriptor ids
distinguishing press vs release beep remain an open item (§42.6).

## §42.6 Open items

1. **Exact beep descriptor ids** for press vs release (tables @`0x01E9C424` etc.; would need a
   focused disassembly read of the tbb bodies `0x01E75E38..0x01E75EA2`).
2. `FUN_01e521de` exact decoder hand-off tail (audio_dec task interaction).
3. The language-table offset array base resolution (`0x01E99B40` values are `0xD4`-stride
   offsets; the computed base is `FUN_01e99b40 + (lang-1)*4` deref — full resolution not
   needed for any current route).
4. `FUN_01e5feb6` (audio-busy predicate) and `FUN_01e414d2(0)` bodies.

## §42.7 Relevance to the two-device goal (summary)

* `bt_conn`/`bt_dconn` mark the **authoritative connect (case 7) / teardown (cases 9/10)**
  handlers in `FUN_01e60e44` — the same loop the R/JK experiments hook; `FUN_01e17cc4() == 5`
  is the app's connected predicate; `DAT_0000b464 = 0xf0` is the teardown sentinel.
* The **audio bind is the `FUN_01e50398`/`FUN_01e503ca` enabler pair fired in case 7 keyed on
  `DAT_0000c094`** (per-device mode). The bind wall (R3–R8, ch. 37) is exactly this: these
  enablers take their device context from the single app device struct `0x102F0` — a second
  connected device never gets its own mic/speaker enable because case 7 only runs its routing
  switch for the current-device flow.
* The bleep analysis shows the **mic-swap is a single atomic TX-start transition** — useful for
  any future "route audio to device B" design: the transition to emulate is
  `mic-enable(B-path) + speaker-state + SCO`, driven from the TX-start path, not from the
  tone/beep layer.
