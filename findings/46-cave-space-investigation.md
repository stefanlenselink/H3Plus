# §46 — Code-cave space investigation: how much room is there, really? (2026-12-11)

> **Status:** static analysis only — nothing flashed, nothing changed on the radio.
> Build base = `work/app_dec.bin` (v1.0.50 app plaintext, 802,784 B = `0xC3FE0`,
> VA base `0x01E00000` = flash `0x5000`). All VAs below are app VAs unless stated.
> Marked **[VERIFIED]** = proven this session from image bytes / code / oracle;
> **[INFERRED]** = reasoned from evidence; **[UNTESTED]** = needs hardware.

## §46.0 The question and the short answer

The project keeps hitting **"cave is too small"** errors: ch43 `--serial-hello`,
ch44 `--nor-dump`, ch45 `--serial-console`, the ch39 JK series and ch37 `--bind-c`
all fight over the one working code cave, and ch45 v4 had to **drop** its BT-name
capture purely to fit. The question asked: *is there other, external, shareable or
poolable cave space — or can firmware blocks be moved to enlarge the cave?*

**Short answer (deflationary but honest):**

1. **Internal flash is essentially fully allocated.** There are no large free runs
   left. Every "big zero region" candidate turns out to be **live data** (calibration
   records, strings, display buffers) — see §46.4.
2. **The famous "295 B window" is really only ~126 B of true free padding.** Its
   tail (`0x01EA77A0..0x01EA7849`, 169 B) sits **inside a live 40×40 display-image
   buffer**. It has worked for years only because the display blit never fires in
   normal field use. This is the chapter's central correction (§46.2).
3. **The only concrete internal gain** is relocating our *own* 68 B BT-PTT2 handler
   (§46.7 option 1) → ~194 B total. Everything else that would give real room is
   **RAM** or **external-NOR**-based, and both need further work (§46.7).

So: the cave cannot be meaningfully enlarged *inside the existing window*. The
growth options are RAM-backed or external-backed, not "find more zeros in flash."

---

## §46.1 Method and the verification gates

Tools used (all repo-standard, platform-independent):

- `tools/freespace.py` + a purpose-built census `work/ch46_cave_scan.py` —
  exhaustive zero-run census of v50 with (a) full-image 2-byte-aligned 32-bit LE
  **pointer scan** per run and (b) cross-version comparison.
- `work/full.lst` (19.5 MB v50 disassembly) and the Ghidra tree in `disassembled/`
  (`functions.txt` 6492 functions, `symbols.txt`, `decompiled/`, `strings.txt`).
- `tools/findva.py` (32-bit LE pointer / mov-immediate finder), `tools/xref.py`
  (call/goto xrefs), the upstream oracle
  (`PYTHONPATH=../pi32v2-isa python3 -m pi32v2isa disasm <hex>`), `tools/jl_sim.py`.

**A candidate run is only "free" if ALL of these hold:**

1. All-zero in v50.
2. **0 inbound 32-bit LE pointers** into the run (full-image scan).
3. **No Ghidra function / data label** covers it.
4. **The surrounding region is not live data** addressed by pointer — *this is the
   gate the census missed, and it is decisive* (§46.4).
5. (For code use) no **call-immediate** reference — the LE-pointer scan does *not*
   catch the 2-byte short-call form (§46.5, §46.6).

**Lesson learned the hard way:** gate 4. A run can have zero *target* references and
still be zero-filled fields *inside a live data section* whose other offsets are
addressed by pointer. "ptr=0" alone is **not** sufficient — always inspect the whole
region and references to *nearby* addresses.

---

## §46.2 ★ The central correction: the window tail is a live display-image buffer

The established cave (ch. 23 / ch. 37) is the ALLZERO run `0x01EA76DE..0x01EA7849`
(~364 B). The "hard end" `0x01EA7849` was assumed to be a data boundary. **It is
not** — it is an *internal* boundary inside a live graphics buffer.

### The image buffer

**[VERIFIED]** A 40×40 16-bit pixel image buffer spans **`0x01EA77A0..0x01EA8420`**
(3200 B = 40·40·2). Proof chain:

- `FUN_01e52f0c` (live — called from dispatcher site `0x01E53440` and from inside
  `FUN_01e7dece`) loads the buffer address with a 6-byte mov-immediate
  `c5 ff a0 77 ea 01` → `r5 = 0x01EA77A0` (oracle-confirmed), stores it, and calls
  `FUN_01e507cc(r0=0x2c, r1=0x1e, r2=0x28, r3=0x28, buf=[sp])`.
- `FUN_01e507cc` reads the buffer argument (`r5 = [sp+0x20]`) and loops
  `param_3`(40) rows × `param_4`(40) cols, consuming **2 bytes per pixel**
  (`lb.z [r6]`, `lb.z [r6+1]` → thunk `0x01e507c8` → indirect `func_0x02001634`),
  row stride `r10 = param_4·2 = 80`. It therefore reads exactly
  `0x01EA77A0 .. 0x01EA8420`.
- `FUN_01e4eddc` (called first in the sequence) issues **SSD1306-style LCD/OLED
  commands**: `0x2a` CASET, `0x2b` RASET, `0x2c` RAMWR with coordinate bytes —
  a graphics blit.
- **Geometry clincher:** `0x01EA77A0 + 3200 = 0x01EA8420`, which is exactly the
  Ghidra label `DAT_01ea8420`.

### The "f8 sea" is the image background, not free space

**[VERIFIED]** The ~2858 B region `0x01EA784A..~0x01EA8374` (histogram 48 % `0x00`,
37 % `0xF8`, 15 % `0xFF`, incl. a 44 B pure-FF run) that earlier looks like "fill"
is simply **the image's background pixels** (`0x00F8` = bg colour) inside the same
buffer. It has **0 inbound 32-bit LE pointers** because it is pixel data, not a
referenced structure — but it is *not* free.

### Corrected window accounting

| Range | Size | What it is |
|---|---|---|
| `0x01EA76DE..0x01EA7722` | 68 B | **our BT-PTT2 handler** (ch. 23 code) |
| `0x01EA7722..0x01EA77A0` | **126 B** | **true free padding** (zero, unreferenced, established ch. 23 cave) |
| `0x01EA77A0..0x01EA7849` | 169 B | **live image-buffer top** (blank/zero in stock; rows 0–2 of the 40×40 image) |
| `0x01EA7849` | — | the old "hard end" = internal blank-top→f8-bg transition *inside* the image |

So the working "295 B window" (`0x01EA7722..0x01EA7849`) = **126 B truly free +
169 B overlapping live image data.**

**[INFERRED] Latent risk (why it still works):** every recent patch (JK-2..13,
ch43/44/45, ch37) writes into `0x01EA77A0..0x01EA7848` = image pixels. The radio
behaves because **the display blit never fires in normal field use** — the top image
rows are never pushed to the panel, so the code bytes are never rendered. If the blit
*did* fire, the top ~2 image rows would show the patch bytes as pixels. This is a
**verification task**, not a proven-safe situation (§46.8).

> **Practical consequence:** the honest free budget of the existing cave is **~126 B,
> not 295 B**. Options that assume the full 295 B are over-optimistic by 169 B.

---

## §46.3 Full region map around the cave (v50)

**[VERIFIED]** via extent scan + function coverage + reference scan:

- **`0x01EA5000..0x01EAE800` (~36 KB) — graphics / RESOURCE DATA section.** Image
  buffers, value tables, f8/FF pixel content. The four "34-byte functions"
  `FUN_01ea6b20` / `FUN_01ea77a0` / `FUN_01eaa450` / `FUN_01eae2b0` are **not code** —
  they are 34-byte **data objects** whose addresses are loaded by mov-immediate
  (`r1=0x1EA6B20` @ `0x01E4EF3E`/`0x01E5339C`/`0x01E7DE64`; `r1=0x1EAA450` @
  `0x01E4EF54/64/78`; `r4=0x1EAE2B0` @ `0x01E533EC`; `r5=0x1EA77A0` @ `0x01E52F24`).
  Ghidra mis-detected them as functions because their addresses are referenced.
  **No cave space in this section** — the cave we use is a zero pocket inside it.
- **`0x01EB0000`** — `FUN_01eb0000`, first real code after the resource section.
- **`0x01EB0800..0x01EB3C00` (~13 KB) — LIVE DATA / CALIBRATION section** (see §46.4;
  this killed the biggest "new candidate").
- **`0x01EB3C00+`** — code resumes (`FUN_01eb3c00`, `FUN_01eb3fdc`, `FUN_01eb4f9e`,
  `FUN_01eb53f0`, `FUN_01eb576e`, `FUN_01eb5bb6`, `FUN_01eb5fd0`, …).
- **LED blob source `0x01EB6140`** — `0xCAF8` (51,960) B copied to RAM at boot. Per
  ch. 36 §36.8 this blob **IS the app's `.data` + RAM-code region** (lands at RAM 0,
  primitive VAs `0x180`/`0xDAA`/`0xDCC`/`0xE6C`/`0xF8E`). The flash copy stays as live
  source data — not a cave. **But it proves RAM-X execution works** (§46.7 option 2).
- **Tail `0x01EC2C97..0x01EC3FE0`** (image end) — strings (`jl_so…` @ `0x01EC2C9B`) +
  32-bit value tables (@ `0x01EC3000`). **Not free.**

---

## §46.4 Candidate verdicts — the "big zero regions" are NOT free

The census surfaced two large zero runs that looked like a jackpot. Both are dead:

### `0x01EB276A` (1196 B) and `0x01EB34EA` (1558 B) — LIVE DATA, reject

**[VERIFIED]** These sit inside the `0x01EB0800..0x01EB3C00` **live data/calibration
section**, proven by:

- **21 mov-immediate references into the region** — struct fields
  `0x01EB3B00/3B10/3B20/3B30/3B40/3B60/3B80/3B88/3B90/3BA8/3BC4/3C00/3C20/3C40`,
  plus `0x01EB0900` and `0x01EB3EE8`, loaded from live code at `0x01E14C3A`,
  `0x01E269A0`, `0x01E305CE`, `0x01E3BD2E`, `0x01E502A2`, `0x01E5A792`, `0x01E5EB78`,
  `0x01E606AA`, `0x01E75CB8`, `0x01E7D2C4`, `0x01E7D558`, `0x01E85906`, …
- **344 non-zero runs (2223 B) of record data** — repeating `10 a2` record patterns
  and `ff ff ff ff` empty slots (a structured table, not padding).
- The `0x01EB34EA` run is **immediately followed by ASCII `"82756913"`** (@ `0x01EB3AF4`,
  a serial/ID string); the `0x01EB276A` run is bounded by data `21 04 29 65 21 24`
  before and `FF FF FF FF` after.

The two big zero runs are **zero-filled fields inside a live data structure** — writing
code there would corrupt calibration/records. **Reject.** This is exactly the §46.1
gate-4 lesson: `findva` returned 0 hits *for the run start* (true — the run isn't a
pointer target), but the *surrounding region* is live data addressed by pointer.

### Tail `0x01EC2C97..0x01EC3FE0` — strings/metadata, reject

**[VERIFIED]** `findva(0x01EC2C97)` = 0 hits, but the region holds the `jl_so…`
string and 32-bit value tables — app tail metadata, not free space. **Reject.**

### `findva.py` reliability — proven by control test

**[VERIFIED]** `findva(0x01EB6140)` (the LED blob source) returns **2 hits** —
file `0x16A`→VA `0x01E0016A` and file `0x05D104`→VA `0x01E5D104` — exactly the two
`mov r1,#0x1EB6140` immediates. So **`findva` reliably catches mov-immediate
references** (it scans raw 32-bit LE bytes, catching both pointer-table entries and
the immediate bytes of 6-byte movs). Therefore a `findva` "0 hits" result *is* solid
evidence of no direct reference — but per §46.4 it does **not** prove a *region* is
dead, only that the *specific address* is not a target.

---

## §46.5 The `0x01EA76D2` blob + the "call into the cave" — dead data

The 12 bytes immediately before the cave, `21 04 42 08 52 8a 52 8a 39 e7 31 86`
(@ `0x01EA76D2`), were flagged as a possible live `call` into the cave nop-sled.

**[VERIFIED] Resolved — it is structural constant data, not code:**

- The 12-byte blob exists **identically in all 11 versions** (v50/x50 @ `0xa76d2`,
  v44 @ `0xa0812`, v45 @ `0xa0882`, x42 @ `0x9efc4`, x43 @ `0x9fc14`, x32 @ `0xbbb52`,
  x35 @ `0xbe13a`, x37 @ `0xbe932`, x39 @ `0xbf562`, x41 @ `0xc3e3a`) — a structural
  constant (six u16: `0x0421, 0x0842, 0x8A52, 0x8A52, 0xE739, 0x8631`).
- The last u16 `31 86` decodes (oracle + lst) as a **2-byte SHORT call, `call 204`**
  = target `(PC+2)+204` = `0x01EA77AA` (into the cave). **But the target is ZERO in
  every version** (v44 `0xa08ea`, v45 `0xa095a`, v50 `0xa77aa` all zeros) → the call
  path **never executes**. It is a coincidental encoding inside data, not a live
  reference. The bytes after the blob are zero in all versions.

**Tooling caveat (important):** `tools/xref.py` **misses the 2-byte short-call form**
(`31 86` = `call 204`) — it only scans 32-bit call/goto. `xref.py(0x01EA77AA)` returned
"0 site(s)" despite the real (dead) call at `0x01EA76DC`. **Do not trust `xref.py`
alone for short-call references**; pair it with an oracle decode of suspicious bytes.

---

## §46.6 Tooling notes and corrections (verified this session)

- **Oracle invocation:** `python3 -m pi32v2isa` fails (not on path). Use
  `PYTHONPATH=../pi32v2-isa python3 -m pi32v2isa disasm <spaced-hex>` (repo at
  `/home/stefan/h3plus/pi32v2-isa`), or `tools/pi32dis.py --upstream=../pi32v2-isa`.
- **`full.lst` mov-immediate rendering:** rendered as `rN = 0xADDR` (uppercase, no
  `#`, no leading `0x0`), e.g. `r1 = 0x1EB6140`, `r5 = 0x1EA77A0`. Grep for
  `= 0x0*1eb…`, **not** `#0x…` (the latter gives false 0-counts). 6-byte
  mov-immediate opcode prefixes: `c0 ff`=r0, `c1 ff`=r1, `c3 ff`=r3, `c4 ff`=r4,
  `c5 ff`=r5, `c7 ff`=r7, `c8 ff`=r8, `c9 ff`=r9 (form `cN ff <imm32-LE>`).
- **`xref.py`** misses 2-byte short calls (§46.5).
- **`findva.py`** catches mov-immediates (control-proven §46.4) but only proves
  *target* references, not *region* liveness (§46.4).
- **`work/ch46_cave_scan.py`** (census script, kept in `work/`): its cross-version
  "stability" gate is a **false-negative source** — the x* images have different
  layouts (x32–x41 = 876–909 KB, v44/v45 = 761 KB, v50 = 802 KB), so same-offset
  comparison is meaningless. (`x50_app_dec.bin` is byte-identical to `app_dec.bin`
  over the common 802,784 B — its "ALLZERO" column is trivially redundant.) The
  correct gate is **v50-internal**: zero + 0 inbound pointers + no function coverage
  + **surrounding-region liveness check** (§46.1 gate 4).

---

## §46.7 Where could MORE cave space come from? (the options)

Internal flash is full (§46.3–§46.4). The realistic avenues, best-first:

### Option 1 — Relocate our own BT-PTT2 handler: **+68 B → ~194 B** (near-term, low risk)

The BT-PTT2 handler (ch. 23, **our** code, hardware-confirmed) occupies
`0x01EA76DE..0x01EA7722` (68 B) at the *bottom* of the cave run. Moving it elsewhere
frees its 68 B, extending the true-free window from 126 B to **~194 B**.

- **Mechanism:** `tools/jl_rt_asm.py` — the byte-exact asm round-trip route,
  **hardware-proven** (ch. 32 §32.11, marker-image PASS).
- **Cost:** update the handler's tail redirect + every caller xref (remember the
  short-call form `xref.py` misses, §46.5), then re-run oracle + `jl_sim` + both
  suites. It is our own code, so no vendor xrefs are involved.
- **Verdict:** the only *concrete* internal gain available now. Marginal (+68 B) but
  real, and it also moves us *further* from the image-buffer tail (§46.2), reducing
  the latent display risk.

### Option 2 — RAM cave (most promising *new* space) **[UNTESTED — needs a RAM map]**

**[VERIFIED]** RAM-X execution works: the vendor itself copies `0xCAF8` B from flash
`0x01EB6140` to RAM at boot and executes from RAM (the LED blob *is* the app's
`.data` + RAM-code region, ch. 36 §36.8). So "copy a cave routine to RAM, execute
there" is a proven pattern on this chip.

- **Blocker:** the RAM map is **not yet located**. The LED blob occupies RAM
  `0x0..0xCAF8` (= the app's own data/code); structures referenced in findings live
  above it (e.g. timer pool `0xFFB0`, BT struct `0x102F0`, scratch `0x1C040`), but
  **which RAM blocks are free is unknown.** `findings/24` only records `PSRAM = 0`
  (PSRAM not used). A linker script / memory map for the exact br23 H3+ build would
  settle it (the SDK forks under `work/sdk-forks/` have `.ld` files for other boards —
  a starting point, not authoritative for this image).
- **Shape of a RAM cave:** a small stub in the 126 B true-free window copies a larger
  routine from flash (or external NOR) to a free RAM block and jumps to it. The stub
  must fit the tight window; the *payload* gets effectively unlimited room.
- **Verdict:** highest-value avenue **if** free RAM exists. Next step = pin the RAM
  map (linker script / RAM-usage scan), not more flash hunting.

### Option 3 — External-NOR RAM-copy loader (big external prize) **[UNTESTED — complex]**

**[VERIFIED]** There is a 16 MiB **external SPI NOR** (res_nor/fat_nor), with
**~12.5 MiB erased** beyond `0x905000` (ch. 40 §40.14, from the v11.2 full-chip
capture `work/ch44_nor_cap11_2.bin`). Reads work via the proven `_norflash_read`
@ `0x01E4C386` (`r0=addr, r1=buf, r2=len, r3=cache=0`; ch. 44 field-proven).

- **Shape:** store a large routine (or a whole alternate code block) in the erased
  external-NOR space; a small stub reads it into free RAM (Option 2's RAM target) and
  executes it. This decouples "how much code" from the internal cave entirely.
- **Cost/risks:** needs a RAM target (Option 2 blocker), a loader stub in the tight
  window, and care that the external NOR is not XIP-mapped in a way that conflicts
  (currently it is driver-read-only via `_norflash_read`; write/erase ops in the
  device table @ `0x01E934A4` are **unverified**). Complex, multi-stage.
- **Verdict:** the only route to *large* additional code space, but the most work.
  Sequel to Option 2 (same RAM target needed).

### Option 4 — Share/reuse the display-image buffer: **RISKY, not recommended blind**

The 3200 B image buffer `0x01EA77A0..0x01EA8420` is referenced by live display code
but **empirically never blitted in the field** (§46.2). It is *tempting* to treat its
blank top (or the whole buffer) as shareable cave space — **but that is a gamble**:
if any UI path ever fires the blit, the rendered image corrupts. This should only be
considered after **proving the display is unused on this model** (trigger-test, §46.8).
Even then it is fragile across firmware versions. **Flagged, not recommended.**

### Option 5 — Relocate vendor code/data blocks: **expensive, last resort**

`jl_rt_asm.py` is hardware-proven, so moving a *vendor* block to create a contiguous
run is technically possible. But every move requires updating all caller xrefs —
including the 2-byte short-call form that `xref.py` misses (§46.5) — and re-validating.
High effort, high regression risk. **Last resort only.**

---

## §46.8 Recommendations and verification tasks

1. **Treat the existing cave as ~126 B true free**, not 295 B. Audit any option that
   assumes the full window; the tail `0x01EA77A0..0x01EA7849` is live image data.
2. **Verification task [UNTESTED]:** confirm the display blit never fires in normal
   use. Cheapest probe: use the ch45 console (`w` RAM-write) or a debug build to
   *force* `FUN_01e507cc` / trigger the UI path that calls `FUN_01e52f0c`, then check
   the panel for garbage in the top image rows. Until proven, the §46.2 patches are
   "works-by-luck," not "proven-safe."
3. **If more room is needed, chase RAM, not flash.** Next concrete step = pin the
   br23 H3+ RAM map (linker script / RAM-usage scan) to find a free block → enables
   Option 2 (RAM cave) and unblocks Option 3 (external-NOR loader).
4. **Do not** use the `0x01EB0800..0x01EB3C00` "zero region" or the tail as cave
   space — both are live data (§46.4).
5. **Quick win if desired:** Option 1 (BT-PTT2 relocation, +68 B) is self-contained
   (our own code) and also increases distance from the image-buffer tail.

---

## §46.9 One-paragraph summary for the index

Internal flash is fully allocated; the "295 B cave window" is really **126 B true
free + 169 B overlapping a live 40×40 display-image buffer** (`0x01EA77A0..0x01EA8420`,
blitted by `FUN_01e507cc`/`FUN_01e4eddc`, SSD1306-style) that never fires in the field —
a latent risk, not proven-safe. The big "zero region" candidates (`0x01EB276A`,
`0x01EB34EA`, tail) are all **live data/calibration/strings** (21 mov-immediate refs,
record tables, the `"82756913"` ID string) — reject. The `0x01EA76D2` blob is dead
constant data (its `31 86` "short call" targets zeros in all 11 versions). Concrete
internal gain is only **+68 B** (relocate our own BT-PTT2 handler, `jl_rt_asm.py`
proven) → ~194 B. Real growth needs **RAM** (vendor proves RAM-X via the LED blob;
RAM map not yet located) or an **external-NOR RAM-copy loader** (~12.5 MiB erased,
`_norflash_read` proven). Tooling lessons: `xref.py` misses 2-byte short calls;
`findva` proves target refs but not region liveness; the census's cross-version
stability gate is a false-negative source.