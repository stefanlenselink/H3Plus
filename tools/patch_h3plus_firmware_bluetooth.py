"""
Patch the TIDRADIO H3 Plus firmware so that:

  A) ANY Bluetooth headset name is treated as a duplex speaker-mic, and
  B) the radio's PHYSICAL PTT button acts as a virtual "+SPP=P" / "+SPP=R".

Together these give the desired end state: connect any named headset, press
the radio's own PTT key, and transmit the microphone audio received over
Bluetooth.


WHY THESE TWO PATCHES
---------------------

Patch A - "duplex for any name"  (VA 0x01E7EC86, flash 0x083C86)

    The accessory classifier at 0x01E7EC28 classifies the peer and stores a
    routing mode at base+0xD4 (Findings.md 9A.28 / 9A.29 / 9A.34):

        mode 1  "TID-PTT"      TX from BT mic, RX to the radio's speaker
        mode 2  "TID-MIC"      TX from BT mic, RX to BT          <- duplex
        mode 4  "TID-MIC-EAR"  identical to mode 2 at the point of use
        mode 3  anything else  TX from the RADIO's mic, RX to BT
        mode 6  link class 0x80 (NOT name-matched; see below)

    Modes 5 and 6 are NOT reachable by name. They come from a separate
    branch taken before the name table is consulted at all:

        01E7EC36  r3 = b[gp + 0xB10]
        01E7EC40  r0 = r3 & ~0x3f         ; link/device class
        01E7EC4A  if (r0 != 0x80) goto <name matching>
        01E7EC4E  r0 = 0x5 ; b[r5+0xD4] = r0
        01E7EC54  r1 = 0x6 ; goto 01E7EC90 -> b[r5+0xD4] = r1

    Note the mode-5 store is immediately overwritten by the mode-6 store at
    the common tail, so mode 5 is almost certainly dead in practice.

    Modes 5/6 matter because they are the ONLY modes that reach the audio
    routing code. The routing-mode byte has exactly six readers, and the two
    that actually switch the audio path and emit "+SPP=R" are gated on 5/6:

        01E72C3C  if (mode - 5) > 1: skip   -> calls 0x01E50398 / 0x01E503CA
                                                (the audio-path GPIO setters)
        01E72DCC  if (mode - 1) < 4: skip   -> sends "+SPP=R" via 0x01E5B28E

    Modes 1-4 never touch either. That is why --bluetooth-mode=5/6 is worth
    testing: it is the only value that puts an ordinary named headset into
    the class whose code path drives the audio routing GPIOs.

    Mode 3 is the fall-through for unrecognised names:

        01E7EC82  r1 = 0x2                    ; "TID-MIC" matched
        01E7EC84  if (r0 == 0) goto 0x01E7EC90
        01E7EC86  r1 = 0x3                    ; <-- default, unrecognised
        01E7EC88  goto 0x01E7EC90

    Changing that single immediate makes the default something other than
    mode 3, so every unrecognised headset is treated as though its name had
    matched one of the table entries. This is smaller and safer than
    rewriting the string table, and it leaves the real "TID-PTT", "TID-MIC"
    and "TID-MIC-EAR" entries intact, so a genuine TIDRADIO PTT button keeps
    working exactly as before.

        41 23   ->   41 22   (--bluetooth-mode=2: same as "TID-MIC")
        41 23   ->   41 24   (--bluetooth-mode=4, default: same as "TID-MIC-EAR")
        41 23   ->   41 21   (--bluetooth-mode=1: same as "TID-PTT")
        41 23   ->   41 26   (--bluetooth-mode=6: the audio-routing class)

    The target mode is selectable with --bluetooth-mode (1-6, default 4).
    Modes 2 and 4 are known to behave identically at the point of use
    (Findings.md 9A.31); both are confirmed working on hardware. Modes 5 and
    6 are UNTESTED and are the current experiment - see above.


Patch B - "physical button -> virtual +SPP=P"  (VA 0x01E60A7E, flash 0x065A7E)

    *** THIS PATCH IS KNOWN-BAD. DO NOT USE IT. ***
    *** It is retained only so the site stays documented and so the tool
    *** can still RECOGNISE and report an already-patched image.

    Tested on hardware: it does not change mic routing. The front-panel PTT
    still transmits the radio's internal mic. Worse, it is unsafe - see
    below. If it has been flashed, restore the 0x065000 sector.

    The original rationale was that 0x01E60A7E sat in the front-panel key
    handler, so retargeting its call to the SPP ring enqueue would turn the
    button into a virtual "+SPP=P" / "+SPP=R":

        01E60A70  if (r0 == 0x80) goto 0x01E60A7C
        01E60A74  if (r0 != 0x20) goto 0x01E60A82
        01E60A78  r0 = 0x2A               ; press
        01E60A7A  goto 0x01E60A7E
        01E60A7C  r0 = 0x2B               ; release
        01E60A7E  call 0x01E4BAEA         ; <-- retargeted

    That rationale was WRONG on two counts (Findings.md 9A.34):

    1. This is not a key handler. The enclosing function starts at
       0x01E609FE and is a TEARDOWN routine - it withdraws a batch of key
       codes (0xE, 0xF, 0x10, 0x11) from the pressed-key set, then unlinks
       a list node, frees it and cancels timers. It has only two callers
       (0x01E60C4C, 0x01E7FD8C). The 0x2A / 0x2B here are being REMOVED
       during cleanup, not generated on a press. So the patch injected a
       ring event during connection teardown, which is why the button's
       behaviour never changed.

    2. The pressed-key set at 0xFF59 has NO READER anywhere in the image.
       Searching every 6-byte constant load of 0xFF59 finds exactly two
       sites - an add at 0x01E4A9DA and the remove at 0x01E4BACA. It is
       write-only bookkeeping and cannot be what keys the transmitter.

    It is also unsafe. The genuine SPP arm always calls 0x01E5B2B4
    (pop-front) BEFORE the enqueue at 0x01E52362. The enqueue only pushes:
    it increments b[gp+0x76] and writes b[gp+0x566+count]. Patch B pushes
    without popping, so every press/release leaks a ring slot and the writes
    can eventually walk past the ring into adjacent RAM.

    The 32-bit call encoding (tools/isa/pi32v2.md line 578, displacement
    rules per Findings.md 9A.26) is recomputed here rather than hardcoded:

        1110101010 Aaaaaa  Bbbbbbbbbbbbbbbb
        target = site + 4 + sign_extend_23((A:B) << 1)


KEY ACTIONS  (--PTT / --PTT2 / --OD-PTT, Findings.md 9A.41-9A.48)
-----------------------------------------------------------------

    Every PTT-like control of the radio can be assigned one of five actions.
    Option names and action values are matched case-insensitively, and
    BT-PTT / BT-PTT2 / OD-PTT may also be spelled BTPTT / BTPTT2 / ODPTT /
    BT_PTT / BT_PTT2 / OD_PTT.

      PTT      normal transmit: TX on the CURRENT VFO with the radio's own
               mic (what the main PTT key always does)
      PTT2     stock menu option: TX forced to VFO B
      BT-PTT   transmit the BLUETOOTH headset's mic (the virtual +SPP=P /
               +SPP=R command); the radio's own mic is used when no headset
               is linked
      BT-PTT2  like BT-PTT but TX forced to VFO B - the SECOND channel
               (menu shows "BT PTT2").  [HARDWARE-CONFIRMED 2026-09-30, ch. 23 SS9C.8]
      OD-PTT   stock menu option: "OD PTT" one-key duplex

    --PTT=A      what the radio's MAIN PTT key does.
                 Default: BT-PTT.  [HARDWARE-CONFIRMED]
                 PTT = stock behaviour (no patch). A wired headset's PTT
                 also transmits the BT mic while BT is linked (same path).
    --PTT2=A     what the PF menu option "PTT2" (stored value 7) does, on
                 every PF key it is assigned to.  Default: PTT2 (stock).
    --OD-PTT=A   what the PF menu option "OD PTT" (stored value 8) does, on
                 every PF key it is assigned to.  Default: OD-PTT (stock).

    So the default build is exactly:

        --bluetooth-mode 4 --PTT=BT-PTT --PTT2=PTT2 --OD-PTT=OD-PTT

    and "--PTT=PTT", "--PTT2=PTT2", "--OD-PTT=OD-PTT" are each a no-op on
    their control.

    HOW THE ACTIONS ARE WIRED (Findings.md 9A.47 / 9A.50). Physical keys
    and "+SPP=P"/"+SPP=R" share one virtual key queue; only the standby
    handler for key code 0x2A (0x01E794A2) switches the mic mux to the BT
    codec (routing modes 1/2/4), so a BT-PTT action is a key that pushes
    0x2A on press and 0x2B on release (patches pttdown/pttup on the main
    PTT, the pfbody7/pfbody8/pfrelease patches in the PF executor).

    The two PF menu options are stored values 7 and 8. The press dispatch
    is a `tbb r0` at 0x01E75DDA over an 8-entry table at 0x01E75DDC (entry
    = byte offset / 2 from the table); entry 7 -> body A at 0x01E75E38
    (10 bytes, stock PTT2 code), entry 8 -> body B at 0x01E75E42 (8 bytes,
    stock OD PTT code). The release executor at 0x01E75E76 has no table:
    two `if (r0 == imm) goto` compares at 0x01E75E78 select the OD
    teardown body (0x01E75E82) or the TX-stop body (0x01E75E92).

    THE MODEL (since v1.0 of this tool, Findings.md 9A.50): each body is
    REWRITTEN in place to whatever action its option must perform - body A
    and body B can each do any of the four actions, and the 32-byte
    release-dispatch window is rewritten to send each value to the release
    code its action needs. The tbb table is never touched. This replaces
    the obsolete "swap" model (exchanging the two tbb entries), which could
    only produce 8 of the 16 pairs; images carrying that old swap are
    detected and refused.

    WHICH COMBINATIONS ARE POSSIBLE. Every ordered pair of DISTINCT
    actions - all 20 - works in either order. The ten unordered combos:

      1. PTT      + PTT2
      2. PTT      + OD-PTT
      3. PTT      + BT-PTT
      4. PTT      + BT-PTT2
      5. PTT2     + OD-PTT     stock (no-op)
      6. PTT2     + BT-PTT
      7. PTT2     + BT-PTT2
      8. OD-PTT   + BT-PTT
      9. OD-PTT   + BT-PTT2
     10. BT-PTT   + BT-PTT2

    ... each in both orientations, e.g. --PTT2=OD-PTT --OD-PTT=BT-PTT is
    served directly: option 7 runs the OD setup, option 8 the BT push, and
    the release dispatch is built to match. No rewiring by the user is
    needed or possible - just choose the action each option should have.

    The only refused pairs are the five where both options would run the
    SAME action (PTT/PTT, PTT2/PTT2, BT-PTT/BT-PTT, BT-PTT2/BT-PTT2,
    OD-PTT/OD-PTT): one code body performs one action, so choose which
    option to sacrifice.

      --PTT=PTT2 / --PTT=OD-PTT   still not possible: the main PTT key
              cannot run the PF-menu executor; only its stock action or
              the BT push exist.

    MENU LABELS. The menu shows the action: an option set to PTT is
    labelled "PTT", to BT-PTT "BT PTT", to BT-PTT2 "BT PTT2", and stock
    options keep "PTT2" / "OD PTT". "PTT" is the tail of the "OD PTT"
    string, so that string is never modified and the Bluetooth menu's own
    "OD PTT" item keeps its name. "BT PTT" (6 chars + NUL) does not fit
    over the 5-byte "PTT2" string, so it overwrites 7 bytes starting at one
    of two places:

      0x01E8E30E  over "PTT2\0" + the first 2 bytes of Russian "NET"
                  (used when no option is still labelled "PTT2")
      0x01E8E313  over Russian "NET\0" exactly
                  (used when "PTT2" must stay readable)

    "BT PTT2" (7 chars + NUL) needs 8 bytes: it goes over "PTT2\0" + the
    first 3 bytes of "NET" when no option is still labelled "PTT2", else
    the shorter "BT2" goes over the first 4 bytes of Russian "NET". When
    BOTH BT actions are in one pair, BT-PTT2 takes "BT2" over the first 4
    bytes of "PTT2\0" (its NUL survives) and BT-PTT takes "BT PTT" over
    "NET" exactly - the placements never overlap.

    In every case that touches Russian "NET", the three pointers to it move
    to the existing Russian "Net" string at 0x01E92010 (same word,
    different capitalisation). Labels are changed in all nine language
    lists.
    [Labels verified in all 9 language lists statically (ch. 23 SS9C.9)
    and on the display 2026-10-01.]

    New menu entries cannot be ADDED, and other options (Weather, Alarm,
    ...) cannot be taken over as a PTT: only values 7/8 are hold keys in
    the scanner and have a release action, the settings validator resets
    values > 8 to 7, and the option arrays are packed back to back.

    An image already carrying a DIFFERENT action combination's labels is
    detected and refused, with a hint naming the combination. The legacy
    per-key scanner patches (pf1down/pf1up/pf2down/pf2up, which take over
    BOTH menu options on one key) are no longer offered as options; they
    remain available through --only for inspection, and combining them
    with the label patch is refused.


CAVEATS - read before flashing
------------------------------
  * Patch B is known-bad and unsafe; see above. It is excluded from the
    default patch set and must be requested explicitly with --only=ptt.
  * Repeated press/release transmitting only the FIRST time (Findings.md
    9A.22) was seen with a PC-emulated headset; it did not reproduce with
    a real headset (9A.44).
  * Modes 5 and 6 are untested. Mode 6 is the more likely of the two to do
    anything, since the mode-5 store is overwritten at the classifier's
    common tail.

Always keep the original .fw. Flashing is at your own risk.


USAGE
-----
    # inspect the current state of every site
    python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin --show

    # default: --bluetooth-mode 4 --PTT=BT-PTT
    # (any headset = duplex; main PTT = BT mic when linked, else radio mic)
    python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin

    # main PTT stays stock
    python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin --PTT=PTT

    # menu option PTT2 becomes "PTT" (TX on current VFO), OD PTT kept
    python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin --PTT2=PTT

    # menu option OD PTT becomes "BT PTT", PTT2 kept
    python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin --OD-PTT=BT-PTT

    # menu option PTT2 becomes "BT PTT2": BT headset mic, TX on VFO B (HW-confirmed)
    python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin --PTT2=BT-PTT2

    # both menu options replaced (the classic combo)
    python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin ^
        --PTT2=PTT --OD-PTT=BT-PTT

    # any other pair of distinct actions, in either order:
    python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin ^
        --PTT2=BT-PTT --OD-PTT=PTT      # BT mic on one, radio TX on the other
    python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin ^
        --PTT2=OD-PTT --OD-PTT=BT-PTT   # OD on the first, BT mic on the second

    # another bluetooth routing mode (see --help for the mode list)
    python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin -b 2

    # duplex patch only, no key patches at all
    python tools/patch_h3plus_firmware_bluetooth.py Dumps/dump_internal.bin out.bin --PTT=PTT --only=duplex

    # minimal in-place flashing: export just the 4 KiB sectors that change,
    # plus the jl-uboot-tool commands to write them
    python tools/patch_h3plus_firmware_bluetooth.py BIN/TD-H3-PlusV1.0.50.bin --sectors=work/sect

Option names and action values are case-insensitive (--ptt=bt-ptt works),
and BT-PTT / OD-PTT may be written BTPTT / ODPTT / BT_PTT / OD_PTT.


FLASHING GRANULARITY
--------------------
A raw flash .bin holds the app at container offset 0x5000, which equals its
flash address, so container offset == flash address throughout (proven in
Findings.md 12A.4: flash content is byte-identical to the distributed .bin).
That makes --sectors safe to use only on a .bin or a full dump, never on a
.fw, where the 0x200 container shift breaks the identity.

The default build (duplex + main PTT = BT-PTT) changes three bytes in two
4 KiB erase sectors (0x057000, 0x083000). Menu-option changes add sites in
0x07A000 (executor bodies / release dispatch), 0x093000 / 0x0C2000 (labels)
and 0x0C4000 (Russian pointers). --sectors lists exactly the sectors that
differ for the chosen pair.
"""
# Copyright (c) 2026 Stefan Lenselink <Stefan@lenselink.org>
#
# SPDX-License-Identifier: MIT
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from jl_sfcenc import sfc_enc_decrypt

# The app region is 0xC3FE0 bytes of SFC/ENC-scrambled code. Its *flash*
# address is 0x5000, but its offset inside a container varies: a raw flash
# dump holds it at 0x5000, while a .fw update file holds it at 0x5200. The
# offset is therefore detected, not assumed.
APP_LEN = 0xC3FE0
FLASH_BASE = 0x5000
CANDIDATE_STARTS = (0x5200, 0x5000)
CHIPKEY = 0xF181
LOAD_BASE = 0x01E00000
LINE = 32

CALL_OPC = 0b1110101010

SECTOR = 0x1000  # SPI NOR erase granularity


# --------------------------------------------------------------------------
# address helpers.  app offset 0 == flash 0x5000 == VA 0x01E00000
# --------------------------------------------------------------------------
def va_to_off(va):
    return va - LOAD_BASE


def off_to_flash(off):
    return off + FLASH_BASE


def encode_call(site_va, target_va):
    """Encode the 32-bit `call target` that lives at `site_va`."""
    disp = target_va - (site_va + 4)
    if disp & 1:
        raise ValueError("odd call displacement")
    v = disp >> 1
    if not (-(1 << 21) <= v < (1 << 21)):
        raise ValueError("call displacement out of range")
    v &= (1 << 22) - 1
    w0 = (CALL_OPC << 6) | (v >> 16)
    w1 = v & 0xFFFF
    return bytes([w0 & 0xFF, w0 >> 8, w1 & 0xFF, w1 >> 8])


def decode_call(site_va, blob):
    """Inverse of encode_call; returns the target VA or None."""
    w0 = blob[0] | (blob[1] << 8)
    if (w0 >> 6) != CALL_OPC:
        return None
    w1 = blob[2] | (blob[3] << 8)
    v = (((w0 & 0x3F) << 16) | w1) << 1
    if v >> 22:
        v -= 1 << 23
    return (site_va + 4 + v) & 0xFFFFFFFF


def encode_goto2(site_va, target_va):
    """Encode the 2-byte forward `goto` (target = site + 2 + 2*d).

    Empirical layout w = 0x8004 | (d << 8), valid for 0 <= d <= 0xF;
    verified against four stock encodings (0x01E75E3E/40/42/44).
    """
    d = (target_va - site_va - 2) // 2
    if not 0 <= d <= 0xF:
        raise ValueError("2-byte goto displacement out of range: %d" % d)
    w = 0x8004 | (d << 8)
    return bytes([w & 0xFF, w >> 8])


def encode_goto32(site_va, target_va):
    """Encode the 32-bit `goto target` (`ff ea xx xx`): the call encoding
    with bit 6 of the first byte set. Verified against stock encodings,
    e.g. 0x01E75E34 -> 0x01E56456 is `ff ea 0f 03`."""
    b = bytearray(encode_call(site_va, target_va))
    b[0] |= 0x40
    return bytes(b)


def decode_goto32(site_va, blob):
    """Inverse of encode_goto32: decode `ff ea xx xx` -> target VA."""
    return decode_call(site_va, bytes([blob[0] & ~0x40]) + blob[1:4])


def encode_branch2(site_va, target_va, neq=True, reg=0):
    """Encode the 2-byte `if (r<reg> != 0) goto target` (or `== 0`).

    Empirical layout (fitted against stock encodings in work/full.lst via
    tools/pi32dis.py): w = 0x4000 | (((u >> 4) & 1) << 12) | ((u & 0xF)
    << 8) | (cond << 7) | (((u >> 5) & 7) << 4) | reg, with cond = 1 for
    `!=` and u = (target - site - 2) / 2 a signed 8-bit halfword count
    (target offsets -254..+256 bytes). Verified: 0x01E75DE8 ->
    0x01E75E74 is `a0 45` (u=69), 0x01E75E3C -> 0x01E75E74 is `80 5b`
    (u=27), 0x01E75E4E -> 0x01E75E70 is `00 50` (==, u=16),
    0x01E75DFC -> 0x01E75E00 is `01 41` (==, r1, u=1), 0x01E75E90 ->
    0x01E75E96 is `00 42` (==, u=2).
    """
    d = target_va - site_va - 2
    if d & 1:
        raise ValueError("odd branch displacement")
    u = d >> 1
    if not -128 <= u <= 127:
        raise ValueError("branch displacement out of range: %d" % u)
    w = (0x4000 | (((u >> 4) & 1) << 12) | ((u & 0xF) << 8)
         | ((1 if neq else 0) << 7) | (((u >> 5) & 7) << 4) | reg)
    return bytes([w & 0xFF, w >> 8])


def encode_cmp_eq_imm(site_va, imm, target_va):
    """Encode `if (r0 == imm) goto target` (4 bytes, `00 f8 lo hi`),
    target = site + 4 + 2*d. Verified against the two stock release
    compares at 0x01E75E78 / 0x01E75E7C."""
    d = (target_va - site_va - 4) // 2
    if not 0 < d <= 0xFF:
        raise ValueError("compare displacement out of range: %d" % d)
    w1 = (imm << 9) | d
    return bytes([0x00, 0xF8, w1 & 0xFF, w1 >> 8])


# --------------------------------------------------------------------------
# patch definitions
#
# Each patch site has a set of KNOWN STATES: every byte pattern the tool is
# prepared to find there, whether that is the untouched factory bytes or a
# value this tool itself can write. `ctx_base` is a longer signature checked
# around the site - one variant is built per known state - so the tool
# refuses to run against a firmware version it does not recognise, instead
# of silently corrupting an unrelated instruction.
# --------------------------------------------------------------------------
DUPLEX_VA = 0x01E7EC86
DUPLEX_CTX_VA = 0x01E7EC82
DUPLEX_CTX_BASE = bytes.fromhex("4122 0045 4123 0483 4121 0481 4124".replace(" ", ""))

# Every value the routing-mode byte at base+0xD4 is known to take. Modes 1-4
# come from the name table; modes 5/6 come from the link-class branch taken
# before it (Findings.md 9A.28 / 9A.29 / 9A.31 / 9A.34).
DUPLEX_LABELS = {
    1: 'mode 1 ("TID-PTT": BT mic -> TX, radio\'s own speaker <- RX)',
    2: 'mode 2 ("TID-MIC": BT mic -> TX, BT <- RX)  [duplex, hardware-confirmed]',
    3: "mode 3 (factory default for unrecognised names: radio's own mic -> TX, BT <- RX)",
    4: 'mode 4 ("TID-MIC-EAR": identical to mode 2 at the point of use)  [hardware-confirmed]',
    5: "mode 5 (link-class branch; store is overwritten by mode 6 at the classifier tail)  [UNTESTED; excluded from the 0x2A mic-mux mask 0x16]",
    6: "mode 6 (link class 0x80)  [TESTED: no BT mic on PTT; excluded from the 0x2A mic-mux mask 0x16]",
}


def encode_mode_imm(m):
    """Encode the `r1 = m` immediate-load instruction used for each of the
    classifier's four routing-mode literals (m must fit in a nibble)."""
    if not 0 <= m <= 15:
        raise ValueError("mode immediate out of range: %d" % m)
    return bytes([0x41, 0x20 | m])


DUPLEX_STATES = {m: encode_mode_imm(m) for m in DUPLEX_LABELS}

# Patches applied when --only is not given. 'ptt' is deliberately excluded:
# it is known-bad and unsafe (see the module docstring), so it must be asked
# for explicitly.
DEFAULT_PATCHES = ["duplex"]

KEY_EVENT_CALL_VA = 0x01E60A7E
PTT_CTX_VA = 0x01E60A74
SET_REMOVE_VA = 0x01E4BAEA  # original: pressed-key set remove
RING_ENQUEUE_VA = 0x01E52362  # replacement: SPP message ring enqueue

PTT_STATES = {
    "native": encode_call(KEY_EVENT_CALL_VA, SET_REMOVE_VA),
    "virtual-spp": encode_call(KEY_EVENT_CALL_VA, RING_ENQUEUE_VA),
}
PTT_LABELS = {
    "native": "native teardown call (call 0x%08X, pressed-key set remove)" % SET_REMOVE_VA,
    "virtual-spp": "KNOWN-BAD redirect to ring enqueue (call 0x%08X)" % RING_ENQUEUE_VA,
}
PTT_CTX_BASE = bytes.fromhex("80f80540 482a 0481 482b".replace(" ", "")) + PTT_STATES["native"]


# Key scanner 0x01E5237E pushes virtual key codes into the queue at
# 0x102F0+0x566 via 0x01E52362; +SPP=P / +SPP=R push 0x2A / 0x2B into the
# same queue (0x01E5B37A). Only the standby handler for 0x2A (0x01E794A2)
# switches the mic mux GPIOs to the BT codec (routing modes 1/2/4), so
# making a key push 0x2A/0x2B makes it identical to the SPP commands
# (Findings.md 9A.40). Each entry swaps one `r0 = imm` literal (`48 xx`).
#
#   name: (site VA, ctx VA, ctx hex, native code, spp code, description)
KEYCODE_PATCHES = {
    # main PTT (ADC key A, state 0x102D6)
    "pttdown": (0x01E52400, 0x01E523FE, "518b 4828 518f", 0x28, 0x2A,
                "main PTT press"),
    "pttup": (0x01E524BE, 0x01E524BA, "d8eeb140 4829 bfea4fff", 0x29, 0x2B,
              "main PTT release"),
    # PF1 (ADC key B, state 0x102DC, setting +0x1058). These literals are
    # only reached when PF1 S Press = PTT2 (7) or OD PTT (8).
    "pf1down": (0x01E5253C, 0x01E52538, "b0ec4f40 482c bfea10ff", 0x2C, 0x2A,
                "PF1 press (PF1 S Press = PTT2/OD PTT only)"),
    "pf1up": (0x01E52578, 0x01E52572, "50eeb602 8050 482d 0493", 0x2D, 0x2B,
              "PF1 release (PF1 S Press = PTT2/OD PTT only)"),
    # PF2 (ADC key C, state 0x102DE, setting +0x105A), same structure.
    "pf2down": (0x01E52678, 0x01E52674, "b0ec4f40 4830 bfea72fe", 0x30, 0x2A,
                "PF2 press (PF2 S Press = PTT2/OD PTT only)"),
    "pf2up": (0x01E526AE, 0x01E526A8, "50eeba02 8044 4831 bfea57fe", 0x31, 0x2B,
              "PF2 release (PF2 S Press = PTT2/OD PTT only)"),
}


# --------------------------------------------------------------------------
# PF S Press executor: direct body rewrite model (Findings.md 9A.50)
#
# The two PF menu options are stored values 7 ("PTT2") and 8 ("OD PTT").
# The press dispatch is a `tbb r0` at 0x01E75DDA over an 8-entry table at
# 0x01E75DDC; entry 7 -> body A at 0x01E75E38 (10 bytes), entry 8 -> body B
# at 0x01E75E42 (8 bytes). The release executor at 0x01E75E76 has no table:
# two `if (r0 == imm) goto` compares at 0x01E75E78 / 0x01E75E7C select a
# body at 0x01E75E82 (OD teardown) or 0x01E75E92 (TX stop).
#
# Instead of the old tbb-swap trick, each body is REWRITTEN directly to the
# action it must perform, so every ordered pair of distinct actions is
# reachable and the tbb table is never touched:
#
#   body A (10 B) can do PTT2 / PTT / BT-PTT / OD-PTT
#   body B (8 B)  can do OD-PTT / BT-PTT / PTT / PTT2
#
# Shared tails: 0x01E75E50 current-VFO (`r0 = b[r4+0x77]>>7`; the only tool
# that ever touches it is --serial-hello, ch. 43), 0x01E75E56 TX start
# (`b[r4+0x46] = r0 ...`), 0x01E75E4A OD tail
# (`b[r5+0xEA]` test), 0x01E75E74 plain return `5504`.
#
# The release dispatch is rewritten as a whole 32-byte window (0x01E75E78):
# the two compares are re-encoded to the body each value needs. A BT-PTT
# release body (8 B, `r0 = 0x2B; call push; ret`) replaces the OD body at
# 0x01E75E82 when that slot is free. The one tight case is the {OD-PTT,
# BT-PTT} combo: both an OD release and a BT release must coexist, so the
# OD release shrinks to `call teardown; call TXstop; ret` (10 B at
# 0x01E75E82) and the BT release goes to 0x01E75E8C. Dropping the native
# `b[r5+0xEA]` test is safe because TXstop (0x01E5A138) self-guards on
# b[0x102F0+0x24C] - it returns immediately when no TX is pending.
# [HARDWARE-CONFIRMED 2026-09-30: --PTT=BT-PTT --PTT2=BT-PTT2 --OD-PTT=PTT
# works with and without a headset, ch. 23 SS9C.8]
#
# None of the release sub-addresses (E80/E82/E8C/E92/E96) is referenced
# from anywhere else in the image (checked 32-bit and /2 forms), and the
# release executor has a single caller (0x01E79658), so the window is free
# to restructure.
OD_SETUP_VA    = 0x01E72C38  # OD PTT press: one-key-duplex setup
OD_REFRESH_VA  = 0x01E56D3C  # OD PTT press: refresh
OD_TEARDOWN_VA = 0x01E72DC4  # OD PTT release: teardown
TXSTOP_VA      = 0x01E5A138  # TX stop (self-guards on b[+0x24C])
PF_BODY7_VA    = 0x01E75E38  # press body of stored value 7 (10 bytes)
PF_BODY8_VA    = 0x01E75E42  # press body of stored value 8 (8 bytes)
OD_TAIL_VA     = 0x01E75E4A
TAIL_VFO_VA    = 0x01E75E50  # r0 = current VFO
TAIL_B_VA      = 0x01E75E56  # b[+0x46] = r0 ; TX start
PF_REL_VA      = 0x01E75E78  # release dispatch window (32 bytes)
PF_REL_LEN     = 32
REL_OD_BODY_VA = 0x01E75E82  # native OD-release body / free BT slot
REL_TX_BODY_VA = 0x01E75E92  # native TX-stop release body
REL_BT_ALT_VA  = 0x01E75E8C  # BT release body slot in the {OD,BT} combo

PF_BODY7_NATIVE = bytes.fromhex("50ee4602 805b 4021 048a".replace(" ", ""))
PF_BODY8_NATIVE = bytes.fromhex("bfeaf9e6 bfea7907".replace(" ", ""))
PF_REL_NATIVE = bytes.fromhex(
    "00f80310 00f8090e 0004"
    "bfea9fe7 c0ff90b3 0000 50ee0a0e 0042"
    "bfea5121 0004".replace(" ", ""))
assert len(PF_REL_NATIVE) == PF_REL_LEN

# action -> release behaviour class
_PF_BEHAV = {"PTT": "TX", "PTT2": "TX", "OD-PTT": "OD", "BT-PTT": "BT",
             "BT-PTT2": "BT2"}

# key-queue push (same target the +SPP=P / +SPP=R handlers use)
PUSH_KEY_VA = 0x01E52362


def _pf_body7(action):
    """10-byte press body for stored value 7 running `action`."""
    if action == "PTT2":
        return PF_BODY7_NATIVE
    if action == "PTT":
        # keep the b[+0x26] guard, enter the current-VFO tail instead of r0=1
        return (PF_BODY7_NATIVE[:6]
                + encode_goto2(PF_BODY7_VA + 6, TAIL_VFO_VA)
                + bytes.fromhex("048a"))
    if action == "BT-PTT":
        return (bytes([0x48, 0x2A])
                + encode_call(PF_BODY7_VA + 2, PUSH_KEY_VA)
                + bytes.fromhex("5504 048a"))
    if action == "BT-PTT2":
        return _pf_body7_h2()
    if action == "OD-PTT":
        return (encode_call(PF_BODY7_VA, OD_SETUP_VA)
                + encode_call(PF_BODY7_VA + 4, OD_REFRESH_VA)
                + encode_goto2(PF_BODY7_VA + 8, OD_TAIL_VA))
    raise ValueError(action)


def _pf_body8(action):
    """8-byte press body for stored value 8 running `action`."""
    if action == "OD-PTT":
        return PF_BODY8_NATIVE
    if action == "BT-PTT":
        return (bytes([0x48, 0x2A])
                + encode_call(PF_BODY8_VA + 2, PUSH_KEY_VA)
                + bytes.fromhex("5504"))
    if action == "BT-PTT2":
        return _pf_body8_h2()
    if action == "PTT":
        # four redundant gotos into the current-VFO tail (only the first runs)
        return b"".join(encode_goto2(PF_BODY8_VA + 2 * i, TAIL_VFO_VA)
                        for i in range(4))
    if action == "PTT2":
        return (bytes([0x40, 0x21])
                + encode_goto2(PF_BODY8_VA + 2, TAIL_B_VA)
                + bytes.fromhex("0004 0004"))
    raise ValueError(action)


def _pf_bt_release(site_va):
    """8-byte release body pushing 0x2B (+SPP=R) and returning."""
    return (bytes([0x48, 0x2B])
            + encode_call(site_va + 2, PUSH_KEY_VA)
            + bytes.fromhex("0004"))


def _pf_release(a7, a8):
    """32-byte release dispatch for the (value 7, value 8) action pair.

    The native compare ORDER is kept (imm 8 first at 0x01E75E78, imm 7
    second at 0x01E75E7C) and only the targets are re-encoded, so every
    pair whose targets are the native ones keeps the window byte-identical
    to the factory bytes.
    """
    b7, b8 = _PF_BEHAV[a7], _PF_BEHAV[a8]
    out = bytearray(PF_REL_NATIVE)

    def put(off, data):
        out[off:off + len(data)] = data

    if {b7, b8} == {"OD", "BT"}:
        # tight combo: OD release = teardown + unconditional TXstop (10 B),
        # BT release at the slot freed after it.
        put(0x0A, encode_call(REL_OD_BODY_VA, OD_TEARDOWN_VA)
            + encode_call(REL_OD_BODY_VA + 4, TXSTOP_VA)
            + bytes.fromhex("0004"))
        put(0x14, _pf_bt_release(REL_BT_ALT_VA))
        t7 = REL_OD_BODY_VA if b7 == "OD" else REL_BT_ALT_VA
        t8 = REL_OD_BODY_VA if b8 == "OD" else REL_BT_ALT_VA
    elif {b7, b8} == {"OD", "BT2"}:
        # same tight combo with the 4-byte BT-PTT2 release in the alt slot
        put(0x0A, encode_call(REL_OD_BODY_VA, OD_TEARDOWN_VA)
            + encode_call(REL_OD_BODY_VA + 4, TXSTOP_VA)
            + bytes.fromhex("0004"))
        put(0x14, _pf_bt2_release(REL_BT_ALT_VA))
        t7 = REL_OD_BODY_VA if b7 == "OD" else REL_BT_ALT_VA
        t8 = REL_OD_BODY_VA if b8 == "OD" else REL_BT_ALT_VA
    elif {b7, b8} == {"BT", "BT2"}:
        # BT release (8 B) at E82, BT-PTT2 release (4 B) at E8C
        put(0x0A, _pf_bt_release(REL_OD_BODY_VA))
        put(0x14, _pf_bt2_release(REL_BT_ALT_VA))
        t7 = REL_OD_BODY_VA if b7 == "BT" else REL_BT_ALT_VA
        t8 = REL_OD_BODY_VA if b8 == "BT" else REL_BT_ALT_VA
    else:
        if "BT" in (b7, b8):
            put(0x0A, _pf_bt_release(REL_OD_BODY_VA))
        if "BT2" in (b7, b8):
            put(0x0A, _pf_bt2_release(REL_OD_BODY_VA))
        tgt = {"TX": REL_TX_BODY_VA, "OD": REL_OD_BODY_VA,
               "BT": REL_OD_BODY_VA, "BT2": REL_OD_BODY_VA}
        t7, t8 = tgt[b7], tgt[b8]
    put(0x00, encode_cmp_eq_imm(PF_REL_VA, 8, t8))
    put(0x04, encode_cmp_eq_imm(PF_REL_VA + 4, 7, t7))
    return bytes(out)


# --- BT-PTT2: Bluetooth PTT forced to the SECOND channel (VFO B) -----------
#
# `BT-PTT` pushes virtual key 0x2A; its standby handler (0x01E794A2) sets
# b[gp+0x46] = current-VFO and calls the TX start (0x01E5993C), which
# routes 0 -> VFO A, nonzero -> VFO B. `BT-PTT2` runs the same 0x2A/0x2B
# pipeline (BT-mic TX, hardware-confirmed for BT-PTT) but forces the TX
# onto VFO B. The press bodies (0x01E75E38 / 0x01E75E42, 10 / 8 bytes) are
# too small to hold the extra logic, so they jump to a code cave at
# 0x01EA76DE (364 bytes ALLZERO in v44/v45/v50, zero pointer hits in any
# 2-byte-aligned LE word of the app) via a trampoline at 0x01E794DA.
#
# The trampoline replaces the first 4 bytes of the key-0x2A standby
# handler's TX-start tail (0x01E794DA: `r0 = b[r7+0x77]; r0 = r0 >> 7;
# b[r7+0x46] = r0; call 0x01E5993C` - straight-line code, zero pointer
# references); the cave handler reproduces it: with the force flag at
# gp+0xC7 set (verified unused: zero `0xC7]` hits in the whole v50
# disassembly) it stores 1 (VFO B) instead of the current-VFO bit, then
# calls the TX start and returns to 0x01E794E8. The flag is set by the
# press helper and cleared by the release helper, so a plain PTT press
# between BT-PTT2 presses keeps working. Register contexts (disassembly-
# verified): press bodies run with r4 = gp (0x102F0); the cave handler
# runs in the 0x2A-handler context with r7 = gp; the release executor
# runs with r0 = the released PF number and r4 NOT gp, so the release
# helper loads gp itself. HW-confirmed 2026-09-30 (ch. 23 SS9C.8).
CAVE_VA = 0x01EA76DE          # 364-byte ALLZERO code cave (v44/v45/v50)
CAVE_LEN = 68                 # bytes of the cave this tool fills
FLAG_OFF = 0xC7               # gp+0xC7: force-VFO-B flag (verified unused)
H2A_TRAMP_VA = 0x01E794DA     # key-0x2A TX-start tail -> cave handler
H2A_TRAMP_LEN = 14            # native span replaced (load/shift/store+call)
H2A_RESUME_VA = 0x01E794E8    # continuation after the native TX-start call
TXSTART2_VA = 0x01E5993C      # TX-start core (key-0x2A handler tail)
CAVE_PRESS_VA = CAVE_VA + 36
CAVE_REL_VA = CAVE_VA + 48
# native trampoline bytes: r0 = b[r7+0x77]; r0 = r0 >> 7; b[r7+0x46] = r0;
# call 0x01E5993C
H2A_TRAMP_NATIVE = bytes.fromhex("50ee7707 80a7 52ee7604 bfea2a02".replace(" ", ""))


def _cave_images(led_probe=False, serial_hello=False):
    """The cave contents: TX handler, press helper, release helper.

    The handler runs in the key-0x2A standby-handler context (r7 = gp)
    right where the stock code used to compute the current-VFO byte and
    call the TX start. It consumes the force-VFO-B flag ONE-SHOT (clears
    it immediately, so a later plain 0x2A press - main PTT with BT-PTT,
    or +SPP=P - is never affected even if a release was missed), stores
    1 (VFO B) when the flag was set or the stock current-VFO bit when it
    was not, calls the TX start, and returns to the instruction right
    after the native call.

    serial_hello (ch. 43): the tail jumps to the serial cave instead of
    resuming, and the flag clear MOVES into the cave (the cave reads the
    flag live to pick 'Hello BT-PTT2' vs 'Hello BT-PTT', then clears it -
    the one-shot property is preserved). Same 36 B handler footprint.
    """
    handler = bytearray()
    handler += bytes.fromhex("50ee770c")               # r0 = b[r7 + 0xC7]
    handler += bytes.fromhex("4120")                   # r1 = 0
    if serial_hello:
        handler += encode_branch2(CAVE_VA + 6, CAVE_VA + 14, neq=False)
        handler += bytes.fromhex("4021")               # r0 = 1 (VFO B)
        handler += encode_goto32(CAVE_VA + 10, CAVE_VA + 20)
        handler += bytes.fromhex("50ee7707")           # r0 = b[r7 + 0x77]
        handler += bytes.fromhex("80a7")               # r0 = r0 >> 7
        handler += bytes.fromhex("52ee7604")           # b[r7 + 0x46] = r0
        handler += encode_call(CAVE_VA + 30, TXSTART2_VA)
        handler += encode_goto32(CAVE_VA + 34, SERIAL_CAVE_VA)
        handler += b"\x00" * (36 - len(handler))
    else:
        handler += bytes.fromhex("52ee771c")           # b[r7 + 0xC7] = r1
        handler += encode_branch2(CAVE_VA + 10, CAVE_VA + 18, neq=False)
        handler += bytes.fromhex("4021")               # r0 = 1 (VFO B)
        handler += encode_goto32(CAVE_VA + 14, CAVE_VA + 24)
        handler += bytes.fromhex("50ee7707")           # r0 = b[r7 + 0x77]
        handler += bytes.fromhex("80a7")               # r0 = r0 >> 7
        handler += bytes.fromhex("52ee7604")           # b[r7 + 0x46] = r0
        handler += encode_call(CAVE_VA + 28, TXSTART2_VA)  # TX-start core
        handler += encode_goto32(CAVE_VA + 32,
                                 LEDPROBE_CAVE_VA if led_probe
                                 else H2A_RESUME_VA)
    assert len(handler) == 36

    press = bytearray()
    press += bytes.fromhex("52ee470c")                 # b[r4 + 0xC7] = r0
    press += bytes.fromhex("482a")                     # r0 = 0x2A
    press += encode_call(CAVE_PRESS_VA + 6, PUSH_KEY_VA)
    press += bytes.fromhex("5504")                     # {pc, r5, r4} = [sp++]
    assert len(press) == 12

    rel = bytearray()
    rel += bytes.fromhex("c0fff0020100")               # r0 = 0x102F0 (gp)
    rel += bytes.fromhex("4120")                       # r1 = 0
    rel += bytes.fromhex("52ee071c")                   # b[r0 + 0xC7] = r1
    rel += bytes.fromhex("482b")                       # r0 = 0x2B
    rel += encode_call(CAVE_REL_VA + 14, PUSH_KEY_VA)
    rel += bytes.fromhex("0004")                       # pc = [sp++]
    assert len(rel) == 20
    return bytes(handler) + bytes(press) + bytes(rel)


# --led-probe  (ch. 36 LED debug probe, v3 2026-11-12): the two top LEDs are
# a SERIAL 4-wire LED-driver IC, bit-banged by an app library that is a
# RAM-RELOCATED BLOB - the app entry copies 0xCAF8 bytes from flash
# 0x01EB6140 to RAM 0x00000000, so the live primitives are RAM functions
# (CS 0x180, lock 0xDAA, shift 0xDCC, init 0xE6C, runner 0xF8E; findings/36
# SS36.8). v1/v2 bit-banged raw frames from the flash copy and LOST the
# render race: the vendor renderer runs right after the TX start and
# re-composes the panel from the RAM STATE BYTES 0xB301..0xB307 (the runner
# loop sends b[0xB301+n], n=0..6, then latches SFR 0x1E0000 |= 0x10). v3
# therefore paints those state bytes ALL-ON (0xFF) and calls the VENDOR
# RENDERER 0x01EB70CE itself (prologue [--sp]={rets,r7-r4} preserves our
# handler registers), then resumes at H2A_RESUME_VA so the stock TX start
# proceeds. The handler tail (CAVE_VA+32) redirect is unchanged; the fire
# routine is 44 B @0x01EA7722 (ends 0x01EA774E, clear of the R1/R1-b cave
# at 0x01EA7758), task context (key-scan standby handler - HW-confirmed
# safe per ch. 23). Every byte verified against the upstream oracle table
# (ch. 34/35 MANDATORY SECOND OPINION).
LEDPROBE_CAVE_VA = 0x01EA7722
LEDPROBE_FIRE_BYTES = bytes.fromhex(
    "c0ff01b30000793f52ee001052ee011052ee021052ee031052ee041052ee0510"
    "52ee061080eac27cfeeacd8e")
assert len(LEDPROBE_FIRE_BYTES) == 44
assert LEDPROBE_CAVE_VA + 44 <= 0x01EA7849          # inside the cave run
assert LEDPROBE_FIRE_BYTES[0:6] == bytes.fromhex("c0ff01b30000")  # r0=0xB301
assert LEDPROBE_FIRE_BYTES[6:8] == bytes.fromhex("793f")          # r1=0xFF
for _lp_n in range(7):                               # 7x b[0xB301+n]=0xFF
    assert (LEDPROBE_FIRE_BYTES[8 + 4 * _lp_n:12 + 4 * _lp_n]
            == bytes([0x52, 0xEE, _lp_n, 0x10]))
assert decode_call(LEDPROBE_CAVE_VA + 36,
                   LEDPROBE_FIRE_BYTES[36:40]) == 0x01EB70CE  # vendor runner
assert decode_call(LEDPROBE_CAVE_VA + 40,
                   bytes([LEDPROBE_FIRE_BYTES[40] & ~0x40])
                   + LEDPROBE_FIRE_BYTES[41:44]) == H2A_RESUME_VA

# --serial-hello  (ch. 43 USB CDC console): the running app enumerates a
# JieLi CDC-ACM composite (4c4a:4155); iface1 is the data plane of
# /dev/ttyACM0 (findings/41). The port is hardware-confirmed SILENT - the
# app never writes the bulk-IN endpoint. The cdc_write_data equivalent in
# this image is 0x01E5BEF2 (r0 = usb_id, r1 = buf, r2 = len; findings/43
# SS43.2): it returns 0 instantly when the USB device handle
# [0x102F0+0x168] is NULL or the host has not opened the port
# (bmTransceiver b[0x1AF88] gate 0x12, SET_CONTROL_LINE_STATE), else chunks
# through usb_g_ep_write 0x01E5BDD2 (CDC bulk-IN EP, txcsr SFR pair
# 0x1E1844/45). Safe to call from the key-handler task context (same
# context the led-probe fired in).
#
# The cave (work/ch43/serial.S, pi32v2-isa as/ld at VA 0x01EA7722, 111 B,
# ends 0x01EA7791) has two entries:
#   serial_bt  @0x01EA7722 - reached from the BT-PTT2 cave handler tail
#     (redirected goto32): reads the force-VFO-B flag b[gp+0xC7] LIVE,
#     sends 'Hello BT-PTT\n' when clear or 'Hello BT-PTT2\n' when set,
#     clears the flag (one-shot preserved), then resumes at H2A_RESUME_VA.
#   serial_ptt @0x01EA7750 - reached from the TAIL_VFO redirect: sends
#     'Hello\n', replays the 6 B TAIL_VFO logic (r0 = b[r4+0x77] >> 7) and
#     falls into TAIL_B_VA. r4 = gp is LIVE at both entries; r0-r3 are dead
#     scratch (H2A_RESUME_VA reloads r0; TAIL_B stores r0).
# Calls use `li r3,imm + call r3` (NOT call.xl 80ff: ch. 39 lesson - the
# sim executes it PC-relative and the vendor never emits it; li+call rN is
# field-proven on this CPU). Strings are cave data (XIP-readable).
# Label-by-action semantics: PTT action -> 'Hello', BT-PTT -> 'Hello
# BT-PTT', BT-PTT2 -> 'Hello BT-PTT2'; +SPP=P remote presses ride the
# 0x2A TX start -> 'Hello BT-PTT'; an OD press falls through TAIL_VFO ->
# 'Hello'. Every code byte verified against the upstream oracle table
# (ch. 34/35 MANDATORY SECOND OPINION) + jl_sim suite work/ch43/ch43_sim.sh
# (7/7 with real stop-va hits).
SERIAL_CAVE_VA = 0x01EA7722
SERIAL_PTT_OFF = 0x2E
SERIAL_CAVE_BYTES = bytes.fromhex(
    "50ee770cc1ff7677ea01422d43200044c1ff8377ea01422e52ee773c4020c3ff"
    "f2bee501c300c3ffe894e701d3004020c1ff7077ea014226c3fff2bee501c300"
    "50ee470780a7c3ff565ee701d30048656c6c6f0a48656c6c6f2042542d505454"
    "0a48656c6c6f2042542d505454320a")
assert len(SERIAL_CAVE_BYTES) == 111
assert SERIAL_CAVE_VA + len(SERIAL_CAVE_BYTES) <= 0x01EA7849   # cave run
assert SERIAL_CAVE_VA + SERIAL_PTT_OFF == 0x01EA7750
assert SERIAL_CAVE_BYTES[0:4] == bytes.fromhex("50ee770c")     # r0=b[r7+C7]
assert SERIAL_CAVE_BYTES[0x1E:0x26] == bytes.fromhex("c3fff2bee501c300")
assert SERIAL_CAVE_BYTES[0x38:0x40] == bytes.fromhex("c3fff2bee501c300")
assert SERIAL_CAVE_BYTES[0x4E:0x54] == b"Hello\n"
assert SERIAL_CAVE_BYTES[0x54:0x61] == b"Hello BT-PTT\n"
assert SERIAL_CAVE_BYTES[0x61:0x6F] == b"Hello BT-PTT2\n"
SERIAL_TAIL_NEW = (encode_goto32(TAIL_VFO_VA, SERIAL_CAVE_VA + SERIAL_PTT_OFF)
                   + b"\x00\x00")
assert len(SERIAL_TAIL_NEW) == 6

# ---- ch. 43 v2: --serial-hello moved off the TX-start tail (findings/43 SS43.10)
# v1 FIELD RESULT (SS43.7): plain 'Hello' HARDWARE-CONFIRMED (press-body /
# TAIL_VFO context blocks SAFE); every BT-PTT / BT-PTT2 / remote +SPP=P press
# LOCKED the radio (green TX icon, power-cycle only): the blocking cdc call
# sat in the key-0x2A TX-start TAIL - after the mic-mux calls + TXSTART2 at
# the RF transition. v1 cave + bt2sh handler variant are LEGACY (kept for
# --show recognition of work/ch43_hello.bin 3331a76e); v1 must not ship.
# v2 moves the BT emit UPSTREAM to the standby TX-start block ENTRY
# 0x01E794A2 (`r0 = b[r7+0x47]`, 4 B hook window, fall-through entry only -
# zero call/goto xrefs, zero pointer-table refs), resume 0x01E794A6, BEFORE
# any mux/TX call. The cave (work/ch43/serial2.S, 123 B, ends 0x01EA779C)
# replays the displaced load; r0 != 0 (not a TX start) resumes immediately
# with r0 intact; r0 == 0 sends 'Hello BT-PTT(2)\n' per b[gp+0xC7] (READ, NOT
# cleared - the stock BT-PTT2 cave handler at 0x01E794DA consumes it AFTER
# the hook runs, one-shot VFO-B force preserved), restores r0 = 0 (the cdc
# return value would otherwise take the stock skip branch at 0x01E794A6!) and
# resumes. serial_ptt @+0x3A = unchanged v1 logic (proven-safe context).
# pfcave uses the DEFAULT handler again (no bt2sh variant, no flag-clear
# deferral). Verified: oracle decode byte-exact + jl_sim
# work/ch43/ch43v2_sim.sh 8/8 with real stop-va hits.
SERIAL2_HOOK_VA = 0x01E794A2
SERIAL2_HOOK_NATIVE = bytes.fromhex("50ee7704")            # r0 = b[r7+0x47]
SERIAL2_RESUME_VA = 0x01E794A6              # if (r0 != 0) goto 0x01E79676
SERIAL2_CAVE_VA = 0x01EA7722
SERIAL2_PTT_OFF = 0x3A
SERIAL2_CAVE_BYTES = bytes.fromhex(
    "50ee77040044c3ffa694e701d300c1ff8277ea01422d50ee773c0344c1ff8f77ea"
    "01422e4020c3fff2bee501c30050ee7704c3ffa694e701d3004020c1ff7c77ea01"
    "4226c3fff2bee501c30050ee470780a7c3ff565ee701d30048656c6c6f0a48656c"
    "6c6f2042542d5054540a48656c6c6f2042542d505454320a")
assert len(SERIAL2_CAVE_BYTES) == 123
assert SERIAL2_CAVE_VA + len(SERIAL2_CAVE_BYTES) <= 0x01EA7849   # cave run
assert SERIAL2_CAVE_VA + SERIAL2_PTT_OFF == 0x01EA775C
assert SERIAL2_CAVE_BYTES[0:4] == SERIAL2_HOOK_NATIVE
assert SERIAL2_CAVE_BYTES[0x26:0x2E] == bytes.fromhex("c3fff2bee501c300")
assert SERIAL2_CAVE_BYTES[0x44:0x4C] == bytes.fromhex("c3fff2bee501c300")
assert SERIAL2_CAVE_BYTES[0x5A:0x60] == b"Hello\n"
assert SERIAL2_CAVE_BYTES[0x60:0x6D] == b"Hello BT-PTT\n"
assert SERIAL2_CAVE_BYTES[0x6D:0x7B] == b"Hello BT-PTT2\n"
SERIAL2_HOOK_NEW = encode_goto32(SERIAL2_HOOK_VA, SERIAL2_CAVE_VA)
assert len(SERIAL2_HOOK_NEW) == 4
SERIAL2_TAIL_NEW = (encode_goto32(TAIL_VFO_VA,
                                  SERIAL2_CAVE_VA + SERIAL2_PTT_OFF)
                    + b"\x00\x00")
assert len(SERIAL2_TAIL_NEW) == 6
# v11 (ch. 44): tailvfo redirects to the stub entry_b (arm + fire), not
# serial_ptt - the stub replays this 6 B and falls into TAIL_B itself.
NORDUMP_V11_TAIL_NEW = (encode_goto32(TAIL_VFO_VA, 0x01EA772E)
                        + b"\x00\x00")
assert len(NORDUMP_V11_TAIL_NEW) == 6

# ---- ch. 44 res_nor dump (--nor-dump, findings/44) --------------------------
# One-shot dump of the FULL external NOR (res_nor, flash 0x100000..0x300000,
# 2 MiB) over /dev/ttyACM0 on a MAIN-PTT press: header line, then 8192 x 256 B
# raw chunks, then footer. Rides on --serial-hello: the v2 serial_ptt tail
# (8 B `c3ff565ee701d300` at cave offset 0x52 = VA 0x01EA7774) is replaced by
# a goto32 into this cave. Read primitive 0x01E4C386 = _norflash_read
# (r0=addr, r1=buf, r2=len, r3=cache=0 direct DMA, success r0==0) - byte-
# matched from SDK norflash.c via vendor-clang compile (findings/44 SS44.2).
# Buffer RAM 0x1C040..0x1C13F (pointer-scan clean). v1's guard byte RAM
# 0x1C030 was never zeroed at boot (field: 'Hello' printed, no NORDUMP
# header); v2 removed the guard (field 2026-12-05: header prints on EVERY
# main-PTT press, but ZERO payload bytes + no footer = silent read-fail bail;
# findings/44 SS44.9). v3 = SELF-DIAGNOSING: static pass CONFIRMED the
# _norflash_read(addr,buf,len,cache) form is correct (vendor objdump + SDK
# norflash.c:355 + wrapper callers), so v3 added a preflight [0x66C8] spi-
# handle != 0 check + 'ERR\n' on any read failure (footer dropped).
# v3 FIELD 2026-12-05 (findings/44 SS44.11): 'ERR\n' fired FAST, radio alive
# -> ROOT CAUSE CONFIRMED: [0x66C8] == 0, the norflash device is NOT OPEN at
# press time (raw _norflash_read has no open check; the tone path opens per
# file access). v4 = OPEN/CLOSE around the dump loop, both FOUND + DECODED
# 2026-12-05 via vendor objdump + 0x66C0-user scan (13 sites):
#   * _norflash_open 0x01E4C478: arg r0 IGNORED; mutex_pend; open_cnt (RAM
#     0x66D3) == 0 -> full init (spi config, JEDEC id -> [0x66C0], capacity
#     -> [0x66C4], spi handle -> [0x66C8], cache malloc); else open_cnt += 1.
#     r0: 0 ok, -14/-19 fail. REFCOUNTED -> safe while tones hold it open.
#   * _norflash_close 0x01E4C972: arg r0 IGNORED; open_cnt -= 1; only at 0
#     full teardown (cache flush/free, spi close). Balanced pair = zero side
#     effects on the tone path.
# v4 cave: open before the loop; close after on BOTH success and read-fail;
# preflight dropped (cause known); 'ERR\n' kept for open/read failure.
# v4 FIELD 2026-12-05 (findings/44 SS44.13): SAME 'ERR\n' FAST, radio alive
# -> ERR came from an open-fail or read-fail bail (preflight was gone).
# v5 = ERROR-CODE DIAGNOSTIC (162 B): err path emitted 2 B 'E' + failing r0
# low byte. v5 FIELD 2026-12-05 (findings/44 SS44.14): after the header,
# EXACTLY 'E' 0x02 -- NOT a documented failure code (ED/F2). Static re-proof:
# _norflash_read's tail is `r0 = r9(&mutex 0x66D8); pop; goto mutex_post`
# => its RETURN VALUE IS THE mutex_post RESULT, not a status; open tails
# likewise. The tone wrapper norfs_dev_read @0x01E4CAF0 maps non-zero -> -14
# and tones work, so tone-context post returns 0; ours returned 2 -> the v4/v5
# != 0 checks BAILED ON SUCCESS (SPI read itself completed fully before the
# tail). v6 = IGNORE ALL DRIVER RETURN VALUES: hdr -> open -> 8192 x (read +
# TX 256 B) -> close -> tail, no err path. v6 FIELD 2026-12-06
# (findings/44 SS44.15): header emitted, ZERO payload, radio CRASHED/REBOOTED
# at the press (dmesg: USB disconnect + hub EMI re-enable) => open FAILED and
# the ignored non-zero meant the first read dereferenced the NULL [0x66C8]
# handle -> fault in the spi helpers. v7 = STATE-BLOCK DIAGNOSTIC PROBE:
# hdr -> open (r0 ignored) -> TX(0, 0x66C0, 16) RAW CTRL BLOCK (flash_id |
# capacity | spi handle | spi_num | r_width | pad | open_cnt) -> ONE read
# (0x100000, 0x1C040, 256, 0) -> TX 256 B -> tail. NO loop, NO close.
# Verdicts: 28 B + reboot = open faulted; 44 B + reboot = read faulted
# (handle NULL after open -> open cannot init in press ctx -> next lever =
# device-framework open); 300 B alive = primitives all work, v6 died in the
# 8192-loop (watchdog) -> per-press slices. The state block shows WHY
# (flash_id 0 = JEDEC fail, handle 0 = not open, capacity expect 0x200000,
# spi_num expect 2).
# Cave work/ch44/nordump.S: 126 B (ends 0x01EA781C, window end 0x01EA7849),
# oracle-clean, jl_sim suite work/ch44/nordump_sim.sh (6/6: hdr args, open
# reached, state-TX args 0x66C0/16 + read args, open r0=2 ignored -> read
# reached, e2e payload TX + tail, chain). UNTESTED on hardware.
NORDUMP_CAVE_VA = 0x01EA779E
# v7 FIELD 2026-12-06 (findings/44 SS44.16): 44 B = header + 16 B state
# block, then REBOOT (dmesg USB re-enumeration) — DECODE flash_id
# 0x00852018 / capacity 0x01000000 / spi handle 2 = OPEN PROVEN OK in press
# ctx; crash is at the read OR the 256 B payload TX (TX only ever proven
# <=22 B here). v8 = STATE-2 DISCRIMINATOR: 24 B state TX (adds spi_num
# b[0x66D0]/r_width b[0x66D1]/open_cnt b[0x66D3]), read, 24 B state TX
# AGAIN, then a 64 B payload TX. Verdicts: 52 B + reboot = read faulted;
# 76 B + reboot = read OK, crash at 64 B TX (chunk-size wall -> deferred
# hello2-safe emit, ch. 43 SS43.11); 140 B alive = all primitives work ->
# full dump in 64 B chunks. Cave 140 B ends 0x01EA782A (window end
# 0x01EA7849), oracle-clean, jl_sim 6/6. UNTESTED on hardware.
# v8 FIELD 2026-12-06 (findings/44 SS44.17): PARTIAL, zero crashes. Read
# PROVEN (state-2 arrived + 64 B REAL JLFS payload: "tone"/"index.idx" dir
# strings at 0x100000, deterministic) but the payload delivered only 2/6 presses
# = SILENT DROP. TX primitive 0x01E5BEF2 full decode: returns BYTES WRITTEN,
# bails when usb_g_ep_write returns 0 (FIFO ring full) with NO RETRY = the drop
# class. v9 = v8 flow + RETRY LOOP: TX(0, buf+written, 64-written) until
# written==64, cap r5=300 tries (closed port = instant 0 returns -> capped
# spin, harmless). Verdicts: 112 B after header EVERY press = retry works ->
# v10 full dump 32768x64 B chunks (T2 watchdog gate); payload still absent
# = not the zero-return class -> deferred hello2-safe emit (ch. 43 SS43.11,
# TX-start 0x01E794A2). Cave work/ch44/nordump.S: 160 B ends 0x01EA783E
# (window end 0x01EA7849), oracle-clean, jl_sim 7/7 (hdr/open/read args,
# open-r0-ignored, FLAKY-stub retry->complete, single-shot e2e, chain).
# v9 FIELD 2026-12-07 (findings/44 SS44.18): payload 3/5 presses (v8: 2/6),
# zero crashes, state blocks healthy every press (fid 0x00852018/cap
# 0x01000000/handle 2, open_cnt +1/press). Retry helps but the cap-300 spin
# is shorter than one full-speed USB frame (1 ms) = drain window too short.
# v10 = SAME cave, cap 65535 (4 B mod-imm 45e02c01 becomes the 6 B li form
# c5 ff ff ff 00 00) so the cave grows
# 160 -> 162 B, ends 0x01EA7840 (window 0x01EA7849, 9 B spare); str_hdr
# 0x01EA782A, retry top 0x01EA7802, done 0x01EA781A. Closed-port worst case
# ~30-60 ms capped spin = harmless. jl_sim 7/7. UNTESTED.
# v10 FIELD 2026-12-07 (findings/44 SS44.19): FAIL - payload 2/4 presses
# (v9: 3/5, v8: 2/6) = cap 65535 ZERO improvement => cap/spin theory DEAD.
# TX primitive 0x01E5BEF2 preserves r4-r7 (loop sound); usb_g_ep_write
# returns len on success / 0 on failure; 65535 immediate retries never
# recover => the payload-TX drop is hardware-LATCHED per press, not a
# drain class. v10c = v10 + in-loop busy-wait DELAY (r8 spin N=65535
# ~1.5-5 ms) before EVERY payload attempt + cap 100 + read len 64
# (saves 2 B): cave 170 B ends 0x01EA7848 (window 0x01EA7849, 1 B spare),
# str_hdr 0x01EA7832, delay li 0x01EA77FC / sub 0x01EA7802 / br 0x01EA7806.
# Discriminator: payload EVERY press = timing/latch class confirmed ->
# paced v11; still dropping = drain-task class -> task emitter or stop.
# jl_sim 7/7 (M5/M6 --max-steps 600000 for the 2x65535 delay spins).
# UNTESTED.
NORDUMP_V10C_CAVE_BYTES = bytes.fromhex(
    "67044020c1ff3278ea014236c3fff2bee501c300c3ff78c4e401c3004020"
    "41e0c0664238c3fff2bee501c30060e08009c1ff40c0010052204320c6ff"
    "86c3e401c600402041e0c0664238c3fff2bee501c30044205d24c7ff40c0"
    "01005620c8ffffff0000f8e0018088f8fc014020711d621fc3fff2bee501"
    "c300441c06e80240fd3ff54d470450ee470780a7c3ff565ee701d3004e4f"
    "5244554d5020313030303030203230303030300a"
)
assert len(NORDUMP_V10C_CAVE_BYTES) == 170
assert NORDUMP_CAVE_VA + len(NORDUMP_V10C_CAVE_BYTES) <= 0x01EA7849
assert NORDUMP_V10C_CAVE_BYTES.endswith(b"NORDUMP 100000 200000\n")
# v11 payload = TASK EMITTER (user picked route (i) after the v10/v10c field
# verdict SS44.19-SS44.21: drops are hardware-LATCHED per press, immune to
# retry count (65535) AND delay (1.5-5 ms) -> the EP drain needs a task
# context the press path never runs in). The emitter streams 16 x 64 B per
# invocation from the CDC polling task behind rx2hook 0x01E717D4, then
# returns (task loop yields -> drain runs). Press-side stub = the serial2
# slot payload below. jl_sim 10/10 (work/ch44/v11_sim.sh). UNTESTED.
# v11.2 emitter - FULL external NOR [0x0,0x1000000) = 16 MiB (CURRENT).
# Same structure as v11; the two end-clamp immediates are 0x1000000
# (60 e0 80 57) not 0x300000. 170 B @0x01EA779E. jl_sim 10/10 (v112_sim.sh).
NORDUMP_CAVE_BYTES = bytes.fromhex(
    "d8e8ff03c9ff84c0010050ee900080f84402c9ff80c00100d0ec904004e1"
    "004460e0805784e9015004815416d0ec9940d0ec9000d0ec981081e90100"
    "049fc9ff40c00100d0ec9004911652204320c8ff86c3e401c800c9ff40c0"
    "0100402091165220c3fff2bee501c300d0ec9004d020d0ec9104d0ec9814"
    "81e9e101c9ff80c00100d0ec900060e0805785e90600c9ff84c00100c014"
    "52ee9080d4e8ff0301174221c3ffd817e701d300"
)
assert len(NORDUMP_CAVE_BYTES) == 170
assert NORDUMP_CAVE_VA + len(NORDUMP_CAVE_BYTES) <= 0x01EA7849
assert NORDUMP_CAVE_BYTES[:2] == bytes.fromhex("d8e8")        # push {r9-r0}
assert NORDUMP_CAVE_BYTES[-12:-10] == bytes.fromhex("0117")   # replay r1=r0.b0
assert NORDUMP_CAVE_BYTES[-10:-8] == bytes.fromhex("4221")    # replay r2=1
# v11 emitter (2 MiB window [0x100000,0x300000)) - FIELD PASS 2026-12-09
# (SS44.23); superseded by v11.2 full-chip; recognition-only.
NORDUMP_V11_CAVE_BYTES = bytes.fromhex(
    "d8e8ff03c9ff84c0010050ee900080f84402c9ff80c00100d0ec904004e1"
    "004460e0405984e9015004815416d0ec9940d0ec9000d0ec981081e90100"
    "049fc9ff40c00100d0ec9004911652204320c8ff86c3e401c800c9ff40c0"
    "0100402091165220c3fff2bee501c300d0ec9004d020d0ec9104d0ec9814"
    "81e9e101c9ff80c00100d0ec900060e0405985e90600c9ff84c00100c014"
    "52ee9080d4e8ff0301174221c3ffd817e701d300"
)
assert len(NORDUMP_V11_CAVE_BYTES) == 170
assert NORDUMP_CAVE_VA + len(NORDUMP_V11_CAVE_BYTES) <= 0x01EA7849
# v11 press-side STUB (serial2 slot 0x01EA7722..0x01EA779D): entry_a =
# serialhook passthrough (replay r0 = b[r7+0x47], resume 0x01E794A6 - stock
# semantics; NO arm on BT-PTT/BT-PTT2 presses, variant strings dropped);
# entry_b @+0x0C = tailvfo fire path (arm cursor 0x1C080 := 0x100000 +
# flag 0x1C084 := 1 + open + TX "Hello" + replay TAIL_VFO -> TAIL_B).
# 78 B + 45 B zero pad = 123 B slot. str "Hello" @0x01EA776A.
NORDUMP_V11_STUB_CAVE_BYTES = bytes.fromhex(
    "50ee7704c3ffa694e701d3006704c3ff80c0010060e08009b0604021b844c3ff"
    "78c4e401c3004020c1ff6a77ea014236c3fff2bee501c300470450ee470780a7"
    "c3ff565ee701d3004e4f5244554d5020313030303030203230303030300a"
) + b"\x00" * 29
assert len(NORDUMP_V11_STUB_CAVE_BYTES) == 123
assert NORDUMP_V11_STUB_CAVE_BYTES[:4] == SERIAL2_HOOK_NATIVE  # entry_a replay
assert NORDUMP_V11_STUB_CAVE_BYTES[0x0C] == 0x67               # entry_b push
assert NORDUMP_V11_STUB_CAVE_BYTES[0x48:0x5E] == b"NORDUMP 100000 200000\n"  # hdr @0x1EA776A
# v11.2 press-side STUB (serial2 slot, 93 B + 30 B zero pad = 123 B):
# entry_a passthrough + entry_b arm cursor:=0 / flag:=1 / open / TX 23 B
# header "NORDUMP 000000 1000000\n" / TAIL_B. str @0x01EA7768 (offset 0x46).
NORDUMP_V112_STUB_CAVE_BYTES = bytes.fromhex(
    "50ee7704c3ffa694e701d3006704c3ff80c001004020b0604021b844c3ff"
    "78c4e401c3004020c1ff6877ea014237c3fff2bee501c300470450ee4707"
    "80a7c3ff565ee701d3004e4f5244554d5020303030303030203130303030"
    "30300a"
) + b"\x00" * 30
assert len(NORDUMP_V112_STUB_CAVE_BYTES) == 123
assert NORDUMP_V112_STUB_CAVE_BYTES[:4] == SERIAL2_HOOK_NATIVE  # entry_a replay
assert NORDUMP_V112_STUB_CAVE_BYTES[0x0C] == 0x67               # entry_b push
assert NORDUMP_V112_STUB_CAVE_BYTES[0x46:0x5D] == b"NORDUMP 000000 1000000\n"  # hdr @0x1EA7768
# v10 payload (RETRY PROBE cap 65535) - FLASHED 2026-12-07 (stage),
# FIELD FAIL 2026-12-07: payload 2/4 presses = cap theory DEAD, drops
# are hardware-LATCHED per press (findings/44 SS44.19); recognition-only.
NORDUMP_V10_CAVE_BYTES = bytes.fromhex(
    "67044020c1ff2a78ea014236c3fff2bee501c300c3ff78c4e401c3004020"
    "41e0c0664238c3fff2bee501c30060e08009c1ff40c0010042e000014320"
    "c6ff86c3e401c600402041e0c0664238c3fff2bee501c3004420c5ffffff"
    "0000c7ff40c0010056204020711d621fc3fff2bee501c300441c06e80240"
    "fd3ff554470450ee470780a7c3ff565ee701d3004e4f5244554d50203130"
    "30303030203230303030300a"
)
assert len(NORDUMP_V10_CAVE_BYTES) == 162
assert NORDUMP_CAVE_VA + len(NORDUMP_V10_CAVE_BYTES) <= 0x01EA7849
assert NORDUMP_V10_CAVE_BYTES.endswith(b"NORDUMP 100000 200000\n")
# v9 payload (RETRY PROBE, cap r5=300) - FLASHED 2026-12-07 (stage),
# FIELD: payload 3/5 presses (v8: 2/6) - retry helps but the 300-try spin
# is shorter than one full-speed USB frame (1 ms) needed to drain the ep
# FIFO ring; zero crashes; recognition-only so --show stays clean.
NORDUMP_V9_CAVE_BYTES = bytes.fromhex(
    "67044020c1ff2878ea014236c3fff2bee501c300c3ff78c4e401c3004020"
    "41e0c0664238c3fff2bee501c30060e08009c1ff40c0010042e000014320"
    "c6ff86c3e401c600402041e0c0664238c3fff2bee501c300442045e02c01"
    "c7ff40c0010056204020711d621fc3fff2bee501c300441c06e80240fd3f"
    "f554470450ee470780a7c3ff565ee701d3004e4f5244554d502031303030"
    "3030203230303030300a"
)
assert len(NORDUMP_V9_CAVE_BYTES) == 160
assert NORDUMP_CAVE_VA + len(NORDUMP_V9_CAVE_BYTES) <= 0x01EA7849
assert NORDUMP_V9_CAVE_BYTES.endswith(b"NORDUMP 100000 200000\n")
# v8 payload (STATE-2 discriminator) - FLASHED 2026-12-06 (stage), FIELD
# partial: read PROVEN, 64 B payload 2/6 presses (FIFO-race silent drop,
# TX returns bytes-written + bails on zero, no retry); zero crashes;
# recognition-only so --show stays clean on the v8 image.
NORDUMP_V8_CAVE_BYTES = bytes.fromhex(
    "67044020c1ff1478ea014236c3fff2bee501c300c3ff78c4e401c3004020"
    "41e0c0664238c3fff2bee501c30060e08009c1ff40c0010042e000014320"
    "c6ff86c3e401c600402041e0c0664238c3fff2bee501c3004020c1ff40c0"
    "01005220c3fff2bee501c300470450ee470780a7c3ff565ee701d3004e4f"
    "5244554d5020313030303030203230303030300a")
assert len(NORDUMP_V8_CAVE_BYTES) == 140
# v7 payload (STATE-BLOCK PROBE, 16 B ctrl block) - FLASHED 2026-12-06
# (stage), FIELD: 44 B = header + 16 B state block then REBOOT at the
# read-or-payload TX; DECODE flash_id 0x00852018 / capacity 0x01000000 /
# handle 2 = OPEN PROVEN OK in press ctx (findings/44 SS44.16); v8 adds a
# second state TX after the read + a 64 B payload TX to discriminate;
# recognition-only so --show stays clean on the v7 image.
NORDUMP_V7_CAVE_BYTES = bytes.fromhex(
    "67044020c1ff0678ea014236c3fff2bee501c300c3ff78c4e401c3004020"
    "41e0c0664230c3fff2bee501c30060e08009c1ff40c0010042e000014320"
    "c6ff86c3e401c6004020c1ff40c0010042e00001c3fff2bee501c3004704"
    "50ee470780a7c3ff565ee701d3004e4f5244554d50203130303030302032"
    "30303030300a")
assert len(NORDUMP_V7_CAVE_BYTES) == 126
# v6 payload (pure streamer) - FLASHED 2026-12-06 (stage), FIELD: header then
# CRASH/reboot at the press (dmesg USB disconnect + hub EMI re-enable), zero
# payload = open FAILED (v5 E 0x02 was open's return), the ignored non-zero
# meant the first read dereferenced the NULL [0x66C8] spi handle -> fault;
# recognition-only so --show stays clean on the v6 image.
NORDUMP_V6_CAVE_BYTES = bytes.fromhex(
    "4020c1ff0a78ea014236c3fff2bee501c300c3ff78c4e401c300670460e0"
    "8049c5ff40c00100c6ff86c3e40147e000204016511642e000014320c600"
    "4020511642e00001c3fff2bee501c30004e10041ff3ff74e4704c3ff72c9"
    "e401c30050ee470780a7c3ff565ee701d3004e4f5244554d502031303030"
    "3030203230303030300a")
assert len(NORDUMP_V6_CAVE_BYTES) == 130
# v5 payload (E+code diagnostic) - FLASHED 2026-12-05 (stage), FIELD: 'E'
# 0x02 = NOT a documented failure code: static proof _norflash_read/open
# RETURN THE mutex_post RESULT, not a status -> the !=0 checks bailed on a
# SUCCESS path; recognition-only so --show stays clean on the v5 image.
NORDUMP_V5_CAVE_BYTES = bytes.fromhex(
    "4020c1ff2a78ea014236c3fff2bee501c300c3ff78c4e401c3009045670460e0"
    "8049c5ff40c00100c6ff86c3e40147e000204016511642e000014320c6008052"
    "4020511642e00001c3fff2bee501c30004e10041ff3ff74d4704c3ff72c9e401"
    "c300048d4704c1ff40c0010052259a40984140204222c3fff2bee501c30050ee"
    "470780a7c3ff565ee701d3004e4f5244554d5020313030303030203230303030"
    "300a")
assert len(NORDUMP_V5_CAVE_BYTES) == 162
# v4 payload (open/close + ERR) - FLASHED 2026-12-05 (full-image write),
# FIELD: ERR fast again = open or read refused (v5 emits WHICH code);
# recognition-only so --show stays clean on the v4 image (superseded).
NORDUMP_V4_CAVE_BYTES = bytes.fromhex(
    "4020c1ff2c78ea014236c3fff2bee501c300c3ff78c4e401c3009049670460e0"
    "8049c5ff40c00100c6ff86c3e40147e000204016511642e000014320c6008052"
    "4020511642e00001c3fff2bee501c30004e10041ff3ff74d4704c3ff72c9e401"
    "c300048e4704c3ff72c9e401c3004020c1ff4278ea014224c3fff2bee501c300"
    "50ee470780a7c3ff565ee701d3004e4f5244554d502031303030303020323030"
    "3030300a4552520a")
assert len(NORDUMP_V4_CAVE_BYTES) == 168
# v3 payload (preflight + ERR, no open) - FLASHED 2026-12-05, FIELD: ERR fast
# = device-not-open (the diagnostic did its job); recognition-only so --show
# stays clean on the v3 image (superseded by v4, mutually exclusive).
NORDUMP_V3_CAVE_BYTES = bytes.fromhex(
    "4020c1ff1e78ea014236c3fff2bee501c30043e0c86630601043670460e08049"
    "c5ff40c00100c6ff86c3e40147e000204016511642e000014320c60080504020"
    "511642e00001c3fff2bee501c30043e00001cc1c4321ff1ef74b4704048a4704"
    "4020c1ff3478ea014224c3fff2bee501c30050ee470780a7c3ff565ee701d300"
    "4e4f5244554d5020313030303030203230303030300a4552520a")
assert len(NORDUMP_V3_CAVE_BYTES) == 154
# v2 payload (guard removed, silent err bail, 'NORDUMP END' footer) -
# FLASHED 2026-12-05, field headers-only; recognition-only so --show stays
# clean on the v2 image (superseded by v3, mutually exclusive).
NORDUMP_V2_CAVE_BYTES = bytes.fromhex(
    "4020c1ff1678ea014236c3fff2bee501c300670460e08049c5ff40c00100c6ff"
    "86c3e40147e000204016511642e000014320c60080594020511642e00001c3ff"
    "f2bee501c30043e00001cc1c4321ff1ef74b4020c1ff2c78ea01422cc3fff2be"
    "e501c30047040481470450ee470780a7c3ff565ee701d3004e4f5244554d5020"
    "313030303030203230303030300a4e4f5244554d5020454e440a")
assert len(NORDUMP_V2_CAVE_BYTES) == 154
# v1 payload (guard-byte design) - FLASHED 2026-12-04, recognition-only so
# --show stays clean on the v1 image (superseded by v2, mutually exclusive).
NORDUMP_V1_CAVE_BYTES = bytes.fromhex(
    "c3ff30c00100384090574021b8404020c1ff2478ea014236c3fff2bee501c300"
    "670460e08049c5ff40c00100c6ff86c3e40147e000204016511642e000014320"
    "c60080594020511642e00001c3fff2bee501c30043e00001cc1c4321ff1ef74b"
    "4020c1ff3a78ea01422cc3fff2bee501c30047040481470450ee470780a7c3ff"
    "565ee701d3004e4f5244554d5020313030303030203230303030300a4e4f5244"
    "554d5020454e440a")
assert len(NORDUMP_V1_CAVE_BYTES) == 168
# serial cave v2 + nordump chain: the serial_ptt 8 B tail's first 4 B become
# goto32 -> NORDUMP_CAVE_VA; remaining bytes are dead after the jump.
assert SERIAL2_CAVE_BYTES[0x52:0x5A] == bytes.fromhex("c3ff565ee701d300")
NORDUMP_SERIAL2_CAVE_BYTES = (
    SERIAL2_CAVE_BYTES[:0x52]
    + encode_goto32(SERIAL2_CAVE_VA + 0x52, NORDUMP_CAVE_VA)
    + SERIAL2_CAVE_BYTES[0x56:])
assert len(NORDUMP_SERIAL2_CAVE_BYTES) == len(SERIAL2_CAVE_BYTES)
assert NORDUMP_SERIAL2_CAVE_BYTES[0x52:0x56] == bytes.fromhex("c0ea1300")
assert (NORDUMP_SERIAL2_CAVE_BYTES[:0x52] == SERIAL2_CAVE_BYTES[:0x52]
        and NORDUMP_SERIAL2_CAVE_BYTES[0x56:] == SERIAL2_CAVE_BYTES[0x56:])

# ---- ch. 45 USB CDC debug console (--serial-console, findings/45) ----------
# Merges findings/43 SS43.13 ideas 1+3 (full-duplex console + RAM/flash peek):
# an ASCII front-end helper (work/ch45_console.py) frames binary commands over
# /dev/ttyACM0; a 207 B compiled-C cave (work/ch45/, ch. 37 toolchain) answers
# them from inside the stock CDC RX scanner context.  Wire (little-endian;
# chunks starting 0x5A stay hands-off for the stock 5A AA A5 protocol):
#   'r' [addr:4][len:4]   -> reply raw bytes (1..0x400; RAM/XIP direct loads)
#   'w' [addr:4][len:4][data] -> RAM write (len<=55, addr<0x01E00000) -> "OK\n"
#   other / malformed     -> "E\n"
# v4 (2026-12-10): the 'n' BT-name-capture command + its classifier hook
# @0x01E7EC98 are DROPPED (~124 B: cap_body + name_entry + n branch) and the
# 'w' RAM-write frame is BACK (~45 B) - net ~80 B headroom; the namehook is
# released (sector 0x83000 freed).  BT names stay available offline from the
# external-NOR dump BT cache @0x800000 (ch.40 SS40.14).
# RX tap: scanner FUN_01e5c0ac @0x01E5C0C6, right after
# `call 0x01E5BC4A  ; n = cdc_read_data(0, buf, 64)` (r0=n, r1=buf): the 4 B
# `dc e9 00 10` (r1 = b[sp]) becomes goto32 rx_entry; the stub re-executes it
# and resumes at 0x01E5C0CA (`04 16` r4=r0).  (v4: the name-capture hook
# @0x01E7EC98 is GONE - name_entry/cap_body removed; the classifier store
# stays STOCK.)  TX = direct blocking cdc_write_data
# 0x01E5BEF2 (gated by handle + bmTransceiver b[0x1AF88]&0x12 -> silent no-op
# when the host port is closed; SS43.9 lists the usb task as blocking-safe).
# UNTESTED on hardware (findings/45); bench gate T0 = frame reply <= 1 s.
# ---- ch. 47 --btlog TBH ring logger (findings/47) --------------------------
# 58 B stub pair in the freed BT-PTT2 bottom region (pfcave site, state
# "btlog"): ltbh @0x01EA76DE hooks the connect-complete routing-byte load
# 0x01E61270 (call-with-link 4 B) and appends [tag 0x02][routing byte]
# records to the RAM ring 0x1C100..0x1C177 (60 x 2 B slots, stride 2,
# u8 pointer cell @0x1C178 = ring offset; alignment self-heal on odd
# garbage; byte-truncation wrap). Read out via --serial-console
# (r 0x1C100 0x100 + r 0x1C178 1). Built + jl_sim 4/4 + oracle-clean
# (findings/47 SS47.5); UNTESTED on hardware. lapp clobbers r0-r4 only.
LOGGER_CAVE_BYTES = bytes.fromhex(
        "d9e8fe037434651d58404122c3fff876ea01c300"
        "5840d5e8fe03c3ff00c1010050ee384754e80100"
        "4420321da940a84141224c1c52ee38478000"
)
TBHLOG_VA = 0x01E61270
TBHLOG_STOCK = bytes.fromhex("50ee640d")          # r0 = b[r6+0xD4]
TBHLOG_NEW = encode_call(TBHLOG_VA, CAVE_VA)      # call w/ link -> ltbh
assert len(LOGGER_CAVE_BYTES) == 58
assert len(TBHLOG_NEW) == 4

CONSOLE_CAVE_VA = 0x01EA7722
CONSOLE_CAVE_BYTES = bytes.fromhex(
        "0516411680ea17005016dce90010c3ffcac0e501d3000816511680ea0c00"
        "0044c3ffac17e701d300801601174221c3ffd817e701d300760414160116"
        "4020114f4e4006f82cb486f805e8c0ffea77ea01412314834881118d0516"
        "4885118a0216f83f86f806e4b0ecff8350162116c0ea140086f80eee00fc"
        "0c6cc0ffffffdf0100ec07504989c3ffa82711025016c300e79cc0ffee77"
        "ea014122018240215604100412160116c3fff2bee5014020c30000040941"
        "11a80a4021190a4222b0084300b82019101980004f4b0a00450a00"
        )
assert len(CONSOLE_CAVE_BYTES) == 207
assert CONSOLE_CAVE_VA + len(CONSOLE_CAVE_BYTES) <= 0x01EA7849
assert CONSOLE_CAVE_BYTES[:2] == bytes.fromhex("0516")       # rx_entry r5=r0
assert CONSOLE_CAVE_BYTES[0x16:0x18] == bytes.fromhex("0816")  # rx2_entry r8=r0
assert CONSOLE_CAVE_BYTES[0xC8:0xCC] == bytes.fromhex("4f4b0a00")  # "OK\n"
assert CONSOLE_CAVE_BYTES[0xCC:0xCF] == bytes.fromhex("450a00")   # "E\n"
RXHOOK_VA = 0x01E5C0C6
RXHOOK_NATIVE = bytes.fromhex("dce90010")   # r1 = b[sp] (u) - displaced insn
RXHOOK_RESUME = 0x01E5C0CA                   # 04 16  r4 = r0
RXHOOK_NEW = encode_goto32(RXHOOK_VA, CONSOLE_CAVE_VA)
assert len(RXHOOK_NEW) == 4 and RXHOOK_NEW == bytes.fromhex("c2ea2c5b")
RX2HOOK_VA = 0x01E717D4           # polling-loop cdc_read_data consumer (v3)
RX2HOOK_NATIVE = bytes.fromhex("01174221")  # r1 = r0.b0 (u); r2 = 1
RX2HOOK_RESUME = 0x01E717D8                  # 04 8c  goto 24
RX2HOOK_NEW = encode_goto32(RX2HOOK_VA, CONSOLE_CAVE_VA + 0x16)
assert len(RX2HOOK_NEW) == 4 and RX2HOOK_NEW == bytes.fromhex("c1eab0af")
RX2HOOK_NORDUMP = encode_goto32(RX2HOOK_VA, NORDUMP_CAVE_VA)  # ch. 44 v11
assert len(RX2HOOK_NORDUMP) == 4

# ---- ch. 37 compiled-C bind route v3 (--bind-c, findings/37 SS37.10-37.11) --
# v1 field-FAILED (SS37.7/37.8): the joiner-addr guard could not tell WHICH
# connect-complete it was watching, so the TID-PTT's own dial-complete hit the
# hook and the cave kicked + re-dialed the command device itself (SPP session
# never re-binds after a forced kick = dead buttons). v3 fix = DIAL STAMP:
# every app-originated dial funnels through the wrapper 0x01E600B4 (exactly 3
# callers: setter-orchestrated 0x01E6022C, bare auto-reconnect FUN_01e66ef8
# 0x01E670C6, settings press FUN_01e6ec9e 0x01E6ECEA; no pointer-table refs).
# A 26 B stamp trampoline (at cave +262 = 0x01EA7828) replaces the wrapper's
# first 4 bytes (goto32) and copies the dialed BD_ADDR (r0) into RAM 0x1C000..
# before re-running the stolen push {rets,r5,r4} + r1=0xB10 and returning to
# +B8. The tbh hook body (compiled C, work/ch37/bind3_c.c, clang -target
# pi32v2 -mcpu=r3 -Oz -mllvm -pi32v2-large-program, link-at-VA, zero relocs)
# engages only when routing byte==1 && idle && BOTH conn records live
# (0x1A5B8/0x1A5D4: inuse byte+0x12 bit5, handle u16 @+6) && DIAL matches
# exactly one => target = the OTHER record = by construction NEVER the device
# the app just dialed (TID-PTT unkickable). tick (TMRADD 0x01E249CE, bt task,
# 500 ms, <=10): FIND 0x01E17420(0,PRIM) -> KDISC 0x01E07B08(h,0x13); once
# gone: mode byte b[0x10E00]:=1 direct + DIRECT inner dial post USP(1,6,PRIM)
# via 0x01E1792E (v3b lesson SS37.14/SS37.16: the dial wrapper 0x01E600B4
# preamble posts 0x4A l2cap_disconnect_all_channel whenever a handle is live
# (@0x01E600EA/EC) = the TID-PTT SPP killer seen in the field, AND the cmd-1
# dispatcher bails when is_1t2_connection() is true (@0x01E17A26/A2A, TRUE in
# the conn-num=2 build with a link up -> v3b's wrapper dial was silently
# dropped). USP(1,6,addr) is the wrapper's OWN inner post @0x01E60114: the 0x3e
# sink rewrites _DAT_00010372, classifier stamps byte 3, HFP+SCO ride the
# dial; the is_1t2 bail is NOP'd at site inchfpbail (R4-proven). STATE sticky 3 until a 0xF0 teardown re-arms
# (self-heal). Statics base 0x1C000: DIAL+0..5 (stamp), PRIM+8..0xD, CTRL+0x10
# (STATE byte0, TICKS byte1). Body always returns the routing byte in r0 (the
# hook replaced the stock load 50ee640d; +4 consumes the byte). Every byte
# upstream-oracle verified (SS37.11); jl_sim gates PASS.
BINDC_HOOK_VA = 0x01E61270
BINDC_CAVE_VA = 0x01EA7722
BINDC_STAMP_OFF = 264                                # stamp inside cave blob
BINDC_STAMP_VA = BINDC_CAVE_VA + BINDC_STAMP_OFF     # 0x01EA7828
BINDC_DIAL_HOOK_VA = 0x01E600B4                      # dial wrapper entry
# Entry prologue = 2 B push (B4) + 4 B `r1 = 2832` (B6..B9): the 4 B goto32
# destroys both; the stamp reproduces BOTH and resumes at 0x01E600BA (the
# first intact boundary — B8 would land mid-instruction, v3 field-FATAL).
BINDC_DIAL_RESUME_VA = 0x01E600BA
BINDC_CAVE_BYTES = bytes.fromhex(
    "002580ea010080007604c0ff64b400000c4004f8080294f838e0c0ff10c00100"
    "40ea00001492c0ff10c001000160914dc1ffb8a5010050ee122152e826281a63"
    "124450ee1e2252e8202850ed1222025d037c0a7a156085e809301d62a61716e8"
    "0045c1ffd4a50100c0ea0800156785e80c3050ed1032a21783e807201260827e"
    "1962897e40ea01000182401656041004c1ffca77ea01c3ffce49e201402042e0"
    "f401c30000047504c4ff10c001004560501780f81502c1ff08c00100c2ff2074"
    "e1014020c200004dc2ff087be0014133c20000e10051c06002ff000a12006197"
    "550460e0870b094061e13f1031268940c2ff08c00100c3ff2e79e10140214126"
    "c30040ea03405504750460e0e03b0d60bd600d61bd610d62bd6241e0100bfdea"
    "3bc4")
assert len(BINDC_CAVE_BYTES) == 290
assert BINDC_CAVE_VA + 288 <= 0x01EA7849             # inside the cave run
assert BINDC_CAVE_BYTES[0:8] == bytes.fromhex("002580ea01008000")  # thunk
assert decode_call(BINDC_CAVE_VA + 2,
                   BINDC_CAVE_BYTES[2:6]) == 0x01EA772A   # thunk -> C body
# stamp: push{rets,r5,r4} + r3=0x1C000 + 3x halfword copy r0->DIAL + r1=0xB10
# + goto32 resume at 0x01E600BA; the 22 B replay the full 6 B stolen prologue
# (`75 04` push + `41 e0 10 0b` r1=2832). Assembled by the upstream oracle
# assembler (pi32v2-isa).
assert BINDC_CAVE_BYTES[BINDC_STAMP_OFF:BINDC_STAMP_OFF + 22] == \
    bytes.fromhex("750460e0e03b0d60bd600d61bd610d62bd6241e0100b")
assert decode_goto32(BINDC_STAMP_VA + 22,
                     BINDC_CAVE_BYTES[286:290]) == BINDC_DIAL_RESUME_VA
BINDC_DIAL_STOCK = bytes.fromhex("750441e0")   # site width 4 B of 6 B window
BINDC_DIAL_HOOK = encode_goto32(BINDC_DIAL_HOOK_VA, BINDC_STAMP_VA)
assert decode_goto32(BINDC_DIAL_HOOK_VA, BINDC_DIAL_HOOK) == BINDC_STAMP_VA
for _bc_v in (0x01E17420, 0x01E07B08, 0x01E1792E, 0x01E249CE,
              0x1A5B8):                              # app targets embedded
    assert bytes([_bc_v & 0xFF, (_bc_v >> 8) & 0xFF,
                  (_bc_v >> 16) & 0xFF,
                  (_bc_v >> 24) & 0xFF]) in BINDC_CAVE_BYTES
BINDC_HOOK = encode_call(BINDC_HOOK_VA, BINDC_CAVE_VA)
assert decode_call(BINDC_HOOK_VA, BINDC_HOOK) == BINDC_CAVE_VA

# ---- ch. 39 B3.4 --jabra-keep (findings/39 SS39.50/SS39.51, 2026-11-30) ----------
# JK-16 = ARM-MAILBOX-ONLY (CURRENT): single tbh hook 0x01E61270 + 122 B body
# @0x01EA7722 (zero-padded to the 242 B window). Classifier/bail/stub/redirect
# hooks RETIRED to stock (their sites stay for --show recognition; JK-15 cave
# = legacy state). Design note in the assert block below. JK-1..JK-15 prose
# further below = HISTORY.
# ---- (orig) ch. 39 B3.4 --jabra-keep (findings/39 SS39.37/SS39.39, 2026-11-27) ----
# JK-11 = JK-10 + CONDITIONAL is_1t2 BAIL BYPASS (28 B stub @0x01EA959C, hook
# @0x01E17A2A): the field-proven root cause of the JK-10 zero-churn (§39.38/39) is
# the cmd-1 bail silently dropping the dial while the Jabra link is up (§37.16).
# Jabra-first two-device keep, JK-10 = TBH-STORE ARM HOOK (one-shot button dial
# at connect-complete) + CLASSIFIER-STORE TAIL HOOK (SPP open +
# record-consistency restore + DEFERRED case-7 ENABLER via ONE timer tick)
# (hand-assembled dual-entry cave, SS39.37). NOTE (JK-10): the arm at mode==3
# described below MOVED to jkb (tbh hook 0x01E61270; @0x01EA77B0 since
# INCOMING bonded auto-joins never classify (SS39.35) and the 500 ms retry
# FLOOD churns but never lands (D4-2, SS39.36); the classifier cave is now the
# TAIL only (mode==1: SPP open + restore + ST_BIND + one TMRADD tick); the
# retry countdown is GONE (jkt binds audio once, no re-post).
# Original JK-3..JK-9 rationale: Rationale (SS39.18): the
# JK-2 tbh hook at
# 0x01E61270 never armed in the field (the routing byte read at BT-task loop
# events 6/7 is stale for this purpose - no button dial observed, and the
# 0xF0 re-arm branch is loop-capable).
# The hook targets the ONLY authoritative write point of the routing byte: the
# classifier store @0x01E7EC98 (FUN_01e7ec28 epilogue path,
# `52 ee 54 1d` = b[r5+0xD4] = r1, r5 = 0xB390 -> b[0xB464]) is replaced by
# a call into the cave. The cave replicates the store for EVERY mode first
# (exact stock behavior, incl. the transient 6 - the transient 5-store at
# 0x01E7EC50 is NOT hooked), then:
#   mode==3 (HFP/headset connect classification) && state==0 && exactly one
#   conn record inuse (bit 0x20 of byte 0x1A5CA XOR 0x1A5E6) && the sole
#   record's BD_ADDR != BTN (reverse guard, SS39.20 - button-first is stock
#   passthrough, never re-dial a connected device):
#     CAPTURE the sole record's Jabra BD_ADDR rec+0..5 -> RAM 0x1C020/0x1C024
#     (two u32 stores; the rec+4 store also lands the Jabra handle at
#     0x1C026 - the old 0x1C014 sv cell is unused since JK-7),
#     state := 0x4A4B3C01 (ST_DIAL | 60 attempts packed in byte 1),
#     stage BTN 6F:E5:E7:FB:12:4F @0x1C018/0x1C01C, post USP(1,6,BTN)
#     DIRECT to dispatcher 0x01E1792E (NEVER the dial wrapper 0x01E600B4 -
#     its 0x4A preamble kills the incumbent SPP, SS37.16). With conn-num=2
#     and one active link the is_1t2 bail is FALSE -> the dial proceeds
#     (SS39.14; NO NOPs anywhere). RETRY (SS39.28/33): the dial is SHARED
#     with a 500 ms TMRADD tick - TMRADD 0x01E249CE(0, jkt, 500),
#     callback jkt @0x01EA780C (dedicated entry, never aliases a mode);
#     while state==ST_DIAL each tick decrements the packed attempts and
#     re-posts the dial (30 s window catches the button's transient
#     advertising window); exhausted -> state := 0 RE-ARMABLE (fixes the
#     stuck-ST_DIAL that killed the zero-build option b, SS39.28). JK-8
#     spaced the ticks to 10 000 ms x 6 to dodge the JK-7 freeze - the
#     field then NEVER landed the dial (SS39.32: the arm path is byte-
#     identical to JK-7 except the constants; the TMRADD thunk has no max
#     clamp - the app posts 80 000 ms @0x01E85174 - so DENSITY itself is
#     what lands the page: queued/overlapping pages give continuous
#     coverage). JK-9 = the JK-7-proven 500 ms x 60 flood RESTORED,
#     keeping ONLY the JK-8 deferred-bind fix (the prime freeze suspect).
#   mode==1 (SPP/button classification) && state==ST_DIAL:
#     open the SPP session FUN_01e1782C(0x1C018, 0, 0x1101) (stock event-3
#     replay - the raw cmd-1 dial brings ACL only, no rfcomm ch-2 session,
#     no +SPP frames, no keying; SS39.20 fix, field-CONFIRMED SS39.22),
#     THEN restore the saved Jabra handle into _DAT_00010372, THEN rewrite
#     the record address *(u32*)0x102F1 = [0x1C020], *(u16*)0x102F5 =
#     [0x1C024] (JK-5: the 0x3e sink FUN_01e5af40 rewrote the WHOLE record
#     to the button on connect-complete - handle-only restore left
#     BTN-addr + Jabra-handle INCONSISTENT and the stock single-audio
#     policy tore the Jabra after the first TX, SS39.22; field SS39.24:
#     S4b y/y/"jabra all the time" = survival FIXED),
#     THEN arm the DEFERRED case-7 audio bind (JK-8 design kept in JK-9,
#     SS39.30/31/33): state
#     byte0 := 3 (ST_BIND). JK-7 called the enabler pair FUN_01e50398(1) +
#     FUN_01e503ca(1) DIRECTLY here - inside the btstack dispatcher
#     (name-result) context - and the field FROZE the BT task 3/3
#     (SS39.30; the app itself never touches the audio path from this
#     context, it defers via timers, ch. 42 SS42.3). The tick now runs the
#     bind at TOP-LEVEL timer context instead: mic enable FUN_01e50398(1)
#     (path 0x20, mirror DAT_0000b476) + speaker enable FUN_01e503ca(1)
#     (path 0, mirror DAT_0000b477) = the stock mode-5/6 re-run for the
#     incumbent (field SS39.24: S5 n = RX stayed on the radio speaker
#     because the second device never gets its own enable pair), THEN state
#     byte0 := 2 (ST_DONE, TERMINAL - bit0 clear stops the tick).
# The tick dispatches on state byte0: 1 = dial-retry, 3 = bind-then-DONE,
# 0/2/other = stop (no re-post). The 30 s window self-closes. KNOWN GAP: no
# teardown repair if the button drops after ST_DONE (echo-latch risk,
# SS30.14.25) - recorded on the field card.
# Body = HAND-ASSEMBLED pi32v2 asm (work/ch39/jk9_a.S; upstream oracle
# assembler pi32v2isa as + ld -Ttext=0x01EA7730; zero relocations;
# llvm-objdump order-verified; upstream pi32v2-isa oracle decode of the
# full cave stream clean; jl_sim 23/23 PASS 2026-11-26: T1/T1t
# (r1=jkt 0x01EA780C, r2=500 at the TMRADD entry)/T1b-e arm+guards,
# T2 tail -> ST_BIND, T2b SPP args, TB1/TB2 tick-bind enabler args r0=1,
# TB3 tick-bind full-run -> ST_DONE byte, T3/T4/T4b mode-1 passthroughs
# (idle/DONE/ST_BIND double gate), T5/T6/T7/T8/T9, TT1 tick 60->59 + USP
# re-post, TT2/TT3 DONE/idle stop, TT4 exhaust -> state:=0). The 6 B
# absolute-call form (80 ff imm32) was REJECTED - vendor-never-emitted +
# sim/hardware semantics unproven (SS39.28); all calls use the proven
# rX = imm32 + call rX pair.
# Cave preamble 14 B @0x01EA7722: push {rets,r9-r4} (79 04 INCLUDES rets -
# pairs with the classifier epilogue 59 04 = {pc,r9-r4}=[sp++]), r5 = r0
# (classifier's live base), r0 = r1 (mode arg), call body, r0 = r5
# (classifier expects r0 preserved across the store), return. RAM statics:
# state u32 @0x1C010 (0 idle / 0x4A4B0001 ST_DIAL / 0x4A4B0004 ST_LANDED
# (JK-13 detector) / 0x4A4B0002 ST_DONE / 0x4A4B0003 ST_BIND unused in
# @0x1C018..1D, saved
# Jabra addr @0x1C020..25, saved handle u16 @0x1C026, retry counter u32
# @0x1C028 (JK-13), 0x1C014 unused. JK-13 tail = store + flip ONLY.
# Cave 292 B
# @0x01EA7722..0x01EA7845 (free run ends 0x01EA7849).
JK_HOOK_VA = 0x01E7EC98
JK_CLS_STORE = bytes.fromhex("52ee541d")            # b[r5+212] = r1 (stock)
JK_CAVE_VA = 0x01EA7722
JK_BODY_VA = 0x01EA7730
JK_PRE = bytes.fromhex("79040516101680ea020050165904")
JK_BODY_BYTES = bytes.fromhex(
    "79040516101680ea0200501659047404c4ff10c00100c1ff64b40000984080f831064160a145c0ffcaa501000a4050ee0c312b1953e83c28c0fff1a501005a2f8a407a258a"
    "417a278a427a3b8a4342328a44522f8a45c2ff6fe5e7fbc26242e0124fc263c2ff01004b4ac2604020c1ffd477ea0142e0b80b4321c5ffec48e201c500049680f814024160"
    "c2ff01004b4a82e80e10c0ff18c00100412042e00111c3ff2c78e101c300c3ff2878ea01c30054047404c4ff10c001004160c2ff01004b4a82e81f1040664221801cc06680"
    "f80528c3ff2878ea01c300049440214126c2fff1a50100c3ff2e79e101c3004020c1ffd477ea0142e0b80b4321c5ffec48e201c5005404c0fff1a5010042208a408a418a42"
    "8a438a448a45c2ff02004b4ac2608000"
)

JK_CAVE_BYTES = JK_BODY_BYTES + b"\x00" * (296 - len(JK_BODY_BYTES))
assert len(JK_PRE) == 14
assert len(JK_BODY_BYTES) == 292
assert len(JK_CAVE_BYTES) == 296
# JK-19 (findings/39 SS39.61/62): CREATE-TIMER classifier cave @0x01EA7722.
# Same proven engine as JK-18 (classifier store hook 0x01E7EC98 + JK-3 14 B
# preamble replicating the store; armed mailbox 0x1A5F1 + dispatcher wake =>
# fold 0x01E2232E -> USP(1,6,mailbox) DEFERS in-task -> event-1 consumer
# LANDS the button with the Jabra ACL up; bind stays NATIVE on the first
# device = goal-audio state seen twice organically, SS39.56/59). ONE fix:
# the tick was DEAD because TMRADD 0x01E249CE NEVER BINDS ITS CALLBACK
# (SS39.60/61: ms>3 = restart-if-present else bare OS post; auto-id maps
# 0->1 so id 0 never exists -> every TMRADD(0,jkt,ms) was a bare post;
# context-INdependent - explains JK-13/17/18 dead ticks uniformly). JK-19
# calls the creation primitive DIRECT: CREATE 0x01E248EC(r0=0, r1=jkt,
# r2=3000, r3=1) via r5 (`c5ff imm32` + `c500`) - claims a pool slot (RAM
# 0xFFB0 x15 stride 0x20), binds cb at entry+0x8, due=now+3000, inserts on
# the 0xB348 list, OS post 0x1111C. One-shot: jkt RE-POSTS CREATE every
# tick (vendor precedent 0x01E22324/0x01E23F56). jkt: state!=ST_ARMED ->
# stop; counter 0x1C028++ == 20 (~60 s cap) -> clmbx; else wake shot
# USP(1,6,mailbox) (process-now churn -> controller activity -> btstack
# task wake -> fold -> DEFERRED dial LANDS) + CREATE re-post. mode-1
# success path UNCHANGED from JK-18: SPP-open 0x01E1782C(0x1C018,0,0x1101)
# (JK-4-proven keying fix, classifier ctx) + clmbx (zero mailbox + ST_DONE
# 0x4A4B0002 -> hijack CLOSED, VM-last clean). tbh stays STOCK 50ee640d;
# NO record restore (restore = RX poison, JK-5 S5). Body 292 B: jkt moved
# to 0x01EA77D4, clmbx 0x01EA7828.
# jl_sim: work/ch39/jk19_sim.sh. UNTESTED (blob services our CREATE entry?
# churn wakes the task?) -> SS39.63.
assert JK_BODY_BYTES[:14] == bytes.fromhex(  # JK-3-proven preamble
    "79040516101680ea020050165904")
assert bytes.fromhex("64b40000") in JK_BODY_BYTES       # r1 = 0x0000B464 store base
assert bytes.fromhex("9840") in JK_BODY_BYTES           # b[r1+0] = r0 (store replica)
assert bytes.fromhex("f1a50100") in JK_BODY_BYTES       # mailbox 0x0001A5F1 imm
assert bytes.fromhex("01004b4a") in JK_BODY_BYTES       # ST_ARMED imm
assert bytes.fromhex("02004b4a") in JK_BODY_BYTES       # ST_DONE imm
assert bytes.fromhex("2e79e101") in JK_BODY_BYTES       # USP VA (tick wake shot)
assert bytes.fromhex("c5ffec48e201") in JK_BODY_BYTES   # r5 = CREATE 0x01E248EC
assert bytes.fromhex("c500") in JK_BODY_BYTES           # call r5 (CREATE x2 sites)
assert bytes.fromhex("2c78e101") in JK_BODY_BYTES       # SPP-open VA (mode-1 success)
assert bytes.fromhex("d477ea01") in JK_BODY_BYTES       # rX = jkt (0x01EA77D4)
assert bytes.fromhex("2878ea01") in JK_BODY_BYTES       # r3 = clmbx (0x01EA7828)
assert bytes.fromhex("124f") in JK_BODY_BYTES           # BTN tail imm
assert bytes.fromhex("ce49e201") not in JK_BODY_BYTES   # TMRADD VA gone (never binds cb)
assert bytes.fromhex("d277ea01") not in JK_BODY_BYTES   # JK-18 jkt VA gone
assert bytes.fromhex("2a78ea01") not in JK_BODY_BYTES   # JK-18 clmbx VA gone
assert bytes.fromhex("05004b4a") not in JK_BODY_BYTES   # ST_WAIT_BTN gone
assert bytes.fromhex("02e109e0") not in JK_BODY_BYTES   # dial-site replay gone
assert bytes.fromhex("04004b4a") not in JK_BODY_BYTES   # ST_LANDED gone
assert bytes.fromhex("5677ea01") not in JK_BODY_BYTES   # old JK-13 jkt VA gone
assert bytes.fromhex("90b30000") not in JK_BODY_BYTES   # tbh r6 base gone
assert bytes.fromhex("50ee640d") not in JK_BODY_BYTES   # tbh passthrough gone
assert bytes.fromhex("82ea5732") not in JK_BODY_BYTES   # tbh hook bytes absent
assert JK_CAVE_VA + len(JK_CAVE_BYTES) <= 0x01EA784A    # end of the free run
JK_HOOK = encode_call(JK_HOOK_VA, JK_CAVE_VA)
assert decode_call(JK_HOOK_VA, JK_HOOK) == JK_CAVE_VA
# JK-10 (findings/39 SS39.36/37): arm MOVED to the connect-complete tbh site
# (incoming auto-joins never classify, SS39.35). jkb = entry_b inside the
# same cave; R3-R8 prove this hook site safe at every connect-complete.
JK_TBH_HOOK_VA = 0x01E61270
JK_TBH_HOOK_CTX = bytes.fromhex("50ee640d")   # r0 = b[r6+212] (u)
JK_TBH_CAVE_VA = 0x01EA7722                   # jkb (work/ch39/jk16_a.S)
JK_TBH_HOOK = encode_call(JK_TBH_HOOK_VA, JK_TBH_CAVE_VA)
assert decode_call(JK_TBH_HOOK_VA, JK_TBH_HOOK) == JK_TBH_CAVE_VA
# JK-15 (findings/39 SS39.48): boot-dial redirect hook. Stock reconnect dial
# insn `r2 = r14 + 0x9` (r14 = 0x1A4C0 -> record 0x1A4C9) @0x01E19EEC becomes
# a goto32 into jkr; resume 0x01E19EF0 (`40 21` r0=1, untouched). jkr replays
# the insn on pass-through, so stock reconnect behavior is intact unless the
# FIRST dial fires while state==0 (then it targets the BTN buffer instead).
JK_REDIR_VA = 0x01E19EEC
JK_REDIR_STOCK = bytes.fromhex("02e109e0")      # r2 = r14 + 0x9 (4 B)
JK_JKR_VA = 0x01EA775C                          # jkr (work/ch39/jk15_a.S)
JK_REDIR_HOOK = encode_goto32(JK_REDIR_VA, JK_JKR_VA)
assert decode_goto32(JK_REDIR_VA, JK_REDIR_HOOK) == JK_JKR_VA
assert JK_REDIR_HOOK == bytes.fromhex("c4ea366c")
# JK-11 (findings/39 SS39.39): CONDITIONAL is_1t2 bail bypass. The bail
# `80 f8 cb 00` @0x01E17A2A (if (r0 != 0) goto 0x01E17BC4) silently drops
# EVERY cmd-1 dial while a link is up (SS37.16 field proof: v3b never
# re-dialed; v4 global NOP fired but crashed the series, SS37.17). JK-11
# replaces the bail with a goto32 into a 28 B stub at the verified-ALLZERO
# window 0x01EA959C (cross-version v44/v45/v50 + zero inbound pointers).
# The stub forwards to the stock post path 0x01E17A2E only when r0 == 0
# (is_1t2 false — stock pass) or state 0x1C010 == 0x4A4B0001 ST_DIAL (our
# one-shot window); otherwise it replicates the stock drop 0x01E17BC4.
JK_BAIL_VA = 0x01E17A2A
JK_BAIL_STOCK = bytes.fromhex("80f8cb00")        # if (r0 != 0) goto drop
JK_STUB_VA = 0x01EA959C
JK_STUB_BYTES = bytes.fromhex(
    "0049c1ff10c001001160c2ff01004b4a82e80210fbea3d72fbea0673")
assert len(JK_STUB_BYTES) == 28
assert JK_STUB_BYTES == bytes.fromhex("0049c1ff10c001001160c2ff01004b4a82e80210fbea3d72fbea0673")                   # work/ch39/jk11_stub.bin
assert JK_STUB_VA + len(JK_STUB_BYTES) <= 0x01EA95D1   # 53 B verified window
JK_BAIL_HOOK = encode_goto32(JK_BAIL_VA, JK_STUB_VA)
assert JK_BAIL_HOOK == bytes.fromhex("c4eab78d")
assert decode_goto32(JK_BAIL_VA, JK_BAIL_HOOK) == JK_STUB_VA

# Legacy recognition (findings/39 SS39.23/SS39.24): the JK-5 252 B cave payload
# (14 B preamble + 238 B body) lived at 0x01EA7722 on flashed images (the radio
# may still carry it) - recognised inside the wider JK-6 window by _jk_reg.
JK5_LEGACY_CAVE_BYTES = JK_PRE + bytes.fromhex(
    "7404c4ff10c001004160c2ff64b40000a84080f802061144540480f8fd03c0ff01004b4a"
    "80e8f811c0ff18c00100c3ff2c78e101412042e00111c3004862c1ff7203010098604064"
    "c1fff10201009060486a9862c0fff23f494a401cc0605404c0ffcaa50100094050ee0c21"
    "291951e8d3290a40c1ffbca50100c0ffd8a5010032ea20001016c3ffb8a50100c1ffd4a5"
    "010032ea200031161260c3ff6fe5e7fb83e805200a6043e0124f03e8b521c2ff72030100"
    "2a60ca621160c1640860c86ac0fff13f494a401cc060c0ff5f25e6fb401cc06240e0124f"
    "c866c2ff18c00100c3ff2e79e10140214126c3005404")
assert len(JK5_LEGACY_CAVE_BYTES) == 252


# Legacy recognition (findings/39 SS39.25/SS39.26): the JK-6 272 B cave payload
# (14 B preamble + 258 B compiled-C body) is on the currently-flashed radio -
# recognised inside the wider JK-7 window by _jk_reg.
JK6_LEGACY_CAVE_BYTES = JK_PRE + bytes.fromhex(
    "7404c4ff10c001004160c2ff64b40000a84080f80206114e540480f8fd03c0ff01004b4a"
    "80e8f811c0ff18c00100c3ff2c78e101412042e00111c3004862c1ff7203010098604064"
    "c1fff10201009060486a9862c1ff9803e5014021c100c1ffca03e5014021c100c0fff23f"
    "494a401cc0605404c0ffcaa50100094050ee0c21291951e8c9290a40c1ffbca50100c0ff"
    "d8a5010032ea20001016c3ffb8a50100c1ffd4a5010032ea200031161260c3ff6fe5e7fb"
    "83e805200a6043e0124f03e8ab21c2ff720301002a60ca621160c1640860c86ac0fff13f"
    "494a401cc060c0ff5f25e6fb401cc06240e0124fc866c2ff18c00100c3ff2e79e1014021"
    "4126c3005404")
assert len(JK6_LEGACY_CAVE_BYTES) == 272


# Legacy recognition (findings/39 SS39.28/SS39.30): the JK-7 286 B cave payload
# (14 B preamble + 272 B hand-asm body) is on the currently-flashed radio -
# recognised inside the wider JK-9 window by _jk_reg.
JK7_LEGACY_CAVE_BYTES = JK_PRE + bytes.fromhex(
    "7404c4ff10c001004160c2ff64b40000a84000f8290680f8260251e82400c0ff18c00100412042e00111c3ff2c78e101c300486bc1ff7203010098604064c1fff10201009060486a"
    "98624021c1ff9803e501c1004021c1ffca03e501c100c0ff02004b4ac0605404f15ec0ffcaa50100094050ee0c21291951e8f529c5ffb8a501000a4052e8022a463cd51d5160c2ff"
    "6fe5e7fb82e80610596242e0124f82e80110f7815160c1645161c165c1ff013c4b4ac160c1ff6fe5e7fbc16241e0124fc966018154041004c2ff18c0010040214126c3ff2e79e101"
    "c300c1ff2078ea01402042e0f401c3ffce49e201c30000041004c0ff10c001000160014751e8050a094101ea030040ea000000048941e79b")
assert len(JK7_LEGACY_CAVE_BYTES) == 286


# Legacy recognition (findings/39 SS39.31/SS39.32): the JK-8 294 B cave payload
# (14 B preamble + 280 B hand-asm body, 10 s x 6 retry) is on the
# currently-flashed radio - recognised inside the wider JK-9 window by
# _jk_reg. SAME LENGTH as the JK-9 cave: recognition is by CONTENT.
JK8_LEGACY_CAVE_BYTES = JK_PRE + bytes.fromhex(
    "7404c4ff10c001004160c2ff64b40000a84000f81f0680f81c0251e81a0051e8180ac0ff18c00100412042e00111c3ff2c78e101c300486bc1ff7203010098604064c1fff10201009060486a98624023"
    "c8405404f15ec0ffcaa50100094050ee0c21291951e8f529c5ffb8a501000a4052e8022a463cd51d5160c2ff6fe5e7fb82e80610596242e0124f82e80110f7815160c1645161c165c1ff01064b4ac160"
    "c1ff6fe5e7fbc16241e0124fc966018154041004c2ff18c0010040214126c3ff2e79e101c300c1ff0c78ea01402042e01027c3ffce49e201c30000047404c4ff10c00100416051e8140051e80d084021"
    "c1ff9803e501c1004021c1ffca03e501c1004022c8405404494101ea030040ea00405404c941e78d")
assert len(JK8_LEGACY_CAVE_BYTES) == 294
# ch. 39 JK-9 legacy recognition (findings/39 SS39.33/SS39.34): the 294 B
# JK-9 cave (14 B preamble + 280 B body, 500 ms x 60 flood) was flashed
# (work/ch39_jk9.bin a04d0d81...). SAME LENGTH as the JK-8 cave: recognition
# is by CONTENT.
JK9_LEGACY_CAVE_BYTES = JK_PRE + bytes.fromhex(
    "7404c4ff10c001004160c2ff64b40000a84000f81f0680f81c0251e81a0051e8180ac0ff18c00100412042e00111c3ff2c78e101c300486bc1ff7203010098604064c1fff10201009060486a98624023"
    "c8405404f15ec0ffcaa50100094050ee0c21291951e8f529c5ffb8a501000a4052e8022a463cd51d5160c2ff6fe5e7fb82e80610596242e0124f82e80110f7815160c1645161c165c1ff013c4b4ac160"
    "c1ff6fe5e7fbc16241e0124fc966018154041004c2ff18c0010040214126c3ff2e79e101c300c1ff0c78ea01402042e0f401c3ffce49e201c30000047404c4ff10c00100416051e8140051e80d084021"
    "c1ff9803e501c1004021c1ffca03e501c1004022c8405404494101ea030040ea00405404c941e78d")
assert len(JK9_LEGACY_CAVE_BYTES) == 294
# ch. 39 JK-15 legacy recognition (findings/39 SS39.48/SS39.50): the 242 B
# JK-15 cave (14 B preamble + 228 B body, boot-dial redirect + mirror
# dial) was flashed (work/ch39_jk15.bin abb18236...). Recognised inside
# the 242 B window by _jk_reg; recognition is by CONTENT.
JK15_LEGACY_CAVE_BYTES = JK_PRE + bytes.fromhex(
    "7404c2ff64b40000a840c4ff10c001004160c2ff01004b4a82e80710422382e80400c0ff02004b4ac0605404c2ff10c0010021608149c0ff05004b4aa060c2ff18c00100fbea"
    "bc9302e109e0fbeab8937404c4ff10c001004160c2ff05004b4a82e83a10c0ffcaa501000a4050ee0c312b1953e83128c1ffb8a5010052e8022a423c911c1260c3ff6fe5e7fb"
    "83e824201a6243e0124f83e81f20c1ffc9a401001a405b2f83e80b2041e0ce1a1a40532f83e80520c0ff02004b4ac060048dc0ff01004b4ac060c2ffc9a4010040214126c3ff"
    "2e79e101c300c6ff90b3000050ee640d5404")
assert len(JK15_LEGACY_CAVE_BYTES) == 242
# ch. 39 JK-16 legacy recognition (findings/39 SS39.52/SS39.53): the 122 B
# arm-mailbox-only body was flashed (work/ch39_jk16.bin eedbe862..., FIELD-
# FAILED goal miss #13). Recognised inside the 296 B window by _jk_reg + the
# teach loops; recognition is by CONTENT.
JK16_LEGACY_CAVE_BYTES = bytes.fromhex(
    "7404c4ff10c001004160422082e82f10c0ffcaa501000a4050ee0c312b1953e82628c1ffb8a5010052e8022a423c911c1260c3ff6fe5e7fb83e806201a6243e0124f83e80120"
    "0493c0fff1a501005a2f8a407a258a417a278a427a3b8a4342328a44522f8a45c2ff01004b4ac260c6ff90b3000050ee640d5404"
)
assert len(JK16_LEGACY_CAVE_BYTES) == 122
# ch. 39 JK-17 legacy recognition (findings/39 SS39.55/SS39.56): the 296 B
# timer-wake body was flashed (work/ch39_jk17.bin 0aaf1300..., FIELD-RAN:
# goal engine PROVEN organically, tick dead from tbh ctx). Recognised by
# _jk_reg + the teach loops; recognition is by CONTENT.
JK17_LEGACY_CAVE_BYTES = bytes.fromhex(
    "7404c4ff10c001004160915ac0ffcaa501000a4050ee0c312b1953e84428c1ffb8a5010052e8022a423c911c1260c3ff6fe5e7fb83e806201a6243e0124f83e801201491c0ff"
    "f1a501005a2f8a407a258a417a278a427a3b8a4342328a44522f8a45c2ff01004b4ac2604020c1ffd477ea0142e0b80bc3ffce49e201c3000493c2ff01004b4a82e80e10c0ff"
    "caa501000a4050ee0c3152e8062853e80428c3ff2c78ea01c300c6ff90b3000050ee640d54047404c4ff10c001004160c2ff01004b4a82e82110c1ff28c0010010604221801c"
    "906080f80528c3ff2c78ea01c300049340214126c2fff1a50100c3ff2e79e101c3004020c1ffd477ea0142e0b80bc3ffce49e201c3005404c0fff1a5010042208a408a418a42"
    "8a438a448a45c2ff02004b4ac2608000"
)
assert len(JK17_LEGACY_CAVE_BYTES) == 296
# ch. 39 JK-18 legacy recognition (findings/39 SS39.57/SS39.59): the 294 B
# classifier-wake body was flashed (work/ch39_jk18.bin c38b02e8..., FIELD-
# FAILED goal miss #15 - tick dead, root cause TMRADD never binds cb).
# Recognised inside the 296 B window by _jk_reg + the teach loops.
JK18_LEGACY_CAVE_BYTES = bytes.fromhex(
    "79040516101680ea0200501659047404c4ff10c00100c1ff64b40000984080f830064160a144c0ffcaa501000a4050ee0c312b1953e83b28c0fff1a501005a2f8a407a258a"
    "417a278a427a3b8a4342328a44522f8a45c2ff6fe5e7fbc26242e0124fc263c2ff01004b4ac2604020c1ffd277ea0142e0b80bc3ffce49e201c300049680f814024160c2ff"
    "01004b4a82e80e10c0ff18c00100412042e00111c3ff2c78e101c300c3ff2a78ea01c30054047404c4ff10c001004160c2ff01004b4a82e82110c1ff28c001001060422180"
    "1c906080f80528c3ff2a78ea01c300049340214126c2fff1a50100c3ff2e79e101c3004020c1ffd277ea0142e0b80bc3ffce49e201c3005404c0fff1a5010042208a408a41"
    "8a428a438a448a45c2ff02004b4ac2608000"
)
assert len(JK18_LEGACY_CAVE_BYTES) == 294


def _pf_body7_h2():
    """PF7 press body (10 bytes) for BT-PTT2: flag + push key 0x2A."""
    return (bytes.fromhex("4021")                       # r0 = 1
            + encode_goto32(PF_BODY7_VA + 2, CAVE_PRESS_VA)
            + b"\x00\x00\x00\x00")


def _pf_body8_h2():
    """PF8 press body (8 bytes) for BT-PTT2: flag + push key 0x2A."""
    return (bytes.fromhex("4021")                       # r0 = 1
            + encode_goto32(PF_BODY8_VA + 2, CAVE_PRESS_VA)
            + b"\x00\x00")


def _pf_bt2_release(site_va):
    """Release body (4 bytes) for BT-PTT2: goto the cave release helper."""
    return encode_goto32(site_va, CAVE_REL_VA)


# Release-dispatch images produced by the OBSOLETE pre-1.0 model
# (tbb-swap + odpttup), kept so already-flashed images stay recognised.
_PF_REL_LEGACY = {
    "legacy odpttup": (PF_REL_NATIVE[:0x0A]
                       + _pf_bt_release(REL_OD_BODY_VA)
                       + PF_REL_NATIVE[0x12:]),
    "legacy swap": (bytes.fromhex("00f8030e 00f80910".replace(" ", ""))
                    + PF_REL_NATIVE[8:]),
    "legacy swap+odpttup": (bytes.fromhex("00f8030e 00f80910".replace(" ", ""))
                            + PF_REL_NATIVE[8:0x0A]
                            + _pf_bt_release(REL_OD_BODY_VA)
                            + PF_REL_NATIVE[0x12:]),
}

# tbb table entries of values 7/8 (offset /2 from the table). The new model
# never touches them; an image whose table IS swapped comes from the old
# model and must not be re-patched by this one.
PF_TBB_78_VA = 0x01E75DE2
PF_TBB_78_NATIVE = bytes.fromhex("2e33")
PF_TBB_78_SWAPPED = bytes.fromhex("332e")

# --------------------------------------------------------------------------
# --conn-num: stack connection-count gate (multipoint experiment, ch. 22
# SS9B.10). The app's BT init (0x01E60EB0) calls __set_user_ctrl_conn_num(1)
# at 0x01E182B0: a read-modify-write of the flag word at RAM 0xBF39
# (user_stack_configs + 0x15) that clears bits 4-5 and then runs `r1 |= 16`
# at 0x01E182DC, i.e. conn_num = 1. The JieLi API (avctp_user.h) documents
# it as "number of BT connections supported; controls discoverability and
# the reconnect flow". `r1 |= 32` (byte 0x25) asks for conn_num = 2.
# conn_num = 2 ALONE was hardware-tested 2026-10-03 and is NOT sufficient
# (eviction persisted - ch. 22 SS9B.11: the reader is scan-management only
# and the app keeps one device struct). It is, however, a member of the
# E6 combo that IS hardware-confirmed 2026-10-08 (ch. 27 SS27.11): with
# --no-kick --force-page-scan --force-role-keep --no-disconnect-13 the radio
# holds two ACL links (incumbent SPP + radio-initiated second join) and SPP
# keys work with both devices up. The app still models ONE remote device
# (RAM 0x102F0), so audio/mic routing follows the current-device struct.
# --------------------------------------------------------------------------
CONN_NUM_VA = 0x01E182DC
CONN_NUM_CTX_VA = 0x01E182CC
CONN_NUM_CTX = bytes.fromhex(
    "71 e1 30 40 92 b8 8a 43 92 b0 8a 42 92 a8 8a 41 31 24")
CONN_NUM_STATES = {"1": bytes.fromhex("3124"), "2": bytes.fromhex("3125")}
CONN_NUM_LABELS = {
    "1": "conn_num = 1 (stock: single BT device)",
    "2": "conn_num = 2 (multipoint: two BT devices; E6 combo, HW-confirmed)",
}

# --------------------------------------------------------------------------
# --no-kick: the app's disconnect kick (multipoint Option A, Findings ch. 26
# SS26.4 / SS26.7). The routine at 0x01E5B22A is the ONLY code path in the
# app that disconnects a connected BT device: if the device struct at RAM
# 0x102F0 holds a connection handle (offset 0x82, RAM 0x10372) it sets state
# 4 and posts cmd 5 to the BT command queue (0x1A688); the relay handler
# (0x01E22890, case 5 at 0x01E22996) runs hci_disconnect_cmd with reason 19.
# The app calls the kick before paging a second device - and on BT off /
# menu disconnect - which is why a second device always EVICTS the first
# even with --conn-num=2 (hardware-confirmed, ch. 22 SS9B.6.1, ch. 26).
# Replacing the entry with `r0 = 3; rts` (40 23 80 00) mimics the stock
# "no connection" early-return: nothing is ever torn down. EXPECT SIDE
# EFFECTS: turning Bluetooth off and the menu "disconnect" no longer
# release the link (power-cycle instead), and the stack still owns ONE
# conn_info slot, so a second device joins as a passive "ghost link" -
# whether its SPP keys reach the app is the experiment. HW round 1
# 2026-10-05 (ch. 26 SS26.9): kick-NOP CONFIRMED - incoming attempts no
# longer evict the incumbent. Option A = this flag combined with --conn-num=2.
# --------------------------------------------------------------------------
NOKICK_VA = 0x01E5B22A
NOKICK_CTX_VA = NOKICK_VA
NOKICK_CTX = bytes.fromhex("7504 c5ff f002 0100 50ed 5208 004f bf ea")
NOKICK_STATES = {
    "stock": bytes.fromhex("7504c5ff"),
    "disabled": bytes.fromhex("40238000"),  # r0 = 3; rts
}
NOKICK_LABELS = {
    "stock": "kick active: disconnects the current device (stock)",
    "disabled": "r0 = 3; rts (kick disabled: never disconnects; HW-confirmed)",
}

# --------------------------------------------------------------------------
# --force-page-scan: keep page scan enabled while connected (multipoint
# Option A2, Findings ch. 26 SS26.9). With --no-kick the radio no longer
# evicts the first device (hardware-confirmed), but it still answers no
# incoming pages once a link is up: btmon shows "Page Timeout (0x04)",
# i.e. page scan is OFF while connected. The scan policy (BT task cases
# 0xd/0xf) only re-enables page scan when is_1t2_connection() is FALSE,
# and the vendor's 1-to-2 scan logic lived in multi_bd.c, which is
# compiled EMPTY in this firmware. The page-scan setter at 0x01E18AFC
# updates bit 1 of the scan byte (RAM 0xBEC8) and issues
# hci_write_scan_enable (0x0C1A); its disable decision is the pair of
# instructions at 0x01E18B0E (`if (r0 != 0) goto keep; r4 = r2` i.e.
# cleared). NOP-ing both makes EVERY call enable page scan, so the
# stack's post-connect "disable" turns it ON instead and the radio stays
# connectable while a headset holds HFP. HW-observed 2026-10-07 (E4 round,
# ch. 27): incoming pages are ANSWERED while connected (the earlier
# "Page Timeout" refuses are gone; the link then died at controller level
# for the INCOMING topology - see ch. 27 SS27.11: outgoing joins work).
# --------------------------------------------------------------------------
PAGESCAN_VA = 0x01E18B0E
PAGESCAN_CTX_VA = PAGESCAN_VA
PAGESCAN_CTX = bytes.fromhex("8041 2416 9c40 bfea")
PAGESCAN_STATES = {
    "stock": bytes.fromhex("80412416"),
    "forced": bytes.fromhex("00000000"),  # nop; nop -> always enable
}
PAGESCAN_LABELS = {
    "stock": "page scan follows stack policy (off while connected)",
    "forced": "nop; nop (page scan always enabled; pages answered while connected)",
}

# --------------------------------------------------------------------------
# --force-role-keep: HCI Accept Connection Request role -> keep-role
# (multipoint experiment E4, Findings ch. 27 SS27.8). The stack task event
# switch (0x01E19E44, case 4 = Connection Request) accepts incoming ACL
# links; the role parameter is chosen by a stack-config flag:
#
#     01E1A03A  lb.z r0,[r9 + 0x107]     ; r0 = b[0xC02B] (r9 = 0xBF24,
#                                           _stack_config base, ch.22 SS9B.10.2)
#     01E1A03E  jmnz r0,#0x8,0x01e1a4c8  ; bit 3 set -> role 0xAA path
#     01E1A044  mov r1,#0x1              ; else role = 1 (become master)
#     ...
#     01E1A4C8  mov r1,#0xaa             ; vendor "keep role"
#     01E1A4CA  mov r0,r5 ; call 0x01e086f2  ; HCI Accept Connection Request
#
# The config blob @0x01EC2064 initialises b[0xC02B] = 0x00, so stock accepts
# every incoming ACL with role 1 (become master). The round-2 btmon capture
# (ch. 27) shows a second link paged while a headset holds HFP dies at the
# LL level ~644 ms after the page (Connect Complete 0x13) - the controller
# terminates it, plausibly over a role conflict (the radio is already master
# on the headset link). Replacing the config test with an unconditional goto
# to the 0xAA load makes the radio accept the second link with keep-role.
# Only the ACL path reaches this site (SCO / eSCO / reject branch away
# earlier), so SCO setup keeps role 1; registers are identical at the jump.
# HW-TESTED 2026-10-07: FAILED - the role parameter is not the trigger. With the
# full E4 build the second incoming link still dies at the LL level ~722 ms after
# the page (Connect Complete 0x13; same signature as the A2 round-2 capture,
# ~644 ms) - and the PC's page even offered "Role switch: Allow peripheral", so
# the stock role-1 accept was permitted too. Also observed: a radio-initiated
# headset join killed the incumbent PC SPP link despite --no-kick (a second
# eviction path beyond the NOPed kick - see ch. 27 SS27.8 for the E3 follow-up).
# Combine with --conn-num=2 --no-kick --force-page-scan.
# --------------------------------------------------------------------------
ROLEKEEP_VA = 0x01E1A03A
ROLEKEEP_CTX_VA = ROLEKEEP_VA
ROLEKEEP_CTX = bytes.fromhex("50ee 9701 61ff 0800 4202")
ROLEKEEP_STATES = {
    "stock": bytes.fromhex("50ee970161ff08004202"),
    "forced": bytes.fromhex("c0ea4502000000000000"),  # goto 0x01E1A4C8; nop x3
}
ROLEKEEP_LABELS = {
    "stock": "ACL accept role from config (stock: role 1, become master)",
    "forced": "goto role-0xAA load (accept keep-role; E4 FAILED 2026-10-07, harmless in combo)",
}

# --------------------------------------------------------------------------
# --no-disconnect-13: disable the app's reason-0x13 disconnect executor
# (multipoint experiment E6, Findings ch. 27 SS27.9). E3 (hardware 2026-10-08,
# btmon capture): with --no-kick active, a RADIO-INITIATED headset join still
# killed the incumbent PC SPP link - but GRACEFULLY: L2CAP Disconnection
# Request/Response on the RFCOMM CIDs, then HCI Disconnect Complete reason
# 0x13 (Remote User Terminated). That is the app's host stack, not the
# controller. The executor is the call at 0x01E178CE inside 0x01E178B2
# (find connection via 0x01E17420 modes 0/2, then disconnect(handle, 0x13)
# through the wrapper at 0x01E07B08). Its callers are every app-level
# "disconnect current device" route: the BT API dispatcher 0x01E1792E case
# 0x4A (callers: BT mode-set 0x01E60188 and the BT task UI state machine
# 0x01E61E22 - the "connect selected device" flow that posts 0xc,0xe,0x12,
# 5,0x4a) and the stack command dispatcher 0x01E21AF8 cases 8/10 (disconnect
# by address). NOP-ing this one call silences ALL of them; the function then
# falls through to `mov r0,r4` (r4 = 0) and returns "disconnected", so every
# caller behaves as if the teardown succeeded. The kick route (cmd 5 ->
# 0x01E074DE, also reason 0x13) is separate and already covered by --no-kick.
# EXPECT SIDE EFFECTS: menu "disconnect" and explicit disconnect commands no
# longer release a link (power-cycle instead); the app's device struct and
# the stack's conn_info slot are NOT freed, so app state diverges from the
# link state - whether the radio can then page a SECOND device while the
# first link stays up (and whether the controller permits it) is exactly the
# E6 experiment. Combine with --conn-num=2 --no-kick --force-page-scan.
# HW-CONFIRMED 2026-10-08 (E6, ch. 27 SS27.11): the incumbent PC SPP link
# SURVIVES a radio-initiated headset join; both links stay up and SPP PTT
# works. Side effect: after a second device joins, the radio's AT+MPTT
# squelch notifications arrive malformed on the first device's SPP channel
# (cr-bit flipped, "+MP" fragments); the +SPP=P/R echo path is unaffected.
# --------------------------------------------------------------------------
DISC13_VA = 0x01E178CE
DISC13_CTX_VA = DISC13_VA
DISC13_CTX = bytes.fromhex("bfea 1b81 4016 5504".replace(" ", ""))
DISC13_STATES = {
    "stock": bytes.fromhex("bfea1b81"),
    "disabled": bytes.fromhex("00000000"),  # nop; nop -> never disconnects
}
DISC13_LABELS = {
    "stock": "call disconnect(handle, 0x13) (app teardown active)",
    "disabled": "nop; nop (app 0x13 disconnects disabled; E6 HW-confirmed)",
}

# --------------------------------------------------------------------------
# --no-pairing-kick (EXPERIMENTAL / UNTESTED): disable the app's reason-0x16
# disconnect-all executor used by the PAIRING / new-device flow.
#
# E6 HW evidence (2026-10-08, user report): with --no-disconnect-13 active,
# joining an ALREADY-PAIRED device no longer evicts the incumbent link - but
# putting the radio in pairing mode and pressing "connect" on a NEW device
# still kicks it. That path uses the stack BT-task dispatcher 0x01E21AF8's
# reason-0x16 sites, which call the thunk 0x01E19492 (a bare `goto
# 0x01E07B08`, the same disconnect wrapper as the 0x13 path):
#   0x01E21DE4 - inside the disconnect-ALL loop over the 2-slot conn array
#                (stride 0x1C, in-used bit 0x20000000 of the word at +0xC);
#                after the call it sets the "was connected" flag r5=1 and
#                continues, then resets scan state. NOP-ing the call leaves
#                the loop and scan reset intact.
#   0x01E21EC4 - single disconnect(handle, 0x16) from a message field
#                (handle at msg+6); NOP-ing falls through to the return.
# E6 proved OUTGOING pages while connected work (radio paged the headset
# while the PC held SPP), so pairing a new device without freeing the
# incumbent link has a real chance. SIDE EFFECTS: any action that uses
# these paths (pairing-mode teardown, explicit 0x16 disconnect commands)
# no longer releases links; power-cycle instead. Combine with the full
# multipoint recipe (--conn-num=2 --no-kick --force-page-scan
# --no-disconnect-13).
# --------------------------------------------------------------------------
PAIRKICK_ALL_VA = 0x01E21DE4
PAIRKICK_ONE_VA = 0x01E21EC4
PAIRKICK_ALL_CTX = bytes.fromhex("bfea55bb4521c63c")
PAIRKICK_ONE_CTX = bytes.fromhex("bfeae5ba059400e1")
PAIRKICK_ALL_STATES = {
    "stock": bytes.fromhex("bfea55bb"),
    "disabled": bytes.fromhex("00000000"),  # nop; nop -> never disconnects
}
PAIRKICK_ONE_STATES = {
    "stock": bytes.fromhex("bfeae5ba"),
    "disabled": bytes.fromhex("00000000"),  # nop; nop -> never disconnects
}
PAIRKICK_LABELS = {
    "stock": "call disconnect(..., 0x16) (pairing kick active)",
    "disabled": "nop; nop (app 0x16 pairing kick disabled; UNTESTED)",
}

# --------------------------------------------------------------------------
# --no-cmd5-kill (EXPERIMENTAL / UNTESTED): disable the PRESS-TIME incumbent
# kill located 2026-10-25 (ch. 30 SS30.13 Q1). The Paired->Connect UI press
# posts user_send_cmd_prepare(5) at 0x01E61E18 (LIVE in every E1-E11/F build:
# E9 only NOP'd the adjacent 0x4A post at 0x01E61E22). BT-task dispatcher
# FUN_01e21af8 case 5 loops the conn_info slots (0x1A5B8/0x1A5D4) and for
# each in-use slot with halfword +8 == 0 calls FUN_01e08a94 (sole caller,
# 0x01E21EF4), which posts controller command 0xCFE (0x01E029DE, sub=3,
# arg 0x400002, BD_ADDR). The 0xCFE handler (0x01E0DDA4) resolves the conn
# by address (0x01E14BA8, table 0x1A0A8) and calls the disconnect executor
# FUN_01e091EA(conn, 0x13) - graceful L2CAP teardown + Disconnect Complete
# 0x13, the E3 btmon signature. This path touches none of the NOP'd sites
# (wrapper 0x01E07B08, relay 0x01E22890, 0x4a posters, close primitives),
# which is why the press kicked at 0 s in F3V3-B r2. Cmd 5 is fire-and-
# forget (ring-buffer post), so NOP-ing the kill call should not deadlock.
CMD5KILL_VA = 0x01E21EF4
CMD5KILL_CTX = bytes.fromhex("bfeace35488d01e1")
CMD5KILL_STATES = {
    "stock": bytes.fromhex("bfeace35"),
    "disabled": bytes.fromhex("00000000"),  # nop; nop -> never kills incumbent
}
CMD5KILL_LABELS = {
    "stock": "call 0x01E08A94 (cmd-5 0xCFE disconnect-by-address kill active)",
    "disabled": "nop; nop (cmd-5 press-time incumbent kill disabled; UNTESTED)",
}

# --------------------------------------------------------------------------
# --cmd5-handle (R1-c, 2026-10-27): fix the cmd-5 stuck-slot test's FIELD.
# The case-5 loop (ring consumer FUN_01e21af8, BTSTACK task) is
#   0x01E21ED0: r1 = r0 + 8            ; r1 = slot + 8
#   ...     r6 = u32 [slot+0xF..0x12]  ; state word
#   0x01E21EE6: r2 = r6 & 0x20000000   ; inused (bit29)
#   0x01E21EEE: if (r2 == 0) skip
#   0x01E21EF0: r1 = h[r1+0]           ; <<< loads MASK at slot+8
#   0x01E21EF2: if (r1 != 0) skip
#   0x01E21EF4: call 0x01E08A94        ; kill by address
# The mask halfword is only ever set by PC-class flows: SPP accessories
# (TID-PTT) keep mask==0 while LIVE, so cmd 5 kills them at every press -
# the class-dependent evictor of E7/F3V3-B (ch. 30 SS30.14.8 corollary 3).
# The correct stuck test is the CONNECTION HANDLE at slot+6 (== 0 iff no
# ACL; same live test used by ring cases 4 and 0x4a). Re-encoding the load
# from h[r1+0] to h[r0+6] (pi32v2: 19 60 -> 09 63, verified against
# 0x01E0349C "0b 63 = r3 = h[r0+6]") keeps cmd 5 live (F4's wait stays
# satisfied) but it now never touches a live link. Runs on the btstack
# task - the killer's queue-post task contract (SS30.14.8) is respected.
CMD5HANDLE_VA = 0x01E21EF0
CMD5HANDLE_CTX_VA = 0x01E21EEC  # 6-byte window ends exactly before 0x26EF4
CMD5HANDLE_CTX = bytes.fromhex("1c8702441960")
CMD5HANDLE_STATES = {
    "stock": bytes.fromhex("1960"),   # r1 = h[r1+0]  (mask@+8 test)
    "handle": bytes.fromhex("0963"),  # r1 = h[r0+6]  (handle@+6 test)
}
CMD5HANDLE_LABELS = {
    "stock": "r1 = h[r1+0] (cmd-5 stuck test on mask@slot+8 - kills live "
             "mask==0 accessories)",
    "handle": "r1 = h[r0+6] (cmd-5 stuck test on handle@slot+6 - live links "
              "never killed; R1-c, UNTESTED)",
}

# --------------------------------------------------------------------------
# --no-cleanup-kick (EXPERIMENTAL / UNTESTED): disable the THREE remaining
# 0x13-capable callers of the disconnect wrapper 0x01E07B08 (via thunk
# 0x01E19492) - the last host-side disconnect executors left after
# --no-disconnect-13 and --no-pairing-kick.
#
# V2b HW evidence (2026-10-19, user capture /tmp/e7v.hcd): with the FULL E7
# image (readback-verified), PC incumbent on SPP, Paired -> TID-PTT ->
# Connect still evicted the PC: graceful L2CAP Disconnection Request +
# Disconnect Complete reason 0x13 - the same E3 signature, so the kick runs
# through an executor that is NOT the NOP-ed 0x01E178CE. The remaining
# 0x13-capable wrapper callers (funnel analysis, ch. 27 SS 27.13):
#   0x01E19AD0 - stack event handler FUN_01e19a78 (events forwarded by the
#                HCI pump 0x01E19E44), jumptable case: disconnect(handle,
#                reason = message byte) - VARIABLE reason from the message.
#   0x01E19B14 - same handler, subtype 0x73: disconnect(handle, 0x13) for
#                any handle not tracked with state 1 in the conn list
#                (orphan-ACL cleanup).
#   0x01E20AB2 - profile-record state machine FUN_01e20962 (callback
#                registered at file 0x018C90): disconnect(record.handle,
#                0x13) for profile types &2 or ==0x40, then clears record.
# E8 NOPs all three. If the kick survives E8, E9 = wrapper-entry early
# return at 0x01E07B08 (kills ALL host disconnects); if THAT survives it,
# the teardown bypasses the wrapper (direct HCI senders, ch. 27 SS 27.4).
# SIDE EFFECTS: orphan/profile cleanup paths no longer release links;
# power-cycle instead. Combine with the full multipoint recipe.
# --------------------------------------------------------------------------
CLEANUPKICK_VAR_VA = 0x01E19AD0
CLEANUPKICK_ORPHAN_VA = 0x01E19B14
CLEANUPKICK_PROF_VA = 0x01E20AB2
CLEANUPKICK_VAR_CTX = bytes.fromhex("bfeadffc649d5016")
CLEANUPKICK_ORPHAN_CTX = bytes.fromhex("bfeabdfc549d84f9")
CLEANUPKICK_PROF_CTX = bytes.fromhex("bfeaeec4486261ff")
CLEANUPKICK_VAR_STATES = {
    "stock": bytes.fromhex("bfeadffc"),
    "disabled": bytes.fromhex("00000000"),  # nop; nop -> never disconnects
}
CLEANUPKICK_ORPHAN_STATES = {
    "stock": bytes.fromhex("bfeabdfc"),
    "disabled": bytes.fromhex("00000000"),  # nop; nop -> never disconnects
}
CLEANUPKICK_PROF_STATES = {
    "stock": bytes.fromhex("bfeaeec4"),
    "disabled": bytes.fromhex("00000000"),  # nop; nop -> never disconnects
}
CLEANUPKICK_LABELS = {
    "stock": "call disconnect(...) (cleanup kick active)",
    "disabled": "nop; nop (cleanup 0x13 disconnect disabled; UNTESTED)",
}

# --------------------------------------------------------------------------
# --no-l2cap-teardown (EXPERIMENTAL / UNTESTED): stop the app's L2CAP
# channel-close that fires on every "Paired -> Connect" (and on routing-mode
# changes) - the eviction layer that survived E6/E7/E8.
#
# E8 HW evidence (2026-10-19, capture /tmp/e8.hcd): with ALL HCI disconnect
# executors NOP-ed (readback-verified), Paired -> TID-PTT -> Connect still
# killed the PC: the radio sent an L2CAP Disconnection Request (ident 17,
# DCID 64, SCID 67) on the live RFCOMM channel; the PC's bluetoothd then
# dropped the now-useless ACL (Disconnect Complete 0x16 LOCAL). The HCI-level
# kick is GONE - this close is one protocol layer higher.
#
# Mechanism (ch. 27 SS 27.15): user_send_cmd_prepare(0x4a) -> dispatcher
# 0x01E1792E branch 0x01E17B20 = l2cap_disconnect_all_channel() inlined -
# walks the channel list, forces each channel to state 0xd and pumps
# l2cap_run (FUN_01e16f60), which for state 0xd sends the L2CAP Disconnect
# Request (sig code 6). Pure L2CAP, synchronous at button-press. Three
# posters of 0x4a exist (full census of all 80 dispatcher call sites,
# 2026-10-24 — the original "two" census missed the third, which F3-B
# proved is the press-time evictor that survived the other two NOPs):
#   0x01E61E22 - FUN_01e60e44 "connect selected device" UI handler
#                (Paired -> MORE -> Connect). UNCONDITIONAL. NOP-ing the
#                call is fall-through safe (next insn reloads r0); the
#                connect-pending bit and the 0xc/0xe/0x12/5 posts remain,
#                so the outgoing page still happens.
#   0x01E60188 - FUN_01e60120 routing-mode setter; posts 0x4a only when the
#                routing mode CHANGES while a link is active (e.g. BT-PTT
#                mode switch after a join). NOP-ed too, for the link-up case.
#   0x01E4F804 - FUN_01e4f652 (AT/SPP command dispatcher family; only xref =
#                branch-table pointer @0x01E4E274). Posts 0x4a when a helper
#                @0x01E4F034 returns nonzero, then arms a 1000 ms timer.
#                F3-B (2026-10-24): with the two sites above NOP-ed, the
#                Paired->Connect press STILL walked the channels (0 s SPP
#                kill + app freeze) — this is that missing poster.
#                NOP-ing is fall-through safe: the call's result is not
#                consumed (next insn at 0x01E4F808 reloads r1, r0 and r2).
# SIDE EFFECTS: the app never tears down L2CAP/RFCOMM channels on these
# flows; stale channels persist until power-cycle (the E6 malformed-AT+MPTT
# side effect remains). The pre-page settle delay inside the 0x4a body is
# lost (page starts marginally earlier; low risk).
# --------------------------------------------------------------------------
L2CAPTEARDOWN_UI_VA = 0x01E61E22
L2CAPTEARDOWN_MODE_VA = 0x01E60188
L2CAPTEARDOWN_APP_VA = 0x01E4F804
L2CAPTEARDOWN_UI_CTX = bytes.fromhex("bdea84ad506b804b")
L2CAPTEARDOWN_MODE_CTX = bytes.fromhex("bdead1bb048dbdea")
L2CAPTEARDOWN_APP_CTX = bytes.fromhex("beea9340c1ff82fa")
L2CAPTEARDOWN_UI_STATES = {
    "stock": bytes.fromhex("bdea84ad"),
    "disabled": bytes.fromhex("00000000"),  # nop; nop -> no channel close
}
L2CAPTEARDOWN_MODE_STATES = {
    "stock": bytes.fromhex("bdead1bb"),
    "disabled": bytes.fromhex("00000000"),  # nop; nop -> no channel close
}
L2CAPTEARDOWN_APP_STATES = {
    "stock": bytes.fromhex("beea9340"),
    "disabled": bytes.fromhex("00000000"),  # nop; nop -> no channel close
}
L2CAPTEARDOWN_LABELS = {
    "stock": "call user_send_cmd_prepare(0x4a) (L2CAP teardown active)",
    "disabled": "nop; nop (L2CAP channel-close disabled; UNTESTED)",
}

# --------------------------------------------------------------------------
# --no-spp-close (EXPERIMENTAL / UNTESTED): no-op the app's
# spp_channel_disconnect() - the primitive that actually sent the E8/E9
# L2CAP Disconnection Requests against the incumbent's SPP channel.
#
# E9 HW evidence (2026-10-20, capture /tmp/e9.hcd): with BOTH 0x4a posters
# NOP-ed (readback-verified, all twelve sites in the decrypted image),
# Paired -> TID-PTT -> Connect STILL closed the PC's SPP channel (L2CAP
# Disconnection Request ident 20, DCID 64, SCID 69; PC bluetoothd then
# dropped the ACL locally, 0x16/MGMT 0x02 - HCI-level still dead).
#
# Root cause (ch. 27 SS 27.16): the close funnels through FUN_01E173EC =
# spp_channel_disconnect() - reads the SPP control block 0x1A740, takes the
# live SPP L2CAP CID at [cb+2] and forces that channel to state 0xd via
# FUN_01E173D0 (l2cap_disconnect(cid)), which pumps l2cap_run -> L2CAP
# Disconnect Request. Press-time routes that reach it: (1) the connect SM
# calls spp_connect (FUN_01E1750C): if the SPP CID field is BUSY (the PC
# holds it) it CLOSES the incumbent channel and returns -2 to retry
# (call 0x01E1751E) - the single-SPP-session chokepoint; (2) the stack
# posts 0xB (DISCONN_SDP_MASTER) -> dispatcher case 0xB -> FUN_01E1782C
# mode 1 -> call 0x01E1786C. THIS ALSO FIXES THE "CLASS DEPENDENCE":
# TID-PTT is an SPP target -> spp_connect -> close; Jabra is HFP -> no
# SPP site runs -> no close (E6). Target PROFILE, not device class.
#
# Patch: entry no-op at 0x01E173EE (after `push rets`): stock
# `c0 ff 40 a7` (mov r0,#0x1a740) -> `40 20 00 04` (mov r0,#0; pop pc) =
# return 0, close nothing. Callers tolerate it: spp_connect's busy path
# returns -2 without closing (retries harmlessly, return value ignored at
# 0x01E20F16); the 0xB mode-1 path returns 0. The outgoing page is NOT
# blocked (it runs through the scan SM + the 0xc/0xe/0x12/5 posts).
# E6 sanity: the fresh-pairing flow never calls spp_connect/0xB ->
# unchanged.
# SIDE EFFECTS: the app can never tear down the SPP channel on these
# flows; stale SPP sessions persist until power-cycle. NEXT WALL after
# this patch: the single SPP session itself (control block 0x1A740) -
# the TID-PTT's SPP cannot bind while the PC's holds the CID.
# --------------------------------------------------------------------------
SPPCLOSE_VA = 0x01E173EE
SPPCLOSE_CTX = bytes.fromhex("c0ff40a701000060")
SPPCLOSE_STATES = {
    "stock": bytes.fromhex("c0ff40a7"),
    "disabled": bytes.fromhex("40200004"),  # mov r0,#0; pop pc -> return 0
    "f3gate": bytes.fromhex("998140a7"),    # F3 gate trampoline @0x01E173EC spills here
}
SPPCLOSE_LABELS = {
    "stock": "spp_channel_disconnect() active",
    "disabled": "r0=0; pc=[sp++] (spp_channel_disconnect disabled; UNTESTED)",
    "f3gate": "--gate-close trampoline present (mutually exclusive)",
}

# --------------------------------------------------------------------------
# --no-l2cap-disconnect (EXPERIMENTAL / UNTESTED): the L2CAP-level kill of
# the channel-close eviction - two sites that together cover every app path
# that can tear down an incumbent's L2CAP channels on a device switch.
#
# E10 HW evidence (2026-10-20, capture /tmp/e10.hcd): with spp_close and
# BOTH 0x4a posters NOP-ed (readback-verified), Paired -> TID-PTT -> Connect
# STILL closed the PC link - and this time the radio sent TWO L2CAP
# Disconnection Requests (ident 6 CID 65 + ident 7 CID 64, handle 1):
# ALL channels on the link, the signature of the l2cap_disconnect_all_
# channel walk, not the single-CID SPP path. The walk bypasses
# spp_channel_disconnect entirely (forces each channel state 0xd + pumps
# l2cap_run), and E9 only NOP-ed the two known POSTERS of 0x4a - the
# dispatcher branch itself and the direct l2cap_disconnect() callers
# (four in the SPP state machine, 0x01E235B8/0x01E2376A/0x01E23A50/
# 0x01E23BF4) remain live.
#
# Patch site 1: NOP the `je r11,#0x4a,0x01e17b20` dispatch branch at
#   0x01E17974 (stock `0b f8 d4 94` -> `00 00 00 00`). Code 0x4a now falls
#   through the je-chain to the default no-op (returns 0, debug-ring log
#   only) for EVERY caller, including any poster the E9 census missed.
#   Fall-through safe: next insn @0x01E17978 is the chain's next je.
# Patch site 2: entry no-op of l2cap_disconnect() at 0x01E173D0 (stock
#   `10 04 bf ea` -> `00 23 80 00` = `r0 = [sp+12]; rts` — an early return
#   that skips the whole disconnect body. NOTE (cross-checked against the
#   pi32v2-isa oracle table 2026-11-10, findings ch. 34): `00 23` decodes as
#   `r0 = [sp+0xC]`, NOT `mov r0,#0` — r0 is caller-stack garbage at entry,
#   not 0. E11 hardware-confirmed anyway: callers ignore the return value
#   and advance while the channel stays open, so the BYTES STAY as flashed.
#   Kills every direct caller at once (the four SPP-SM sites above +
#   spp_channel_disconnect, already NOP-ed by --no-spp-close, + any other).
#   Pointer scan: no 32-bit LE refs to either address (direct calls only).
# SIDE EFFECTS: the app can never tear down ANY L2CAP channel (RFCOMM/AVDTP
# included) through these paths; stale channels persist until power-cycle.
# The 0x4a body's bookkeeping (FUN_01e16878 query + delays) is skipped -
# it sent nothing else. NEXT WALL if the close persists: something forces
# channel state 0xd + pumps l2cap_run outside both sites (deeper walk in
# the stack task; would need the l2cap_run send-gate itself).
# --------------------------------------------------------------------------
L2CAPDISC_BRANCH_VA = 0x01E17974
L2CAPDISC_ENTRY_VA = 0x01E173D0
L2CAPDISC_BRANCH_CTX = bytes.fromhex("0bf8d49400ff58b0")
L2CAPDISC_ENTRY_CTX = bytes.fromhex("1004bfeab1fa0049")
L2CAPDISC_BRANCH_STATES = {
    "stock": bytes.fromhex("0bf8d494"),
    "disabled": bytes.fromhex("00000000"),  # nop; nop -> 0x4a falls to default
}
L2CAPDISC_ENTRY_STATES = {
    "stock": bytes.fromhex("1004bfea"),
    "disabled": bytes.fromhex("00238000"),  # r0=[sp+12]; rts -> early return, body skipped
    "f3gate": bytes.fromhex("c4eab581"),    # F3 gate trampoline replaces the entry
}
L2CAPDISC_LABELS = {
    "stock": "l2cap disconnect path active",
    "disabled": "nop / r0=[sp+12]; rts early-return (l2cap disconnect disabled; UNTESTED)",
    "f3gate": "--gate-close trampoline present (mutually exclusive)",
}

# --------------------------------------------------------------------------
# --gate-close (EXPERIMENTAL / UNTESTED, ch.30 F3): CONDITIONAL close gate.
#
# E11 (ch.27 SS27.17/27.18) proved the evictor on every press path is the
# pair of close primitives themselves - entry-NOP-ing both kills eviction
# completely - but unconditionally: closes blocked OUTSIDE the connect press
# too, which deadlocked the app (SS27.19 "blocking closes -> deadlock") and
# corrupted normal operation. E1-E11 never tried gating the closes to the
# press window only.
#
# The press window flag already exists: RAM 0x1A662 bit 7 (page-pending),
# set by FUN_01E185F0(1) in the "connect selected device" press flow
# (0x01E61DEA) and cleared only by FUN_01E185F0(0) on the no-connection
# timeout path (0x01E7F032) or the scan-reset FUN_01E184A2. It is STICKY
# across a successful connect (level gate, see ch.30 SS30.11) - after the
# first manual menu-connect, channel closes stay skipped until BT-off /
# power-cycle; HCI-level disconnects (kick 0x01E074DE, BT toggle
# FUN_01E6076C) are NOT gated.
#
# Patch: 4-byte goto32 at each primitive entry into a stub in the second
# half of the code cave (CAVE2 = 0x01EA76DE + 68, after the BT-PTT2 code;
# 296 B free, 54 used). Stub: test 0x1A662 bit 7; set -> r0=0; rts (skip
# the close; the hw link still holds the caller's return - the stolen
# `push rets` has not run yet); clear -> replay the stolen instructions
# (push rets + [mov r0,#0x1A740] / [call 0x01E16938], the call
# re-encoded for the cave site) and goto back to entry+6. Stack balance
# verified both ways; stubs use r0/r1 which the bodies clobber anyway
# (r0 = cid in l2cap_disconnect must survive the test - it does, the test
# uses r1 there).
#
# Covered executors (all funnel through these two entries): Order-B press
# eviction = 0xB -> FUN_01E1782C(0,1,0) -> spp_connect busy path
# (0x01E1751E) -> spp_channel_disconnect; Order-A chokepoint close = same;
# LAB_01e20ef6 direct close = same; the 0x4a walk and the four SPP-SM
# direct callers -> l2cap_disconnect. Stock behavior is preserved for
# every close outside a press window (the E11 differentiator).
# CONFlicts: the trampolines overwrite the same 4 bytes as --no-spp-close
# (0x01E173EE) / --no-l2cap-disconnect (0x01E173D0) - mutually exclusive.
# --------------------------------------------------------------------------
GATE_FLAG_ADDR = 0x0001A662          # halfword; bit 7 = page-pending
GATE_CAVE2_VA = 0x01EA76DE + 68      # 0x01EA7722, free after the BT-PTT2 cave code
GATE_SPP_TRAMP_VA = 0x01E173EC       # spp_channel_disconnect() entry
GATE_L2CAP_TRAMP_VA = 0x01E173D0     # l2cap_disconnect() entry
GATE_SPP_STUB_VA = GATE_CAVE2_VA
GATE_L2CAP_STUB_VA = GATE_CAVE2_VA + 28


def _gate_stubs():
    """(spp_stub, l2cap_stub) gate stubs for the second cave half."""
    def stub(dst, reg, resume, replay):
        a = bytearray()
        a += (b"\xc0\xff" if reg == 0 else b"\xc1\xff") + \
            GATE_FLAG_ADDR.to_bytes(4, "little")        # rN = &flag
        a += b"\x08\x40" if reg == 0 else b"\x19\x40"   # rN = b[rN+0] (u)
        a += b"\x80\xa7" if reg == 0 else b"\x99\xa7"   # rN = rN >> 7
        a += encode_branch2(dst + len(a), dst + 0x10, neq=False, reg=reg)
        a += b"\x40\x20"                                # r0 = 0
        a += b"\x80\x00"                                # rts (hw link, nothing pushed)
        a += b"\x10\x04"                                # [--sp] = rets   (replay)
        a += replay                                     # stolen instrs (site-relative!)
        a += encode_goto32(dst + len(a), resume)
        return bytes(a)
    spp = stub(GATE_SPP_STUB_VA, 0, 0x01E173F4,
               b"\xc0\xff" + (0x1A740).to_bytes(4, "little"))   # mov r0,#0x1A740
    l2 = stub(GATE_L2CAP_STUB_VA, 1, 0x01E173D6,
              encode_call(GATE_L2CAP_STUB_VA + 0x12, 0x01E16938))  # find channel
    return spp, l2


GATE_SPP_STUB, GATE_L2CAP_STUB = _gate_stubs()
GATE_CAVE2_IMG = GATE_SPP_STUB + GATE_L2CAP_STUB
GATE_CAVE2_LEN = len(GATE_CAVE2_IMG)                   # 54
GATE_SPP_TRAMP = encode_goto32(GATE_SPP_TRAMP_VA, GATE_SPP_STUB_VA)
GATE_L2CAP_TRAMP = encode_goto32(GATE_L2CAP_TRAMP_VA, GATE_L2CAP_STUB_VA)
GATE_SPP_CTX = bytes.fromhex("1004c0ff")              # push rets; mov r0,#0x1a740
GATE_L2CAP_CTX = bytes.fromhex("1004bfea")            # push rets; call find_channel

# --------------------------------------------------------------------------
# --r1-conditional-kill (EXPERIMENTAL / UNTESTED, ch.30 R1-a): CONDITIONAL
# cmd-5 incumbent kill.
#
# The cmd-5 cleanup loop (FUN_01e21af8 case 5, ch.30 SS30.13 Q1/Q4/Q5/Q6)
# kills EVERY inused conn slot whose state halfword (+8) is 0:
# `call FUN_01e08a94(slot)` -> controller 0xCFE disconnect-by-address,
# reason 0x13.  That is the press-time incumbent killer behind every
# surviving eviction (M3-A, F3V2-B, F3V3-B r2).  F4 (NOP the call) is a
# regression: the phantom-repair flow (Paired->Connect on the boot phantom)
# depends on the kill, and the page path's already-connected address guard
# (FUN_01e16824) blocks a same-device re-page without it.
#
# R1-a makes the kill conditional instead of removing it.  Hook: replace
# the 4-byte `call` at 0x01E21EF4 with `call` to a 50-byte cave at
# 0x01EA7758 (free run after BT-PTT2 code + F3 gate stubs; region verified
# all-zero in v44/v45/v50, pointer-scan clean).  Cave predicate:
#   kill iff  handle(slot+6) == 0            (stuck slot, walker needs it)
#      OR     paired-list ptr [0xB468] == 0  (not in Paired UI -> stock)
#      OR     slot addr == selected addr     (repair flow -> stock)
#   else skip kill (goal: different device selected, incumbent survives;
#   the page to the selected target then fires on the E6-proven path).
# Selected-device source (SS Q6a): [[0xB468] + [0x102D0]*0xC + 8] (the same
# heap double-deref the settings-Connect handlers FUN_01e6ec9e/FUN_01e66ef8
# use); 0xB468 is zeroed when the Paired screen exits, so any non-UI cmd-5
# poster (BT-off, power) takes the stock kill path.
# Register contract at hook (verified, ch.30 SS30.13): r0 = slot ptr,
# r4 = slot+15 LIVE, r14/r6/r7 live; cave clobbers only r1/r2/r3 (dead
# after the call) and uses no stack.  Both exits land at stock 0x01E21EF8
# (tail-call KILL via goto; SKIP via rts returning to the loop).
# Mutually exclusive with --no-cmd5-kill (same 4 bytes).
# --------------------------------------------------------------------------
R1_KILL_HOOK_VA = 0x01E21EF4
R1_KILL_CTX = bytes.fromhex("bfeace35")               # stock call FUN_01e08a94
R1_KILLER_VA = 0x01E08A94
R1_LIST_PTR_ADDR = 0x0000B468                         # paired-list heap ptr
R1_LIST_IDX_ADDR = 0x000102D0                         # selection index byte
R1_CAVE_VA = 0x01EA7758                               # free (434 B run)
R1_CAVE_BYTES = bytes.fromhex(
    "09638142"            # r1 = h[r0+6]; if (r1 != 0) goto +4  (handle)
    "fbea9a09"            # goto 0x01E08A94                     (KILL tail)
    "42e068b4"            # r2 = 0xB468
    "2260"                # r2 = [r2+0]                         (list ptr)
    "725a"                # if (r2 == 0) goto KILL              (list dead)
    "c3ffd0020100"        # r3 = 0x102D0                        (17-bit mov)
    "3b40"                # r3 = b[r3+0]                        (index)
    "e3e10c30"            # r3 = r3 * 0xC                       (mul)
    "2318"                # r3 += r2
    "3362"                # r3 = [r3+8]                         (sel addr ptr)
    "0160"                # r1 = [r0+0]
    "3260"                # r2 = [r3+0]
    "2919"                # r1 ^= r2
    "0a62"                # r2 = h[r0+4]
    "2919"                # r1 ^= r2
    "3b62"                # r3 = h[r3+4]
    "3919"                # r1 ^= r3  (r1 = XOR of all 6 address bytes)
    "714a"                # if (r1 == 0) goto KILL  (same device)
    "8000"                # rts                       (skip kill)
)
R1_KILL_HOOK = encode_call(R1_KILL_HOOK_VA, R1_CAVE_VA)

# The r1condkill hook lives at CMD5KILL_VA, so teach the cmd5kill state table
# about it: find_app_start() validates EVERY patch's context, and an image
# carrying the conditional hook must still be recognised (and labelled).
CMD5KILL_STATES["conditional"] = R1_KILL_HOOK
CMD5KILL_LABELS["conditional"] = (
    "call cave 0x%08X (R1 conditional kill; --r1-conditional-kill)" % R1_CAVE_VA
)

# --------------------------------------------------------------------------
# --r1-walker-kill (EXPERIMENTAL / UNTESTED, ch.30 SS30.14.6 R1-b): move the
# press-time incumbent kill from the cmd-5 loop (field-FROZE as R1-a: the
# selection cell there is race-stale / unvalidated on the Paired-screen path)
# to the WALKER page-post site, where the armed target cell 0x10E34 is fresh
# (CON pump cases 8/0xb write it, then call the walker synchronously).
# Hook = the `call 0x01E1792E` at 0x01E60DE4 (walker FUN_01e60d34; r0=1, r1=6,
# r2=0x10E34 live at entry; r4-r11 live -> callee-saved, handled by the
# compiled prologue).  Cave2 (official JieLi clang -target pi32v2 -mcpu=r3
# -Oz from C, objdump-verified, /tmp/opencode/cave2.{c,o}): scan the two conn
# slots (0x1A5B8/0x1A5D4, stride 0x1C); if inused (b[slot+0x12] & 0x20) AND
# mask h[slot+8]==0 AND slot[0..5] == [0x10E34] -> tail-call the disconnect-
# by-address executor 0x01E08A94(r0=slot) and RETURN (skip this page post;
# the walker's 6 s rearm retries once the record is gone).  Otherwise tail-
# call 0x01E1792E(1,6,0x10E34) = the original page post, different-device
# incumbents untouched.  Combined with NOP'ing the cmd-5 kill (same effect as
# --no-cmd5-kill; that flag alone = F4, field-FROZE repairs because nothing
# killed the same-address stuck record - cave2 cures exactly that).
# Mutually exclusive with --r1-conditional-kill (same cave region) and
# --no-cmd5-kill (subsumed).
# --------------------------------------------------------------------------
R1B_HOOK_VA = 0x01E60DE4
R1B_HOOK_CTX = bytes.fromhex("bdeaa3b5")               # stock call 0x01E1792E
R1B_CAVE_VA = 0x01EA7758                               # free (434 B run)
R1B_CAVE_BYTES = bytes.fromhex(
    "7404c0ffb8a50100c1ff340e010002e1"   # push {rets,r4}; r0=0x1A5B8; r1=0x10E34; r2=r0+56
    "380050ee02410b6454e8092883480360"   # loop: r4=b[slot+18]; r3=h[slot+8]; if((r4&32)==0) next; if(r3!=0) next; r3=[slot]
    "146084e804300b621c6204e80b30c03c"   # r4=[tgt]; if(r3!=r4) next; r3=h[slot+4]; r4=h[tgt+4]; if(r3==r4) KILL; r0+=28
    "82e9ef011216c3ff2e79e10140214126"   # if(r0<r2) loop; r2=r1; r3=0x01E1792E; r0=1; r1=6
    "3404d300"                           # pop {rets,r4}; goto r3   (PAGE POST tail-call)
    "c1ff948ae0013404d100"               # KILL: r1=0x01E08A94; pop {rets,r4}; goto r1 (r0=slot)
)
R1B_HOOK = encode_call(R1B_HOOK_VA, R1B_CAVE_VA)

# --------------------------------------------------------------------------
# --cmd5-target (R1-e, designed 2026-10-28, ch. 30 §30.14.11 + ch. 31):
# targeted cmd-5 incumbent kill + press-time target store. The root defect:
# the cmd-5 kill loop (ring consumer FUN_01e21af8 case 5, BTSTACK task) kills
# every inused slot whose mask halfword is 0 — and SPP accessories keep
# mask==0 while LIVE, so a Paired->Connect press on device B kills a live
# device A (the class-dependent evictor of E7/F3V3-B). R1-c's handle test
# fixed that but froze on same-address repair: the page guard FUN_01e16824
# (call @0x01E21E76) refuses to page an address that still holds an inused
# record, so the kill must remove the TARGET's record and nobody else's.
# R1-a failed because reading the UI selection cell at cmd-5 time is
# race-stale; R1-e instead STORES the pressed device's address into the
# stack's own saved-target cell 0x0001A5F1 (written by ring cmd-0 @0x01E21C44
# via `rep 4 6`) at press time, in the app task, where the list pointer r5
# and index offset r4 are live. Two hooks, both running on the correct task:
#   presstore  @0x01E6ECDA — the settings-press cmd-5 post `call 0x01E1792E`
#              (r0=5, r1=0, r2=0 at 0x01E6ECD4-8) becomes a call to a 32-byte
#              cave: recompute [[r5]+r4+8] (selected BD_ADDR, the exact load
#              the same handler does at 0x01E6ECE4), copy 6 B to 0x0001A5F1
#              with the stock `rep 4 6` block move, then replay the original
#              post (r0=5, r1=0, r2=0, call 0x01E1792E) and rts.
#   cmd5target @0x01E21EF0 — the mask load+test `19 60 81 42` becomes a goto
#              to a 40-byte cave: kill iff handle@slot+6 == 0 (stuck record,
#              R1-c's liveness test) OR slot[0..5] == [0x0001A5F1] (the
#              pressed device — repair-any-class); every other inused slot
#              survives -> goal multipoint. Loop continues at 0x01E21EF8
#              either way (r4/r14 live across the killer call, r0-r3 scratch;
#              the address compare is a BYTE-wise XOR-fold — 0x1A5F1 is odd,
#              multi-byte loads there fault, see R1-e2 note below).
# Cave run 0x01EA76DE: F3-v3 uses up to 0x01EA7757, the r1cave window ends at
# 0x01EA778A and the r1bcave window (76 B) ends at 0x01EA77A4, D1 (R1-f)
# reserves 0x01EA7758..63 — R1-e caves sit at 0x01EA77A8 and 0x01EA77D0
# (ALLZERO in v44/v45/v50, inside the pointer-scan-clean run). Mutually
# exclusive with the other cmd-5 variants.
# --------------------------------------------------------------------------
CMD5T_HOOK_VA = 0x01E21EF0
CMD5T_HOOK_CTX = bytes.fromhex("19608142")     # r1=h[r1+0]; if(r1!=0) skip
CMD5T_KILLER_VA = 0x01E08A94                   # disconnect-by-address(r0=slot)
CMD5T_LOOPCONT_VA = 0x01E21EF8                 # r0 = r4 + 13 (next slot)
CMD5T_SAVE_VA = 0x0001A5F1                     # saved-target cell (6 B)
CMD5T_CAVE_VA = 0x01EA77A8
_c = CMD5T_CAVE_VA
# NOTE (2026-10-30, R1-e2): the first cave build compared the target cell with
# multi-byte loads ([r3+0] word, h[r3+4] half) — but 0x0001A5F1 is ODD and
# pi32v2 faults on misaligned multi-byte access (the vendor builds the slot+0xF
# misaligned word byte-by-byte 30 B earlier in this very loop). Field R1-e
# hard-locked the radio on any Connect press with a live slot (§30.14.12).
# The compare below is byte-wise: XOR-fold 6 slot bytes + 6 target bytes into
# r1 with post-increment byte loads (all forms objdump round-trip verified).
CMD5T_CAVE_BYTES = (
    bytes.fromhex("0963")                       # r1 = h[r0+6]   (ACL handle)
    + encode_branch2(_c + 2, _c + 0x0C, neq=True, reg=1)
    + encode_call(_c + 4, CMD5T_KILLER_VA)     # KILL: killer(r0=slot)
    + encode_goto32(_c + 8, CMD5T_LOOPCONT_VA)
    + bytes.fromhex("c3ff") + CMD5T_SAVE_VA.to_bytes(4, "little")
                                                # r3 = 0x0001A5F1 (target ptr)
    + bytes.fromhex("0616")                     # r6 = r0       (slot ptr)
    + bytes.fromhex("4120")                     # r1 = 0        (XOR accumulator)
    + bytes.fromhex("1085") + bytes.fromhex("6207")
    + bytes.fromhex("2919")                     # rep 4 6 { r2 = b[r6++]; r1 ^= r2 }
    + bytes.fromhex("1085") + bytes.fromhex("3207")
    + bytes.fromhex("2919")                     # rep 4 6 { r2 = b[r3++]; r1 ^= r2 }
    + encode_branch2(_c + 0x22, _c + 4, neq=False, reg=1)   # r1==0 -> KILL
    + encode_goto32(_c + 0x24, CMD5T_LOOPCONT_VA)           # skip this slot
)
assert len(CMD5T_CAVE_BYTES) == 0x28
CMD5T_HOOK = encode_goto32(CMD5T_HOOK_VA, CMD5T_CAVE_VA)

PRESST_HOOK_VA = 0x01E6ECDA                     # settings-press cmd-5 post
PRESST_HOOK_CTX = bytes.fromhex("bdea2846")     # stock call 0x01E1792E
PRESST_POSTER_VA = 0x01E1792E
PRESST_CAVE_VA = 0x01EA77D0
PRESST_CAVE_BYTES = (
    bytes.fromhex("5060")                       # r0 = [r5+0]   (list base)
    + bytes.fromhex("4018")                     # r0 += r4      (idx*0xC)
    + bytes.fromhex("0062")                     # r0 = [r0+8]   (BD_ADDR ptr)
    + bytes.fromhex("0116")                     # r1 = r0       (rep source)
    + bytes.fromhex("c0ff") + CMD5T_SAVE_VA.to_bytes(4, "little")
    + bytes.fromhex("108512078207")             # rep 4 6 { b[r0++] = b[r1++] }
    + bytes.fromhex("4025" "4120" "4220")       # r0=5, r1=0, r2=0
    + encode_call(PRESST_CAVE_VA + 0x1A, PRESST_POSTER_VA)
    + bytes.fromhex("8000")                     # rts -> 0x01E6ECDE
)
assert len(PRESST_CAVE_BYTES) == 0x20
PRESST_HOOK = encode_call(PRESST_HOOK_VA, PRESST_CAVE_VA)

# --------------------------------------------------------------------------
# D1 (--d1-target-wait, ch. 31 SS30 Q6 recipe, GO 2026-10-28; R1-e3 2026-10-31):
# make FUN_01e600b4's two quiescence waits TARGET-SPECIFIC. Stock waits on the
# GLOBAL controller-link check (0x01E17F26), which reads 0 for a STABLE link
# (E6 calibration), so a repair press posts page cmd 1 while the target's own
# conn record is still inuse -> the stack cmd-1 guard 0x01E16824 refuses it ->
# silent "Connecting" hang (the R1-e/R1-e2 field failure: the async cmd-5 kill
# only wins if the btstack task starts it within the ~15 ms dly window).
# D1 replaces both checks with FUN_01e16824(r4) (target BD_ADDR ptr -> slot
# ptr or 0, ignores handle): the page waits until the TARGET's record is gone,
# which the cmd5-target kill (or stock mask kill) frees. Cave thunk VA moved
# from the ch. 31 note (0x01EA7758) to 0x01EA77F0: 0x01EA7758 is the start of
# the always-checked r1bcave state window (76 B, ends 0x01EA77A4); 0x01EA77F0
# sits right after presstcave (ends 0x01EA77EF), ALLZERO + pointer-scan clean
# in v44/v45/v50 (verified 2026-10-31).
# --------------------------------------------------------------------------
D1_PAGEFN_VA = 0x01E600B4                      # FUN_01e600b4 (r0 = BD_ADDR)
D1_SLOTCHK_VA = 0x01E16824                     # slot-ptr-or-0 for BD_ADDR ptr
D1_WAIT1_VA = 0x01E600DC                       # LOOP A check (10 B)
D1_WAIT1_CTX = bytes.fromhex("bdea23bf051615f8f501")
#   r0=r4; call 0x16824; r5=r0; if (r5 != 0) goto 0x600D0   (loop A)
D1_WAIT1 = (bytes.fromhex("4016")
            + encode_call(D1_WAIT1_VA + 2, D1_SLOTCHK_VA)
            + bytes.fromhex("0516")
            + encode_branch2(D1_WAIT1_VA + 8, 0x01E600D0, neq=True, reg=5))
D1_WAIT2_VA = 0x01E6010E                       # LOOP B check (4 B call)
D1_WAIT2_CTX = bytes.fromhex("bdea0abf")       # stock call 0x01E17F26
D1_THUNK_CAVE_VA = 0x01EA77F0
#   r0=r4; goto 0x16824   (tail call; r4 = BD_ADDR ptr, live in 0x600B4 frame)
D1_THUNK_CAVE_BYTES = (bytes.fromhex("4016")
                       + encode_goto32(D1_THUNK_CAVE_VA + 2, D1_SLOTCHK_VA))
assert len(D1_WAIT1) == 10 and len(D1_THUNK_CAVE_BYTES) == 6
D1_WAIT2 = encode_call(D1_WAIT2_VA, D1_THUNK_CAVE_VA)

# --------------------------------------------------------------------------
# --incoming-mode3  (ch. 30 §30.14.18-20, R3): force routing mode 3 when a
# SECOND device is up while the routing byte is stuck at 1 (TID-PTT mode).
# The name classifier (0x01E7EC28) runs only on the btstack remote-name result
# (dispatcher FUN_01e19e44 case 7 @0x01E1A106); an INCOMING join (headset
# paging the radio) never classifies, so the connect-complete mode-switch tbh
# @0x01E61270 takes the mode-1 NO-OP exit (0x01E61778) -> no audio bind: the
# field crippling (button mic on TX, RX silent everywhere; §30.14.17).
# Hook: the 4-byte routing-byte load `50 ee 64 0d` (r0 = b[r6+212], r6=0xB390
# -> RAM 0xB464) at 0x01E61270 becomes a call to a 54-byte cave. Cave: load
# the byte; if != 1 return it (exact stock path). If == 1, test the two conn
# records (0x1A5B8/0x1A5D4, inused = bit29 of the word @slot+0xF = byte
# @slot+0x12 & 0x20 — byte-wise, misaligned word loads FAULT on pi32v2): iff
# BOTH inused (goal state: SPP incumbent + incoming headset) write 0xB464 = 3
# and return 3 -> tbh takes the mode-3 bind call 0x01E503CA(3) (P6-proven
# healthy: BT mic TX + RX in earphones). Uses only r0 (return) and r1 (dead:
# stock overwrites it at 0x01E61274). Accepted caveat: a second TID-MIC-class
# device would also be forced to 3; the goal flow (§30.0: one SPP + one HFP)
# makes the second device always the headset. Cave @0x01EA77F6: the free tail
# of the 364 B ALLZERO run 0x01EA76DE..0x01EA7849 (earlier caves consume up to
# 0x01EA77F5), ALLZERO in v44/v45/v50 + pointer-scan clean (2026-11-02),
# sector 0xAC000. (An earlier design note claimed 0x01EA793A..0x01EA7D75 -
# WRONG: that site holds f8 00/ff data; caught by the ctx-window check.)
# Does NOT fix the once-per-boot incoming re-join limit (§30.14.20 P7).
# --------------------------------------------------------------------------
INCMODE3_HOOK_VA = 0x01E61270
INCMODE3_HOOK_CTX = bytes.fromhex("50ee640d")   # r0 = b[r6+212] (u)
INCMODE3_CAVE_VA = 0x01EA77F6
INCMODE3_BYTE_VA = 0x0000B464                   # RAM routing byte (gp+0xD4)
# conn-record inuse bytes: slot+0x12 (bit5 = bit29 of the slot+0xF word)
INCMODE3_SLOT0_INUSE = 0x0001A5CA               # 0x1A5B8 + 0x12
INCMODE3_SLOT1_INUSE = 0x0001A5E6               # 0x1A5D4 + 0x12
_c = INCMODE3_CAVE_VA
INCMODE3_CAVE_BYTES = (
    bytes.fromhex("50ee640d")                   # +0  r0 = b[r6+212]
    + bytes.fromhex("31e1ff0f")                 # +4  r1 = r0 + -1
    + encode_branch2(_c + 8, _c + 48, neq=True, reg=1)   # +8  byte != 1 -> rts
    + bytes.fromhex("c1ff") + INCMODE3_SLOT0_INUSE.to_bytes(4, "little")
    + bytes.fromhex("50ee1000")                 # +16 r0 = b[r1+0]
    + bytes.fromhex("60e12000")                 # +20 r0 = r0 & 0x20
    + encode_branch2(_c + 24, _c + 50, neq=False, reg=0)  # +24 free -> RET1
    + bytes.fromhex("c1ff") + INCMODE3_SLOT1_INUSE.to_bytes(4, "little")
    + bytes.fromhex("50ee1000")                 # +32 r0 = b[r1+0]
    + bytes.fromhex("60e12000")                 # +36 r0 = r0 & 0x20
    + encode_branch2(_c + 40, _c + 50, neq=False, reg=0)  # +40 free -> RET1
    + bytes.fromhex("4023")                     # +42 r0 = 3
    + bytes.fromhex("52ee640d")                 # +44 b[r6+212] = r0
    + bytes.fromhex("8000")                     # +48 rts
    + bytes.fromhex("4021")                     # +50 r0 = 1
    + bytes.fromhex("8000")                     # +52 rts
)
assert len(INCMODE3_CAVE_BYTES) == 54
INCMODE3_HOOK = encode_call(INCMODE3_HOOK_VA, INCMODE3_CAVE_VA)

# --------------------------------------------------------------------------
# --incoming-hfp  (ch. 30 §30.14.26, R4): give the INCOMING second device
# its profiles. The radio only brings up HFP/SCO when it DIALS OUT: the page
# fn FUN_01e600b4 ends with user_send_cmd_prepare(1, 6, addr) =
# USER_CTRL_START_CONNEC_VIA_ADDR @0x01E60114 (P6/E6 audio rides on it).
# An incoming join (headset paging the radio) never posts cmd 1 -> no
# profile links -> the §30.14.17/23 crippling (R3 proved forcing the routing
# byte binds nothing because there is no SCO to bind). R4 replays the post:
# hook the SAME proven-safe tbh entry 0x01E61270 (R3 ran it every join with
# no freeze), and when the routing byte == 1 AND both conn records are
# inused, post cmd 1 for the JOINING device, then return the byte UNCHANGED
# (stock mode-1 arm continues; the far path 0x61D7C, which posts the
# disconnect cmds 5/74, is never reached). The joining 6-byte BD_ADDR
# pointer is the caller's [sp+16] (the mode-3 arm's own source, same frame,
# no pushes between) = [sp+20] inside the cave (32-bit call pushes rets).
# The cmd-1 handler bails when is_1t2_connection() is true (0x01E17A2A),
# which is exactly our 2-links/conn-num=2 case -> NOP that branch too.
INCHFP_HOOK_VA = 0x01E61270
INCHFP_HOOK_CTX = bytes.fromhex("50ee640d")       # r0 = b[r6+212] (u)
INCHFP_CAVE_VA = 0x01EA77F6
INCHFP_USP_VA = 0x01E1792E                        # user_send_cmd_prepare
INCHFP_BAIL_VA = 0x01E17A2A                       # if (r0 != 0) goto exit
INCHFP_BAIL_CTX = bytes.fromhex("80f8cb00")
INCHFP_SLOT0_INUSE = 0x0001A5CA                   # 0x1A5B8 + 0x12
INCHFP_SLOT1_INUSE = 0x0001A5E6                   # 0x1A5D4 + 0x12
_c = INCHFP_CAVE_VA
INCHFP_RET = _c + 52
INCHFP_CAVE_BYTES = (
    bytes.fromhex("50ee640d")                     # +0  r0 = b[r6+212]
    + bytes.fromhex("31e1ff0f")                   # +4  r1 = r0 + -1
    + encode_branch2(_c + 8, INCHFP_RET, neq=True, reg=1)
                                                  # +8  if (r1 != 0) goto RET
    + bytes.fromhex("c1ff") + INCHFP_SLOT0_INUSE.to_bytes(4, "little")
                                                  # +10 r1 = 0x1A5CA
    + bytes.fromhex("50ee1000")                   # +16 r0 = b[r1+0] (u)
    + bytes.fromhex("60e12000")                   # +20 r0 = r0 & 0x20
    + encode_branch2(_c + 24, INCHFP_RET, neq=False, reg=0)
                                                  # +24 if (r0 == 0) goto RET
    + bytes.fromhex("c1ff") + INCHFP_SLOT1_INUSE.to_bytes(4, "little")
                                                  # +26 r1 = 0x1A5E6
    + bytes.fromhex("50ee1000")                   # +32 r0 = b[r1+0] (u)
    + bytes.fromhex("60e12000")                   # +36 r0 = r0 & 0x20
    + encode_branch2(_c + 40, INCHFP_RET, neq=False, reg=0)
                                                  # +40 if (r0 == 0) goto RET
    + bytes.fromhex("0225")                       # +42 r2 = [sp+20] (addr ptr)
    + bytes.fromhex("4021")                       # +44 r0 = 1 (START_CONNEC_VIA_ADDR)
    + bytes.fromhex("4126")                       # +46 r1 = 6 (BD_ADDR len)
    + encode_call(_c + 48, INCHFP_USP_VA)         # +48 user_send_cmd_prepare(1,6,addr)
    + bytes.fromhex("50ee640d")                   # +52 RET: r0 = b[r6+212]
    + bytes.fromhex("8000")                       # +56 rts (byte UNCHANGED)
)
assert len(INCHFP_CAVE_BYTES) == 58
INCHFP_HOOK = encode_call(INCHFP_HOOK_VA, INCHFP_CAVE_VA)

# --incoming-redial  (ch. 30 SS30.14.29-31, R5): make the radio DIAL the
# INCOMING second device so its profiles come up. R4 proved posting cmd 1
# for an already-connected ACL no-ops at the same-address page guard
# 0x01E16824 (cmd 1 is a DIAL command), and R3 proved forcing the routing
# byte binds nothing when no SCO exists to bind. So R5 turns the incoming
# join into an outgoing dial: hook the SAME proven-safe tbh entry
# 0x01E61270 (R3/R4 ran it every connect-complete, no freeze), and when
# the routing byte == 1 AND both conn records are inused (the two-device
# state, SS30.14.17), (1) arm the stack's re-dial mailbox 0x0001A5F1 with
# the joining 6-byte BD_ADDR (byte-wise copy - the cell is ODD, misaligned
# multi-byte accesses FAULT, the R1-e lesson), then (2) HCI-Disconnect the
# joiner's ACL (find-conn 0x01E17420 mode 0 -> 0x01E07B08(handle, 0x13)).
# The btstack dispatcher's event-0 epilogue 0x01E2232E OR-folds the armed
# mailbox and re-posts cmd 1 through 0x01E21E46 -> a RADIO-ORIGINATED dial
# of that address, the one flow that brings up HFP/SCO (E6/P6-proven).
# The mailbox STAYS armed: stock power-on reconnect then picks the same
# device (an incidental P7 fix), and the teardown sentinel (0xF0 write
# @0x01E61C88) reaching the tbh with mailbox == that address takes the
# DONE arm: byte := 3 (mode-3 local mic/speaker enablers, SS30.14.24).
# Loop guard: if the mailbox already holds the joining address the join is
# left alone (byte unchanged, no kick) - no kick/redial cycle can form.
# At redial time only 1 link is up (< conn_num 2) so is_1t2_connection()
# is false and the cmd-1 handler passes naturally: unlike R4, NO bail NOP.
# The 174-byte cave sits at 0x01EA7722 (212 B ALLZERO run, pointer-scan
# clean, verified in v44/v45/v50 + E7-ref) and ends EXACTLY at 0x01EA77D0,
# the end of the legacy cmd5tcave window (= presstcave start): presstcave/
# d1thunk/incmode3cave stay untouched. Mutually exclusive with
# --incoming-mode3/--incoming-hfp (same hook) and with --gate-close/
# --r1-conditional-kill/--r1-walker-kill/--cmd5-target (this cave window).
# Objdump round-trip verified 2026-11-03.
INCHRDL_HOOK_VA = 0x01E61270
INCHRDL_HOOK_CTX = bytes.fromhex("50ee640d")       # r0 = b[r6+212] (u)
INCHRDL_CAVE_VA = 0x01EA7722
INCHRDL_MB = 0x0001A5F1                            # re-dial mailbox (ODD!)
INCHRDL_FIND_VA = 0x01E17420                       # find-conn(mode, addr)
INCHRDL_KDISC_VA = 0x01E07B08                      # disconnect(handle, reason)
INCHRDL_CAVE_BYTES = bytes.fromhex(
    "50ee640d00f80d0210f803e050ee640d8000022580ea2c00f059402352ee640d"
    "8000c1ffcaa5010050ee100060e12000704dc1ffe6a5010050ee100060e12000"
    "7045022580ea14007041c0fff1a50100012510851207820700254120bbea4f7e"
    "6055c1ff13000000bbeabd0140218000c1fff1a5010010072307381980561007"
    "230738198052100723073819804e100723073819804a10072307381980461007"
    "2307381980424020800040218000")
# +0   50 ee 64 0d        r0 = b[r6+212]              (routing byte)
# +4   00 f8 0d 02        if (r0 == 1)   goto ARM (+34)
# +8   10 f8 03 e0        if (r0 == 240) goto DONE (+18)
# +12  50 ee 64 0d 80 00  RET: r0 = b[r6+212]; rts    (byte unchanged)
# +18  02 25              DONE: r2 = [sp+20]          (joining BD_ADDR ptr)
#      80 ea 2c 00         call CMP6 (+112)
#      f0 59               if (r0 != 0) goto RET       (mailbox != addr)
#      40 23 52 ee 64 0d   r0 = 3; b[r6+212] = r0     (teardown -> mode 3)
#      80 00               rts
# +34  c1 ff ca a5 01 00  ARM: r1 = 0x1A5CA            (slot 0 inused byte)
#      50 ee 10 00         r0 = b[r1+0] (u)
#      60 e1 20 00         r0 = r0 & 0x20             (bit29 = inused)
#      70 4d               if (r0 == 0) goto RET      (slot 0 free)
#      c1 ff e6 a5 01 00  r1 = 0x1A5E6                (slot 1 inused byte)
#      50 ee 10 00         r0 = b[r1+0] (u)
#      60 e1 20 00         r0 = r0 & 0x20
#      70 45               if (r0 == 0) goto RET      (slot 1 free)
#      02 25              r2 = [sp+20]
#      80 ea 14 00         call CMP6
#      70 41               if (r0 == 0) goto RET      LOOP GUARD: armed = addr
#      c0 ff f1 a5 01 00  r0 = 0x1A5F1                (mailbox dst)
#      01 25              r1 = [sp+20]                (addr src)
#      10 85              rep 4 6 {                   copy 6 bytes
#        12 07              r2 = b[r1++=1] (u)
#        82 07              b[r0++=1] = r2 }
#      00 25              r0 = [sp+20]
#      41 20              r1 = 0                      (find-conn mode 0)
#      bb ea 4f 7e         call 0x01E17420            (find-conn)
#      60 55               if (r0 == 0) goto RET      (no conn record)
#      c1 ff 13 00 00 00  r1 = 0x13                   (r0 = handle, zero-ext)
#      bb ea bd 01         call 0x01E07B08            (HCI Disconnect)
#      40 21 80 00         r0 = 1; rts                (byte == 1 on ARM path)
# +112 c1 ff f1 a5 01 00  CMP6: r1 = 0x1A5F1
#      6x { 10 07           r0 = b[r1++=1] (u)
#           23 07           r3 = b[r2++=1] (u)
#           38 19           r0 ^= r3
#           80 5x           if (r0 != 0) goto NE (+170) }
#      40 20 80 00         r0 = 0; rts                (all 6 equal)
# +170 40 21 80 00         NE:  r0 = 1; rts
assert len(INCHRDL_CAVE_BYTES) == 174
INCHRDL_HOOK = encode_call(INCHRDL_HOOK_VA, INCHRDL_CAVE_VA)

# --redial-bind  (ch. 30 SS30.14.34-35, R6a): R5's loop guard (byte == 1 &&
# mailbox == joiner at connect-complete = OUR redial just landed, profiles
# up) returned with the routing byte UNCHANGED, so the app stayed in mode 1
# bound to the SPP incumbent (SS30.14.34 verdict: chain sound, wall = app
# binding). R6a retargets that one branch from RET (+12) to DONE (+18):
# DONE re-runs CMP6 on the same inputs (returns 0) and stamps byte := 3 -
# mode 3 with a live HFP link, unlike R3 which stamped with no profiles.
# 2-byte short branch: target = pc + (byte1 - 95) * 2; +73: 0x41 (RET) ->
# 0x44 (DONE). Everything else byte-identical to R5.
INCHRDL_BIND_OFF = 73
INCHRDL_CAVE_BYTES_BIND = (INCHRDL_CAVE_BYTES[:INCHRDL_BIND_OFF]
                           + b"\x44"
                           + INCHRDL_CAVE_BYTES[INCHRDL_BIND_OFF + 1:])
assert len(INCHRDL_CAVE_BYTES_BIND) == 174
assert INCHRDL_CAVE_BYTES_BIND[72] == 0x70 and INCHRDL_BIND_OFF == 73

# --redial-current  (ch. 30 SS30.14.37, R6b): R6a stamped routing byte 3 at
# OUR redial's connect-complete and audio still never bound - mode-3 tbh is
# an enable/state path; the real bind (app event 0xB -> block 0x61292) asks
# the STACK current-device record via is_current_device() 0x01E184D6 (valid
# = bit14 of dword 0xBF39, BD_ADDR = 0xBF41..46), which only a radio-
# originated dial fills. R6b retargets the same loop-guard branch to a new
# 90-byte window right after the cave (0x01EA77D0, ends 0x01EA782A inside
# the 364 B run): zero the re-dial mailbox 0x1A5F1..F6 (fixes the R6a S5
# repair-press regression + releases the P7 stuck record), copy the joiner
# [sp+20] -> 0xBF41..46 byte-wise, set b[0xBF3A] |= 0x40, then post
# user_send_cmd_prepare(6 = READ_REMOTE_NAME, 6, [sp+20]) -> HCI name result
# -> btstack dispatcher 0x01E19E5E tbh event 5 -> 0x1A106 -> ops[0xBF48+4] =
# classifier 0x01E7EC28, which UNCONDITIONALLY self-stamps b[0xB464] := 3
# (Jabra = default name match). Routing byte stays untouched at the tbh.
# Guard branch (2-byte, site cave +72 = 0x01EA776A): RET(+12) -> CUR entry
# (0x01EA77D0): 0x70 0x41 -> 0x10 0x52 (encode_branch2 verified, fits).
INCHRDL_CUR_CAVE_VA = INCHRDL_CAVE_VA + 174            # 0x01EA77D0
INCHRDL_CUR_BYTES = bytes.fromhex(
    "0225c0fff1a501004120810781078107810781078107c0ff41bf000023078307"
    "2307830723078307230783072307830723078307c1ff3abf000050ee1000c2ff"
    "40000000201952ee1000402641260225bbea858050ee640d8000")
assert len(INCHRDL_CUR_BYTES) == 90
assert decode_call(INCHRDL_CUR_CAVE_VA + 80, INCHRDL_CUR_BYTES[80:84]) \
    == 0x01E1792E                      # dispatcher post (cmd 6, 6, [sp+20])
assert INCHRDL_CUR_BYTES[-6:] == b"\x50\xee\x64\x0d\x80\x00"  # r0=b[r6+212]; rts
INCHRDL_GUARD_CUR = encode_branch2(INCHRDL_CAVE_VA + 72, INCHRDL_CUR_CAVE_VA,
                                   neq=False)
assert INCHRDL_GUARD_CUR == b"\x10\x52"
INCHRDL_CAVE_BYTES_CUR = (INCHRDL_CAVE_BYTES[:72] + INCHRDL_GUARD_CUR
                          + INCHRDL_CAVE_BYTES[74:])
assert len(INCHRDL_CAVE_BYTES_CUR) == 174
assert INCHRDL_CAVE_BYTES_CUR[72:74] == b"\x10\x52"

# --redial-bind2  (ch. 30 SS30.14.41, R7): R6b's name-replay never bound
# audio (S1c/S1d goal-miss, plus an S4 menu-Connect freeze the replay is the
# prime suspect for). Phase A decoded the real bind: bt-task loop FUN_01e60e44
# event 0xB -> block 0x01E61292 (b[0xB4FA]:=120, 6-byte copy [sp+16]->[sp+12],
# free [0x102F0+0x280], is_current_device([sp+12]) gate, b[0x10E00]&1 gate,
# state |=5, FUN_01e07ff6(3), 500 ms timer, post stack cmd 0x1E). The event
# poster lives in the precompiled btstack, so R7 JUMPS INTO THE BIND BLOCK
# directly: same guard branch (10 52) into the same 0x01EA77D0 window, whose
# first 74 bytes are R6b's (zero mailbox 0x1A5F1, joiner -> 0xBF41..46,
# b[0xBF3A] |= 0x40 = the current-device record the bind gate demands), then
# stamp routing byte b[0xB464] := 3 (mode-3 enablers = what a classified
# Jabra dials in with), synthesize the payload pointers [sp+12] = [sp+16] =
# joiner addr (self-copy src==dst harmless) and `goto 0x01E61292` — the stock
# bind runs synchronously in the bt-task loop, r6 = 0xB390 still live. The
# cmd-6 READ_REMOTE_NAME replay is DROPPED. 90 B, ends 0x01EA782A.
INCHRDL_BIND2_BYTES = bytes.fromhex(
    "0225c0fff1a501004120810781078107810781078107c0ff41bf000023078307"
    "2307830723078307230783072307830723078307c1ff3abf000050ee1000c2ff"
    "40000000201952ee1000412352ee641d022582238224fdea34cd")
assert len(INCHRDL_BIND2_BYTES) == 90
assert INCHRDL_BIND2_BYTES[:74] == INCHRDL_CUR_BYTES[:74]
assert INCHRDL_BIND2_BYTES[74:80] == b"\x41\x23\x52\xee\x64\x1d"  # r1=3; b[r6+212]=r1
assert INCHRDL_BIND2_BYTES[80:86] == b"\x02\x25\x82\x23\x82\x24"  # r2=[sp+20]; [sp+12]=r2; [sp+16]=r2
_g2 = INCHRDL_BIND2_BYTES[86:90]
assert _g2[0] & 0xC0 == 0xC0 and _g2[1] == 0xEA  # goto32 shape
assert decode_call(INCHRDL_CUR_CAVE_VA + 86,
                   bytes([_g2[0] & ~0x40]) + _g2[1:]) == 0x01E61292

# --redial-appswap  (ch. 30 SS30.14.47, R8): R7 ran the stock bind block yet
# audio never bound (6th identical goal-miss). Statics located the app's own
# device record: _DAT_00010372 (0x102F0+0x82, connection handle) is written
# ONLY by the app 0x3e connect-complete event sink FUN_01e5af40 (and zeroed
# by its teardown); a stack-originated redial evidently never delivers it,
# so the app audio path kept handle 0/stale and cmd 0x1E bound nothing.
# R8 = R7 + the app-slot swap: same 74 B prefix, then `call 0x01E16E0E`
# (current conn-record handle u16, 0 if none), guard `if (r0 == 0) goto
# tail`, `r3 = 0x102F0`, `h[r3+130] = r0` (stamp the joiner's handle into
# the app device record), then R7's bind tail (b[0xB464] := 3, payload
# synth, goto 0x01E61292). DAT_0000b463 (0x3e's connected flag) dropped:
# write-only, no readers. 106 B, ends 0x01EA783A (cave run ends
# 0x01EA7849). Every byte verified against the upstream oracle table
# (MANDATORY SECOND OPINION, ch. 34/35); the tail goto32 is RE-ENCODED for
# the +16 shift (R7's bytes would land at 0x01E612A2 - caught by the gate).
INCHRDL_APPSWAP_BYTES = bytes.fromhex(
    "0225c0fff1a501004120810781078107810781078107c0ff41bf000023078307"
    "2307830723078307230783072307830723078307c1ff3abf000050ee1000c2ff"
    "40000000201952ee1000bbeaf87a0045c3fff002010050ed3308412352ee641d"
    "022582238224fdea2ccd")
assert len(INCHRDL_APPSWAP_BYTES) == 106
assert INCHRDL_APPSWAP_BYTES[:74] == INCHRDL_CUR_BYTES[:74]
assert decode_call(INCHRDL_CUR_CAVE_VA + 74,
                   INCHRDL_APPSWAP_BYTES[74:78]) == 0x01E16E0E
assert INCHRDL_APPSWAP_BYTES[78:80] == b"\x00\x45"   # if (r0 == 0) goto +10
assert INCHRDL_APPSWAP_BYTES[80:90] == bytes.fromhex("c3fff002010050ed3308")
_a_tail = INCHRDL_APPSWAP_BYTES[102:106]
assert _a_tail[0] & 0xC0 == 0xC0 and _a_tail[1] == 0xEA  # goto32 shape
assert decode_call(INCHRDL_CUR_CAVE_VA + 102,
                   bytes([_a_tail[0] & ~0x40]) + _a_tail[1:]) == 0x01E61292

# The cmd5target hook overwrites the low half of the cmd5handle site, so
# teach that state table (and thus find_app_start/--show) about it.
CMD5HANDLE_STATES["target"] = CMD5T_HOOK[:2]
CMD5HANDLE_LABELS["target"] = (
    "goto cave 0x%08X (cmd-5 target kill; --cmd5-target)" % CMD5T_CAVE_VA
)


# Kept for tools/verify_actions.py: the native body addresses.
ODPTT_PRESS_VA = PF_BODY8_VA
ODPTT_RELEASE_VA = REL_OD_BODY_VA

# --------------------------------------------------------------------------
# key actions (--PTT / --PTT2 / --OD-PTT, see the module docstring)
#
# Actions are matched case-insensitively; BT-PTT / OD-PTT also accept the
# spellings BTPTT / ODPTT / BT_PTT / OD_PTT and "BT PTT" / "OD PTT".
# --------------------------------------------------------------------------
ACTIONS = ("PTT", "PTT2", "BT-PTT", "BT-PTT2", "OD-PTT")
_ACTION_ALIASES = {
    "PTT": "PTT", "PTT2": "PTT2",
    "BT-PTT": "BT-PTT", "BTPTT": "BT-PTT", "BT_PTT": "BT-PTT",
    "BT-PTT2": "BT-PTT2", "BTPTT2": "BT-PTT2", "BT_PTT2": "BT-PTT2",
    "OD-PTT": "OD-PTT", "ODPTT": "OD-PTT", "OD_PTT": "OD-PTT",
}


def normalize_action(value, opt):
    key = value.strip().upper().replace(" ", "-").replace("_", "-")
    action = _ACTION_ALIASES.get(key)
    if action is None:
        raise SystemExit(
            "%s: unknown action %r. Choose from: %s"
            % (opt, value, ", ".join(ACTIONS))
        )
    return action


# Default configuration when the option is not given (see main() and --help).
DEFAULT_ACTIONS = {"PTT": "BT-PTT", "PTT2": "PTT2", "OD-PTT": "OD-PTT"}

# --PTT: the main PTT key. It has its own scanner literals (pttdown/pttup);
# the PF-menu executor is not reachable from it, so only these two actions
# exist. "PTT" (its stock behaviour) needs no patch.
PTT_KEY_PATCHES = {
    "PTT": [],
    "BT-PTT": ["pttdown", "pttup"],
}

# (--PTT2, --OD-PTT) -> the executor patches implementing that pair.
# Every ordered pair of DISTINCT actions is reachable: body A (value 7) and
# body B (value 8) are each rewritten to the action their option must
# perform, and the release dispatch is rewritten to match. The stock pair
# needs no patch at all. Same-action pairs are refused (one body, one
# action); the user picks which option to sacrifice.
def _combo_names(a7, a8):
    names = []
    if a7 != "PTT2":
        names.append("pfbody7")
    if a8 != "OD-PTT":
        names.append("pfbody8")
    if (a7, a8) != ("PTT2", "OD-PTT"):
        names.append("pfrelease")
    if "BT-PTT2" in (a7, a8):
        names += ["pfhandler", "pfcave"]
    return names


PF_COMBO_PATCHES = {
    (a7, a8): _combo_names(a7, a8)
    for a7 in ACTIONS
    for a8 in ACTIONS
    if a7 != a8
}


def validate_pf_combo(a7, a8):
    """Refuse same-action pairs with an explanation of what is possible."""
    if (a7, a8) in PF_COMBO_PATCHES:
        return
    if a7 == a8:
        raise SystemExit(
            "--PTT2=%s --OD-PTT=%s is not possible: the two menu options\n"
            "cannot run the same action - each option is one code body and\n"
            "one release path. Pick a different action for one of them;\n"
            "every pair of distinct actions works, e.g.:\n%s"
            % (
                a7, a8,
                "\n".join(
                    "  --PTT2=%-7s --OD-PTT=%-7s%s"
                    % (c[0], c[1], "  (stock)" if c == ("PTT2", "OD-PTT") else "")
                    for c in sorted(PF_COMBO_PATCHES)
                ),
            )
        )
    raise SystemExit("internal error: unknown pair %r" % ((a7, a8),))


def pf_combo_patches(a7, a8):
    """Patch names for a validated (--PTT2, --OD-PTT) pair, including the
    label patch when the pair changes any menu label."""
    names = list(PF_COMBO_PATCHES[(a7, a8)])
    if _label_sites(a7, a8)[0]:
        names.append("pflabels")
    return names


# PF S Press option labels (Findings.md 9A.47). Nine language lists of eight
# string pointers; entry 6 = PTT2 (value 7), entry 7 = OD PTT (value 8).
PF_LIST_PTT2_PTRS = (0x01EBD740, 0x01EBD760, 0x01EBF0A4, 0x01EBF0C4, 0x01EBF0E4,
                     0x01EBF104, 0x01EBF124, 0x01EBF144, 0x01EBF164)
STR_PTT2_VA = 0x01E8E30E       # "PTT2\0", referenced only by the lists above
STR_OD_PTT_VA = 0x01E8CE54     # "OD PTT\0", shared with the Bluetooth menu
STR_PTT_VA = STR_OD_PTT_VA + 3  # "PTT\0" = tail of "OD PTT"
STR_RU_NONE_VA = 0x01E8E313    # Russian "NET\0", directly after "PTT2\0"
STR_RU_NO_VA = 0x01E92010      # Russian "Net\0"
RU_NONE_PTRS = (0x01EBF0AC, 0x01EBF188, 0x01EBF400)


def _ptr(va):
    return va.to_bytes(4, "little")


# Multi-site patches: every site is (VA, native bytes, new bytes); guards are
# (VA, bytes) that must already hold, e.g. the strings new pointers target.
# The only multi-patch is "pflabels", built per (--PTT2, --OD-PTT) action
# pair by build_patches() from _label_sites() below.
#
# "BT PTT" (6 chars + NUL = 7 bytes) does not fit over the 5-byte "PTT2"
# string, so it always overwrites 7 bytes starting at one of two places:
#
#   0x01E8E30E over "PTT2\0" + the first 2 bytes of Russian "NET"
#     (when no menu entry still needs to read "PTT2")
#   0x01E8E313 over Russian "NET\0" exactly, 7 bytes
#     (when an entry still reads "PTT2" - stock value 7, or --OD-PTT=PTT2)
#
# In both cases the three pointers to Russian "NET" move to the existing
# Russian "Net" string at 0x01E92010, which means exactly the same thing.
# The nine PF S Press lists hold entry 6 = value 7 (native "PTT2") and
# entry 7 = value 8 (native "OD PTT"); "PTT" is the tail of "OD PTT" at
# 0x01E8CE57, so that string is never modified and the Bluetooth menu's own
# "OD PTT" item keeps its name.
_RU_NET = "\u041d\u0415\u0422\0".encode()      # Russian "NET" (uppercase)
_RU_NET_AT = STR_PTT2_VA + 5                   # 0x01E8E313, right after PTT2
_BT_PTT_AT_PTT2 = STR_PTT2_VA                   # "BT PTT\0" over "PTT2"+NET[0:2]
_BT_PTT_AT_NET = _RU_NET_AT                     # "BT PTT\0" over "NET\0"


def _label_sites(a7, a8):
    """(sites, guards) for the PF S Press label patch of one action pair.

    a7 = action of stored value 7 (the stock "PTT2" option, list entry 6),
    a8 = action of stored value 8 (the stock "OD PTT" option, list entry 7).
    Each entry is repointed to the label of its action; entries that keep
    their stock action keep their stock pointer.

    BT-PTT2 labels: "BT PTT2\\0" (8 B) over "PTT2"+NET[0:3] when no entry
    still reads "PTT2"; "BT2\\0" (4 B) over Russian "NET" when one does;
    when BOTH BT actions are in the pair, BT-PTT2 takes "BT2\\0" over the
    first 4 bytes of "PTT2\\0" (the NUL at +4 survives) and BT-PTT takes
    "BT PTT\\0" over "NET" exactly - the two placements never overlap.
    Every BT-PTT2 placement destroys Russian "NET", so its three pointers
    move to "Net" just like for BT-PTT.
    """
    label_va = {"PTT": STR_PTT_VA, "PTT2": STR_PTT2_VA, "OD-PTT": STR_OD_PTT_VA}
    bt_needed = "BT-PTT" in (a7, a8)
    bt2_needed = "BT-PTT2" in (a7, a8)
    # "PTT2" must stay readable whenever an entry still points at it
    keep_ptt2 = "PTT2" in (a7, a8)
    bt_at = _BT_PTT_AT_NET if (bt_needed and (keep_ptt2 or bt2_needed)) else _BT_PTT_AT_PTT2
    label_va["BT-PTT"] = bt_at
    if bt2_needed:
        label_va["BT-PTT2"] = (
            STR_PTT2_VA if bt_needed
            else (_RU_NET_AT if keep_ptt2 else STR_PTT2_VA))

    sites = []
    if bt_needed:
        if bt_at == _BT_PTT_AT_NET:
            sites.append((_BT_PTT_AT_NET, _RU_NET, b"BT PTT\0"))
        else:
            sites.append((_BT_PTT_AT_PTT2, b"PTT2\0" + _RU_NET[:2], b"BT PTT\0"))
    if bt2_needed:
        if bt_needed:
            sites.append((STR_PTT2_VA, b"PTT2", b"BT2\0"))
        elif keep_ptt2:
            sites.append((_RU_NET_AT, _RU_NET[:4], b"BT2\0"))
        else:
            sites.append((STR_PTT2_VA, b"PTT2\0" + _RU_NET[:3], b"BT PTT2\0"))
    if a7 != "PTT2":
        sites += [(p, _ptr(STR_PTT2_VA), _ptr(label_va[a7]))
                  for p in PF_LIST_PTT2_PTRS]
    if a8 != "OD-PTT":
        sites += [(p + 4, _ptr(STR_OD_PTT_VA), _ptr(label_va[a8]))
                  for p in PF_LIST_PTT2_PTRS]
    if bt_needed or bt2_needed:
        # the Russian "NET" bytes are gone either way; point at "Net"
        sites += [(p, _ptr(STR_RU_NONE_VA), _ptr(STR_RU_NO_VA))
                  for p in RU_NONE_PTRS]
    # a pointer that already holds its target value is a no-op site: with
    # --PTT2=BT-PTT written over "PTT2" itself, entry 7 keeps its native
    # pointer and must not be listed (it would read "already applied" and
    # make --show think the image is partly patched)
    sites = [s for s in sites if s[1] != s[2]]
    guards = []
    if "PTT" in (a7, a8) or a7 == "OD-PTT":
        guards.append((STR_OD_PTT_VA, b"OD PTT\0"))
    if bt_needed or bt2_needed:
        guards.append((STR_RU_NO_VA, "\u041d\u0435\u0442\0".encode()))
    return sites, guards


def _combo_desc(a7, a8):
    if (a7, a8) == ("PTT2", "OD-PTT"):
        return 'menu options keep their stock labels "PTT2" / "OD PTT"'
    return 'PF S Press labels: value 7 -> "%s", value 8 -> "%s" (all languages)' % (
        _MENU_LABEL[a7], _MENU_LABEL[a8])


_MENU_LABEL = {"PTT": "PTT", "PTT2": "PTT2", "BT-PTT": "BT PTT",
               "BT-PTT2": "BT PTT2", "OD-PTT": "OD PTT"}

# All reachable non-stock (--PTT2, --OD-PTT) label layouts, precomputed.
# build_patches() installs the selected one as the "pflabels" patch and
# attaches the others as detection-only alternatives (PF_LABEL_VARIANTS),
# so --show and app-offset detection still recognise an image patched with
# a DIFFERENT combination while apply_multi refuses to mix them. The stock
# pair has no label sites and is not a variant.
PF_LABEL_VARIANTS = {c: _label_sites(*c) for c in PF_COMBO_PATCHES
                     if c != ("PTT2", "OD-PTT")}
PF_LITERAL_PATCHES = {"pf1down", "pf1up", "pf2down", "pf2up"}


def _ctx_variant_fn(va, ctx_va, ctx_base):
    """Build a function that substitutes a candidate state's bytes into the
    fixed context window, at the offset where the patch site sits inside it."""
    site_off = va_to_off(va) - va_to_off(ctx_va)

    def variant(state_bytes):
        return ctx_base[:site_off] + state_bytes + ctx_base[site_off + len(state_bytes) :]

    return variant


def build_patches(duplex_mode=4, ptt2_action="PTT2", odptt_action="OD-PTT",
                  conn_num=None, no_kick=False, force_page_scan=False,
                  force_role_keep=False, no_disconnect_13=False,
                  no_pairing_kick=False, no_cleanup_kick=False,
                  no_l2cap_teardown=False, no_spp_close=False,
                  no_l2cap_disconnect=False, gate_close=False,
                  no_cmd5_kill=False, r1_conditional_kill=False,
                  r1_walker_kill=False, cmd5_handle=False,
                  cmd5_target=False, d1_target_wait=False,
                  incoming_mode3=False, incoming_hfp=False,
                  incoming_redial=False, redial_bind=False,
                  redial_current=False, redial_bind2=False,
                  redial_appswap=False, led_probe=False, bind_c=False,
                  jabra_keep=False, serial_hello=False, nor_dump=False,
           serial_console=False, btlog=False):
    """Return the patch table, with the `duplex` patch's target selected by
    `duplex_mode` (see DUPLEX_LABELS) and the `pflabels` multi-patch built
    for the (--PTT2, --OD-PTT) action pair (see PF_COMBO_PATCHES). The
    other label variants stay in PF_LABEL_VARIANTS, detection-only, so an
    image patched with a different combination is still recognised. The
    stock pair has no label patch at all. `conn_num` (1 or 2) selects the
    target of the experimental stack connection-count gate (see CONN_NUM_VA);
    `no_kick` disables the app's disconnect kick (see NOKICK_VA);
    `force_page_scan` keeps page scan enabled while connected (see
    PAGESCAN_VA); `force_role_keep` forces the ACL accept role to keep-role
    (see ROLEKEEP_VA); `no_disconnect_13` disables the app's reason-0x13
    disconnect executor (see DISC13_VA); `no_pairing_kick` disables the
    app's reason-0x16 pairing disconnect-all executor (see
    PAIRKICK_ALL_VA / PAIRKICK_ONE_VA); `no_cleanup_kick` disables the three
    remaining 0x13-capable cleanup executors (see CLEANUPKICK_VAR_VA /
    CLEANUPKICK_ORPHAN_VA / CLEANUPKICK_PROF_VA); `no_l2cap_teardown` stops
    the app's L2CAP channel-close posters of user_send_cmd_prepare(0x4a)
    (see L2CAPTEARDOWN_UI_VA / L2CAPTEARDOWN_MODE_VA); `no_spp_close` no-ops
    spp_channel_disconnect() (see SPPCLOSE_VA); `no_l2cap_disconnect` kills
    the 0x4a dispatch branch and the l2cap_disconnect() entry (see
    L2CAPDISC_BRANCH_VA / L2CAPDISC_ENTRY_VA); `gate_close` installs the
    conditional close gate: both close-primitive entries jump to cave stubs
    that skip the close while the press-window page-pending flag
    (GATE_FLAG_ADDR bit 7) is set and run stock otherwise (see
    GATE_SPP_TRAMP_VA / GATE_L2CAP_TRAMP_VA / GATE_CAVE2_VA; mutually
    exclusive with no_spp_close / no_l2cap_disconnect); `no_cmd5_kill` NOPs
    the bt-task cmd-5 cleanup loop's sole call to the controller
    disconnect-by-address helper (see CMD5KILL_VA), the press-time incumbent
    killer located 2026-10-25 (ch. 30 SS30.13 Q1). `r1_walker_kill` = R1-b:
    NOPs that cmd-5 kill AND installs the walker page-post conditional kill
    (see R1B_HOOK_VA / R1B_CAVE_VA; ch. 30 SS30.14.6). All entries are always
    present so --show recognises all states."""
    if duplex_mode not in DUPLEX_STATES:
        raise SystemExit("--bluetooth-mode must be one of %s" % sorted(DUPLEX_STATES))
    validate_pf_combo(ptt2_action, odptt_action)
    patches = {
        "duplex": {
            "desc": "unrecognised headset name -> %s" % DUPLEX_LABELS[duplex_mode],
            "va": DUPLEX_VA,
            "new": DUPLEX_STATES[duplex_mode],
            "states": DUPLEX_STATES,
            "labels": DUPLEX_LABELS,
            "target": duplex_mode,
            "ctx_va": DUPLEX_CTX_VA,
            "ctx_base": DUPLEX_CTX_BASE,
            "ctx_variant": _ctx_variant_fn(DUPLEX_VA, DUPLEX_CTX_VA, DUPLEX_CTX_BASE),
        },
        "ptt": {
            "desc": "KNOWN-BAD: front-panel PTT key -> ring enqueue (no effect, leaks ring slots)",
            "va": KEY_EVENT_CALL_VA,
            "new": PTT_STATES["virtual-spp"],
            "states": PTT_STATES,
            "labels": PTT_LABELS,
            "target": "virtual-spp",
            "ctx_va": PTT_CTX_VA,
            "ctx_base": PTT_CTX_BASE,
            "ctx_variant": _ctx_variant_fn(KEY_EVENT_CALL_VA, PTT_CTX_VA, PTT_CTX_BASE),
        },
    }
    cn = str(conn_num) if conn_num is not None else "1"
    patches["connum"] = {
        "desc": "stack connection-count gate __set_user_ctrl_conn_num(1) -> %s"
                % cn,
        "va": CONN_NUM_VA,
        "new": CONN_NUM_STATES[cn],
        "states": CONN_NUM_STATES,
        "labels": CONN_NUM_LABELS,
        "target": cn,
        "ctx_va": CONN_NUM_CTX_VA,
        "ctx_base": CONN_NUM_CTX,
        "ctx_variant": _ctx_variant_fn(CONN_NUM_VA, CONN_NUM_CTX_VA,
                                       CONN_NUM_CTX),
    }
    nk = "disabled" if no_kick else "stock"
    patches["nokick"] = {
        "desc": "app disconnect kick (0x01E5B22A) -> %s" % nk,
        "va": NOKICK_VA,
        "new": NOKICK_STATES[nk],
        "states": NOKICK_STATES,
        "labels": NOKICK_LABELS,
        "target": nk,
        "ctx_va": NOKICK_CTX_VA,
        "ctx_base": NOKICK_CTX,
        "ctx_variant": _ctx_variant_fn(NOKICK_VA, NOKICK_CTX_VA, NOKICK_CTX),
    }
    ps = "forced" if force_page_scan else "stock"
    patches["pagescan"] = {
        "desc": "page-scan disable branch (0x01E18B0E) -> %s" % ps,
        "va": PAGESCAN_VA,
        "new": PAGESCAN_STATES[ps],
        "states": PAGESCAN_STATES,
        "labels": PAGESCAN_LABELS,
        "target": ps,
        "ctx_va": PAGESCAN_CTX_VA,
        "ctx_base": PAGESCAN_CTX,
        "ctx_variant": _ctx_variant_fn(PAGESCAN_VA, PAGESCAN_CTX_VA,
                                       PAGESCAN_CTX),
    }
    rk = "forced" if force_role_keep else "stock"
    patches["rolekeep"] = {
        "desc": "ACL accept role test (0x01E1A03A) -> %s" % rk,
        "va": ROLEKEEP_VA,
        "new": ROLEKEEP_STATES[rk],
        "states": ROLEKEEP_STATES,
        "labels": ROLEKEEP_LABELS,
        "target": rk,
        "ctx_va": ROLEKEEP_CTX_VA,
        "ctx_base": ROLEKEEP_CTX,
        "ctx_variant": _ctx_variant_fn(ROLEKEEP_VA, ROLEKEEP_CTX_VA,
                                       ROLEKEEP_CTX),
    }
    d13 = "disabled" if no_disconnect_13 else "stock"
    patches["disc13"] = {
        "desc": "app disconnect executor (0x01E178CE) -> %s" % d13,
        "va": DISC13_VA,
        "new": DISC13_STATES[d13],
        "states": DISC13_STATES,
        "labels": DISC13_LABELS,
        "target": d13,
        "ctx_va": DISC13_CTX_VA,
        "ctx_base": DISC13_CTX,
        "ctx_variant": _ctx_variant_fn(DISC13_VA, DISC13_CTX_VA,
                                       DISC13_CTX),
    }
    pk = "disabled" if no_pairing_kick else "stock"
    patches["pairkickall"] = {
        "desc": "app pairing kick, disconnect-all loop (0x01E21DE4) -> %s" % pk,
        "va": PAIRKICK_ALL_VA,
        "new": PAIRKICK_ALL_STATES[pk],
        "states": PAIRKICK_ALL_STATES,
        "labels": PAIRKICK_LABELS,
        "target": pk,
        "ctx_va": PAIRKICK_ALL_VA,
        "ctx_base": PAIRKICK_ALL_CTX,
        "ctx_variant": _ctx_variant_fn(PAIRKICK_ALL_VA, PAIRKICK_ALL_VA,
                                       PAIRKICK_ALL_CTX),
    }
    patches["pairkickone"] = {
        "desc": "app pairing kick, single disconnect (0x01E21EC4) -> %s" % pk,
        "va": PAIRKICK_ONE_VA,
        "new": PAIRKICK_ONE_STATES[pk],
        "states": PAIRKICK_ONE_STATES,
        "labels": PAIRKICK_LABELS,
        "target": pk,
        "ctx_va": PAIRKICK_ONE_VA,
        "ctx_base": PAIRKICK_ONE_CTX,
        "ctx_variant": _ctx_variant_fn(PAIRKICK_ONE_VA, PAIRKICK_ONE_VA,
                                       PAIRKICK_ONE_CTX),
    }
    c5 = "disabled" if (no_cmd5_kill or r1_walker_kill) else "stock"
    patches["cmd5kill"] = {
        "desc": "bt-task cmd-5 cleanup incumbent kill, sole call to 0x01E08A94 "
                "(0x01E21EF4) -> %s" % c5,
        "va": CMD5KILL_VA,
        "new": CMD5KILL_STATES[c5],
        "states": CMD5KILL_STATES,
        "labels": CMD5KILL_LABELS,
        "target": c5,
        "ctx_va": CMD5KILL_VA,
        "ctx_base": CMD5KILL_CTX,
        "ctx_variant": _ctx_variant_fn(CMD5KILL_VA, CMD5KILL_VA, CMD5KILL_CTX),
    }
    c5h = "handle" if cmd5_handle else "stock"
    patches["cmd5handle"] = {
        "desc": "bt-task cmd-5 stuck-slot test load (0x01E21EF0) -> %s" % c5h,
        "va": CMD5HANDLE_VA,
        "new": CMD5HANDLE_STATES[c5h],
        "states": CMD5HANDLE_STATES,
        "labels": CMD5HANDLE_LABELS,
        "target": c5h,
        "ctx_va": CMD5HANDLE_CTX_VA,
        "ctx_base": CMD5HANDLE_CTX,
        "ctx_variant": _ctx_variant_fn(CMD5HANDLE_VA, CMD5HANDLE_CTX_VA,
                                       CMD5HANDLE_CTX),
    }
    if r1_conditional_kill:
        r1k = "conditional"
    elif no_cmd5_kill or r1_walker_kill:
        r1k = "disabled"
    else:
        r1k = "stock"
    patches["r1condkill"] = {
        "desc": "bt-task cmd-5 cleanup incumbent kill, sole call to 0x01E08A94 "
                "(0x01E21EF4) -> %s" % r1k,
        "va": R1_KILL_HOOK_VA,
        "new": {"conditional": R1_KILL_HOOK, "disabled": b"\x00\x00\x00\x00",
                "stock": R1_KILL_CTX}[r1k],
        "states": {"stock": R1_KILL_CTX, "conditional": R1_KILL_HOOK,
                   "disabled": b"\x00\x00\x00\x00"},
        "labels": {"stock": "call 0x01E08A94 (cmd-5 kill active, unconditional)",
                   "conditional": "call cave 0x01EA7758 (kill only stuck/"
                                  "same-device/not-in-Paired-UI)",
                   "disabled": "NOP (cmd-5 kill disabled; --no-cmd5-kill/"
                               "--r1-walker-kill)"},
        "target": r1k,
        "ctx_va": R1_KILL_HOOK_VA,
        "ctx_base": R1_KILL_CTX,
        "ctx_variant": _ctx_variant_fn(R1_KILL_HOOK_VA, R1_KILL_HOOK_VA,
                                       R1_KILL_CTX),
    }
    patches["r1cave"] = {
        "desc": "code cave @0x%08X: R1 conditional-kill predicate" % R1_CAVE_VA,
        "va": R1_CAVE_VA,
        "new": (R1_CAVE_BYTES if r1_conditional_kill
                else b"\x00" * len(R1_CAVE_BYTES)),
        "states": {"native": b"\x00" * len(R1_CAVE_BYTES),
                   "r1cave": R1_CAVE_BYTES},
        "labels": {"native": "erased (all zero)",
                   "r1cave": "predicate: kill iff stuck | list-dead | same-dev"},
        "target": "r1cave" if r1_conditional_kill else "native",
        "ctx_va": R1_CAVE_VA,
        "ctx_base": b"\x00" * len(R1_CAVE_BYTES),
        "ctx_variant": _ctx_variant_fn(R1_CAVE_VA, R1_CAVE_VA,
                                       b"\x00" * len(R1_CAVE_BYTES)),
    }
    # r1bcave shares r1cave's VA (same cave region, mutually exclusive
    # payloads): teach each state table about the other's bytes so every
    # image stays recognised, and make the non-active entry write the
    # ACTIVE payload's bytes (zero-padded) so apply order can't clobber.
    R1B_PAD_R1 = (R1_CAVE_BYTES
                  + b"\x00" * (len(R1B_CAVE_BYTES) - len(R1_CAVE_BYTES)))
    patches["r1cave"]["states"]["r1bcave"] = R1B_CAVE_BYTES[:len(R1_CAVE_BYTES)]
    patches["r1cave"]["labels"]["r1bcave"] = "walker-kill cave (R1-b)"
    patches["r1bcave"] = {
        "desc": "code cave @0x%08X: R1-b walker conditional-kill predicate"
                % R1B_CAVE_VA,
        "va": R1B_CAVE_VA,
        "new": (R1B_CAVE_BYTES if r1_walker_kill else
                R1B_PAD_R1 if r1_conditional_kill else
                b"\x00" * len(R1B_CAVE_BYTES)),
        "states": {"native": b"\x00" * len(R1B_CAVE_BYTES),
                   "r1bcave": R1B_CAVE_BYTES,
                   "r1cave": R1B_PAD_R1},
        "labels": {"native": "erased (all zero)",
                   "r1bcave": "walker kill: kill iff same-addr stuck rec",
                   "r1cave": "R1-a predicate cave (dead hook)"},
        "target": "r1bcave" if r1_walker_kill else "native",
        "ctx_va": R1B_CAVE_VA,
        "ctx_base": b"\x00" * len(R1B_CAVE_BYTES),
        "ctx_variant": _ctx_variant_fn(R1B_CAVE_VA, R1B_CAVE_VA,
                                       b"\x00" * len(R1B_CAVE_BYTES)),
    }
    patches["r1bhook"] = {
        "desc": "walker FUN_01e60d34 page post, call 0x01E1792E (0x01E60DE4) "
                "-> %s" % ("r1bhook" if r1_walker_kill else "stock"),
        "va": R1B_HOOK_VA,
        "new": R1B_HOOK if r1_walker_kill else R1B_HOOK_CTX,
        "states": {"stock": R1B_HOOK_CTX, "r1bhook": R1B_HOOK},
        "labels": {"stock": "call 0x01E1792E (page post, stock)",
                   "r1bhook": "call cave 0x%08X (walker conditional kill)"
                              % R1B_CAVE_VA},
        "target": "r1bhook" if r1_walker_kill else "stock",
        "ctx_va": R1B_HOOK_VA,
        "ctx_base": R1B_HOOK_CTX,
        "ctx_variant": _ctx_variant_fn(R1B_HOOK_VA, R1B_HOOK_VA,
                                       R1B_HOOK_CTX),
    }
    c5t = "target" if cmd5_target else "stock"
    patches["cmd5target"] = {
        "desc": "bt-task cmd-5 kill test (0x01E21EF0) -> %s" % c5t,
        "va": CMD5T_HOOK_VA,
        "new": CMD5T_HOOK if cmd5_target else CMD5T_HOOK_CTX,
        "states": {"stock": CMD5T_HOOK_CTX,
                   "handle": bytes.fromhex("09638142"),
                   "target": CMD5T_HOOK},
        "labels": {"stock": "r1 = h[r1+0]; if (r1 != 0) skip (mask test)",
                   "handle": "r1 = h[r0+6] half changed (R1-c, --cmd5-handle)",
                   "target": "goto cave 0x%08X (kill iff stuck | same-as-"
                             "stored-target)" % CMD5T_CAVE_VA},
        "target": c5t,
        "ctx_va": CMD5T_HOOK_VA,
        "ctx_base": CMD5T_HOOK_CTX,
        "ctx_variant": _ctx_variant_fn(CMD5T_HOOK_VA, CMD5T_HOOK_VA,
                                       CMD5T_HOOK_CTX),
    }
    patches["cmd5tcave"] = {
        "desc": "code cave @0x%08X: R1-e cmd-5 target-kill predicate" % CMD5T_CAVE_VA,
        "va": CMD5T_CAVE_VA,
        "new": CMD5T_CAVE_BYTES if cmd5_target
               else b"\x00" * len(CMD5T_CAVE_BYTES),
        "states": {"native": b"\x00" * len(CMD5T_CAVE_BYTES),
                   "cmd5tcave": CMD5T_CAVE_BYTES},
        "labels": {"native": "erased (all zero)",
                   "cmd5tcave": "kill iff handle==0 | addr==0x0001A5F1"},
        "target": "cmd5tcave" if cmd5_target else "native",
        "ctx_va": CMD5T_CAVE_VA,
        "ctx_base": b"\x00" * len(CMD5T_CAVE_BYTES),
        "ctx_variant": _ctx_variant_fn(CMD5T_CAVE_VA, CMD5T_CAVE_VA,
                                       b"\x00" * len(CMD5T_CAVE_BYTES)),
    }
    ps = "stored" if cmd5_target else "stock"
    patches["presstore"] = {
        "desc": "settings-press cmd-5 post, call 0x01E1792E (0x01E6ECDA) "
                "-> %s" % ps,
        "va": PRESST_HOOK_VA,
        "new": PRESST_HOOK if cmd5_target else PRESST_HOOK_CTX,
        "states": {"stock": PRESST_HOOK_CTX, "stored": PRESST_HOOK},
        "labels": {"stock": "call 0x01E1792E (cmd-5 post, stock)",
                   "stored": "call cave 0x%08X (store selected addr -> "
                             "0x0001A5F1, replay post)" % PRESST_CAVE_VA},
        "target": ps,
        "ctx_va": PRESST_HOOK_VA,
        "ctx_base": PRESST_HOOK_CTX,
        "ctx_variant": _ctx_variant_fn(PRESST_HOOK_VA, PRESST_HOOK_VA,
                                       PRESST_HOOK_CTX),
    }
    patches["presstcave"] = {
        "desc": "code cave @0x%08X: R1-e press target store" % PRESST_CAVE_VA,
        "va": PRESST_CAVE_VA,
        "new": PRESST_CAVE_BYTES if cmd5_target
               else b"\x00" * len(PRESST_CAVE_BYTES),
        "states": {"native": b"\x00" * len(PRESST_CAVE_BYTES),
                   "presstcave": PRESST_CAVE_BYTES},
        "labels": {"native": "erased (all zero)",
                   "presstcave": "copy [[r5]+r4+8] 6 B -> 0x0001A5F1, post 5"},
        "target": "presstcave" if cmd5_target else "native",
        "ctx_va": PRESST_CAVE_VA,
        "ctx_base": b"\x00" * len(PRESST_CAVE_BYTES),
        "ctx_variant": _ctx_variant_fn(PRESST_CAVE_VA, PRESST_CAVE_VA,
                                       b"\x00" * len(PRESST_CAVE_BYTES)),
    }
    d1 = "target" if d1_target_wait else "stock"
    patches["d1wait1"] = {
        "desc": "page-fn FUN_01e600b4 LOOP A check (0x01E600DC) -> %s" % d1,
        "va": D1_WAIT1_VA,
        "new": D1_WAIT1 if d1_target_wait else D1_WAIT1_CTX,
        "states": {"stock": D1_WAIT1_CTX, "d1wait1": D1_WAIT1},
        "labels": {"stock": "r5 = call 0x17F26 (GLOBAL link check); "
                            "if (r5 == 128) loop",
                   "d1wait1": "r0=r4; call 0x16824; r5=r0; "
                              "if (r5 != 0) loop (TARGET-record wait)"},
        "target": "d1wait1" if d1_target_wait else "stock",
        "ctx_va": D1_WAIT1_VA,
        "ctx_base": D1_WAIT1_CTX,
        "ctx_variant": _ctx_variant_fn(D1_WAIT1_VA, D1_WAIT1_VA,
                                       D1_WAIT1_CTX),
    }
    patches["d1wait2"] = {
        "desc": "page-fn FUN_01e600b4 LOOP B call (0x01E6010E) -> %s" % d1,
        "va": D1_WAIT2_VA,
        "new": D1_WAIT2 if d1_target_wait else D1_WAIT2_CTX,
        "states": {"stock": D1_WAIT2_CTX, "d1wait2": D1_WAIT2},
        "labels": {"stock": "call 0x17F26 (GLOBAL link check)",
                   "d1wait2": "call cave 0x%08X (r0=r4; goto 0x16824)"
                              % D1_THUNK_CAVE_VA},
        "target": "d1wait2" if d1_target_wait else "stock",
        "ctx_va": D1_WAIT2_VA,
        "ctx_base": D1_WAIT2_CTX,
        "ctx_variant": _ctx_variant_fn(D1_WAIT2_VA, D1_WAIT2_VA,
                                       D1_WAIT2_CTX),
    }
    patches["d1thunk"] = {
        "desc": "code cave @0x%08X: D1 slot-check thunk" % D1_THUNK_CAVE_VA,
        "va": D1_THUNK_CAVE_VA,
        "new": D1_THUNK_CAVE_BYTES if d1_target_wait
               else b"\x00" * len(D1_THUNK_CAVE_BYTES),
        "states": {"native": b"\x00" * len(D1_THUNK_CAVE_BYTES),
                   "d1thunk": D1_THUNK_CAVE_BYTES,
                   # recognition only: the ch.37 bindc blob covers this
                   # window (CUR-window variants added by the teaching loop)
                   "bindc": BINDC_CAVE_BYTES[D1_THUNK_CAVE_VA - BINDC_CAVE_VA
                                             :D1_THUNK_CAVE_VA - BINDC_CAVE_VA
                                             + len(D1_THUNK_CAVE_BYTES)]},
        "labels": {"native": "erased (all zero)",
                   "d1thunk": "r0 = r4; goto 0x01E16824 (tail call)",
                   "bindc": "ch. 37 --bind-c cave occupies this window "
                            "(mutually exclusive)"},
        "target": "d1thunk" if d1_target_wait else "native",
        "ctx_va": D1_THUNK_CAVE_VA,
        "ctx_base": b"\x00" * len(D1_THUNK_CAVE_BYTES),
        "ctx_variant": _ctx_variant_fn(D1_THUNK_CAVE_VA, D1_THUNK_CAVE_VA,
                                       b"\x00" * len(D1_THUNK_CAVE_BYTES)),
    }
    im = "forced" if incoming_mode3 else "stock"
    patches["incmode3"] = {
        "desc": "connect-complete mode-switch tbh byte load (0x01E61270) "
                "-> %s" % im,
        "va": INCMODE3_HOOK_VA,
        "new": INCMODE3_HOOK if incoming_mode3 else INCMODE3_HOOK_CTX,
        "states": {"stock": INCMODE3_HOOK_CTX, "incmode3": INCMODE3_HOOK},
        "labels": {"stock": "r0 = b[r6+212] (routing byte, stock)",
                   "incmode3": "call cave 0x%08X (byte==1 && 2 conn records "
                               "inused -> byte:=3)" % INCMODE3_CAVE_VA},
        "target": "incmode3" if incoming_mode3 else "stock",
        "ctx_va": INCMODE3_HOOK_VA,
        "ctx_base": INCMODE3_HOOK_CTX,
        "ctx_variant": _ctx_variant_fn(INCMODE3_HOOK_VA, INCMODE3_HOOK_VA,
                                       INCMODE3_HOOK_CTX),
    }
    patches["incmode3cave"] = {
        "desc": "code cave @0x%08X: R3 incoming-mode3 predicate"
                % INCMODE3_CAVE_VA,
        "va": INCMODE3_CAVE_VA,
        "new": INCMODE3_CAVE_BYTES if incoming_mode3
               else b"\x00" * len(INCMODE3_CAVE_BYTES),
        "states": {"native": b"\x00" * len(INCMODE3_CAVE_BYTES),
                   "incmode3cave": INCMODE3_CAVE_BYTES,
                   # recognition only: the mutually exclusive R4 cave shares
                   # this window (same hook too) - never a target here.
                   # Truncated to this site's 54-byte width; the R4 cave's
                   # tail (55..58) lives in never-inspected zeros.
                   "inchfpcave": INCHFP_CAVE_BYTES[:len(INCMODE3_CAVE_BYTES)],
                   # recognition only: the ch.37 bindc blob (288 B from
                   # 0x01EA7722) covers this window too.
                   "bindc": BINDC_CAVE_BYTES[INCMODE3_CAVE_VA - BINDC_CAVE_VA
                                             :INCMODE3_CAVE_VA - BINDC_CAVE_VA
                                             + len(INCMODE3_CAVE_BYTES)]},
        "labels": {"native": "erased (all zero)",
                   "incmode3cave": "rout==1 && both conn records inused "
                                   "-> 0xB464 = 3",
                   "inchfpcave": "R4 --incoming-hfp cave occupies this "
                                 "window (mutually exclusive)",
                   "bindc": "ch. 37 --bind-c cave occupies this window "
                            "(mutually exclusive)"},
        "target": "incmode3cave" if incoming_mode3 else "native",
        "ctx_va": INCMODE3_CAVE_VA,
        "ctx_base": b"\x00" * len(INCMODE3_CAVE_BYTES),
        "ctx_variant": _ctx_variant_fn(INCMODE3_CAVE_VA, INCMODE3_CAVE_VA,
                                       b"\x00" * len(INCMODE3_CAVE_BYTES)),
    }
    ih = "enabled" if (incoming_hfp or bind_c) else "stock"
    patches["inchfp"] = {
        "desc": "connect-complete mode-switch tbh byte load (0x01E61270) "
                "-> %s" % ih,
        "va": INCHFP_HOOK_VA,
        "new": INCHFP_HOOK if incoming_hfp else INCHFP_HOOK_CTX,
        "states": {"stock": INCHFP_HOOK_CTX, "inchfp": INCHFP_HOOK},
        "labels": {"stock": "r0 = b[r6+212] (routing byte, stock)",
                   "inchfp": "call cave 0x%08X (byte==1 && 2 conn records "
                             "inused -> post cmd 1 for joiner)" % INCHFP_CAVE_VA},
        "target": "inchfp" if incoming_hfp else "stock",
        "ctx_va": INCHFP_HOOK_VA,
        "ctx_base": INCHFP_HOOK_CTX,
        "ctx_variant": _ctx_variant_fn(INCHFP_HOOK_VA, INCHFP_HOOK_VA,
                                       INCHFP_HOOK_CTX),
    }
    patches["inchfpcave"] = {
        "desc": "code cave @0x%08X: R4 incoming-HFP post"
                % INCHFP_CAVE_VA,
        "va": INCHFP_CAVE_VA,
        "new": INCHFP_CAVE_BYTES if incoming_hfp
               else b"\x00" * len(INCHFP_CAVE_BYTES),
        "states": {"native": b"\x00" * len(INCHFP_CAVE_BYTES),
                   "inchfpcave": INCHFP_CAVE_BYTES,
                   # recognition only: the mutually exclusive R3 cave shares
                   # this window (same hook too) - never a target here.
                   # Padded to this site's 58-byte width: the R3 cave leaves
                   # +54..+58 erased.
                   "incmode3cave": INCMODE3_CAVE_BYTES
                                   + b"\x00" * (len(INCHFP_CAVE_BYTES)
                                                - len(INCMODE3_CAVE_BYTES)),
                   # recognition only: the ch.37 bindc blob covers this too.
                   "bindc": BINDC_CAVE_BYTES[INCHFP_CAVE_VA - BINDC_CAVE_VA
                                             :INCHFP_CAVE_VA - BINDC_CAVE_VA
                                             + len(INCHFP_CAVE_BYTES)]},
        "labels": {"native": "erased (all zero)",
                   "inchfpcave": "rout==1 && both conn records inused -> "
                                 "user_send_cmd_prepare(1, 6, [sp+20])",
                   "incmode3cave": "R3 --incoming-mode3 cave occupies this "
                                   "window (mutually exclusive)",
                   "bindc": "ch. 37 --bind-c cave occupies this window "
                            "(mutually exclusive)"},
        "target": "inchfpcave" if incoming_hfp else "native",
        "ctx_va": INCHFP_CAVE_VA,
        "ctx_base": b"\x00" * len(INCHFP_CAVE_BYTES),
        "ctx_variant": _ctx_variant_fn(INCHFP_CAVE_VA, INCHFP_CAVE_VA,
                                       b"\x00" * len(INCHFP_CAVE_BYTES)),
    }
    patches["inchfpbail"] = {
        "desc": "cmd-1 handler is_1t2_connection bail (0x01E17A2A) -> %s" % ih,
        "va": INCHFP_BAIL_VA,
        "new": b"\x00" * 4 if (incoming_hfp or bind_c) else INCHFP_BAIL_CTX,
        "states": {"stock": INCHFP_BAIL_CTX, "inchfpbail": b"\x00" * 4},
        "labels": {"stock": "if (r0 != 0) goto exit (bail at 2 links)",
                   "inchfpbail": "nop x4 (cmd 1 works with 2 links up)"},
        "target": "inchfpbail" if (incoming_hfp or bind_c) else "stock",
        "ctx_va": INCHFP_BAIL_VA,
        "ctx_base": INCHFP_BAIL_CTX,
        "ctx_variant": _ctx_variant_fn(INCHFP_BAIL_VA, INCHFP_BAIL_VA,
                                       INCHFP_BAIL_CTX),
    }
    ird = "redial" if incoming_redial else "stock"
    patches["inchrdl"] = {
        "desc": "connect-complete mode-switch tbh byte load (0x01E61270) "
                "-> %s" % ird,
        "va": INCHRDL_HOOK_VA,
        "new": INCHRDL_HOOK if incoming_redial else INCHRDL_HOOK_CTX,
        "states": {"stock": INCHRDL_HOOK_CTX, "inchrdl": INCHRDL_HOOK,
                   # recognition only: the mutually exclusive R3/R4 hook
                   # shares this site (same tbh entry, identical bytes).
                   "incmode3": INCHFP_HOOK},
        "labels": {"stock": "r0 = b[r6+212] (routing byte, stock)",
                   "inchrdl": "call cave 0x%08X (byte==1 && 2 conn records "
                               "inused -> arm re-dial mailbox + kick "
                               "joiner; teardown+mailbox match -> byte:=3)"
                               % INCHRDL_CAVE_VA,
                   "incmode3": "R3/R4 --incoming-mode3/-hfp hook at this "
                               "site (mutually exclusive)"},
        "target": "inchrdl" if incoming_redial else "stock",
        "ctx_va": INCHRDL_HOOK_VA,
        "ctx_base": INCHRDL_HOOK_CTX,
        "ctx_variant": _ctx_variant_fn(INCHRDL_HOOK_VA, INCHRDL_HOOK_VA,
                                       INCHRDL_HOOK_CTX),
    }
    _ird_w = len(INCHRDL_CAVE_BYTES)
    _ird_cur = bool(incoming_redial and redial_current)
    _ird_bind2 = bool(incoming_redial and redial_bind2)
    _ird_appswap = bool(incoming_redial and redial_appswap)
    if _ird_appswap:
        _ird_bind2 = False
    if _ird_bind2:
        _ird_cur = False
    _ird_bind = bool(incoming_redial and redial_bind and not _ird_cur
                     and not _ird_bind2 and not _ird_appswap)
    _ird_new = (LEDPROBE_FIRE_BYTES + b"\x00" * (_ird_w - 44)
                if (led_probe and not incoming_redial) else
                INCHRDL_CAVE_BYTES_CUR if (_ird_cur or _ird_bind2 or
                                        _ird_appswap)
                else INCHRDL_CAVE_BYTES_BIND if _ird_bind
                else INCHRDL_CAVE_BYTES if incoming_redial
                else b"\x00" * _ird_w)
    _ird_state = ("inchrdlcur" if (_ird_cur or _ird_bind2 or
                              _ird_appswap)
                  else "inchrdlbind" if _ird_bind
                  else "inchrdlcave" if incoming_redial else "native")
    patches["inchrdlcave"] = {
        "desc": "code cave @0x%08X: R5 incoming kick+redial%s"
                % (INCHRDL_CAVE_VA,
                   " (R8 appswap)" if _ird_appswap
                   else " (R7 bind2)" if _ird_bind2
                   else " (R6b current)" if _ird_cur
                   else " (R6a bind)" if _ird_bind else ""),
        "va": INCHRDL_CAVE_VA,
        "new": _ird_new,
        "states": {"native": b"\x00" * _ird_w,
                   "inchrdlcave": INCHRDL_CAVE_BYTES,
                   # recognition only (static): the R6a --redial-bind
                   # variant differs from R5 at one branch byte.
                   "inchrdlbind": INCHRDL_CAVE_BYTES_BIND,
                   # recognition only (static): R6b --redial-current
                   # retargets the guard branch to the CUR window.
                   "inchrdlcur": INCHRDL_CAVE_BYTES_CUR,
                   "ledprobe": LEDPROBE_FIRE_BYTES
                               + b"\x00" * (_ird_w - 44)},
        "labels": {"native": "erased (all zero)",
                   "ledprobe": "LED-probe fire routine occupies this window "
                               "(mutually exclusive)",
                   "inchrdlcave": "rout==1 && 2 recs inused -> arm 0x1A5F1="
                                  "joiner, kick its ACL; 0xF0 && match -> 3",
                   "inchrdlbind": "R5 cave + R6a: loop-guard (mailbox=="
                                  "joiner) stamps byte:=3 (bind at redial "
                                  "connect-complete)",
                   "inchrdlcur": "R5 cave + R6b: loop-guard branches to CUR "
                                 "@0x01EA77D0 (current-device + name replay)"},
        "target": _ird_state,
        "ctx_va": INCHRDL_CAVE_VA,
        "ctx_base": b"\x00" * _ird_w,
        "ctx_variant": _ctx_variant_fn(INCHRDL_CAVE_VA, INCHRDL_CAVE_VA,
                                       b"\x00" * _ird_w),
    }
    # R6b --redial-current CUR window (ch. 30 SS30.14.37): 90 B right after
    # the R5 cave. Legacy occupants of THIS window (all mutually exclusive
    # with --redial-current: --cmd5-target's presstcave/d1thunk, R3's and
    # R4's caves) are taught as recognition-only states, and the legacy
    # sites learn the CUR payload below the teaching loop.
    _ic_w = len(INCHRDL_APPSWAP_BYTES)   # 106: R8 needs +16 past R7's end
    _ic_off_p = PRESST_CAVE_VA - INCHRDL_CUR_CAVE_VA            # 0
    _ic_off_d = D1_THUNK_CAVE_VA - INCHRDL_CUR_CAVE_VA          # 32
    _ic_off_m = INCMODE3_CAVE_VA - INCHRDL_CUR_CAVE_VA          # 38
    def _ic_win(payload, off):
        w = bytearray(_ic_w)
        n = min(len(payload), _ic_w - off)   # window-clamped (R3/R4 tails
        w[off:off + n] = payload[:n]         # live in never-inspected zeros)
        return bytes(w)
    patches["inchrdlcurcave"] = {
        "desc": "code cave @0x%08X: R6b current-device + name replay / R7"
                " direct bind" % INCHRDL_CUR_CAVE_VA,
        "va": INCHRDL_CUR_CAVE_VA,
        "new": (INCHRDL_APPSWAP_BYTES if _ird_appswap
                else INCHRDL_BIND2_BYTES if _ird_bind2
                else INCHRDL_CUR_BYTES if _ird_cur else b"\x00" * _ic_w),
        "states": {"native": b"\x00" * _ic_w,
                   "inchrdlcur": INCHRDL_CUR_BYTES + b"\x00" * 16,
                   "inchrdlbind2": INCHRDL_BIND2_BYTES + b"\x00" * 16,
                   "inchrdlappswap": INCHRDL_APPSWAP_BYTES,
                   "legacy_presst": _ic_win(PRESST_CAVE_BYTES, _ic_off_p),
                   "legacy_d1": _ic_win(D1_THUNK_CAVE_BYTES, _ic_off_d),
                   "legacy_presst_d1": _ic_win(
                       PRESST_CAVE_BYTES + D1_THUNK_CAVE_BYTES, _ic_off_p),
                   "legacy_incmode3": _ic_win(INCMODE3_CAVE_BYTES, _ic_off_m),
                   "legacy_inchfp": _ic_win(INCHFP_CAVE_BYTES, _ic_off_m)},
        "labels": {"native": "erased (all zero)",
                   "inchrdlcur": "guard hit: zero 0x1A5F1, 0xBF41..46=joiner,"
                                 " b[0xBF3A]|=0x40, post cmd 6 (name ->"
                                 " classifier stamps byte)",
                   "inchrdlbind2": "guard hit: zero 0x1A5F1, 0xBF41..46=joiner,"
                                   " b[0xBF3A]|=0x40, byte:=3, goto bind block"
                                   " 0x01E61292 (R7)",
                   "inchrdlappswap": "guard hit: zero 0x1A5F1, 0xBF41..46="
                                    "joiner, b[0xBF3A]|=0x40, h[0x10372]=cur"
                                    "-record handle (APP SLOT SWAP), byte:="
                                    "3, goto bind block 0x01E61292 (R8)",
                   "legacy_presst": "R1-e presstcave occupies this window "
                                    "(mutually exclusive)",
                   "legacy_d1": "D1 slot-check thunk occupies this window "
                                "(mutually exclusive)",
                   "legacy_presst_d1": "R1-e presstcave + D1 thunk occupy "
                                       "this window (mutually exclusive)",
                   "legacy_incmode3": "R3 incmode3cave occupies this window "
                                      "(mutually exclusive)",
                   "legacy_inchfp": "R4 inchfpcave occupies this window "
                                    "(mutually exclusive)"},
        "target": ("inchrdlbind2" if _ird_bind2
                   else "inchrdlcur" if _ird_cur else "native"),
        "ctx_va": INCHRDL_CUR_CAVE_VA,
        "ctx_base": b"\x00" * _ic_w,
        "ctx_variant": _ctx_variant_fn(INCHRDL_CUR_CAVE_VA,
                                       INCHRDL_CUR_CAVE_VA,
                                       b"\x00" * _ic_w),
    }
    # Recognition only (static): legacy occupants of the 0x01EA7722 cave
    # run (all mutually exclusive with --incoming-redial) so --show AND
    # find_app_start stay clean on F3/R1-e-era images. find_app_start runs
    # against the default build_patches(), so these states must not depend
    # on the current flags.
    def _ird_legacy(gate=False, r1=None, c5t=False):
        w = bytearray(_ird_w)
        if gate:
            w[0:len(GATE_CAVE2_IMG)] = GATE_CAVE2_IMG
        if r1 == "a":
            w[R1_CAVE_VA - INCHRDL_CAVE_VA:
              R1_CAVE_VA - INCHRDL_CAVE_VA + len(R1_CAVE_BYTES)] = \
                R1_CAVE_BYTES
        elif r1 == "b":
            w[R1B_CAVE_VA - INCHRDL_CAVE_VA:
              R1B_CAVE_VA - INCHRDL_CAVE_VA + len(R1B_CAVE_BYTES)] = \
                R1B_CAVE_BYTES
        if c5t:
            w[CMD5T_CAVE_VA - INCHRDL_CAVE_VA:
              CMD5T_CAVE_VA - INCHRDL_CAVE_VA
              + len(CMD5T_CAVE_BYTES)] = CMD5T_CAVE_BYTES
        return bytes(w)
    for _lz_key, _lz_w in (
            ("legacy_gate", _ird_legacy(gate=True)),
            ("legacy_r1a", _ird_legacy(r1="a")),
            ("legacy_r1b", _ird_legacy(r1="b")),
            ("legacy_cmd5t", _ird_legacy(c5t=True)),
            ("legacy_gate_cmd5t", _ird_legacy(gate=True, c5t=True))):
        patches["inchrdlcave"]["states"][_lz_key] = _lz_w
        patches["inchrdlcave"]["labels"][_lz_key] = (
            "legacy R1-e/F3 cave payloads in this window (mutually "
            "exclusive with --incoming-redial)")
    # And teach the R3/R4 hook sites about the R5 hook (shared site).
    patches["incmode3"]["states"]["inchrdl"] = INCHRDL_HOOK
    patches["incmode3"]["labels"]["inchrdl"] = (
        "R5 --incoming-redial hook at this site (mutually exclusive)")
    patches["inchfp"]["states"]["inchrdl"] = INCHRDL_HOOK
    patches["inchfp"]["labels"]["inchrdl"] = (
        "R5 --incoming-redial hook at this site (mutually exclusive)")
    # ---- ch. 37 compiled-C bind route (--bind-c, findings/37 SS37.4-37.6) ----
    # Same tbh hook 0x01E61270 (BINDC_HOOK is byte-identical to INCHRDL_HOOK:
    # both caves live at 0x01EA7722); the 288 B cave window disambiguates.
    patches["bindchook"] = {
        "desc": "connect-complete tbh hook 0x01E61270 -> compiled-C bind "
                "cave (ch. 37)" if bind_c else
                "connect-complete tbh hook 0x01E61270 (stock routing load)",
        "va": BINDC_HOOK_VA,
        "new": BINDC_HOOK if bind_c else INCHRDL_HOOK_CTX,
        "states": {"stock": INCHRDL_HOOK_CTX,
                   "bindc": BINDC_HOOK,
                   "incmode3": INCHFP_HOOK},
        "labels": {"stock": "stock: r0 = b[r6+212] (routing byte load)",
                   "bindc": "compiled-C bind cave hook (bytes == R5 hook; "
                            "the cave window disambiguates)",
                   "incmode3": "R3/R4 hook at this site (mutually exclusive)"},
        "target": "bindc" if bind_c else "stock",
        "ctx_va": BINDC_HOOK_VA,
        "ctx_base": INCHRDL_HOOK_CTX,
        "ctx_variant": _ctx_variant_fn(BINDC_HOOK_VA, BINDC_HOOK_VA,
                                       INCHRDL_HOOK_CTX),
    }
    _bc_w = len(BINDC_CAVE_BYTES)                    # 288
    _bc_pad = _bc_w - _ird_w                         # 114

    def _bcfit(_bs):
        return _bs + b"\x00" * (_bc_w - len(_bs))
    _bc_cur_win = _bcfit(INCHRDL_CAVE_BYTES_CUR[:_ird_w] + INCHRDL_CUR_BYTES)
    _bc_b2_win = _bcfit(INCHRDL_CAVE_BYTES_CUR[:_ird_w] + INCHRDL_BIND2_BYTES)
    _bc_sw_win = _bcfit(INCHRDL_CAVE_BYTES_CUR[:_ird_w]
                       + INCHRDL_APPSWAP_BYTES)
    patches["bindccave"] = {
        "desc": "code cave @0x%08X: compiled-C bind state machine (ch. 37)"
                % BINDC_CAVE_VA,
        "va": BINDC_CAVE_VA,
        "new": BINDC_CAVE_BYTES if bind_c else b"\x00" * _bc_w,
        "states": {"native": b"\x00" * _bc_w,
                   "bindc": BINDC_CAVE_BYTES,
                   "ledprobe": LEDPROBE_FIRE_BYTES
                               + b"\x00" * (_bc_w - 44),
                   "inchrdlcave": INCHRDL_CAVE_BYTES + b"\x00" * _bc_pad,
                   "inchrdlbind": INCHRDL_CAVE_BYTES_BIND + b"\x00" * _bc_pad,
                   "inchrdlcur": _bc_cur_win,
                   "inchrdlbind2": _bc_b2_win,
                   "inchrdlappswap": _bc_sw_win,
                    "legacy_presst": _bcfit(b"\x00" * _ird_w
                                            + PRESST_CAVE_BYTES)},
        "labels": {"native": "erased (all zero)",
                   "bindc": "compiled-C bind v4: DIAL-stamp discriminator, "
                             "kick the non-dialed live record + DIRECT "
                             "cmd-1 dial USP(1,6,addr) (ch. 37 SS37.16)",
                   "ledprobe": "LED-probe fire routine occupies this window "
                               "(mutually exclusive)",
                   "inchrdlcave": "R5 cave occupies this window (mutually "
                                  "exclusive)",
                   "inchrdlbind": "R6a cave occupies this window (mutually "
                                  "exclusive)",
                   "inchrdlcur": "R6b cave + CUR window head occupy this "
                                 "window (mutually exclusive)",
                   "inchrdlbind2": "R7 cave + CUR window head occupy this "
                                   "window (mutually exclusive)",
                   "inchrdlappswap": "R8 cave + CUR window head occupy this "
                                     "window (mutually exclusive)",
                   "legacy_presst": "R1-e presstcave occupies this window "
                                    "(mutually exclusive)"},
        "target": "bindc" if bind_c else "native",
        "ctx_va": BINDC_CAVE_VA,
        "ctx_base": b"\x00" * _bc_w,
        "ctx_variant": _ctx_variant_fn(BINDC_CAVE_VA, BINDC_CAVE_VA,
                                       b"\x00" * _bc_w),
    }
    for _bz_key, _bz_w in (
            ("legacy_gate", _ird_legacy(gate=True) + b"\x00" * _bc_pad),
            ("legacy_r1a", _ird_legacy(r1="a") + b"\x00" * _bc_pad),
            ("legacy_r1b", _ird_legacy(r1="b") + b"\x00" * _bc_pad),
            ("legacy_cmd5t", _ird_legacy(c5t=True) + b"\x00" * _bc_pad),
            ("legacy_gate_cmd5t",
             _ird_legacy(gate=True, c5t=True) + b"\x00" * _bc_pad),
            ("legacy_cmd5t_presst",
             _bcfit(_ird_legacy(c5t=True) + PRESST_CAVE_BYTES)),
            ("legacy_gate_cmd5t_presst",
             _bcfit(_ird_legacy(gate=True, c5t=True)
                    + PRESST_CAVE_BYTES)),
            ("legacy_cmd5t_presst_d1",
             _bcfit(_ird_legacy(c5t=True) + PRESST_CAVE_BYTES
                    + D1_THUNK_CAVE_BYTES)),
            ("legacy_gate_cmd5t_presst_d1",
             _bcfit(_ird_legacy(gate=True, c5t=True)
                    + PRESST_CAVE_BYTES + D1_THUNK_CAVE_BYTES)),
            ("d1thunk",
             b"\x00" * (D1_THUNK_CAVE_VA - BINDC_CAVE_VA)
             + D1_THUNK_CAVE_BYTES
             + b"\x00" * (_bc_w - (D1_THUNK_CAVE_VA - BINDC_CAVE_VA
                                   + len(D1_THUNK_CAVE_BYTES)))),
            ("incmode3",
             b"\x00" * (INCMODE3_CAVE_VA - BINDC_CAVE_VA)
             + INCMODE3_CAVE_BYTES
             + b"\x00" * (_bc_w - (INCMODE3_CAVE_VA - BINDC_CAVE_VA
                                   + len(INCMODE3_CAVE_BYTES)))),
            ("inchfp",
             b"\x00" * (INCHFP_CAVE_VA - BINDC_CAVE_VA)
             + INCHFP_CAVE_BYTES
             + b"\x00" * (_bc_w - (INCHFP_CAVE_VA - BINDC_CAVE_VA
                                   + len(INCHFP_CAVE_BYTES))))):
        patches["bindccave"]["states"][_bz_key] = _bz_w
        patches["bindccave"]["labels"][_bz_key] = (
            "legacy R1-e/F3 cave payloads in this window (mutually "
            "exclusive with --bind-c)")
    # v3 dial-stamp hook at the dial wrapper entry (ch. 37 SS37.10): goto32 ->
    # stamp tramp in the bindccave window; copies dialed BD_ADDR -> 0x1C000.
    patches["bindcdial"] = {
        "desc": "dial wrapper entry 0x01E600B4 -> DIAL stamp tramp (ch. 37)"
                if bind_c else
                "dial wrapper entry 0x01E600B4 (stock prologue)",
        "va": BINDC_DIAL_HOOK_VA,
        "new": BINDC_DIAL_HOOK if bind_c else BINDC_DIAL_STOCK,
        "states": {"stock": BINDC_DIAL_STOCK, "bindc": BINDC_DIAL_HOOK},
        "labels": {"stock": "stock: push {rets,r5,r4}; r1 = 0xB10",
                   "bindc": "goto32 DIAL stamp tramp (records dialed addr "
                            "at RAM 0x1C000, ch. 37 SS37.10)"},
        "target": "bindc" if bind_c else "stock",
        "ctx_va": BINDC_DIAL_HOOK_VA,
        "ctx_base": BINDC_DIAL_STOCK,
        "ctx_variant": _ctx_variant_fn(BINDC_DIAL_HOOK_VA,
                                       BINDC_DIAL_HOOK_VA, BINDC_DIAL_STOCK),
    }
    # ---- ch. 39 B3.4 --jabra-keep (findings/39 SS39.36/37, UNTESTED) -----
    patches["jkhook"] = {
        "desc": "classifier routing-byte store 0x01E7EC98 --jabra-keep "
                "JK-18 arm/success hook (jkc)" if jabra_keep else
                "classifier routing-byte store 0x01E7EC98 (stock)",
        "va": JK_HOOK_VA,
        "new": JK_HOOK if jabra_keep else JK_CLS_STORE,
        "states": {"stock": JK_CLS_STORE, "jabrakeep": JK_HOOK},
        "labels": {"stock": "stock: b[r5+212] = r1 (classifier store)",
                   "jabrakeep": "ch. 39 --jabra-keep JK-18 classifier "
                                "hook (jkc: store replica + arm + SPP-open)"},
        "target": "jabrakeep" if jabra_keep else "stock",
        "ctx_va": JK_HOOK_VA,
        "ctx_base": JK_CLS_STORE,
        "ctx_variant": _ctx_variant_fn(JK_HOOK_VA, JK_HOOK_VA,
                                       JK_CLS_STORE),
    }
    patches["jkcave"] = {
        "desc": "code cave 0x01EA7722 --jabra-keep JK-19 create-timer body"
                if jabra_keep else "code cave 0x01EA7722 (free)",
        "va": JK_CAVE_VA,
        "new": JK_CAVE_BYTES if jabra_keep else b"\x00" * len(JK_CAVE_BYTES),
        "states": {"native": b"\x00" * len(JK_CAVE_BYTES),
                   "jabrakeep": JK_CAVE_BYTES,
                   "jk15legacy": JK15_LEGACY_CAVE_BYTES.ljust(
                       len(JK_CAVE_BYTES), b"\x00"),
                   "jk16legacy": JK16_LEGACY_CAVE_BYTES.ljust(
                       len(JK_CAVE_BYTES), b"\x00"),
                   "jk17legacy": JK17_LEGACY_CAVE_BYTES.ljust(
                       len(JK_CAVE_BYTES), b"\x00"),
                   "jk18legacy": JK18_LEGACY_CAVE_BYTES.ljust(
                       len(JK_CAVE_BYTES), b"\x00"),
                   "bindc": BINDC_CAVE_BYTES[:len(JK_CAVE_BYTES)].ljust(
                       len(JK_CAVE_BYTES), b"\x00"),
                   "gateclose": GATE_CAVE2_IMG + b"\x00" * (
                       len(JK_CAVE_BYTES) - len(GATE_CAVE2_IMG))},
        "labels": {"native": "erased (all zero)",
                   "jabrakeep": "ch. 39 --jabra-keep JK-19 create-timer "
                                "cave (292 B body)",
                   "jk15legacy": "ch. 39 --jabra-keep JK-15 boot-dial-redirect "
                                "cave (superseded)",
                   "jk16legacy": "ch. 39 --jabra-keep JK-16 arm-mailbox cave "
                                "(superseded)",
                   "jk17legacy": "ch. 39 --jabra-keep JK-17 timer-wake cave "
                                "(superseded)",
                   "jk18legacy": "ch. 39 --jabra-keep JK-18 classifier-wake "
                                "cave (superseded)",
                   "bindc": "ch. 37 --bind-c cave occupies this window "
                            "(mutually exclusive)",
                   "gateclose": "ch. 27 gate-close stubs occupy this window "
                                "(mutually exclusive)"},
        "target": "jabrakeep" if jabra_keep else "native",
        "ctx_va": JK_CAVE_VA,
        "ctx_base": b"\x00" * len(JK_CAVE_BYTES),
        "ctx_variant": _ctx_variant_fn(JK_CAVE_VA, JK_CAVE_VA,
                                       b"\x00" * len(JK_CAVE_BYTES)),
    }
    patches["jktbh"] = {
        "desc": "connect-complete tbh hook 0x01E61270 (stock routing load; "
                "JK-16/JK-17 arm hook retired in JK-18)",
        "va": JK_TBH_HOOK_VA,
        "new": JK_TBH_HOOK_CTX,
        "states": {"stock": JK_TBH_HOOK_CTX, "jktbh": JK_TBH_HOOK,
                   "jktbh15": bytes.fromhex("82ea8632"),
                   "incmode3": INCHFP_HOOK, "bindc": BINDC_HOOK},
        "labels": {"stock": "stock: r0 = b[r6+212] (routing byte load)",
                   "jktbh": "ch. 39 --jabra-keep JK-16/JK-17 arm hook "
                                "(jkb, superseded)",
                   "jktbh15": "ch. 39 --jabra-keep JK-15 hook (superseded)",
                   "incmode3": "R3/R4 hook at this site (mutually exclusive)",
                   "bindc": "ch. 37 --bind-c hook at this site "
                            "(mutually exclusive)"},
        "target": "stock",
        "ctx_va": JK_TBH_HOOK_VA,
        "ctx_base": JK_TBH_HOOK_CTX,
        "ctx_variant": _ctx_variant_fn(JK_TBH_HOOK_VA, JK_TBH_HOOK_VA,
                                       JK_TBH_HOOK_CTX),
    }
    # ---- ch. 39 JK-11 --jabra-keep bail stub (findings/39 SS39.39) --------
    patches["jkbail"] = {
        "desc": "is_1t2 dial bail 0x01E17A2A (stock; JK-11 bypass retired "
                "in JK-16)",
        "va": JK_BAIL_VA,
        "new": JK_BAIL_STOCK,
        "states": {"stock": JK_BAIL_STOCK, "jkbail": JK_BAIL_HOOK,
                   "inchfpbail": b"\x00" * 4},
        "labels": {"stock": "stock: if (is_1t2_connection) goto drop",
                   "jkbail": "ch. 39 --jabra-keep JK-11 conditional bail stub "
                                 "(retired in JK-16)",
                   "inchfpbail": "R4/ch.37 v4 global bail NOP "
                                 "(mutually exclusive)"},
        "target": "stock",
        "ctx_va": JK_BAIL_VA,
        "ctx_base": JK_BAIL_STOCK,
        "ctx_variant": _ctx_variant_fn(JK_BAIL_VA, JK_BAIL_VA, JK_BAIL_STOCK),
    }
    patches["jkstub"] = {
        "desc": "code cave 0x01EA959C (free; JK-11 stub retired in JK-16)",
        "va": JK_STUB_VA,
        "new": b"\x00" * len(JK_STUB_BYTES),
        "states": {"stock": b"\x00" * len(JK_STUB_BYTES),
                   "jkstub": JK_STUB_BYTES},
        "labels": {"stock": "stock: erased-all-zero verified window",
                   "jkstub": "ch. 39 --jabra-keep JK-11 stub (28 B) "
                              "(retired in JK-16)"},
        "target": "stock",
        "ctx_va": JK_STUB_VA,
        "ctx_base": b"\x00" * len(JK_STUB_BYTES),
        "ctx_variant": _ctx_variant_fn(JK_STUB_VA, JK_STUB_VA,
                                       b"\x00" * len(JK_STUB_BYTES)),
    }
    # ---- ch. 39 JK-15 boot-dial redirect (findings/39 SS39.48) ------------
    patches["jkredir"] = {
        "desc": "stock reconnect dial 0x01E19EEC (r2 = r14 + 0x9; JK-15 "
                "redirect retired in JK-16)",
        "va": JK_REDIR_VA,
        "new": JK_REDIR_STOCK,
        "states": {"stock": JK_REDIR_STOCK, "jkredir": JK_REDIR_HOOK},
        "labels": {"stock": "stock: r2 = r14 + 0x9 (reconnect record)",
                   "jkredir": "ch. 39 --jabra-keep JK-15 boot-dial redirect "
                              "(superseded)"},
        "target": "stock",
        "ctx_va": JK_REDIR_VA,
        "ctx_base": JK_REDIR_STOCK,
        "ctx_variant": _ctx_variant_fn(JK_REDIR_VA, JK_REDIR_VA,
                                       JK_REDIR_STOCK),
    }
    # Recognition only (static): teach the families sharing the cave run
    # about the bindc blob (all mutually exclusive via CLI).
    patches["inchrdlcave"]["states"]["bindc"] = BINDC_CAVE_BYTES[:_ird_w]
    patches["inchrdlcave"]["labels"]["bindc"] = (
        "ch. 37 --bind-c cave occupies this window (mutually exclusive)")
    patches["inchrdlcurcave"]["states"]["bindc"] = (
        BINDC_CAVE_BYTES[_ird_w:_ird_w + _ic_w])
    patches["inchrdlcurcave"]["labels"]["bindc"] = (
        "ch. 37 --bind-c cave tail occupies this window (mutually exclusive)")
    patches["r1cave"]["states"]["bindc"] = BINDC_CAVE_BYTES[54:104]
    patches["r1cave"]["labels"]["bindc"] = (
        "ch. 37 --bind-c cave occupies this window (mutually exclusive)")
    patches["r1bcave"]["states"]["bindc"] = BINDC_CAVE_BYTES[54:132]
    patches["r1bcave"]["labels"]["bindc"] = (
        "ch. 37 --bind-c cave occupies this window (mutually exclusive)")
    patches["cmd5tcave"]["states"]["bindc"] = BINDC_CAVE_BYTES[134:174]
    patches["cmd5tcave"]["labels"]["bindc"] = (
        "ch. 37 --bind-c cave occupies this window (mutually exclusive)")
    patches["presstcave"]["states"]["bindc"] = (
        BINDC_CAVE_BYTES[174:174 + len(PRESST_CAVE_BYTES)])
    patches["presstcave"]["labels"]["bindc"] = (
        "ch. 37 --bind-c cave occupies this window (mutually exclusive)")
    # Recognition only (static): teach the same families the --jabra-keep
    # cave bytes (all mutually exclusive via CLI).
    _jk_win = JK_CAVE_BYTES + b"\x00" * 295
    for _jk_site, _jk_slice in (
            ("inchrdlcave", _jk_win[:_ird_w]),
            ("inchrdlcurcave", _jk_win[_ird_w:_ird_w + _ic_w]),
            ("r1cave", _jk_win[54:104]),
            ("r1bcave", _jk_win[54:132]),
            ("cmd5tcave", _jk_win[134:174]),
            ("presstcave", _jk_win[174:174 + len(PRESST_CAVE_BYTES)])):
        patches[_jk_site]["states"]["jabrakeep"] = _jk_slice
        patches[_jk_site]["labels"]["jabrakeep"] = (
            "ch. 39 --jabra-keep cave occupies this window "
            "(mutually exclusive)")
    patches["bindccave"]["states"]["jabrakeep"] = \
        JK_CAVE_BYTES + b"\x00" * (_bc_w - len(JK_CAVE_BYTES))
    patches["bindccave"]["labels"]["jabrakeep"] = (
        "ch. 39 --jabra-keep cave occupies this window (mutually exclusive)")
    patches["bindchook"]["states"]["jabrakeep"] = JK_TBH_HOOK
    patches["bindchook"]["labels"]["jabrakeep"] = (
        "ch. 39 --jabra-keep JK-10 arm hook at this site "
        "(mutually exclusive)")
    patches["inchrdl"]["states"]["jabrakeep"] = JK_TBH_HOOK
    patches["inchrdl"]["labels"]["jabrakeep"] = (
        "ch. 39 --jabra-keep JK-10 arm hook at this site "
        "(mutually exclusive)")
    patches["inchfpbail"]["states"]["jkbail"] = JK_BAIL_HOOK
    patches["inchfpbail"]["labels"]["jkbail"] = (
        "ch. 39 --jabra-keep JK-11 conditional bail stub at this site "
        "(mutually exclusive)")
    # Recognition only (static): the --jabra-keep 286 B window is a prefix of
    # the R5 cave run window (same VA 0x01EA7722). Recognise every payload the
    # inchrdlcave site knows (R5 / R6a / R6b-R8 variants / LED-probe / legacy
    # R1-e-F3 / bindc) sliced to 294 B, so images carrying those blobs still
    # pass find_app_start() and --show stays clean (findings/39 SS39.19).
    for _jk_mk, _jk_mv in list(patches["inchrdlcave"]["states"].items()):
        if _jk_mk not in patches["jkcave"]["states"]:
            patches["jkcave"]["states"][_jk_mk] = \
                _jk_mv[:len(JK_CAVE_BYTES)]
            patches["jkcave"]["labels"][_jk_mk] = (
                "ch. 27/30/37 cave payload occupies this window "
                "(mutually exclusive)")
    ck = "disabled" if no_cleanup_kick else "stock"
    patches["cleanupkickvar"] = {
        "desc": "app cleanup kick, variable-reason event (0x01E19AD0) -> %s" % ck,
        "va": CLEANUPKICK_VAR_VA,
        "new": CLEANUPKICK_VAR_STATES[ck],
        "states": CLEANUPKICK_VAR_STATES,
        "labels": CLEANUPKICK_LABELS,
        "target": ck,
        "ctx_va": CLEANUPKICK_VAR_VA,
        "ctx_base": CLEANUPKICK_VAR_CTX,
        "ctx_variant": _ctx_variant_fn(CLEANUPKICK_VAR_VA, CLEANUPKICK_VAR_VA,
                                       CLEANUPKICK_VAR_CTX),
    }
    patches["cleanupkickorphan"] = {
        "desc": "app cleanup kick, orphan-ACL cleanup (0x01E19B14) -> %s" % ck,
        "va": CLEANUPKICK_ORPHAN_VA,
        "new": CLEANUPKICK_ORPHAN_STATES[ck],
        "states": CLEANUPKICK_ORPHAN_STATES,
        "labels": CLEANUPKICK_LABELS,
        "target": ck,
        "ctx_va": CLEANUPKICK_ORPHAN_VA,
        "ctx_base": CLEANUPKICK_ORPHAN_CTX,
        "ctx_variant": _ctx_variant_fn(CLEANUPKICK_ORPHAN_VA,
                                       CLEANUPKICK_ORPHAN_VA,
                                       CLEANUPKICK_ORPHAN_CTX),
    }
    patches["cleanupkickprof"] = {
        "desc": "app cleanup kick, profile-record cleanup (0x01E20AB2) -> %s" % ck,
        "va": CLEANUPKICK_PROF_VA,
        "new": CLEANUPKICK_PROF_STATES[ck],
        "states": CLEANUPKICK_PROF_STATES,
        "labels": CLEANUPKICK_LABELS,
        "target": ck,
        "ctx_va": CLEANUPKICK_PROF_VA,
        "ctx_base": CLEANUPKICK_PROF_CTX,
        "ctx_variant": _ctx_variant_fn(CLEANUPKICK_PROF_VA,
                                       CLEANUPKICK_PROF_VA,
                                       CLEANUPKICK_PROF_CTX),
    }
    lt = "disabled" if no_l2cap_teardown else "stock"
    patches["l2capteardownui"] = {
        "desc": "app L2CAP teardown, connect-UI 0x4a post (0x01E61E22) -> %s" % lt,
        "va": L2CAPTEARDOWN_UI_VA,
        "new": L2CAPTEARDOWN_UI_STATES[lt],
        "states": L2CAPTEARDOWN_UI_STATES,
        "labels": L2CAPTEARDOWN_LABELS,
        "target": lt,
        "ctx_va": L2CAPTEARDOWN_UI_VA,
        "ctx_base": L2CAPTEARDOWN_UI_CTX,
        "ctx_variant": _ctx_variant_fn(L2CAPTEARDOWN_UI_VA,
                                       L2CAPTEARDOWN_UI_VA,
                                       L2CAPTEARDOWN_UI_CTX),
    }
    patches["l2capteardownmode"] = {
        "desc": "app L2CAP teardown, mode-setter 0x4a post (0x01E60188) -> %s" % lt,
        "va": L2CAPTEARDOWN_MODE_VA,
        "new": L2CAPTEARDOWN_MODE_STATES[lt],
        "states": L2CAPTEARDOWN_MODE_STATES,
        "labels": L2CAPTEARDOWN_LABELS,
        "target": lt,
        "ctx_va": L2CAPTEARDOWN_MODE_VA,
        "ctx_base": L2CAPTEARDOWN_MODE_CTX,
        "ctx_variant": _ctx_variant_fn(L2CAPTEARDOWN_MODE_VA,
                                       L2CAPTEARDOWN_MODE_VA,
                                       L2CAPTEARDOWN_MODE_CTX),
    }
    patches["l2capteardownapp"] = {
        "desc": "app L2CAP teardown, AT/SPP-dispatcher 0x4a post (0x01E4F804) -> %s" % lt,
        "va": L2CAPTEARDOWN_APP_VA,
        "new": L2CAPTEARDOWN_APP_STATES[lt],
        "states": L2CAPTEARDOWN_APP_STATES,
        "labels": L2CAPTEARDOWN_LABELS,
        "target": lt,
        "ctx_va": L2CAPTEARDOWN_APP_VA,
        "ctx_base": L2CAPTEARDOWN_APP_CTX,
        "ctx_variant": _ctx_variant_fn(L2CAPTEARDOWN_APP_VA,
                                       L2CAPTEARDOWN_APP_VA,
                                       L2CAPTEARDOWN_APP_CTX),
    }
    sc = "disabled" if no_spp_close else "stock"
    patches["sppclose"] = {
        "desc": "app spp_channel_disconnect() entry (0x01E173EE) -> %s" % sc,
        "va": SPPCLOSE_VA,
        "new": SPPCLOSE_STATES[sc],
        "states": SPPCLOSE_STATES,
        "labels": SPPCLOSE_LABELS,
        "target": sc,
        "ctx_va": SPPCLOSE_VA,
        "ctx_base": SPPCLOSE_CTX,
        "ctx_variant": _ctx_variant_fn(SPPCLOSE_VA,
                                       SPPCLOSE_VA,
                                       SPPCLOSE_CTX),
    }
    ld = "disabled" if no_l2cap_disconnect else "stock"
    patches["l2capdiscbranch"] = {
        "desc": "app 0x4a dispatch branch (0x01E17974) -> %s" % ld,
        "va": L2CAPDISC_BRANCH_VA,
        "new": L2CAPDISC_BRANCH_STATES[ld],
        "states": L2CAPDISC_BRANCH_STATES,
        "labels": L2CAPDISC_LABELS,
        "target": ld,
        "ctx_va": L2CAPDISC_BRANCH_VA,
        "ctx_base": L2CAPDISC_BRANCH_CTX,
        "ctx_variant": _ctx_variant_fn(L2CAPDISC_BRANCH_VA,
                                       L2CAPDISC_BRANCH_VA,
                                       L2CAPDISC_BRANCH_CTX),
    }
    patches["l2capdiscentry"] = {
        "desc": "app l2cap_disconnect() entry (0x01E173D0) -> %s" % ld,
        "va": L2CAPDISC_ENTRY_VA,
        "new": L2CAPDISC_ENTRY_STATES[ld],
        "states": L2CAPDISC_ENTRY_STATES,
        "labels": L2CAPDISC_LABELS,
        "target": ld,
        "ctx_va": L2CAPDISC_ENTRY_VA,
        "ctx_base": L2CAPDISC_ENTRY_CTX,
        "ctx_variant": _ctx_variant_fn(L2CAPDISC_ENTRY_VA,
                                       L2CAPDISC_ENTRY_VA,
                                       L2CAPDISC_ENTRY_CTX),
    }
    gc = "gated" if gate_close else "stock"
    patches["gatespptramp"] = {
        "desc": "spp_channel_disconnect() entry gate trampoline (0x01E173EC) -> %s" % gc,
        "va": GATE_SPP_TRAMP_VA,
        "new": GATE_SPP_TRAMP if gate_close else bytes.fromhex("1004c0ff"),
        "states": {"stock": bytes.fromhex("1004c0ff"),
                   "gated": GATE_SPP_TRAMP,
                   "e10": bytes.fromhex("10044020")},
        "labels": {"stock": "entry runs stock",
                   "gated": "goto cave stub (close skipped while page-pending)",
                   "e10": "--no-spp-close no-op present (mutually exclusive)"},
        "target": gc,
        "ctx_va": GATE_SPP_TRAMP_VA,
        "ctx_base": GATE_SPP_CTX,
        "ctx_variant": _ctx_variant_fn(GATE_SPP_TRAMP_VA,
                                       GATE_SPP_TRAMP_VA,
                                       GATE_SPP_CTX),
    }
    patches["gatel2captramp"] = {
        "desc": "l2cap_disconnect() entry gate trampoline (0x01E173D0) -> %s" % gc,
        "va": GATE_L2CAP_TRAMP_VA,
        "new": GATE_L2CAP_TRAMP if gate_close else bytes.fromhex("1004bfea"),
        "states": {"stock": bytes.fromhex("1004bfea"),
                   "gated": GATE_L2CAP_TRAMP,
                   "e11": bytes.fromhex("00238000")},
        "labels": {"stock": "entry runs stock",
                   "gated": "goto cave stub (close skipped while page-pending)",
                   "e11": "--no-l2cap-disconnect no-op present (mutually exclusive)"},
        "target": gc,
        "ctx_va": GATE_L2CAP_TRAMP_VA,
        "ctx_base": GATE_L2CAP_CTX,
        "ctx_variant": _ctx_variant_fn(GATE_L2CAP_TRAMP_VA,
                                       GATE_L2CAP_TRAMP_VA,
                                       GATE_L2CAP_CTX),
    }
    patches["gatecave"] = {
        "desc": "code cave @0x%08X: close-gate stubs (spp + l2cap)" % GATE_CAVE2_VA,
        "va": GATE_CAVE2_VA,
        "new": (GATE_CAVE2_IMG if gate_close
                else LEDPROBE_FIRE_BYTES
                     + b"\x00" * (GATE_CAVE2_LEN - 44) if led_probe
                else b"\x00" * GATE_CAVE2_LEN),
        "states": {"native": b"\x00" * GATE_CAVE2_LEN, "gated": GATE_CAVE2_IMG,
                   "ledprobe": LEDPROBE_FIRE_BYTES
                               + b"\x00" * (GATE_CAVE2_LEN - 44),
                   "bindc": BINDC_CAVE_BYTES[:GATE_CAVE2_LEN]},
        "labels": {"native": "erased (all zero)",
                   "gated": "gate stubs (flag test + replay + resume)",
                   "ledprobe": "LED-probe fire routine occupies this window "
                               "(mutually exclusive)",
                   "bindc": "ch. 37 --bind-c cave head occupies this window "
                            "(mutually exclusive)"},
        "target": "gated" if gate_close else "native",
        "ctx_va": GATE_CAVE2_VA,
        "ctx_base": b"\x00" * GATE_CAVE2_LEN,
        "ctx_variant": _ctx_variant_fn(GATE_CAVE2_VA, GATE_CAVE2_VA,
                                       b"\x00" * GATE_CAVE2_LEN),
    }
    # Recognition only: the R5 --incoming-redial cave (mutually exclusive
    # with every legacy occupant) spans these windows; teach each site so
    # --show stays clean on R5 images.
    for _lz_name, _lz_va, _lz_len in (
            ("gatecave", GATE_CAVE2_VA, GATE_CAVE2_LEN),
            ("r1cave", R1_CAVE_VA, len(R1_CAVE_BYTES)),
            ("r1bcave", R1B_CAVE_VA, len(R1B_CAVE_BYTES)),
            ("cmd5tcave", CMD5T_CAVE_VA, len(CMD5T_CAVE_BYTES))):
        _lz_s = _lz_va - INCHRDL_CAVE_VA
        patches[_lz_name]["states"]["inchrdlcave"] = \
            INCHRDL_CAVE_BYTES[_lz_s:_lz_s + _lz_len]
        patches[_lz_name]["labels"]["inchrdlcave"] = (
            "R5 --incoming-redial cave occupies this window "
            "(mutually exclusive)")
        # R6a --redial-bind: same cave, one branch byte differs at +73.
        patches[_lz_name]["states"]["inchrdlbind"] = \
            INCHRDL_CAVE_BYTES_BIND[_lz_s:_lz_s + _lz_len]
        patches[_lz_name]["labels"]["inchrdlbind"] = (
            "R6a --incoming-redial --redial-bind cave occupies this window "
            "(mutually exclusive)")
        # R6b --redial-current: same cave, guard branch retargeted at +72.
        patches[_lz_name]["states"]["inchrdlcur"] = \
            INCHRDL_CAVE_BYTES_CUR[_lz_s:_lz_s + _lz_len]
        patches[_lz_name]["labels"]["inchrdlcur"] = (
            "R6b --incoming-redial --redial-current cave occupies this "
            "window (mutually exclusive)")
    # R6b CUR window (0x01EA77D0..82A): teach the legacy sites it overlaps
    # (all mutually exclusive with --redial-current: --cmd5-target's
    # presstcave/d1thunk, --incoming-mode3's and --incoming-hfp's caves).
    # Windows wider than the CUR overlap are zero-padded (their tails live
    # in never-inspected erased cave).
    for _cu_name, _cu_off, _cu_w in (
            ("presstcave", _ic_off_p, len(PRESST_CAVE_BYTES)),
            ("d1thunk", _ic_off_d, len(D1_THUNK_CAVE_BYTES)),
            ("incmode3cave", _ic_off_m, len(INCMODE3_CAVE_BYTES)),
            ("inchfpcave", _ic_off_m, len(INCHFP_CAVE_BYTES))):
        _cu_s = INCHRDL_CUR_BYTES[_cu_off:_cu_off + _cu_w]
        if len(_cu_s) < _cu_w:
            _cu_s += b"\x00" * (_cu_w - len(_cu_s))
        patches[_cu_name]["states"]["inchrdlcur"] = _cu_s
        patches[_cu_name]["labels"]["inchrdlcur"] = (
            "R6b --redial-current CUR cave occupies this window "
            "(mutually exclusive)")
        # R7 --redial-bind2 shares the window; payload differs from +74 on.
        _cb_s = INCHRDL_BIND2_BYTES[_cu_off:_cu_off + _cu_w]
        if len(_cb_s) < _cu_w:
            _cb_s += b"\x00" * (_cu_w - len(_cb_s))
        patches[_cu_name]["states"]["inchrdlbind2"] = _cb_s
        patches[_cu_name]["labels"]["inchrdlbind2"] = (
            "R7 --redial-bind2 bind cave occupies this window "
            "(mutually exclusive)")
        # R8 --redial-appswap shares the window too (106 B).
        _ca_s = INCHRDL_APPSWAP_BYTES[_cu_off:_cu_off + _cu_w]
        if len(_ca_s) < _cu_w:
            _ca_s += b"\x00" * (_cu_w - len(_ca_s))
        patches[_cu_name]["states"]["inchrdlappswap"] = _ca_s
        patches[_cu_name]["labels"]["inchrdlappswap"] = (
            "R8 --redial-appswap cave occupies this window "
            "(mutually exclusive)")
    for name, (va, ctx_va, ctx_hex, native, spp, what) in KEYCODE_PATCHES.items():
        states = {"native": bytes([0x48, native]), "spp": bytes([0x48, spp])}
        ctx_base = bytes.fromhex(ctx_hex.replace(" ", ""))
        patches[name] = {
            "desc": "%s pushes key 0x%02X (same as +SPP=%s) instead of 0x%02X"
            % (what, spp, "P" if spp == 0x2A else "R", native),
            "va": va,
            "new": states["spp"],
            "states": states,
            "labels": {
                "native": "r0 = 0x%02X (native %s)" % (native, what),
                "spp": "r0 = 0x%02X (+SPP=%s)" % (spp, "P" if spp == 0x2A else "R"),
            },
            "target": "spp",
            "ctx_va": ctx_va,
            "ctx_base": ctx_base,
            "ctx_variant": _ctx_variant_fn(va, ctx_va, ctx_base),
        }
    # PF S Press executor bodies + release dispatch (direct-rewrite model).
    # Installed for every build so --show and app-offset detection recognise
    # any combination; only the ones named by pf_combo_patches() are applied.
    b7_states = {a: _pf_body7(a) for a in ACTIONS}
    patches["pfbody7"] = {
        "desc": 'PF menu option "PTT2" (stored value 7) press body -> %s'
                % ptt2_action,
        "va": PF_BODY7_VA,
        "new": _pf_body7(ptt2_action),
        "states": b7_states,
        "labels": {a: 'value 7 press body runs "%s"' % a for a in ACTIONS},
        "target": ptt2_action,
        "ctx_va": PF_BODY7_VA,
        "ctx_base": PF_BODY7_NATIVE,
        "ctx_variant": _ctx_variant_fn(PF_BODY7_VA, PF_BODY7_VA, PF_BODY7_NATIVE),
    }
    b8_states = {a: _pf_body8(a) for a in ACTIONS}
    patches["pfbody8"] = {
        "desc": 'PF menu option "OD PTT" (stored value 8) press body -> %s'
                % odptt_action,
        "va": PF_BODY8_VA,
        "new": _pf_body8(odptt_action),
        "states": b8_states,
        "labels": {a: 'value 8 press body runs "%s"' % a for a in ACTIONS},
        "target": odptt_action,
        "ctx_va": PF_BODY8_VA,
        "ctx_base": PF_BODY8_NATIVE,
        "ctx_variant": _ctx_variant_fn(PF_BODY8_VA, PF_BODY8_VA, PF_BODY8_NATIVE),
    }
    rel_states, rel_labels = {}, {}
    for c in PF_COMBO_PATCHES:
        rel_states[c] = _pf_release(*c)
        rel_labels[c] = "release dispatch for --PTT2=%s --OD-PTT=%s%s" % (
            c[0], c[1], "  (stock)" if c == ("PTT2", "OD-PTT") else "")
    for key, img in _PF_REL_LEGACY.items():
        rel_states[key] = img
        rel_labels[key] = "%s  [obsolete pre-1.0 model]" % key
    patches["pfrelease"] = {
        "desc": "PF release dispatch -> --PTT2=%s --OD-PTT=%s"
                % (ptt2_action, odptt_action),
        "va": PF_REL_VA,
        "new": _pf_release(ptt2_action, odptt_action),
        "states": rel_states,
        "labels": rel_labels,
        "target": (ptt2_action, odptt_action),
        "ctx_va": PF_REL_VA,
        "ctx_base": PF_REL_NATIVE,
        "ctx_variant": _ctx_variant_fn(PF_REL_VA, PF_REL_VA, PF_REL_NATIVE),
    }
    # The tbb table entries of values 7/8. Never written by this model; a
    # swapped table means the image came from the obsolete swap model, which
    # check_pf_table() refuses to re-patch (the bodies would be mislabelled).
    patches["pftable"] = {
        "desc": "PF press tbb table entries for values 7/8 (must stay native)",
        "va": PF_TBB_78_VA,
        "new": PF_TBB_78_NATIVE,
        "states": {"native": PF_TBB_78_NATIVE, "swapped": PF_TBB_78_SWAPPED},
        "labels": {
            "native": "native (value 7 -> body A, value 8 -> body B)",
            "swapped": "swapped by the obsolete model (re-flash a stock image first)",
        },
        "target": "native",
        "ctx_va": 0x01E75DDA,
        "ctx_base": bytes.fromhex("0001 0415 4c19 2125 2e33".replace(" ", "")),
        "ctx_variant": _ctx_variant_fn(PF_TBB_78_VA, 0x01E75DDA,
                                       bytes.fromhex("0001 0415 4c19 2125 2e33".replace(" ", ""))),
    }
    # BT-PTT2 support code: key-0x2A TX-start trampoline + code cave.
    # Installed for every build so --show and app-offset detection recognise
    # them; only applied when pf_combo_patches() names them, i.e. when one of
    # the two options runs BT-PTT2.
    h2a_new = encode_goto32(H2A_TRAMP_VA, CAVE_VA) + b"\x00" * (H2A_TRAMP_LEN - 4)
    patches["pfhandler"] = {
        "desc": "key-0x2A TX-start tail -> BT-PTT2 cave handler",
        "va": H2A_TRAMP_VA,
        "new": h2a_new,
        "states": {"native": H2A_TRAMP_NATIVE, "bt2": h2a_new},
        "labels": {
            "native": "stock current-VFO TX-start tail",
            "bt2": "tail jumps to the cave handler (force-VFO-B aware)",
        },
        "target": "bt2",
        "ctx_va": H2A_TRAMP_VA,
        "ctx_base": H2A_TRAMP_NATIVE,
        "ctx_variant": _ctx_variant_fn(H2A_TRAMP_VA, H2A_TRAMP_VA, H2A_TRAMP_NATIVE),
    }
    cave_new = _cave_images()
    cave_new_lp = _cave_images(led_probe=True)
    cave_new_sh = _cave_images(serial_hello=True)
    patches["tbhlog"] = {
        "desc": "connect-complete routing-byte load 0x%08X: ch. 47 "
                "--btlog ring-logger hook" % TBHLOG_VA,
        "va": TBHLOG_VA,
        "new": TBHLOG_NEW if btlog else TBHLOG_STOCK,
        "states": {"stock": TBHLOG_STOCK, "btlog": TBHLOG_NEW},
        "labels": {
            "stock": "stock: r0 = b[r6+0xD4] (routing byte)",
            "btlog": "ch. 47 --btlog call -> ltbh stub @0x01EA76DE",
        },
        "target": "btlog" if btlog else "stock",
        "ctx_va": TBHLOG_VA,
        "ctx_base": TBHLOG_STOCK,
        "ctx_variant": _ctx_variant_fn(TBHLOG_VA, TBHLOG_VA, TBHLOG_STOCK),
    }
    # Recognition only (static): the 0x01E61270 tbh site is SHARED by the
    # R3-R8/bind-c/JK hook options (same VA, mutually exclusive). Mirror
    # every sibling hook variant into tbhlog AND teach every sibling the
    # btlog payload - same lesson as SS39.19/SS39.23/SS39.52: sites sharing
    # the tbh site must mirror sibling states or --show/idempotency break.
    for _tbn, _tbq in patches.items():
        if _tbn == "tbhlog" or _tbq.get("kind") == "multi":
            continue
        if _tbq.get("ctx_va") != TBHLOG_VA:
            continue
        for _st, _sb in _tbq["states"].items():
            if _st == "stock":
                continue
            patches["tbhlog"]["states"].setdefault(
                _st, _sb[:len(TBHLOG_STOCK)])
            patches["tbhlog"]["labels"].setdefault(
                _st, "recognition only: %s hook variant at this site "
                     "(mutually exclusive)" % _tbn)
    for _tbn, _tbq in patches.items():
        if _tbn == "tbhlog" or _tbq.get("kind") == "multi":
            continue
        if _tbq.get("ctx_va") != TBHLOG_VA:
            continue
        _tbq["states"].setdefault("btlog", TBHLOG_NEW)
        _tbq["labels"].setdefault(
            "btlog", "ch. 47 --btlog hook at this site (mutually exclusive)")
    patches["pfcave"] = {
        "desc": "code cave @0x%08X: BT-PTT2 TX handler + press/release helpers"
                % CAVE_VA,
        "va": CAVE_VA,
        "new": (LOGGER_CAVE_BYTES + b"\x00" * (CAVE_LEN
                - len(LOGGER_CAVE_BYTES)) if btlog else
                (cave_new_lp if led_probe else cave_new)),
        "states": {"native": b"\x00" * CAVE_LEN, "bt2": cave_new,
                   "bt2lp": cave_new_lp, "bt2sh": cave_new_sh,
                   "btlog": LOGGER_CAVE_BYTES
                            + b"\x00" * (CAVE_LEN - len(LOGGER_CAVE_BYTES))},
        "labels": {
            "native": "erased (all zero)",
            "bt2": "BT-PTT2 helper code",
            "bt2lp": "BT-PTT2 helper code + LED-probe tail redirect",
            "bt2sh": "BT-PTT2 helper code + serial-hello v1 tail redirect "
                     "(legacy: ch. 43 v2 uses the default handler)",
            "btlog": "ch. 47 --btlog ring-logger stubs (ltbh + lapp, "
                     "58 B; findings/47)",
        },
        "target": ("btlog" if btlog else ("bt2lp" if led_probe else "bt2")),
        "ctx_va": CAVE_VA,
        "ctx_base": b"\x00" * CAVE_LEN,
        "ctx_variant": _ctx_variant_fn(CAVE_VA, CAVE_VA, b"\x00" * CAVE_LEN),
    }
    patches["ledprobefire"] = {
        "desc": "code cave @0x%08X: LED-probe both-LEDs frame fire (ch. 36)"
                % LEDPROBE_CAVE_VA,
        "va": LEDPROBE_CAVE_VA,
        "new": LEDPROBE_FIRE_BYTES if led_probe else b"\x00" * 44,
        "states": {"native": b"\x00" * 44, "ledprobe": LEDPROBE_FIRE_BYTES,
                   # recognition only: other cave options occupy this base
                   "gated": GATE_CAVE2_IMG[:44],
                   "inchrdl": INCHRDL_CAVE_BYTES[:44],
                   "inchrdlbind": INCHRDL_CAVE_BYTES_BIND[:44],
                   "inchrdlcur": INCHRDL_CAVE_BYTES_CUR[:44],
                   "inchrdlappswap": INCHRDL_APPSWAP_BYTES[:44],
                   "bindc": BINDC_CAVE_BYTES[:44]},
        "labels": {"native": "erased (all zero)",
                   "ledprobe": "LED fire: paint b[0xB301..0xB307]=0xFF, call "
                               "vendor renderer 0x01EB70CE -> resume 0x01E794E8",
                   "gated": "close-gate stubs occupy this window "
                            "(mutually exclusive)",
                   "inchrdl": "R5 redial cave head occupies this window "
                              "(mutually exclusive)",
                   "inchrdlbind": "R6a redial-bind cave head occupies this "
                                  "window (mutually exclusive)",
                   "inchrdlcur": "R6b redial-current cave head occupies "
                                 "this window (mutually exclusive)",
                   "inchrdlappswap": "R8 appswap cave head occupies this "
                                     "window (mutually exclusive)",
                   "bindc": "ch. 37 --bind-c cave head occupies this "
                            "window (mutually exclusive)"},
        "target": "ledprobe" if led_probe else "native",
        "ctx_va": LEDPROBE_CAVE_VA,
        "ctx_base": b"\x00" * 44,
        "ctx_variant": _ctx_variant_fn(LEDPROBE_CAVE_VA, LEDPROBE_CAVE_VA,
                                       b"\x00" * 44),
    }
    _sh_w = len(SERIAL2_CAVE_BYTES)
    patches["serialcave"] = {
        "desc": "code cave @0x%08X: USB CDC 'Hello' strings on PTT/BT-PTT/"
                "BT-PTT2 press (ch. 43 v2)" % SERIAL2_CAVE_VA,
        "va": SERIAL2_CAVE_VA,
        "new": ((NORDUMP_V112_STUB_CAVE_BYTES if nor_dump else SERIAL2_CAVE_BYTES)
                if serial_hello else b"\x00" * _sh_w),
        "states": {"native": b"\x00" * _sh_w, "serialhello": SERIAL2_CAVE_BYTES,
                   "serialhello_nordump": NORDUMP_SERIAL2_CAVE_BYTES,
                   "serialhello_nordump_v11": NORDUMP_V11_STUB_CAVE_BYTES,
                   "serialhello_nordump_v112": NORDUMP_V112_STUB_CAVE_BYTES,
                   "serialhello_v1": SERIAL_CAVE_BYTES.ljust(_sh_w, b"\x00"),
                   # recognition only: other cave options occupy this base
                   "ledprobe": LEDPROBE_FIRE_BYTES + b"\x00" * (_sh_w - 44),
                   "gated": GATE_CAVE2_IMG + b"\x00" * (_sh_w - 54),
                   "inchrdl": INCHRDL_CAVE_BYTES[:_sh_w],
                   "inchrdlbind": INCHRDL_CAVE_BYTES_BIND[:_sh_w],
                   "inchrdlcur": INCHRDL_CAVE_BYTES_CUR[:_sh_w],
                   "bindc": BINDC_CAVE_BYTES[:_sh_w],
                   "jabrakeep": JK_CAVE_BYTES[:_sh_w],
                   "jk5legacy": JK5_LEGACY_CAVE_BYTES[:_sh_w],
                   "jk6legacy": JK6_LEGACY_CAVE_BYTES[:_sh_w],
                   "jk7legacy": JK7_LEGACY_CAVE_BYTES[:_sh_w],
                   "jk8legacy": JK8_LEGACY_CAVE_BYTES[:_sh_w],
                   "jk9legacy": JK9_LEGACY_CAVE_BYTES[:_sh_w],
                   "jk15legacy": JK15_LEGACY_CAVE_BYTES[:_sh_w],
                   "jk16legacy": JK16_LEGACY_CAVE_BYTES[:_sh_w],
                   "jk17legacy": JK17_LEGACY_CAVE_BYTES[:_sh_w],
                   "jk18legacy": JK18_LEGACY_CAVE_BYTES[:_sh_w],
                   "r1": b"\x00" * 54 + R1_CAVE_BYTES[:_sh_w - 54],
                   "r1b": b"\x00" * 54 + R1B_CAVE_BYTES[:_sh_w - 54]},
        "labels": {"native": "erased (all zero)",
                   "serialhello_nordump": "serial Hello cave v2 with "
                                          "--nor-dump chain: serial_ptt tail "
                                          "goto32 0x01EA779E (nordump cave); "
                                          "all other paths identical",
                   "serialhello_nordump_v11": "v11 task-emitter stub: "
                                          "entry_a passthrough (serialhook "
                                          "0x01E794A2) + entry_b arm/TAIL_B "
                                          "replay (tailvfo 0x01E75E50 -> "
                                          "+0x0C); serial2 variant strings "
                                          "dropped (dump = main-PTT only)",
                   "serialhello_nordump_v112": "v11.2 full-chip stub: "
                                          "entry_a passthrough (serialhook "
                                          "0x01E794A2) + entry_b arm cursor:=0 "
                                          "/TX 23 B header/TAIL_B replay "
                                          "(tailvfo 0x01E75E50 -> +0x0C)",
                   "serialhello": "serial Hello cave v2: TX-start-hook entry "
                                  "send 'Hello BT-PTT(2)' via 0x01E5BEF2 -> "
                                  "resume 0x01E794A6; 'Hello' entry at "
                                  "+0x3A -> TAIL_B",
                   "serialhello_v1": "serial Hello cave v1 occupies this "
                                  "window (legacy: must not ship, the "
                                  "TX-start-tail emit locks the radio)",
                   "ledprobe": "LED-probe fire routine occupies this window "
                               "(mutually exclusive)",
                   "gated": "close-gate stubs occupy this window "
                            "(mutually exclusive)",
                   "inchrdl": "R5 redial cave head occupies this window "
                              "(mutually exclusive)",
                   "inchrdlbind": "R6a redial-bind cave head occupies this "
                                  "window (mutually exclusive)",
                   "inchrdlcur": "R6b-R8 redial cave head occupies this "
                                 "window (mutually exclusive)",
                   "bindc": "ch. 37 --bind-c cave head occupies this "
                            "window (mutually exclusive)",
                   "jabrakeep": "ch. 39 --jabra-keep cave occupies this "
                                "window (mutually exclusive)",
                   "r1": "ch. 30 R1-e cave occupies this window "
                         "(mutually exclusive)",
                   "r1b": "ch. 30 R1-b cave occupies this window "
                          "(mutually exclusive)"},
        "target": ("serialhello_nordump_v112" if (serial_hello and nor_dump)
                   else "serialhello" if serial_hello else "native"),
        "ctx_va": SERIAL_CAVE_VA,
        "ctx_base": b"\x00" * _sh_w,
        "ctx_variant": _ctx_variant_fn(SERIAL_CAVE_VA, SERIAL_CAVE_VA,
                                       b"\x00" * _sh_w),
    }
    for _sn in ("jk5legacy", "jk6legacy", "jk7legacy", "jk8legacy",
                "jk9legacy", "jk15legacy", "jk16legacy", "jk17legacy",
                "jk18legacy"):
        patches["serialcave"]["labels"].setdefault(
            _sn, "ch. 39 --jabra-keep %s cave head occupies this window "
                 "(superseded, mutually exclusive)" % _sn.replace("legacy", ""))
    _nd_w = len(NORDUMP_CAVE_BYTES)
    patches["nordumpcave"] = {
        "desc": "res_nor dump cave @0x%08X: FULL 16 MiB external-NOR dump "
                "over USB CDC, task-context emitter (ch. 44 v11.2)" % NORDUMP_CAVE_VA,
        "va": NORDUMP_CAVE_VA,
        "new": NORDUMP_CAVE_BYTES if nor_dump else b"\x00" * _nd_w,
        "states": {
            "native": b"\x00" * _nd_w,
            "nordump": NORDUMP_CAVE_BYTES,
            "nordump_v1": NORDUMP_V1_CAVE_BYTES.ljust(_nd_w, b"\x00")[:_nd_w],
            "nordump_v2": NORDUMP_V2_CAVE_BYTES.ljust(_nd_w, b"\x00")[:_nd_w],
            "nordump_v3": NORDUMP_V3_CAVE_BYTES.ljust(_nd_w, b"\x00")[:_nd_w],
            "nordump_v4": NORDUMP_V4_CAVE_BYTES.ljust(_nd_w, b"\x00")[:_nd_w],
            "nordump_v5": NORDUMP_V5_CAVE_BYTES.ljust(_nd_w, b"\x00")[:_nd_w],
            "nordump_v6": NORDUMP_V6_CAVE_BYTES.ljust(_nd_w, b"\x00")[:_nd_w],
            "nordump_v7": NORDUMP_V7_CAVE_BYTES.ljust(_nd_w, b"\x00")[:_nd_w],
            "nordump_v8": NORDUMP_V8_CAVE_BYTES.ljust(_nd_w, b"\x00")[:_nd_w],
            "nordump_v9": NORDUMP_V9_CAVE_BYTES.ljust(_nd_w, b"\x00")[:_nd_w],
            "nordump_v10": NORDUMP_V10_CAVE_BYTES.ljust(_nd_w, b"\x00")[:_nd_w],
            "nordump_v10c": NORDUMP_V10C_CAVE_BYTES.ljust(_nd_w, b"\x00")[:_nd_w],
            "nordump_v11": NORDUMP_V11_CAVE_BYTES.ljust(_nd_w, b"\x00")[:_nd_w],
        },
        "labels": {
            "native": "all-zero stock free space (no --nor-dump cave)",
            "nordump": "ch. 44 --nor-dump v11.2 FULL-CHIP TASK EMITTER "
                       "(UNTESTED): dumps the ENTIRE external NOR "
                       "[0x0,0x1000000) = 16 MiB; press stub (serial2 slot) "
                       "arms cursor:=0 + this emitter runs in the CDC polling "
                       "task behind rx2hook 0x01E717D4: 16 x 64 B per "
                       "invocation, task-loop yields between = EP drain runs "
                       "(fixes the v10c LATCHED per-press drop, SS44.21); "
                       "jl_sim 10/10 (v112_sim.sh)",
            "nordump_v11": "ch. 44 --nor-dump v11 TASK EMITTER (2 MiB window "
                       "[0x100000,0x300000)) - FIELD PASS 2026-12-09 (SS44.23, "
                       "full 2 MiB, drain-task CONFIRMED); superseded by "
                       "v11.2 full-chip, mutually exclusive",
            "nordump_v1": "ch. 44 --nor-dump v1 (guard-byte RAM 0x1C030 "
                          "design, flashed 2026-12-04, field-PARTIAL: cold "
                          "RAM garbage tripped the guard, dump never "
                          "started; superseded, mutually exclusive)",
            "nordump_v2": "ch. 44 --nor-dump v2 (no guard, silent err bail, "
                          "'NORDUMP END' footer; flashed 2026-12-05, field: "
                          "header only, ZERO payload bytes = read-fail bail; "
                          "superseded, mutually exclusive)",
            "nordump_v3": "ch. 44 --nor-dump v3 (preflight [0x66C8] + ERR; "
                          "flashed 2026-12-05, FIELD: ERR fast = device NOT "
                          "OPEN at press time — root cause found, fixed in "
                          "v4; superseded, mutually exclusive)",
            "nordump_v4": "ch. 44 --nor-dump v4 (open/close around the loop "
                          "+ 'ERR\\n'; flashed 2026-12-05 full-image, FIELD: "
                          "ERR fast again = open or read refused — v5 emits "
                          "the code; superseded, mutually exclusive)",
            "nordump_v5": "ch. 44 --nor-dump v5 (E+code diagnostic; flashed "
                          "2026-12-05, FIELD: 'E' 0x02 = mutex_post result on "
                          "a SUCCESS path (driver returns post result, not a "
                          "status); v6 ignores return values; superseded, "
                          "mutually exclusive)",
            "nordump_v6": "ch. 44 --nor-dump v6 (pure streamer, ignores driver "
                       "returns; flashed 2026-12-06, field: header then "
                       "CRASH/reboot at press; v7 decode later PROVED open OK "
                       "— crash at read-or-256 B payload TX; superseded, "
                       "mutually exclusive)",
            "nordump_v7": "ch. 44 --nor-dump v7 (16 B state-block probe; "
                       "flashed 2026-12-06, field: 44 B header+state then "
                       "REBOOT at read-or-payload TX; flash_id 0x00852018/"
                       "capacity 0x01000000/handle 2 = OPEN PROVEN OK; "
                       "superseded, mutually exclusive)",
            "nordump_v8": "ch. 44 --nor-dump v8 (STATE-2 "
                       "discriminator; flashed 2026-12-06, field PARTIAL: "
                       "read PROVEN + real JLFS payload but 2/6 presses "
                       "(FIFO-race silent drop, no retry in TX primitive); "
                       "zero crashes; superseded by v9 retry loop, "
                       "mutually exclusive)",
            "nordump_v9": "ch. 44 --nor-dump v9 (RETRY PROBE cap 300; "
                       "flashed 2026-12-07, field: payload 3/5 presses, "
                       "zero crashes - retry helps, spin cap too short; "
                       "superseded by v10 cap 65535, mutually exclusive)",
            "nordump_v10": "ch. 44 --nor-dump v10 (RETRY PROBE cap "
                       "65535; flashed 2026-12-07, field: payload 2/4 "
                       "presses = cap theory DEAD - drops are "
                       "hardware-LATCHED per press; superseded by v10c "
                       "delay probe, mutually exclusive)",
            "nordump_v10c": "ch. 44 --nor-dump v10c DELAY PROBE (flashed "
                       "2026-12-08, field FLAKY 2/4 - delay zero effect = "
                       "NOT timing class, drops LATCHED per press; "
                       "superseded by v11 task emitter, mutually "
                       "exclusive)",
        },
        "target": "nordump" if nor_dump else "native",
        "ctx_va": NORDUMP_CAVE_VA,
        "ctx_base": b"\x00" * _nd_w,
        "ctx_variant": _ctx_variant_fn(NORDUMP_CAVE_VA, NORDUMP_CAVE_VA,
                                       b"\x00" * _nd_w),
    }
    for _sn, _sb, _sp in (
            ("inchrdl", SERIAL2_CAVE_VA, INCHRDL_CAVE_BYTES),
            ("inchrdlbind", SERIAL2_CAVE_VA, INCHRDL_CAVE_BYTES_BIND),
            ("inchrdlcur", SERIAL2_CAVE_VA, INCHRDL_CAVE_BYTES_CUR),
            ("bindc", SERIAL2_CAVE_VA, BINDC_CAVE_BYTES),
            ("jabrakeep", SERIAL2_CAVE_VA, JK_CAVE_BYTES),
            ("jk5legacy", SERIAL2_CAVE_VA, JK5_LEGACY_CAVE_BYTES),
            ("jk6legacy", SERIAL2_CAVE_VA, JK6_LEGACY_CAVE_BYTES),
            ("jk7legacy", SERIAL2_CAVE_VA, JK7_LEGACY_CAVE_BYTES),
            ("jk8legacy", SERIAL2_CAVE_VA, JK8_LEGACY_CAVE_BYTES),
            ("jk9legacy", SERIAL2_CAVE_VA, JK9_LEGACY_CAVE_BYTES),
            ("jk15legacy", SERIAL2_CAVE_VA, JK15_LEGACY_CAVE_BYTES),
            ("jk16legacy", SERIAL2_CAVE_VA, JK16_LEGACY_CAVE_BYTES),
            ("jk17legacy", SERIAL2_CAVE_VA, JK17_LEGACY_CAVE_BYTES),
            ("jk18legacy", SERIAL2_CAVE_VA, JK18_LEGACY_CAVE_BYTES),
            ("r1", SERIAL2_CAVE_VA + 54, R1_CAVE_BYTES),
            ("r1b", SERIAL2_CAVE_VA + 54, R1B_CAVE_BYTES)):
        _o = NORDUMP_CAVE_VA - _sb
        if 0 <= _o < len(_sp):
            patches["nordumpcave"]["states"].setdefault(
                _sn, _sp[_o:_o + _nd_w].ljust(_nd_w, b"\x00"))
            patches["nordumpcave"]["labels"].setdefault(
                _sn, "ch. 30/37/39 %s cave overage occupies this window "
                     "(mutually exclusive)" % _sn)

    def _nd_overlay(base, payload, cur=None):
        """`payload` placed at `base` inside the nordump window (composites
        build up through `cur`); payloads starting before the window are
        clipped."""
        b = bytearray(cur if cur is not None else b"\x00" * _nd_w)
        o = base - NORDUMP_CAVE_VA
        if o >= _nd_w:
            return bytes(b)
        if o < 0:
            payload = payload[-o:]
            o = 0
        seg = payload[:_nd_w - o]
        b[o:o + len(seg)] = seg
        return bytes(b)

    # recognition only: the ch. 30 R-series tbh caves live in this window
    for _sn, _sb in (
            ("cmd5target", _nd_overlay(
                CMD5T_CAVE_VA, CMD5T_CAVE_BYTES,
                _nd_overlay(PRESST_CAVE_VA, PRESST_CAVE_BYTES))),
            ("cmd5target+d1thunk", _nd_overlay(
                D1_THUNK_CAVE_VA, D1_THUNK_CAVE_BYTES,
                _nd_overlay(CMD5T_CAVE_VA, CMD5T_CAVE_BYTES,
                            _nd_overlay(PRESST_CAVE_VA, PRESST_CAVE_BYTES)))),
            ("d1thunk", _nd_overlay(D1_THUNK_CAVE_VA, D1_THUNK_CAVE_BYTES)),
            ("incmode3", _nd_overlay(INCMODE3_CAVE_VA, INCMODE3_CAVE_BYTES)),
            ("inchfp", _nd_overlay(INCHFP_CAVE_VA, INCHFP_CAVE_BYTES)),
            ("inchrdlappswap", _nd_overlay(
                0x01EA77D0, INCHRDL_APPSWAP_BYTES,
                _nd_overlay(SERIAL2_CAVE_VA, INCHRDL_CAVE_BYTES)))):
        patches["nordumpcave"]["states"].setdefault(_sn, _sb)
        patches["nordumpcave"]["labels"].setdefault(
            _sn, "ch. 30 R-series %s cave occupies this window "
                 "(mutually exclusive)" % _sn)
    patches["serialtail"] = {
        "desc": "current-VFO tail @0x%08X: serial 'Hello' on plain-PTT "
                "press (ch. 43)" % TAIL_VFO_VA,
        "va": TAIL_VFO_VA,
        "new": (NORDUMP_V11_TAIL_NEW if (serial_hello and nor_dump)
                else SERIAL2_TAIL_NEW if serial_hello
                else bytes.fromhex("50ee470780a7")),
        "states": {"stock": bytes.fromhex("50ee470780a7"),
                   "serialhello": SERIAL2_TAIL_NEW,
                   "serialhello_nordump_v11": NORDUMP_V11_TAIL_NEW,
                   "serialhello_v1": SERIAL_TAIL_NEW},
        "labels": {"stock": "r0 = b[r4+0x77] >> 7 (current VFO), falls "
                            "into the TX-start tail",
                   "serialhello": "goto32 serial_ptt v2 (send 'Hello\\n', "
                                  "replay this 6 B, fall into TAIL_B)",
                   "serialhello_nordump_v11": "goto32 v11 stub entry_b "
                                  "@0x01EA772E (arm stream + header TX + "
                                  "replay this 6 B, fall into TAIL_B)",
                   "serialhello_v1": "goto32 serial_ptt v1 (legacy ch. 43 v1 "
                                     "cave layout)"},
        "target": ("serialhello_nordump_v11" if (serial_hello and nor_dump)
                   else "serialhello" if serial_hello else "stock"),
        "ctx_va": TAIL_VFO_VA,
        "ctx_base": bytes.fromhex("50ee470780a7"),
        "ctx_variant": _ctx_variant_fn(TAIL_VFO_VA, TAIL_VFO_VA,
                                       bytes.fromhex("50ee470780a7")),
    }
    patches["serialhook"] = {
        "desc": "standby TX-start block entry @0x%08X: serial logger hook "
                "(ch. 43 v2)" % SERIAL2_HOOK_VA,
        "va": SERIAL2_HOOK_VA,
        "new": SERIAL2_HOOK_NEW if serial_hello else SERIAL2_HOOK_NATIVE,
        "states": {"native": SERIAL2_HOOK_NATIVE,
                   "serialhello": SERIAL2_HOOK_NEW},
        "labels": {"native": "r0 = b[r7+0x47] (standby check)",
                   "serialhello": "goto32 serial_hook cave (send "
                                  "'Hello BT-PTT(2)', resume 0x01E794A6)"},
        "target": "serialhello" if serial_hello else "native",
        "ctx_va": SERIAL2_HOOK_VA,
        "ctx_base": SERIAL2_HOOK_NATIVE,
        "ctx_variant": _ctx_variant_fn(SERIAL2_HOOK_VA, SERIAL2_HOOK_VA,
                                       SERIAL2_HOOK_NATIVE),
    }
    sites, guards = (PF_LABEL_VARIANTS[(ptt2_action, odptt_action)]
                     if (ptt2_action, odptt_action) != ("PTT2", "OD-PTT")
                     else ([], []))
    patches["pflabels"] = {
        "desc": _combo_desc(ptt2_action, odptt_action),
        "sites": sites,
        "guards": guards,
        "kind": "multi",
        "va": sites[0][0] if sites else STR_PTT2_VA,
        "alternatives": [
            {"sites": s2, "guards": g2}
            for c2, (s2, g2) in PF_LABEL_VARIANTS.items()
            if c2 != (ptt2_action, odptt_action)
        ],
    }
    # Recognition only (static): teach every sibling site whose context
    # window overlaps the ch. 43 --serial-hello cave (0x01EA7722..0x01EA779C)
    # so serial images pass find_app_start() and --show stays clean (same
    # lesson as SS39.19/SS39.23: sites sharing the 0x01EA7722 run must
    # mirror sibling states). v2 payload + legacy v1 payload both taught.
    for _shk, _shp in (("serialhello", SERIAL2_CAVE_BYTES),
                       ("serialhello_nordump", NORDUMP_SERIAL2_CAVE_BYTES),
                       ("serialhello_nordump_v11", NORDUMP_V11_STUB_CAVE_BYTES),
                        ("serialhello_nordump_v112", NORDUMP_V112_STUB_CAVE_BYTES),
                       ("serialhello_v1", SERIAL_CAVE_BYTES)):
        for _shn, _shq in patches.items():
            if _shq.get("kind") == "multi" or "ctx_va" not in _shq:
                continue
            _shv = _shq["ctx_va"]
            if (_shn != "serialcave" and SERIAL_CAVE_VA <= _shv
                    < SERIAL_CAVE_VA + len(_shp)):
                _o = _shv - SERIAL_CAVE_VA
                _shw = len(_shq["ctx_base"])
                _shb = _shp[_o:_o + _shw]
                if len(_shb) < _shw:
                    _shb += b"\x00" * (_shw - len(_shb))
                if _shk in ("serialhello_nordump", "serialhello_nordump_v11",
                            "serialhello_nordump_v112"):
                    # the nordump cave rides at 0x01EA779E inside wider
                    # sibling ctx windows -> composite it into the state
                    # (version-matched: the v10c-era state pairs the v10c
                    # emitter, the v11 state pairs the v11 emitter)
                    _ndp2 = (NORDUMP_V10C_CAVE_BYTES
                             if _shk == "serialhello_nordump"
                             else NORDUMP_V11_CAVE_BYTES
                             if _shk == "serialhello_nordump_v11"
                             else NORDUMP_CAVE_BYTES)
                    _s = max(0, NORDUMP_CAVE_VA - _shv)
                    _e = min(_shw, NORDUMP_CAVE_VA + _nd_w - _shv)
                    if _s < _e:
                        _shb = (_shb[:_s]
                                + _ndp2[_shv + _s
                                        - NORDUMP_CAVE_VA:
                                        _shv + _e
                                        - NORDUMP_CAVE_VA]
                                + _shb[_e:])
                _shq["states"].setdefault(_shk, _shb)
                _shq["labels"].setdefault(
                    _shk, "ch. 43 --serial-hello%s cave occupies this "
                          "window (mutually exclusive)"
                          % (" v1" if _shk.endswith("_v1") else ""))
    # Recognition only (static): teach every sibling site the SUPERSEDED JK-15
    # payloads (findings/39 SS39.50/SS39.52) so images carrying the JK-15 cave
    # and tbh hook (work/ch39_jk15.bin abb18236...) still pass find_app_start()
    # and --show stays clean - same lesson as SS39.19/SS39.23: sites sharing
    # the 0x01EA7722 run or the 0x01E61270 tbh site must mirror sibling states.
    _jk15_win = JK15_LEGACY_CAVE_BYTES + b"\x00" * (
        295 - len(JK15_LEGACY_CAVE_BYTES))
    for _jk15n, _jk15q in patches.items():
        if _jk15q.get("kind") == "multi" or "ctx_va" not in _jk15q:
            continue
        if (_jk15n != "jkcave" and JK_CAVE_VA <= _jk15q["ctx_va"]
                < JK_CAVE_VA + len(JK15_LEGACY_CAVE_BYTES)):
            _o = _jk15q["ctx_va"] - JK_CAVE_VA
            _jk15q["states"].setdefault(
                "jk15legacy", _jk15_win[_o:_o + len(_jk15q["ctx_base"])])
            _jk15q["labels"].setdefault(
                "jk15legacy", "ch. 39 --jabra-keep JK-15 cave occupies this "
                              "window (superseded, mutually exclusive)")
        if _jk15n != "jktbh" and _jk15q["ctx_va"] == JK_TBH_HOOK_VA:
            _jk15q["states"].setdefault("jktbh15", bytes.fromhex("82ea8632"))
            _jk15q["labels"].setdefault(
                "jktbh15", "ch. 39 --jabra-keep JK-15 tbh hook at this site "
                           "(superseded, mutually exclusive)")
    # Recognition only (static): teach every sibling site the SUPERSEDED JK-16
    # arm-mailbox payload (findings/39 SS39.52/SS39.53) so the flashed
    # work/ch39_jk16.bin image still passes find_app_start() and --show stays
    # clean (same lesson as SS39.19/SS39.23/SS39.52).
    _jk16_win = JK16_LEGACY_CAVE_BYTES + b"\x00" * (
        len(JK_CAVE_BYTES) - len(JK16_LEGACY_CAVE_BYTES))
    for _jk16n, _jk16q in patches.items():
        if _jk16q.get("kind") == "multi" or "ctx_va" not in _jk16q:
            continue
        if (_jk16n != "jkcave" and JK_CAVE_VA <= _jk16q["ctx_va"]
                < JK_CAVE_VA + len(JK16_LEGACY_CAVE_BYTES)):
            _o = _jk16q["ctx_va"] - JK_CAVE_VA
            _jk16q["states"].setdefault(
                "jk16legacy", _jk16_win[_o:_o + len(_jk16q["ctx_base"])])
            _jk16q["labels"].setdefault(
                "jk16legacy", "ch. 39 --jabra-keep JK-16 cave occupies this "
                              "window (superseded, mutually exclusive)")
    # Recognition only (static): teach every sibling site the SUPERSEDED
    # JK-17 timer-wake payload (findings/39 SS39.55/SS39.56) so the flashed
    # work/ch39_jk17.bin image still passes find_app_start() and --show
    # stays clean (same lesson as SS39.19/SS39.23/SS39.52).
    _jk17_win = JK17_LEGACY_CAVE_BYTES + b"\x00" * (
        len(JK_CAVE_BYTES) - len(JK17_LEGACY_CAVE_BYTES))
    for _jk17n, _jk17q in patches.items():
        if _jk17q.get("kind") == "multi" or "ctx_va" not in _jk17q:
            continue
        if (_jk17n != "jkcave" and JK_CAVE_VA <= _jk17q["ctx_va"]
                < JK_CAVE_VA + len(JK17_LEGACY_CAVE_BYTES)):
            _o = _jk17q["ctx_va"] - JK_CAVE_VA
            _jk17q["states"].setdefault(
                "jk17legacy", _jk17_win[_o:_o + len(_jk17q["ctx_base"])])
            _jk17q["labels"].setdefault(
                "jk17legacy", "ch. 39 --jabra-keep JK-17 cave occupies this "
                              "window (superseded, mutually exclusive)")
    # Recognition only (static): teach every sibling site the SUPERSEDED
    # JK-18 classifier-wake payload (findings/39 SS39.57/SS39.59) so the
    # flashed work/ch39_jk18.bin image still passes find_app_start() and
    # --show stays clean (same lesson as SS39.19/SS39.23/SS39.52).
    _jk18_win = JK18_LEGACY_CAVE_BYTES + b"\x00" * (
        len(JK_CAVE_BYTES) - len(JK18_LEGACY_CAVE_BYTES))
    for _jk18n, _jk18q in patches.items():
        if _jk18q.get("kind") == "multi" or "ctx_va" not in _jk18q:
            continue
        if (_jk18n != "jkcave" and JK_CAVE_VA <= _jk18q["ctx_va"]
                < JK_CAVE_VA + len(JK18_LEGACY_CAVE_BYTES)):
            _o = _jk18q["ctx_va"] - JK_CAVE_VA
            _jk18q["states"].setdefault(
                "jk18legacy", _jk18_win[_o:_o + len(_jk18q["ctx_base"])])
            _jk18q["labels"].setdefault(
                "jk18legacy", "ch. 39 --jabra-keep JK-18 cave occupies this "
                              "window (superseded, mutually exclusive)")
    # Recognition only (static): the jkcave window (len(JK_CAVE_BYTES))
    # overlaps the legacy caves of the 0x01EA7722 free run (R3/R4 @212,
    # R1-e cmd5t @134, presst @174, r1/r1b @30, R6b-R8 CUR @174, bindc/gate
    # @0).  Their 294 B window views are composites (zeros + payload slices;
    # payloads may extend past the window end), so resolve them dynamically
    # from the site defs instead of enumerating every combination
    # (findings/39 SS39.23).  Mirrors/teach loops above stay: they feed
    # find_app_start()/check_context() ctx_variants.
    _jk_w = len(JK_CAVE_BYTES)
    # Static registry of every legacy payload that has ever lived inside the
    # 0x01EA7722 free run (findings/39 SS39.23): the option-gated legacy cave
    # sites are ABSENT from `patches` under a plain --show, so recognition
    # must not depend on which options happen to be on.  (offset, payload)
    # pairs from the module constants; window = [JK_CAVE_VA, +_jk_w).
    _jk_reg = [
        (0, INCHRDL_CAVE_BYTES),                    # R5 --incoming-redial
        (0, INCHRDL_CAVE_BYTES_BIND),               # R6a --redial-bind
        (0, INCHRDL_CAVE_BYTES_CUR),                # R6b-R8 guard retarget
        (0, LEDPROBE_FIRE_BYTES),                   # ch. 36 --led-probe
        (174, INCHRDL_CUR_BYTES + b"\x00" * 16),    # R6b CUR window
        (174, INCHRDL_BIND2_BYTES + b"\x00" * 16),  # R7/R8 CUR window
        (54, R1_CAVE_BYTES),                        # ch. 30 R1-e cave
        (54, R1B_CAVE_BYTES),                       # ch. 30 R1-e2/e3 cave
        (134, CMD5T_CAVE_BYTES),                    # --cmd5-target cave
        (174, PRESST_CAVE_BYTES),                   # --cmd5-target press cave
        (206, D1_THUNK_CAVE_BYTES),                 # --d1-target-wait thunk
        (212, INCMODE3_CAVE_BYTES),                 # R3 --incoming-mode3
        (212, INCHFP_CAVE_BYTES),                   # R4 --incoming-hfp
        (0, JK5_LEGACY_CAVE_BYTES),                   # ch. 39 JK-5 --jabra-keep (SS39.23)
        (0, JK6_LEGACY_CAVE_BYTES),                   # ch. 39 JK-6 --jabra-keep (SS39.25)
        (0, JK7_LEGACY_CAVE_BYTES),                   # ch. 39 JK-7 --jabra-keep (SS39.28)
        (0, JK8_LEGACY_CAVE_BYTES),                   # ch. 39 JK-8 --jabra-keep (SS39.31)
        (0, JK9_LEGACY_CAVE_BYTES),                   # ch. 39 JK-9 --jabra-keep (SS39.33)
        (0, JK15_LEGACY_CAVE_BYTES),                  # ch. 39 JK-15 --jabra-keep (SS39.48/50)
        (0, JK16_LEGACY_CAVE_BYTES),                  # ch. 39 JK-16 --jabra-keep (SS39.52/53)
        (0, JK17_LEGACY_CAVE_BYTES),                  # ch. 39 JK-17 --jabra-keep (SS39.55/56)
        (0, JK18_LEGACY_CAVE_BYTES),                  # ch. 39 JK-18 --jabra-keep (SS39.57/59)
    ]
    _jk_ov = [(q["va"] - JK_CAVE_VA, q) for n, q in patches.items()
              if n != "jkcave" and q.get("kind") != "multi"
              and JK_CAVE_VA <= q["va"] < JK_CAVE_VA + _jk_w]

    def _jk_resolve(cur):
        base = bytearray(_jk_w)
        hits = 0
        for _o, _sv in _jk_reg:
            _vis = min(len(_sv), _jk_w - _o)
            if _vis and cur[_o:_o + _vis] == _sv[:_vis]:
                base[_o:_o + _vis] = _sv[:_vis]
                hits += 1
        for _o, _q in _jk_ov:      # option-on legacy sites (superset)
            for _k, _sv in _q["states"].items():
                if _k == "native":
                    continue
                _vis = min(len(_sv), _jk_w - _o)
                if _vis and cur[_o:_o + _vis] == _sv[:_vis]:
                    base[_o:_o + _vis] = _sv[:_vis]
                    hits += 1
                    break
        return "legacy" if hits and bytes(base) == bytes(cur) else None

    patches["jkcave"]["resolve"] = _jk_resolve
    patches["jkcave"]["labels"]["legacy"] = (
        "ch. 27/30/37 legacy cave payload occupies this window "
        "(mutually exclusive)")

    # ---- ch. 45 --serial-console (findings/45): the console cave (207 B v4) sits
    # in the reserved 0x01EA7722..0x01EA7847 window (teach width 293).  Teach every sibling site whose
    # context window INTERSECTS it (mirror of the ch. 43/44 teach loops, the
    # SS39.19/SS39.23 lesson), then define the console's own sites.  Runs LAST
    # so all sibling states above are already complete.
    for _csn, _csq in patches.items():
        if _csn in ("concave", "rxhook") or _csq.get("kind") == "multi":
            continue
        if "ctx_va" not in _csq:
            continue
        _csv = _csq["ctx_va"]
        _csw = len(_csq["ctx_base"])
        if _csv >= CONSOLE_CAVE_VA + 293 or _csv + _csw <= CONSOLE_CAVE_VA:
            continue
        _o = max(0, CONSOLE_CAVE_VA - _csv)
        _seg = CONSOLE_CAVE_BYTES[max(0, _csv - CONSOLE_CAVE_VA):
                                  min(293, _csv + _csw - CONSOLE_CAVE_VA)]
        _csb = b"\x00" * _o + _seg
        if len(_csb) < _csw:
            _csb += b"\x00" * (_csw - len(_csb))
        if _csb in (_csq["states"].get("native"), _csq["states"].get("stock")):
            continue
        _csq["states"].setdefault("serialconsole", _csb)
        _csq["labels"].setdefault(
            "serialconsole", "ch. 45 --serial-console cave occupies this "
                             "window (mutually exclusive)")

    def _cs_overlay(base, payload, cur=None):
        """`payload` placed at `base` inside the 293 B console window
        (composites build up through `cur`); payloads starting before the
        window are clipped (mirror of _nd_overlay)."""
        b = bytearray(cur if cur is not None else b"\x00" * 293)
        o = base - CONSOLE_CAVE_VA
        if o >= 293:
            return bytes(b)
        if o < 0:
            payload = payload[-o:]
            o = 0
        seg = payload[:293 - o]
        b[o:o + len(seg)] = seg
        return bytes(b)

    _cs_states = {"native": b"\x00" * 293, "serialconsole": CONSOLE_CAVE_BYTES.ljust(293, b"\x00")}
    _cs_labels = {"native": "erased (all zero)",
                  "serialconsole": "ch. 45 console cave (compiled C, ch. 37 "
                                   "toolchain) @0x01EA7722"}
    for _sn, _sp in (
            ("serialhello", SERIAL2_CAVE_BYTES),
            ("serialhello_v1", SERIAL_CAVE_BYTES),
            ("serialhello_nordump",
             NORDUMP_SERIAL2_CAVE_BYTES + NORDUMP_V10C_CAVE_BYTES),
            ("serialhello_nordump_v11",
             NORDUMP_V11_STUB_CAVE_BYTES + NORDUMP_V11_CAVE_BYTES),
            ("serialhello_nordump_v112",
             NORDUMP_V112_STUB_CAVE_BYTES + NORDUMP_CAVE_BYTES),
            ("serialhello_nordump_v3",
             NORDUMP_SERIAL2_CAVE_BYTES + NORDUMP_V3_CAVE_BYTES),
            ("serialhello_nordump_v4",
             NORDUMP_SERIAL2_CAVE_BYTES + NORDUMP_V4_CAVE_BYTES),
            ("serialhello_nordump_v5",
             NORDUMP_SERIAL2_CAVE_BYTES + NORDUMP_V5_CAVE_BYTES),
            ("serialhello_nordump_v6",
             NORDUMP_SERIAL2_CAVE_BYTES + NORDUMP_V6_CAVE_BYTES),
            ("serialhello_nordump_v7",
             NORDUMP_SERIAL2_CAVE_BYTES + NORDUMP_V7_CAVE_BYTES),
            ("serialhello_nordump_v8",
             NORDUMP_SERIAL2_CAVE_BYTES + NORDUMP_V8_CAVE_BYTES),
            ("serialhello_nordump_v9",
             NORDUMP_SERIAL2_CAVE_BYTES + NORDUMP_V9_CAVE_BYTES),
            ("serialhello_nordump_v10",
             NORDUMP_SERIAL2_CAVE_BYTES + NORDUMP_V10_CAVE_BYTES),
            ("ledprobe", LEDPROBE_FIRE_BYTES),
            ("gated", GATE_CAVE2_IMG),
            ("inchrdl", INCHRDL_CAVE_BYTES),
            ("inchrdlbind", INCHRDL_CAVE_BYTES_BIND),
            ("inchrdlcur", INCHRDL_CAVE_BYTES_CUR),
            ("bindc", BINDC_CAVE_BYTES),
            ("jabrakeep", JK_CAVE_BYTES),
            ("jk5legacy", JK5_LEGACY_CAVE_BYTES),
            ("jk6legacy", JK6_LEGACY_CAVE_BYTES),
            ("jk7legacy", JK7_LEGACY_CAVE_BYTES),
            ("jk8legacy", JK8_LEGACY_CAVE_BYTES),
            ("jk9legacy", JK9_LEGACY_CAVE_BYTES),
            ("jk15legacy", JK15_LEGACY_CAVE_BYTES),
            ("jk16legacy", JK16_LEGACY_CAVE_BYTES),
            ("jk17legacy", JK17_LEGACY_CAVE_BYTES),
            ("jk18legacy", JK18_LEGACY_CAVE_BYTES)):
        _cs_states[_sn] = _sp[:293].ljust(293, b"\x00")
        _cs_labels[_sn] = ("ch. 30/37/39/43/44 %s cave occupies this window "
                           "(mutually exclusive)" % _sn)
    for _sn, _sb in (
            ("inchrdlappswap", _cs_overlay(
                0x01EA77D0, INCHRDL_APPSWAP_BYTES,
                INCHRDL_CAVE_BYTES_CUR.ljust(293, b"\x00"))),
            ("inchrdlbind2", _cs_overlay(
                0x01EA77D0, INCHRDL_BIND2_BYTES,
                INCHRDL_CAVE_BYTES_CUR.ljust(293, b"\x00"))),
            ("gated+cmd5target", _cs_overlay(
                CMD5T_CAVE_VA, CMD5T_CAVE_BYTES,
                _cs_overlay(PRESST_CAVE_VA, PRESST_CAVE_BYTES,
                            GATE_CAVE2_IMG.ljust(293, b"\x00")))),
            ("gated+cmd5target+d1thunk", _cs_overlay(
                D1_THUNK_CAVE_VA, D1_THUNK_CAVE_BYTES,
                _cs_overlay(CMD5T_CAVE_VA, CMD5T_CAVE_BYTES,
                            _cs_overlay(PRESST_CAVE_VA, PRESST_CAVE_BYTES,
                                        GATE_CAVE2_IMG.ljust(293, b"\x00"))))),
            ("cmd5target", _cs_overlay(
                CMD5T_CAVE_VA, CMD5T_CAVE_BYTES,
                _cs_overlay(PRESST_CAVE_VA, PRESST_CAVE_BYTES))),
            ("cmd5target+d1thunk", _cs_overlay(
                D1_THUNK_CAVE_VA, D1_THUNK_CAVE_BYTES,
                _cs_overlay(CMD5T_CAVE_VA, CMD5T_CAVE_BYTES,
                            _cs_overlay(PRESST_CAVE_VA, PRESST_CAVE_BYTES)))),
            ("d1thunk", _cs_overlay(D1_THUNK_CAVE_VA, D1_THUNK_CAVE_BYTES)),
            ("incmode3", _cs_overlay(INCMODE3_CAVE_VA, INCMODE3_CAVE_BYTES)),
            ("inchfp", _cs_overlay(INCHFP_CAVE_VA, INCHFP_CAVE_BYTES)),
            ("r1", _cs_overlay(SERIAL2_CAVE_VA + 54, R1_CAVE_BYTES)),
            ("r1b", _cs_overlay(SERIAL2_CAVE_VA + 54, R1B_CAVE_BYTES))):
        _cs_states[_sn] = _sb
        _cs_labels[_sn] = ("ch. 30 R-series %s cave occupies this window "
                           "(mutually exclusive)" % _sn)
    patches["concave"] = {
        "desc": "console cave @0x%08X: ch. 45 USB CDC debug console (207 B "
                "compiled C, binary frames r/w/t, findings/45)"
                % CONSOLE_CAVE_VA,
        "va": CONSOLE_CAVE_VA,
        "new": (CONSOLE_CAVE_BYTES.ljust(293, b"\x00") if serial_console
                else b"\x00" * 293),
        "states": _cs_states,
        "labels": _cs_labels,
        "target": "serialconsole" if serial_console else "native",
        "ctx_va": CONSOLE_CAVE_VA,
        "ctx_base": b"\x00" * 293,
        "ctx_variant": _ctx_variant_fn(CONSOLE_CAVE_VA, CONSOLE_CAVE_VA,
                                       b"\x00" * 293),
    }
    patches["rxhook"] = {
        "desc": "CDC RX tap @0x%08X: after cdc_read_data(0,buf,64) in the "
                "stock scanner FUN_01e5c0ac (r0=n, r1=buf) - ch. 45 console "
                "hook" % RXHOOK_VA,
        "va": RXHOOK_VA,
        "new": RXHOOK_NEW if serial_console else RXHOOK_NATIVE,
        "states": {"native": RXHOOK_NATIVE, "serialconsole": RXHOOK_NEW},
        "labels": {"native": "r1 = b[sp] (u) - magic[0] load",
                   "serialconsole": "goto32 console rx_entry @0x01EA7722 "
                                    "(stub replays the load, resume "
                                    "0x01E5C0CA)"},
        "target": "serialconsole" if serial_console else "native",
        "ctx_va": RXHOOK_VA,
        "ctx_base": RXHOOK_NATIVE,
        "ctx_variant": _ctx_variant_fn(RXHOOK_VA, RXHOOK_VA, RXHOOK_NATIVE),
    }
    patches["rx2hook"] = {
        "desc": "CDC RX tap B @0x%08X: after cdc_read_data(0,buf,256) in the "
                "polling-loop task FUN_01e71734 (r0=n, r5=buf) - the LIVE RX "
                "path in normal mode, ch. 45 console v3 hook" % RX2HOOK_VA,
        "va": RX2HOOK_VA,
        "new": (RX2HOOK_NORDUMP if nor_dump
                else RX2HOOK_NEW if serial_console else RX2HOOK_NATIVE),
        "states": {"native": RX2HOOK_NATIVE, "serialconsole": RX2HOOK_NEW,
                   "nordump_stream": RX2HOOK_NORDUMP},
        "labels": {"native": "r1 = r0.b0 (u); r2 = 1 (source tag)",
                   "serialconsole": "goto32 console rx2_entry @0x01EA7738 "
                                    "(stub replays both, resume 0x01E717D8)",
                   "nordump_stream": "goto32 v11 nordump emitter @0x01EA779E "
                                     "(replays both, resume 0x01E717D8)"},
        "target": ("nordump_stream" if nor_dump
                   else "serialconsole" if serial_console else "native"),
        "ctx_va": RX2HOOK_VA,
        "ctx_base": RX2HOOK_NATIVE,
        "ctx_variant": _ctx_variant_fn(RX2HOOK_VA, RX2HOOK_VA, RX2HOOK_NATIVE),
    }
    # reverse direction: teach every site whose context window INTERSECTS the
    # nordump cave to recognise it (same lesson as SS39.19/SS43: sites sharing
    # a cave run must mirror sibling states). Both cave generations, plus the
    # serial+nordump COMPOSITE (variant + 1 gap byte + cave) for windows that
    # straddle the serial cave at 0x01EA7722 - the plain serialhello teaching
    # zero-pads past 123 B and does NOT match a --nor-dump image. Runs LAST:
    # every site dict (incl. the ch. 45 console sites) must exist first.
    for _ndk, _ndb, _ndp in (
            ("nordump", NORDUMP_CAVE_VA, NORDUMP_CAVE_BYTES),
            ("nordump_v1", NORDUMP_CAVE_VA, NORDUMP_V1_CAVE_BYTES),
            ("nordump_v2", NORDUMP_CAVE_VA, NORDUMP_V2_CAVE_BYTES),
            ("nordump_v3", NORDUMP_CAVE_VA, NORDUMP_V3_CAVE_BYTES),
            ("serialhello_nordump", SERIAL2_CAVE_VA,
             NORDUMP_SERIAL2_CAVE_BYTES + b"\x00" + NORDUMP_V10C_CAVE_BYTES),
            ("serialhello_nordump_v11", SERIAL2_CAVE_VA,
             NORDUMP_V11_STUB_CAVE_BYTES + b"\x00" + NORDUMP_V11_CAVE_BYTES),
            ("serialhello_nordump_v112", SERIAL2_CAVE_VA,
             NORDUMP_V112_STUB_CAVE_BYTES + b"\x00" + NORDUMP_CAVE_BYTES),
            ("serialhello_nordump_v1", SERIAL2_CAVE_VA,
             NORDUMP_SERIAL2_CAVE_BYTES + b"\x00" + NORDUMP_V1_CAVE_BYTES),
            ("serialhello_nordump_v2", SERIAL2_CAVE_VA,
             NORDUMP_SERIAL2_CAVE_BYTES + b"\x00" + NORDUMP_V2_CAVE_BYTES),
            ("serialhello_nordump_v3", SERIAL2_CAVE_VA,
             NORDUMP_SERIAL2_CAVE_BYTES + b"\x00" + NORDUMP_V3_CAVE_BYTES),
            ("nordump_v4", NORDUMP_CAVE_VA, NORDUMP_V4_CAVE_BYTES),
            ("serialhello_nordump_v4", SERIAL2_CAVE_VA,
             NORDUMP_SERIAL2_CAVE_BYTES + b"\x00" + NORDUMP_V4_CAVE_BYTES),
            ("nordump_v5", NORDUMP_CAVE_VA, NORDUMP_V5_CAVE_BYTES),
            ("serialhello_nordump_v5", SERIAL2_CAVE_VA,
             NORDUMP_SERIAL2_CAVE_BYTES + b"\x00" + NORDUMP_V5_CAVE_BYTES),
            ("nordump_v6", NORDUMP_CAVE_VA, NORDUMP_V6_CAVE_BYTES),
            ("serialhello_nordump_v6", SERIAL2_CAVE_VA,
             NORDUMP_SERIAL2_CAVE_BYTES + b"\x00" + NORDUMP_V6_CAVE_BYTES),
            ("nordump_v7", NORDUMP_CAVE_VA, NORDUMP_V7_CAVE_BYTES),
            ("serialhello_nordump_v7", SERIAL2_CAVE_VA,
             NORDUMP_SERIAL2_CAVE_BYTES + b"\x00" + NORDUMP_V7_CAVE_BYTES),
            ("nordump_v8", NORDUMP_CAVE_VA, NORDUMP_V8_CAVE_BYTES),
            ("serialhello_nordump_v8", SERIAL2_CAVE_VA,
             NORDUMP_SERIAL2_CAVE_BYTES + b"\x00" + NORDUMP_V8_CAVE_BYTES),
            ("nordump_v9", NORDUMP_CAVE_VA, NORDUMP_V9_CAVE_BYTES),
            ("serialhello_nordump_v9", SERIAL2_CAVE_VA,
             NORDUMP_SERIAL2_CAVE_BYTES + b"\x00" + NORDUMP_V9_CAVE_BYTES),
            ("nordump_v10", NORDUMP_CAVE_VA, NORDUMP_V10_CAVE_BYTES),
            ("serialhello_nordump_v10", SERIAL2_CAVE_VA,
             NORDUMP_SERIAL2_CAVE_BYTES + b"\x00" + NORDUMP_V10_CAVE_BYTES),
            ("nordump_v10c", NORDUMP_CAVE_VA, NORDUMP_V10C_CAVE_BYTES)):
        for _shn, _shq in patches.items():
            if _shn == "nordumpcave" or _shq.get("kind") == "multi":
                continue
            if "ctx_va" not in _shq:
                continue
            _shv = _shq["ctx_va"]
            _shw = len(_shq["ctx_base"])
            if _shv >= _ndb + len(_ndp) or _shv + _shw <= _ndb:
                continue
            _seg = _ndp[max(0, _shv - _ndb):
                        min(len(_ndp), _shv + _shw - _ndb)]
            _shb = b"\x00" * max(0, _ndb - _shv) + _seg
            if len(_shb) < _shw:
                _shb += b"\x00" * (_shw - len(_shb))
            if _shb in (_shq["states"].get("native"), _shq["states"].get("stock")):
                continue
            if _ndk.startswith("serialhello"):
                # composite keys: authoritative overwrite (the plain
                # serialhello loop may have zero-padded this window wrongly)
                _shq["states"][_ndk] = _shb
            else:
                _shq["states"].setdefault(_ndk, _shb)
            _shq["labels"].setdefault(
                _ndk, "ch. 44 --nor-dump%s cave occupies this window "
                      "(mutually exclusive)"
                      % (" v1" if _ndk.endswith("_v1")
                         else " v2" if _ndk.endswith("_v2") else ""))
    return patches


PATCHES = build_patches()


# --------------------------------------------------------------------------
def ctx_variants(p):
    """Every context signature this tool recognises at this site - one per
    known state (the factory original plus every value this tool can write),
    so a previously-applied patch - including one made with a different
    --bluetooth-mode - is still recognised as valid, not just the untouched or
    exactly-this-run's-target bytes.
    """
    return {p["ctx_variant"](s) for s in p["states"].values()}


def decrypt_rel(raw, app_start, rel_off, length):
    """Descramble `length` bytes at app-relative `rel_off` without doing the
    whole image. The SFC key depends on the app-relative address, so the
    covering 32-byte cache lines are decrypted and then sliced."""
    a = rel_off & ~(LINE - 1)
    b = (rel_off + length + LINE - 1) // LINE * LINE
    chunk = raw[app_start + a : app_start + b]
    if len(chunk) != b - a:
        return None
    return sfc_enc_decrypt(chunk, a, CHIPKEY)[rel_off - a : rel_off - a + length]


def find_app_start(raw):
    """Locate the scrambled app region inside the container.

    A candidate is accepted only if every patch site's context signature
    descrambles correctly, which simultaneously validates the offset, the
    chipkey and the firmware version.
    """
    def ok(start, p):
        if p.get("kind") == "multi":
            cands = [p] + list(p.get("alternatives", []))
            return any(
                all(
                    decrypt_rel(raw, start, va_to_off(va), len(new)) == new
                    or decrypt_rel(raw, start, va_to_off(va), len(nat)) == nat
                    for va, nat, new in c["sites"]
                ) and all(
                    decrypt_rel(raw, start, va_to_off(va), len(b)) == b
                    for va, b in c["guards"]
                )
                for c in cands
            )
        win = decrypt_rel(raw, start, va_to_off(p["ctx_va"]),
                          len(p["ctx_base"]))
        if win in ctx_variants(p):
            return True
        # legacy-window resolver (jkcave): composite payloads accepted
        return "resolve" in p and p["resolve"](win) is not None

    for start in CANDIDATE_STARTS:
        if len(raw) < start + APP_LEN:
            continue
        if all(ok(start, p) for p in PATCHES.values()):
            return start
    return None


def load_app(path):
    with open(path, "rb") as f:
        raw = f.read()
    start = find_app_start(raw)
    if start is None:
        raise SystemExit(
            "%s: could not locate a recognised app region.\n"
            "Tried container offsets %s with chipkey 0x%04X.\n"
            "This is either not an H3 Plus image, or not firmware v1.0.50 "
            "(the version these patches were derived from)."
            % (path, ", ".join("0x%X" % c for c in CANDIDATE_STARTS), CHIPKEY)
        )
    app = sfc_enc_decrypt(raw[start : start + APP_LEN], 0, CHIPKEY)
    return raw, bytearray(app), start


def check_context(app, p, name):
    off = va_to_off(p["ctx_va"])
    got = bytes(app[off : off + len(p["ctx_base"])])
    if got not in ctx_variants(p) and not (
            "resolve" in p and p["resolve"](got) is not None):
        raise SystemExit(
            "patch '%s': context mismatch at VA 0x%08X\n"
            "  found    %s\n"
            "  expected one of:\n%s\n"
            "This firmware is not the version this patch was derived from "
            "(v1.0.50), or the site holds something this tool does not "
            "recognise. Refusing to patch."
            % (
                name,
                p["ctx_va"],
                got.hex(" "),
                "\n".join("    %s" % v.hex(" ") for v in ctx_variants(p)),
            )
        )


def show(app):
    print("%-10s %-10s %-10s  %s" % ("patch", "VA", "flash", "state"))
    print("-" * 76)
    for name, p in PATCHES.items():
        off = va_to_off(p["va"])
        if p.get("kind") == "multi":
            st = multi_state(app, p)
            n = len(p["sites"])
            state = "%s  (%d/%d sites native, %d/%d at target)" % (
                {"native": "current", "target": "TARGET "}.get(st, "MIXED  "),
                sum(s == "native" for s in multi_sites(app, p)), n,
                sum(s == "target" for s in multi_sites(app, p)), n,
            )
            print("%-10s 0x%08X 0x%08X  %s" % (name, p["va"], off_to_flash(off), state))
            print("%-10s %-10s %-10s    %s" % ("", "", "", p["desc"]))
            continue
        cur = bytes(app[off : off + len(p["new"])])
        label = next((k for k, v in p["states"].items() if v == cur), None)
        if label is None and "resolve" in p:
            label = p["resolve"](cur)
        if label is None:
            state = "UNKNOWN (%s)" % cur.hex(" ")
        elif cur == p["new"]:
            state = "TARGET  (%s)" % p["labels"][label]
        else:
            state = "current (%s)" % p["labels"][label]
        print(
            "%-10s 0x%08X 0x%08X  %s"
            % (name, p["va"], off_to_flash(off), state)
        )
        print("%-10s %-10s %-10s    %s" % ("", "", "", p["desc"]))
    print()


def multi_sites(app, p):
    """Per-site state of a multi-site patch: 'native', 'target' or 'other'."""
    out = []
    for va, nat, new in p["sites"]:
        o = va_to_off(va)
        if bytes(app[o : o + len(new)]) == new:
            out.append("target")
        elif bytes(app[o : o + len(nat)]) == nat:
            out.append("native")
        else:
            out.append("other")
    return out


def multi_state(app, p):
    s = set(multi_sites(app, p))
    if not s:
        return "native"
    return s.pop() if len(s) == 1 else "mixed"


def _multi_at_target(app, sites):
    return all(
        bytes(app[va_to_off(va): va_to_off(va) + len(new)]) == new
        for va, nat, new in sites
    )


def apply_multi(app, name):
    p = PATCHES[name]
    for va, b in p["guards"]:
        o = va_to_off(va)
        if bytes(app[o : o + len(b)]) != b:
            raise SystemExit("patch '%s': guard mismatch at VA 0x%08X" % (name, va))
    if not p["sites"]:
        print("[=] %-7s stock labels, nothing to do" % name)
        return False
    st = multi_state(app, p)
    if st == "target":
        print("[=] %-7s already at target state, skipping" % name)
        return False
    if st != "native":
        alt = next((c2 for c2, (s2, _g2) in PF_LABEL_VARIANTS.items()
                    if _multi_at_target(app, s2)), None)
        hint = ""
        if alt:
            hint = ("\nThe image already carries the labels for "
                    "--PTT2=%s --OD-PTT=%s; re-run with those actions "
                    "(or start from a stock image) to change them."
                    % alt)
        raise SystemExit(
            "patch '%s': sites are %s; refusing to patch a partly modified image%s"
            % (name, ", ".join(multi_sites(app, p)), hint)
        )
    print("[+] %s" % name)
    print("      %s" % p["desc"])
    for va, nat, new in p["sites"]:
        o = va_to_off(va)
        app[o : o + len(new)] = new
        print("      VA 0x%08X / flash 0x%08X  %s  ->  %s"
              % (va, off_to_flash(o), nat.hex(" "), new.hex(" ")))
    return True


def apply_patch(app, name):
    p = PATCHES[name]
    if p.get("kind") == "multi":
        return apply_multi(app, name)
    off = va_to_off(p["va"])
    cur = bytes(app[off : off + len(p["new"])])

    if cur == p["new"]:
        print("[=] %-7s already at target state, skipping" % name)
        return False

    label = next((k for k, v in p["states"].items() if v == cur), None)
    if label is None and "resolve" in p:
        label = p["resolve"](cur)
    if label is None:
        raise SystemExit(
            "patch '%s': unexpected bytes at VA 0x%08X (found %s)\n"
            "recognised states:\n%s"
            % (
                name,
                p["va"],
                cur.hex(" "),
                "\n".join(
                    "  %-24s %s" % (p["labels"][k], v.hex(" "))
                    for k, v in p["states"].items()
                ),
            )
        )

    check_context(app, p, name)
    app[off : off + len(p["new"])] = p["new"]

    print("[+] %s" % name)
    print("      %s" % p["desc"])
    print("      VA 0x%08X / flash 0x%08X" % (p["va"], off_to_flash(off)))
    print("      %s  ->  %s" % (cur.hex(" "), p["new"].hex(" ")))
    print("      %s" % p["labels"][label])
    print("   -> %s" % p["labels"][p["target"]])
    return True


def export_sectors(raw, out, app_start, prefix):
    """Write the 4 KiB flash sectors that differ, and the commands to flash them.

    Only valid when the container is a raw flash image (app_start == FLASH_BASE),
    because otherwise a container offset is not a flash address.
    """
    if app_start != FLASH_BASE:
        raise SystemExit(
            "--sectors requires a raw flash image (.bin or a full dump).\n"
            "This container holds the app at 0x%X, not 0x%X, so container "
            "offsets are not flash addresses. Patch the whole file instead."
            % (app_start, FLASH_BASE)
        )

    diff = [i for i in range(len(raw)) if raw[i] != out[i]]
    if not diff:
        return []
    sectors = sorted({i & ~(SECTOR - 1) for i in diff})

    d = os.path.dirname(prefix)
    if d:
        os.makedirs(d, exist_ok=True)

    print("changed bytes: %d, in %d sector(s) of 0x%X\n" % (len(diff), len(sectors), SECTOR))

    written = []
    for s in sectors:
        path = "%s_%06X.bin" % (prefix, s)
        with open(path, "wb") as f:
            f.write(out[s : s + SECTOR])
        n = sum(1 for i in diff if s <= i < s + SECTOR)
        print("  flash 0x%06X-0x%06X  %d byte(s) changed  -> %s" % (s, s + SECTOR - 1, n, path))
        written.append((s, path))

    print("\njl-uboot-tool commands:\n")
    for s, path in written:
        print("  erase 0x%06X 0x%X" % (s, SECTOR))
        print("  write 0x%06X %s" % (s, path))
    print("\nread back to verify:\n")
    for s, path in written:
        print("  read 0x%06X 0x%X verify_%06X.bin" % (s, SECTOR, s))
    return written


_MODE_HELP = """\
1 = TID-PTT      BT mic -> TX, radio's own speaker <- RX
2 = TID-MIC      full duplex: BT mic -> TX, BT <- RX  [hardware-confirmed]
3 = stock        radio's own mic -> TX (factory default; = no patch)
4 = TID-MIC-EAR  full duplex, same as 2 in practice  [hardware-confirmed]
5 = link-class   audio-routing GPIO class  [UNTESTED]
6 = link-class   audio-routing GPIO class  [tested: no BT mic on PTT]"""

_PAIR_HELP = "\n".join(
    "  --PTT2=%-7s --OD-PTT=%-7s%s" % (c[0], c[1], "  (stock)" if c == ("PTT2", "OD-PTT") else "")
    for c in PF_COMBO_PATCHES)

DEFAULT_LINE = ("--bluetooth-mode 4 --PTT=BT-PTT --PTT2=PTT2 --OD-PTT=OD-PTT")


def _action_type(opt):
    def f(value):
        return normalize_action(value, opt)
    return f


class _Formatter(argparse.RawDescriptionHelpFormatter):
    """Keeps the explicit newlines in the epilog AND in individual option
    help strings, so the mode / action lists render one per line."""

    def _split_lines(self, text, width):
        if "\n" in text:
            return text.splitlines()
        return super()._split_lines(text, width)


def _canonicalize_options(parser, argv):
    """Make the option NAMES case-insensitive too (argparse only does exact
    spellings): rewrite every leading-dash token whose upper-case form is a
    known option string to the canonical spelling, e.g. --ptt -> --PTT,
    --BlUeTooth-MoDe -> --bluetooth-mode. Values are left alone (the action
    values are normalised separately by normalize_action)."""
    by_upper = {}
    for action in parser._actions:
        for opt in action.option_strings:
            by_upper.setdefault(opt.upper(), opt)
    out = []
    for tok in argv:
        if tok.startswith("-") and not tok.startswith("---"):
            flag, sep, value = tok.partition("=")
            canon = by_upper.get(flag.upper())
            if canon is not None:
                tok = canon + sep + value
        out.append(tok)
    return out


def main():
    global PATCHES
    ap = argparse.ArgumentParser(
        description="Patch H3 Plus firmware: any-name Bluetooth duplex and "
        "configurable PTT / PTT2 / OD PTT key actions.",
        epilog="DEFAULTS - running with no options is exactly:\n\n"
        "    " + DEFAULT_LINE + "\n\n"
        "  i.e. any Bluetooth headset is treated as a duplex speaker-mic\n"
        "  (mode 4), the main PTT key transmits the headset's Bluetooth mic\n"
        "  while one is linked (the radio's own mic otherwise), and the two\n"
        "  PF menu options PTT2 / OD PTT keep their stock behaviour.\n\n"
        "Option names and action values are matched case-insensitively;\n"
        "BT-PTT / OD-PTT may also be written BTPTT / ODPTT / BT_PTT / OD_PTT.",
        formatter_class=_Formatter,
    )
    ap.add_argument("src", help="input .fw / .bin (e.g. FW/TD-H3-PlusV1.0.50.fw)")
    ap.add_argument("dst", nargs="?", help="output file (same container type as src)")
    ap.add_argument("--show", action="store_true", help="report current state and exit")
    ap.add_argument(
        "--only",
        choices=sorted(PATCHES),
        action="append",
        help="apply only this internal patch (repeatable, for experts / "
        "inspection); the default is %s plus the key patches implied by the "
        "action options below. When --only is given, the default --PTT=BT-PTT "
        "is NOT added unless --PTT is also given explicitly"
        % ", ".join(DEFAULT_PATCHES),
    )
    ap.add_argument(
        "--bluetooth-mode", "--bt", "-b",
        dest="bluetooth_mode",
        type=int,
        choices=sorted(DUPLEX_STATES),
        default=4,
        help="what a connected Bluetooth headset whose name the radio does "
        "not recognise (anything but TID-PTT / TID-MIC / TID-MIC-EAR) does. "
        "Default: 4 (hardware-confirmed).\n" + _MODE_HELP,
    )
    ap.add_argument(
        "--PTT",
        dest="PTT",
        type=_action_type("--PTT"),
        default=None,
        metavar="ACTION",
        help="what the radio's MAIN PTT key does. Default: BT-PTT "
        "(hardware-confirmed).\n"
        "  PTT     stock: transmit on the current VFO (no patch)\n"
        "  BT-PTT  transmit the Bluetooth headset's mic while a headset is\n"
        "          linked, the radio's own mic otherwise\n"
        "  PTT2 / OD-PTT are not possible for the main PTT key",
    )
    ap.add_argument(
        "--PTT2",
        dest="PTT2",
        type=_action_type("--PTT2"),
        default=None,
        metavar="ACTION",
        help='what the PF menu option "PTT2" does, on every PF key assigned '
        'to it. Default: PTT2 (stock).\n'
        "  PTT2     stock: TX forced to VFO B\n"
        "  PTT      TX on the current VFO, radio mic (menu shows \"PTT\")\n"
        "  BT-PTT   transmit the Bluetooth headset's mic (menu shows \"BT PTT\")\n"
        "  BT-PTT2  Bluetooth headset's mic, TX forced to VFO B / the second\n"
        "           channel (menu shows \"BT PTT2\", HW-confirmed 2026-09-30)\n"
        "  OD-PTT   stock one-key duplex (menu shows \"OD PTT\")\n"
        "  Any action works here as long as --OD-PTT differs from it.",
    )
    ap.add_argument(
        "--OD-PTT",
        dest="OD_PTT",
        type=_action_type("--OD-PTT"),
        default=None,
        metavar="ACTION",
        help='what the PF menu option "OD PTT" does, on every PF key '
        'assigned to it. Default: OD-PTT (stock).\n'
        "  OD-PTT   stock one-key duplex\n"
        "  BT-PTT   transmit the Bluetooth headset's mic (menu shows \"BT PTT\")\n"
        "  BT-PTT2  Bluetooth headset's mic, TX forced to VFO B / the second\n"
        "           channel (menu shows \"BT PTT2\", HW-confirmed 2026-09-30)\n"
        "  PTT      TX on the current VFO, radio mic (menu shows \"PTT\")\n"
        "  PTT2     TX forced to VFO B (menu shows \"PTT2\")\n"
        "  Any action works here as long as --PTT2 differs from it.\n"
        "The two options must run DIFFERENT actions; every pair of distinct\n"
        "actions is supported, in either order:\n" + _PAIR_HELP,
    )
    ap.add_argument(
        "--conn-num",
        dest="conn_num",
        type=int,
        choices=(1, 2),
        default=None,
        help="MULTIPOINT (member of the HW-CONFIRMED E6 combo, 2026-10-08, "
        "ch. 27 SS27.11): number of Bluetooth "
        "connections the stack maintains. Stock is 1: a second device that "
        "connects EVICTS the first (hardware-confirmed, ch. 22 SS9B.6.1). "
        "2 rewrites the app's __set_user_ctrl_conn_num(1) init override to "
        "(2), asking the stack to hold two ACL links at once - e.g. a "
        "headset (HFP) plus a TID-PTT button (SPP). The app still tracks "
        "ONE remote device (RAM 0x102F0), so expect last-connected-wins "
        "for audio and mic routing. Findings ch. 22 SS9B.10.",
    )
    ap.add_argument(
        "--no-kick",
        dest="no_kick",
        action="store_true",
        help="MULTIPOINT (kick-NOP HW-confirmed 2026-10-05; E6 combo "
        "2026-10-08): disable the app's "
        "disconnect kick. The routine at 0x01E5B22A is the ONLY code that "
        "disconnects a BT device, and the app runs it before paging a "
        "second one - which is why a second device always evicts the "
        "first, even with --conn-num=2 (hardware-confirmed). Patching it "
        "to `r0 = 3; rts` (the stock no-connection return) stops all "
        "app-initiated disconnects, so a second device (e.g. a TID-PTT "
        "button joining while a headset holds HFP) may stay linked as a "
        "passive 'ghost' connection. Option A of Findings ch. 26 SS26.7: "
        "combine with --conn-num=2. SIDE EFFECTS: turning Bluetooth off "
        "and the menu disconnect no longer release the link "
        "(power-cycle instead); audio/mic routing for the second link is "
        "undefined.",
    )
    ap.add_argument(
        "--force-page-scan",
        dest="force_page_scan",
        action="store_true",
        help="MULTIPOINT (pages answered while connected, HW-observed "
        "2026-10-07; E6 combo 2026-10-08): keep page scan enabled "
        "while a link is up, so a SECOND device can connect TO the radio. "
        "With --no-kick the radio no longer evicts the first device, but "
        "it still answers no incoming pages once connected (btmon: 'Page "
        "Timeout'); the stack only re-enables page scan when "
        "is_1t2_connection() is false and the vendor's 1-to-2 scan logic "
        "in multi_bd.c is compiled EMPTY. NOP-ing the page-scan disable "
        "branch at 0x01E18B0E turns every 'disable' into an 'enable'. "
        "Option A2 of Findings ch. 26 SS26.9: combine with --no-kick and "
        "--conn-num=2. SIDE EFFECT: the radio is always connectable.",
    )
    ap.add_argument(
        "--force-role-keep",
        dest="force_role_keep",
        action="store_true",
        help="MULTIPOINT (experiment E4: FAILED standalone 2026-10-07 - role "
        "is not the trigger - but harmless in the E6 combo): accept incoming ACL "
        "links with the vendor keep-role parameter (0xAA) instead of the "
        "stock role 1 (become master). The stack task always accepts "
        "incoming ACLs (0x01E19E44 case 4); the role comes from a "
        "stack-config flag that is clear in this firmware, so the radio "
        "tries to become master of every link. When a headset already "
        "holds HFP the controller tears the second link down at the LL "
        "level ~644 ms after the page (btmon Connect Complete 0x13, ch. "
        "27); forcing keep-role is experiment E4 of the ch. 27 SS27.8 "
        "matrix - combine with --conn-num=2 --no-kick --force-page-scan. "
        "SCO setup is unaffected (it branches away before the patched "
        "test).",
    )
    ap.add_argument(
        "--no-disconnect-13",
        dest="no_disconnect_13",
        action="store_true",
        help="MULTIPOINT (E6 HW-CONFIRMED 2026-10-08: the incumbent link "
        "survives a radio-initiated join - multipoint works): disable the app's "
        "reason-0x13 disconnect executor. E3 (btmon, 2026-10-08) proved a "
        "SECOND eviction path beyond the kick: a radio-initiated headset "
        "join GRACEFULLY killed the incumbent PC SPP link (L2CAP "
        "disconnect + HCI Disconnect Complete 0x13) even with --no-kick. "
        "The executor is the call at 0x01E178CE (disconnect(handle,0x13) "
        "via 0x01E07B08) reached from the BT API dispatcher case 0x4A "
        "('disconnect current', fired by the UI 'connect selected device' "
        "flow) and stack dispatcher cmd 8/10. NOP-ing it stops all "
        "app-initiated 0x13 teardowns so the incumbent link survives the "
        "join - experiment E6 of Findings ch. 27 SS27.9: combine with "
        "--conn-num=2 --no-kick --force-page-scan. SIDE EFFECTS: menu "
        "disconnect and explicit disconnect commands no longer release "
        "links (power-cycle instead); app device state diverges from the "
        "link state.",
    )
    ap.add_argument(
        "--no-pairing-kick",
        dest="no_pairing_kick",
        action="store_true",
        help="MULTIPOINT (EXPERIMENTAL / UNTESTED): additionally NOP the "
        "app's reason-0x16 pairing disconnect-all executor (call sites "
        "0x01E21DE4 in the conn-array disconnect-all loop and 0x01E21EC4 "
        "single 0x16 disconnect, both via thunk 0x01E19492 -> 0x01E07B08). "
        "E6 showed already-paired joins no longer evict, but pairing-mode "
        "'connect' on a new device still kicks the incumbent via this path; "
        "NOP-ing it lets the radio page a new device while keeping the "
        "existing link (outgoing pages while connected are E6-proven). "
        "SIDE EFFECTS: pairing-mode teardown and 0x16 disconnect commands "
        "no longer release links; power-cycle instead. Requires the full "
        "multipoint recipe.",
    )
    ap.add_argument(
        "--no-cmd5-kill",
        dest="no_cmd5_kill",
        action="store_true",
        help="MULTIPOINT (EXPERIMENTAL / UNTESTED): NOP the bt-task cmd-5 "
        "cleanup loop's call to FUN_01e08a94 (0x01E21EF4), the sole caller "
        "site of the controller 0xCFE disconnect-by-address command "
        "(handler 0x01E0DDA4 -> executor FUN_01e091EA, reason 0x13). This "
        "is the press-time incumbent killer located 2026-10-25 (ch. 30 "
        "SS30.13 Q1): the Paired->Connect press posts cmd 5 at 0x01E61E18 "
        "(live in ALL E1-E11/F builds - E9 only killed the adjacent 0x4A "
        "post), which disconnected the incumbent at 0 s via a path touching "
        "none of the other NOP'd sites. Cmd 5 is fire-and-forget, so this "
        "NOP should not deadlock. SIDE EFFECTS: the 'connect selected "
        "device' cleanup no longer releases stale/idle links; power-cycle "
        "instead. Requires the full multipoint recipe.",
    )
    ap.add_argument(
        "--r1-conditional-kill",
        dest="r1_conditional_kill",
        action="store_true",
        help="MULTIPOINT (EXPERIMENTAL / UNTESTED): replace the cmd-5 "
        "cleanup loop's incumbent kill (0x01E21EF4) with a CALL to a "
        "50-byte predicate cave at 0x01EA7758 (ch. 30 SS30.13 R1-a). The "
        "cave kills iff the slot is stuck (handle==0), the paired list is "
        "not alive (BT-off/power-down paths keep stock behavior), or the "
        "slot's address equals the UI-selected device (phantom-repair keeps "
        "stock behavior); a DIFFERENT-device incumbent is kept, after which "
        "the page to the selected device still fires (E6-proven path). "
        "Unlike --no-cmd5-kill (F4, field-FAILED: wholesale NOP wedges the "
        "connect flow on any press) this preserves every stock cleanup "
        "function. Mutually exclusive with --no-cmd5-kill (same 4 bytes). "
        "FIELD-FAILED 2026-10-27 (freeze, ch. 30 SS30.14.6): the selection "
        "cell read at cmd-5 time is race-stale on the Paired-screen path. "
        "See --r1-walker-kill for the successor. Requires the full "
        "multipoint recipe.",
    )
    ap.add_argument(
        "--r1-walker-kill",
        dest="r1_walker_kill",
        action="store_true",
        help="MULTIPOINT R1-b (EXPERIMENTAL / UNTESTED, ch. 30 SS30.14.6): "
        "NOP the cmd-5 cleanup kill (0x01E21EF4) AND hook the walker "
        "FUN_01e60d34 page post (0x01E60DE4) with a 78-byte cave at "
        "0x01EA7758 that kills only a same-address stuck conn record "
        "(inused, mask==0, slot[0..5]==armed target [0x10E34]) before "
        "skipping one post cycle (6 s rearm), else replays the page post. "
        "At this site the target cell is FRESH (CON pump cases 8/0xb write "
        "it then call the walker synchronously) - unlike the cmd-5 site "
        "used by --r1-conditional-kill (field-FAILED). A different-device "
        "incumbent is never killed -> goal multipoint; same-device repair "
        "keeps working via the kill. Subsumes --no-cmd5-kill. Mutually "
        "exclusive with --no-cmd5-kill and --r1-conditional-kill. Requires "
        "the full multipoint recipe.",
    )
    ap.add_argument(
        "--cmd5-handle",
        dest="cmd5_handle",
        action="store_true",
        help="MULTIPOINT R1-c (EXPERIMENTAL / UNTESTED, ch. 30 SS30.14.9): "
        "re-encode the cmd-5 stuck-slot test at 0x01E21EF0 from "
        "'r1 = h[r1+0]' (mask halfword at slot+8) to 'r1 = h[r0+6]' (ACL "
        "handle at slot+6): 2 bytes 19 60 -> 09 63. Accessories (TID-PTT) "
        "keep mask==0 while LIVE, so the stock mask test makes cmd 5 kill "
        "them on every Paired->Connect press - the class-dependent evictor "
        "of E7/F3V3-B. The handle test kills only genuinely stuck records "
        "(inused, no ACL), the same liveness test ring cases 4 and 0x4a "
        "use. cmd 5 stays LIVE (no F4-style deadlock) and the kill runs on "
        "the btstack task, honouring the killer's queue-post task contract "
        "that froze R1-a/R1-b. Mutually exclusive with --no-cmd5-kill, "
        "--r1-conditional-kill and --r1-walker-kill (they disable or "
        "replace this kill). Requires the full multipoint recipe.",
    )
    ap.add_argument(
        "--cmd5-target",
        dest="cmd5_target",
        action="store_true",
        help="MULTIPOINT R1-e (EXPERIMENTAL / UNTESTED, ch. 30 SS30.14.11 "
        "+ ch. 31): targeted cmd-5 incumbent kill. Two hooks. (1) Press "
        "store: the settings-press cmd-5 post call 0x01E1792E (0x01E6ECDA) "
        "becomes a call to a 32-byte cave that first copies the selected "
        "device's BD_ADDR ([[r5]+r4+8], the same load the handler does at "
        "0x01E6ECE4) into the stack saved-target cell 0x0001A5F1, then "
        "replays the post. (2) Target kill: the cmd-5 loop's mask test "
        "19 60 81 42 (0x01E21EF0) becomes a goto to a 40-byte cave that "
        "kills a slot iff its ACL handle (slot+6) is 0 (stuck record) OR "
        "its address equals the stored target (same-device repair) - a "
        "DIFFERENT live incumbent survives, then the page to the target "
        "fires (E6-proven outgoing-join direction). Unlike --cmd5-handle "
        "(R1-c, froze: same-address page guard 0x01E16824 refuses to page "
        "an address still holding an inused record) repair works for any "
        "class, and unlike --r1-conditional-kill (R1-a, froze: selection "
        "cell race-stale at cmd-5 time) the address is captured fresh at "
        "press time in the app task. Cave sites 0x01EA77A8/0x01EA77D0. "
        "Mutually exclusive with --no-cmd5-kill, --r1-conditional-kill, "
        "--r1-walker-kill and --cmd5-handle (same cmd-5 kill). FIELD-"
        "FAILED 2026-10-30/31 without --d1-target-wait (R1-e/R1-e2: the "
        "kill is async and the page-fn GLOBAL waits read 0 on a stable "
        "link -> page posted while target record inuse -> guard 0x01E16824 "
        "refuses -> 'Connecting' hang). Combine with --d1-target-wait "
        "(R1-e3). Requires the full multipoint recipe.",
    )
    ap.add_argument(
        "--d1-target-wait",
        dest="d1_target_wait",
        action="store_true",
        help="MULTIPOINT D1 (EXPERIMENTAL / UNTESTED, ch. 31 SS30 Q6 GO "
        "recipe; R1-e3 2026-10-31): make page function FUN_01e600b4's two "
        "quiescence waits TARGET-SPECIFIC instead of GLOBAL. Three sites: "
        "LOOP A check 0x01E600DC (10 B) 'r5 = call 0x17F26; if (r5 == 128) "
        "loop' -> 'r0=r4; call 0x16824; r5=r0; if (r5 != 0) loop'; LOOP B "
        "call 0x01E6010E (4 B) 'call 0x17F26' -> 'call cave 0x01EA77F0' "
        "(6-B thunk 'r0=r4; goto 0x16824', tail call). FUN_01e16824 "
        "returns the conn-record slot pointer iff the TARGET BD_ADDR "
        "(r4) still holds an inused record, so the page waits for the "
        "target's OWN record to disappear (which the cmd-5 kill frees) "
        "instead of racing it through a ~15 ms window. The global check "
        "reads 0 for a STABLE link (E6 calibration) - that race is the "
        "root cause of the R1-e/R1-e2 field lockups. A different-address "
        "target has no record -> no wait -> GOAL orders unaffected. "
        "Designed to pair with --cmd5-target (R1-e3 = both); works "
        "standalone too (deterministic stock mask-kill repair). All three "
        "sites objdump round-trip verified. Requires the full multipoint "
        "recipe.",
    )
    ap.add_argument(
        "--incoming-mode3",
        dest="incoming_mode3",
        action="store_true",
        help="MULTIPOINT R3 (EXPERIMENTAL / UNTESTED, ch. 30 SS30.14.18-20): "
        "fix the crippled audio of the INCOMING second device. The name "
        "classifier 0x01E7EC28 (TID-PTT->1, other->3) runs ONLY on the "
        "btstack remote-name result (dispatcher FUN_01e19e44 case 7), which "
        "an incoming join never gets -> the connect-complete mode-switch tbh "
        "0x01E61270 takes the mode-1 NO-OP exit -> no SCO/audio bind (field "
        "SS30.14.17: button mic on TX, RX silent everywhere). Hook: the "
        "routing-byte load r0 = b[r6+212] (RAM 0xB464) @0x01E61270 becomes a "
        "call to a 54-byte cave @0x01EA77F6: if the byte != 1 return it "
        "(exact stock); if == 1 AND both conn records (0x1A5B8/0x1A5D4, "
        "inused = byte@slot+0x12 & 0x20 = bit29 of the slot+0xF word, read "
        "byte-wise - misaligned word loads FAULT on pi32v2) are inused, "
        "write 0xB464 = 3 and return 3 -> tbh takes the mode-3 bind call "
        "0x01E503CA(3) (P6-proven: BT mic TX + RX in earphones). Uses only "
        "r0/r1 (r1 dead: stock overwrites at 0x01E61274). Accepted caveat: a "
        "second TID-MIC-class device is also forced to 3; the goal flow is "
        "one SPP + one HFP, second device always the headset. Does NOT fix "
        "the once-per-boot incoming re-join limit (P7). No exclusivities; "
        "combine with the E7 recipe (R3). Objdump round-trip verified.",
    )
    ap.add_argument(
        "--incoming-hfp",
        dest="incoming_hfp",
        action="store_true",
        help="MULTIPOINT R4 (EXPERIMENTAL / UNTESTED, ch. 30 SS30.14.26): "
        "give the INCOMING second device its profiles. The radio only "
        "brings up HFP/SCO by dialing the profile toward the device: the "
        "outgoing page fn FUN_01e600b4 ends with "
        "user_send_cmd_prepare(1, 6, addr) = START_CONNEC_VIA_ADDR "
        "(@0x01E60114); an incoming join (headset paging the radio) never "
        "posts it -> no profile links -> the SS30.14.17 crippling (button "
        "mic on TX, RX silent). Three sites: (1) hook the routing-byte load "
        "@0x01E61270 (same site as --incoming-mode3, MUTUALLY EXCLUSIVE) -> "
        "62-byte cave @0x01EA77F6: if byte == 1 AND both conn records "
        "inused -> post user_send_cmd_prepare(1, 6, joining_addr) with the "
        "addr ptr from [sp+20] (the mode-3 arm's own [sp+16] slot), then "
        "return the byte UNCHANGED (stock mode-1 tbh continues, no forced "
        "bind, far path never entered); (2) NOP the cmd-1 handler's "
        "is_1t2_connection bail @0x01E17A2A (it rejects cmd 1 exactly when "
        "2 links are up = our case). R3 lesson applied: NO forced routing "
        "byte this time - the profile links are made to exist instead. "
        "Combine with the E7 recipe. Objdump round-trip verified.",
    )
    ap.add_argument(
        "--incoming-redial",
        dest="incoming_redial",
        action="store_true",
        help="MULTIPOINT R5 (EXPERIMENTAL / UNTESTED, ch. 30 SS30.14.29-31): "
        "turn the INCOMING second device into an OUTGOING dial so its "
        "HFP/SCO profiles come up. R4 (FIELD-FAILED SS30.14.28) proved "
        "cmd 1 replayed for an already-connected ACL no-ops at the "
        "same-address page guard 0x01E16824; R3 (SS30.14.23) proved a "
        "forced routing byte binds nothing without SCO. R5: hook the "
        "routing-byte load @0x01E61270 (same site as --incoming-mode3/"
        "--incoming-hfp, MUTUALLY EXCLUSIVE) -> 174-byte cave @0x01EA7722: "
        "if byte == 1 AND both conn records inused, copy the joining "
        "BD_ADDR ([sp+20]) byte-wise into the stack re-dial mailbox "
        "0x0001A5F1 (ODD cell - word accesses FAULT), then HCI-Disconnect "
        "the joiner (find-conn 0x01E17420 -> 0x01E07B08(handle,0x13)); "
        "the dispatcher event-0 epilogue 0x01E2232E OR-folds the mailbox "
        "and posts cmd 1 (0x01E21E46) = radio-originated dial, the "
        "E6/P6-proven profile path. Mailbox stays armed (stock reconnect "
        "follows; P7 bonus); teardown sentinel 0xF0 + mailbox==addr sets "
        "byte := 3 (mode-3 local enablers). Loop guard: mailbox already "
        "== joiner -> untouched. NO cmd-1 bail NOP needed (at redial "
        "time links=1 < conn_num=2). Cave ends exactly at the cmd5tcave "
        "boundary 0x01EA77D0; mutually exclusive with --gate-close/"
        "--r1-conditional-kill/--r1-walker-kill/--cmd5-target (shared "
        "cave run). Combine with the E7 recipe. Objdump round-trip "
        "verified.",
    )
    ap.add_argument(
        "--redial-bind",
        dest="redial_bind",
        action="store_true",
        help="MULTIPOINT R6a (EXPERIMENTAL / UNTESTED, ch. 30 SS30.14.34-"
        "35): requires --incoming-redial. R5 field-FAILED because the "
        "stack-originated redial's connect-complete hit the cave's loop "
        "guard and returned with the routing byte UNCHANGED (mode 1 = "
        "no-op, SS30.14.34: chain sound, wall = app binding). R6a "
        "retargets that one branch (cave +73: 0x41->0x44) from RET to "
        "DONE, which stamps byte := 3 at the exact instant a profile-"
        "complete HFP link to the joined device exists (R3 failed "
        "because it stamped with no profiles present). One byte of the "
        "R5 cave; same hook, same window.",
    )
    ap.add_argument(
        "--redial-current",
        dest="redial_current",
        action="store_true",
        help="MULTIPOINT R6b (EXPERIMENTAL / UNTESTED, ch. 30 SS30.14.37): "
        "requires --incoming-redial; replaces --redial-bind. R6a field-"
        "FAILED: stamping routing byte 3 at the redial connect-complete "
        "binds nothing (mode-3 tbh = enable/state path; the real bind asks "
        "the STACK current-device record, is_current_device() 0x01E184D6: "
        "valid = bit14 of dword 0xBF39, BD_ADDR = 0xBF41..46 - only a "
        "radio-originated dial fills it). R6b branches the same loop-guard "
        "(cave +72: 0x70 0x41 -> 0x10 0x52) to a new 90 B window at "
        "0x01EA77D0: zero the re-dial mailbox 0x1A5F1..F6 (fixes R6a's S5 "
        "repair-press regression, releases the P7 stuck record), copy the "
        "joiner [sp+20] -> 0xBF41..46, set b[0xBF3A] |= 0x40, then post "
        "user_send_cmd_prepare(6 = READ_REMOTE_NAME, 6, [sp+20]) - the "
        "name result reaches the btstack dispatcher (0x01E19E5E tbh event 5 "
        "-> 0x1A106 -> ops[0xBF48+4]) = classifier 0x01E7EC28, which "
        "unconditionally self-stamps b[0xB464] := 3 (Jabra = default name). "
        "Routing byte untouched at the tbh; classification lands ~100 ms "
        "later with a live HFP link.",
    )
    ap.add_argument(
        "--redial-bind2",
        dest="redial_bind2",
        action="store_true",
        help="MULTIPOINT R7 (EXPERIMENTAL / UNTESTED, ch. 30 SS30.14.41): "
        "requires --incoming-redial; replaces --redial-current (R6b "
        "field-FAILED: name replay bound nothing + S4 freeze). Phase A "
        "decoded the real bind: bt-task loop FUN_01e60e44 event 0xB -> "
        "block 0x01E61292 (is_current_device gate, state 0x10E00 |= 5, "
        "FUN_01e07ff6(3), 500 ms timer, post stack cmd 0x1E). Its poster "
        "lives in the precompiled btstack, so R7 jumps into the block "
        "directly: same guard branch (cave +72: 0x70 0x41 -> 0x10 0x52) "
        "into 0x01EA77D0, whose first 74 B are R6b's (zero mailbox "
        "0x1A5F1, joiner -> 0xBF41..46 + b[0xBF3A] |= 0x40 = the current-"
        "device record the bind gate demands), then stamp routing byte "
        "b[0xB464] := 3, synthesize the payload [sp+12] = [sp+16] = joiner "
        "addr (self-copy harmless) and goto 0x01E61292 - the STOCK bind "
        "block runs synchronously in the bt-task loop, the exact aftermath "
        "of an app-originated connect (the only flow ever observed "
        "binding audio, S5b/P6). Name replay dropped.",
    )

    ap.add_argument(
        "--redial-appswap",
        dest="redial_appswap",
        action="store_true",
        help="MULTIPOINT R8 (EXPERIMENTAL / UNTESTED, ch. 30 SS30.14.47): "
        "requires --incoming-redial; replaces --redial-bind2 (R7 "
        "field-FAILED: stock bind block ran, audio never bound). Statics: "
        "the app device record _DAT_00010372 (0x102F0+0x82 handle) is "
        "written ONLY by the app 0x3e connect-complete sink FUN_01e5af40; "
        "the stack-originated redial never delivers it, so the app audio "
        "path kept a stale/zero handle and cmd 0x1E bound nothing. R8 = R7 "
        "+ app-slot swap: same 74 B prefix, then call 0x01E16E0E (current "
        "conn-record handle), guard if (r0 == 0) skip, r3 = 0x102F0, "
        "h[r3+130] = r0 (stamp joiner handle into the app record), then "
        "R7's bind tail (b[0xB464] := 3, payload synth, goto 0x01E61292). "
        "106 B window 0x01EA77D0..0x01EA783A, every byte verified against "
        "the upstream oracle table.",
    )

    ap.add_argument(
        "--led-probe",
        dest="led_probe",
        action="store_true",
        help="LED DEBUG PROBE (ch. 36 v3): paints the LED state bytes "
        "RAM 0xB301..0xB307 all-ON and calls the vendor renderer "
        "0x01EB70CE (bit-bang lib relocated to RAM 0x0 at boot) at EVERY "
        "key-0x2A TX start (PTT / PTT2 / BT-PTT), then resumes the stock "
        "TX-start path unchanged. Requires a "
        "BT-PTT2 action (reuses its cave: 4 B handler-tail redirect + 44 B "
        "fire routine @0x01EA7722, task context). Use as an on-hardware "
        "execution marker for statically-predicted code paths.",
    )

    ap.add_argument(
        "--serial-hello",
        dest="serial_hello",
        action="store_true",
        help="USB CDC LOGGER (ch. 43 v2): send 'Hello\\n' over "
        "/dev/ttyACM0 (USB CDC ACM bulk-IN) on a plain-PTT-action press, "
        "'Hello BT-PTT\\n' on BT-PTT and 'Hello BT-PTT2\\n' on BT-PTT2. "
        "Calls the image's own cdc_write_data 0x01E5BEF2 from the standby "
        "TX-start entry 0x01E794A2 (4 B goto32 hook) and the TAIL_VFO "
        "redirect; 123 B cave @0x01EA7722; instant no-op when USB is off. "
        "v1 FIELD-PARTIAL: plain path confirmed, the old TX-start-tail emit "
        "locked the radio (findings/43 SS43.7); v2 UNTESTED SS43.10. "
        "Validate: `cat /dev/ttyACM0` BEFORE pressing, then press.",
    )

    ap.add_argument(
        "--nor-dump",
        dest="nor_dump",
        action="store_true",
        help="RES_NOR DUMP (ch. 44 v11.2 FULL-CHIP TASK EMITTER, UNTESTED): FULL external-NOR dump (flash 0x000000..0x1000000 = 16 MiB) over /dev/ttyACM0. Press-side stub (serial2 slot @0x01EA7722, tailvfo 0x01E75E50 redirect) arms cursor 0x1C080 + flag 0x1C084 + opens the NOR + TXes a Hello marker and RETURNS; the CDC polling-task emitter @0x01EA779E (rx2hook 0x01E717D4) streams 16 x 64 B per invocation with task-loop yields between = the EP drain runs (fixes the v10c LATCHED per-press drop, findings/44 SS44.21). REQUIRES --serial-hello (supplies serialhook 0x01E794A2; the stub REPLACES the serial2 cave - BT-PTT/BT-PTT2 presses become passthrough, variant strings dropped). Fire path = the plain-PTT-action press: build with --PTT=PTT from a stock base (findings/44 SS44.4a). The emitter hook only runs while b[0xB2DC]==1 -> capture needs a PUMP (writer sends 1 B every few ms). Closed USB port = harmless instant no-op. Capture + verify: work/ch44_nor_capture.sh.",
    )

    ap.add_argument(
        "--btlog",
        dest="btlog",
        action="store_true",
        help="BT EVENT RING LOGGER (ch. 47, UNTESTED): hooks the "
             "connect-complete routing-byte load 0x01E61270 (4 B call -> "
             "ltbh stub @0x01EA76DE in the freed BT-PTT2 bottom region) and "
             "appends [tag 0x02][routing byte] records to the RAM ring "
             "0x1C100..0x1C177 (60 x 2 B slots, u8 pointer @0x1C178) on "
             "every BT connect-complete event. REQUIRES --serial-console to "
             "read the ring (r 0x1C100 0x100). Refuses the BT-PTT2 action "
             "(pfcave state collision). Observation only - no engine.",
    )
    ap.add_argument(
        "--serial-console",
        dest="serial_console",
        action="store_true",
        help="USB CDC DEBUG CONSOLE v4 (ch. 45, UNTESTED): full-duplex peek/"
        "poke console over /dev/ttyACM0 (merges findings/43 SS43.13 ideas "
        "1+3). Binary frames on the wire (little-endian; chunks starting "
        "0x5A stay hands-off for the stock protocol): 'r'+addr4+len4 -> "
        "reply raw bytes (1..0x400, RAM/XIP); 'w'+addr4+len4+data -> RAM "
        "write (len 1..55, addr<0x01E00000) -> \"OK\\n\"; 't' -> \"OK\\n\" "
        "liveness test; other -> \"E\\n\". RX taps: scanner FUN_01e5c0ac "
        "@0x01E5C0C6 AND polling-loop task FUN_01e71734 @0x01E717D4 after "
        "cdc_read_data 0x01E5BC4A (v2 lesson: normal mode reads ONLY through "
        "the polling loop - hook A alone never fires). TX = direct blocking "
        "cdc_write_data 0x01E5BEF2 from the polling-task context (SS43.9 "
        "blocking-safe; bench gate T0). 207 B compiled-C cave "
        "@0x01EA7722 (work/ch45/, ch. 37 toolchain); v4 (2026-12-10) DROPS "
        "the 'n' BT-name capture + its classifier hook 0x01E7EC98 (~124 B) "
        "to bring the 'w' RAM-write frame back - names stay available offline "
        "from the NOR-dump BT cache @0x800000. Use the text front-end "
        "work/ch45_console.py (`read 1c000 44`, `write 1c030 deadbeef`, "
        "`test`). Mutually exclusive with every other cave-window option.",
    )

    ap.add_argument(
        "--jabra-keep",
        dest="jabra_keep",
        action="store_true",
        help="TWO-DEVICE JABRA-FIRST KEEP v18 (ch. 39 SS39.56/57, UNTESTED): "
        "direction inversion - the Jabra lands FIRST via the untouched stock "
        "boot reconnect (native audio bind: RX in the headset, S1 parity); "
        "the cave arms the vendor re-dial mailbox 0x1A5F1 with the TID-PTT "
        "address and a 3 s timer tick wakes the btstack task so the "
        "dispatcher event-0 epilogue 0x01E2232E folds the mailbox -> the "
        "vendor DEFERRED dial LANDS the button with the Jabra link up "
        "(SS39.53/56 field GOLD); the button name result then opens its "
        "SPP session (keying, JK-4-proven). CLASSIFIER HOOK 0x01E7EC98 "
        "(the ONLY authoritative write of routing byte b[0xB464], btstack "
        "task context) entry jkc = 14 B preamble (JK-3-proven: saves live "
        "r0/r4-r9/rets, body gets r0=mode, resumes 0x01E7EC9C) + body: "
        "replicates the stock store for EVERY mode; mode==3 (Jabra name "
        "result) && state 0x1C010==0 && exactly-one conn record inuse -> "
        "mailbox := BTN 6F:E5:E7:FB:12:4F + 0x1C018 := BTN + ST_ARMED + "
        "TMRADD(0, jkt, 3000) (timer FIRES from this context - JK-7-proven; "
        "DEAD from the tbh context - JK-17 SS39.56); mode==1 (button name "
        "result) && ST_ARMED -> SPP-open(0x1C018,0,0x1101) 0x01E1782C + "
        "clear (mailbox zero + ST_DONE -> tick dies, menu-Connect hijack "
        "CLOSED, VM-last clean). jkt tick (timer ctx): state!=ST_ARMED -> "
        "stop; counter 0x1C028++ ==20 (~60 s cap) -> clear + stop; else "
        "wake shot USP(1,6,mailbox) 0x01E1792E (process-now churn -> "
        "controller activity -> task wake -> fold -> LANDS) + re-arm. The "
        "tbh hook 0x01E61270 STAYS STOCK (zero connect-flow regression "
        "surface); bail/stub/redirect all stock. Requires the S1 base "
        "(--bt 4 + E7 kick-NOPs + --conn-num=2). Hand-assembled cave "
        "294 B @0x01EA7722..0x01EA7847 (window hard end 0x01EA7849; "
        "work/ch39/jk18_a.S via the upstream oracle assembler); objdump + "
        "oracle 0 ???; jl_sim work/ch39/jk18_sim.sh. Hardware UNTESTED."
    )

    ap.add_argument(
        "--bind-c",
        dest="bind_c",
        action="store_true",
        help="COMPILED-C BIND ROUTINE v4 (ch. 37 SS37.16): a DIAL-stamp "
        "hook at the dial wrapper 0x01E600B4 records every radio-dialed "
        "BD_ADDR (RAM 0x1C000); at the connect-complete tbh hook "
        "0x01E61270, when an INCOMING join arrives with routing byte 1, "
        "both conn slots live, and the joiner is NOT the last-dialed "
        "record, the routine HCI-kicks the joiner and posts the dial "
        "INNER cmd 1 DIRECTLY, USP(1,6,joiner) @0x01E1792E (v3b lesson: "
        "the wrapper preamble posts 0x4A = TID-PTT SPP killer, and the "
        "cmd-1 is_1t2 bail @0x01E17A2A drops the post in this conn-num=2 "
        "build - the bail is NOP'd at site inchfpbail, R4-proven), so the "
        "app-originated dial path binds audio clean. Compiled from "
        "work/ch37/bind4_c.c with the open pi32v2 LLVM; 290 B cave "
        "@0x01EA7722 (stamp tramp @0x01EA782A) + 4 B dial hook "
        "@0x01E600B4 + 4 B bail NOP @0x01E17A2A; statics RAM 0x1C000. "
        "Shares the tbh hook and the cave run with the gate/R1/R3-R8/"
        "led-probe options; UNTESTED (verdict SS37.17).",
    )
    ap.add_argument(
        "--no-cleanup-kick",
        dest="no_cleanup_kick",
        action="store_true",
        help="MULTIPOINT (EXPERIMENTAL / UNTESTED): additionally NOP the "
        "three remaining 0x13-capable disconnect executors that call the "
        "wrapper 0x01E07B08 via thunk 0x01E19492: 0x01E19AD0 (stack event "
        "handler, variable reason from message), 0x01E19B14 (subtype-0x73 "
        "orphan-ACL cleanup) and 0x01E20AB2 (profile-record cleanup in "
        "FUN_01e20962). V2b evidence: with E7 flashed and readback-"
        "verified, Paired->TID-PTT->Connect still evicted the PC incumbent "
        "with reason 0x13, so the kick runs through one of these (ch. 27 "
        "SS 27.13/27.14; experiment E8, UNTESTED). SIDE EFFECTS: orphan "
        "and profile cleanup paths no longer release links; power-cycle "
        "instead. Requires the full multipoint recipe.",
    )
    ap.add_argument(
        "--no-l2cap-teardown",
        dest="no_l2cap_teardown",
        action="store_true",
        help="MULTIPOINT (EXPERIMENTAL / UNTESTED): stop the app's L2CAP "
        "channel-close (the eviction layer that survived E6/E7/E8). NOPs "
        "the three user_send_cmd_prepare(0x4a) posts: 0x01E61E22 in the "
        "Paired->Connect UI handler (unconditional), 0x01E60188 in the "
        "routing-mode setter (mode change while a link is active) and "
        "0x01E4F804 in FUN_01e4f652 (AT/SPP command dispatcher; found by "
        "the F3-B full-census re-audit 2026-10-24 - the press-time evictor "
        "that survived the other two NOPs). 0x4a "
        "runs l2cap_disconnect_all_channel(): it forces every open L2CAP "
        "channel to state 0xd and pumps l2cap_run, which sends the L2CAP "
        "Disconnection Request seen in the E8 capture while the HCI-level "
        "kicks were already dead (ch. 27 SS 27.15; experiment E9, "
        "UNTESTED). The outgoing page still happens (connect-pending bit "
        "and the 0xc/0xe/0x12/5 posts remain). SIDE EFFECTS: the app never "
        "tears down L2CAP/RFCOMM channels on these flows; stale channels "
        "persist until power-cycle. Requires the full multipoint recipe.",
    )
    ap.add_argument(
        "--no-spp-close",
        dest="no_spp_close",
        action="store_true",
        help="MULTIPOINT (EXPERIMENTAL / UNTESTED): no-op the app "
        "spp_channel_disconnect() entry (0x01E173EC) — the primitive that "
        "sent the E8/E9 L2CAP Disconnection Requests against the incumbent "
        "SPP channel (SPP control block 0x1A740, live CID at [cb+2] forced "
        "to state 0xd via l2cap_disconnect -> l2cap_run). E9 evidence: both "
        "0x4a posters NOP-ed, the close STILL happened; root cause = the "
        "single-SPP-session chokepoint spp_connect (0x01E1750c) closes the "
        "incumbent CID then retries, plus the 0xB DISCONN_SDP_MASTER path. "
        "Entry no-op mov r0,#0; rts; outgoing page unaffected; pairing flow "
        "unchanged. SIDE EFFECTS: stale SPP sessions until power-cycle. "
        "NEXT WALL: single SPP session — a second SPP device may not bind "
        "(ch. 27 SS 27.16; experiment E10, UNTESTED). Requires the full "
        "multipoint recipe.",
    )
    ap.add_argument(
        "--no-l2cap-disconnect",
        dest="no_l2cap_disconnect",
        action="store_true",
        help="MULTIPOINT (EXPERIMENTAL / UNTESTED): the L2CAP-level kill "
        "of the channel-close eviction (the layer that survived E6-E10). "
        "NOPs the `je r11,#0x4a` dispatch branch at 0x01E17974 (code 0x4a "
        "-> default no-op for EVERY caller, incl. posters E9 missed) and "
        "entry-no-ops l2cap_disconnect() at 0x01E173D0 (early return "
        "`r0=[sp+12]; rts` - callers ignore the value, E11-confirmed - "
        "kills all direct callers incl. the four SPP-state-machine sites). "
        "E10 evidence: with --no-spp-close and both 0x4a posters NOP-ed, "
        "Paired->Connect still closed ALL channels on the PC link (two "
        "L2CAP Disconnection Requests, CIDs 64+65) - the all-channel walk "
        "bypasses spp_channel_disconnect (ch. 27 SS 27.17; experiment E11). "
        "SIDE EFFECTS: the app can never tear down any L2CAP channel; "
        "stale channels persist until power-cycle. Requires the full "
        "multipoint recipe.",
    )
    ap.add_argument(
        "--gate-close",
        dest="gate_close",
        action="store_true",
        help="MULTIPOINT (EXPERIMENTAL / UNTESTED, ch.30 F3): CONDITIONAL "
        "version of --no-spp-close/--no-l2cap-disconnect. spp_channel_"
        "disconnect() and l2cap_disconnect() entries jump to code-cave "
        "stubs that return 0 (skip the close) ONLY while the press-window "
        "page-pending flag (RAM 0x1A662 bit 7, set by the menu Connect "
        "press, cleared by the no-connection timeout) is set; every other "
        "close runs stock. E11 proved these two entries are the whole "
        "evictor, but its unconditional NOPs deadlocked the app "
        "(ch. 27 SS 27.19); the gate keeps normal teardown intact. The "
        "flag is sticky after a successful connect: closes stay skipped "
        "until BT-off/power-cycle. Mutually exclusive with --no-spp-close "
        "and --no-l2cap-disconnect (same entry bytes). ch. 30 SS 30.11.",
    )
    ap.add_argument(
        "--sectors",
        metavar="PREFIX",
        help="also export the changed 4 KiB flash sectors as PREFIX_<addr>.bin "
        "with jl-uboot-tool commands (raw .bin / dump only)",
    )
    args = ap.parse_args(_canonicalize_options(ap, sys.argv[1:]))

    ptt_action = args.PTT if args.PTT is not None else DEFAULT_ACTIONS["PTT"]
    a7 = args.PTT2 if args.PTT2 is not None else DEFAULT_ACTIONS["PTT2"]
    a8 = args.OD_PTT if args.OD_PTT is not None else DEFAULT_ACTIONS["OD-PTT"]

    if ptt_action not in PTT_KEY_PATCHES:
        raise SystemExit(
            "--PTT=%s is not possible: the main PTT key has only its stock "
            "action (PTT) or the Bluetooth-mic action (BT-PTT); the PF menu "
            "executor that runs PTT2 / BT-PTT2 / OD PTT is not reachable "
            "from it."
            % ptt_action
        )
    validate_pf_combo(a7, a8)
    if args.gate_close and (args.no_spp_close or args.no_l2cap_disconnect):
        raise SystemExit(
            "--gate-close rewrites the same function entries as "
            "--no-spp-close / --no-l2cap-disconnect (0x01E173EC / "
            "0x01E173D0); pick the conditional gate OR the unconditional "
            "no-ops, not both."
        )
    if args.r1_conditional_kill and args.no_cmd5_kill:
        raise SystemExit(
            "--r1-conditional-kill and --no-cmd5-kill both rewrite the "
            "same 4 bytes at 0x01E21EF4 (call -> cave vs NOP); pick the "
            "conditional predicate OR the wholesale NOP, not both."
        )
    if args.r1_walker_kill and (args.no_cmd5_kill or args.r1_conditional_kill):
        raise SystemExit(
            "--r1-walker-kill subsumes --no-cmd5-kill (it NOPs the cmd-5 "
            "kill itself) and uses the same cave region 0x01EA7758 as "
            "--r1-conditional-kill; pick one R1 variant."
        )
    if args.cmd5_handle and (args.no_cmd5_kill or args.r1_conditional_kill
                             or args.r1_walker_kill or args.cmd5_target):
        raise SystemExit(
            "--cmd5-handle fixes the cmd-5 kill's stuck test; "
            "--no-cmd5-kill / --r1-conditional-kill / --r1-walker-kill / "
            "--cmd5-target disable or replace that kill outright - pick "
            "one variant."
        )
    if args.cmd5_target and (args.no_cmd5_kill or args.r1_conditional_kill
                             or args.r1_walker_kill):
        raise SystemExit(
            "--cmd5-target rewrites the cmd-5 kill test itself; "
            "--no-cmd5-kill / --r1-conditional-kill / --r1-walker-kill "
            "disable or replace that kill - pick one variant."
        )
    _tbh_picks = [n for n, v in (("--incoming-mode3", args.incoming_mode3),
                                 ("--incoming-hfp", args.incoming_hfp),
                                 ("--incoming-redial", args.incoming_redial))
                  if v]
    if len(_tbh_picks) > 1:
        raise SystemExit(
            "%s all hook the routing-byte load 0x01E61270; pick one "
            "(R5 --incoming-redial is the current experiment)."
            % " and ".join(_tbh_picks)
        )
    if args.incoming_redial and (args.gate_close or args.r1_conditional_kill
                                 or args.r1_walker_kill or args.cmd5_target):
        raise SystemExit(
            "--incoming-redial's cave occupies the 0x01EA7722 code-cave "
            "run shared by --gate-close/--r1-conditional-kill/"
            "--r1-walker-kill/--cmd5-target; they cannot be combined."
        )
    if args.redial_bind and not args.incoming_redial:
        raise SystemExit(
            "--redial-bind modifies the --incoming-redial cave (R6a); "
            "pass --incoming-redial too."
        )
    if args.redial_current and not args.incoming_redial:
        raise SystemExit(
            "--redial-current modifies the --incoming-redial cave (R6b) "
            "and adds its CUR window; pass --incoming-redial too."
        )
    if args.redial_current and args.redial_bind:
        raise SystemExit(
            "--redial-current (R6b) and --redial-bind (R6a) both retarget "
            "the --incoming-redial loop guard; pick one."
        )
    if args.redial_current and args.d1_target_wait:
        raise SystemExit(
            "--redial-current's CUR window (0x01EA77D0..0x01EA782A) "
            "contains the D1 slot-check thunk cave (0x01EA77F0); they "
            "cannot be combined."
        )
    if args.redial_bind2 and not args.incoming_redial:
        raise SystemExit(
            "--redial-bind2 modifies the --incoming-redial cave (R7) "
            "and adds its bind window; pass --incoming-redial too."
        )
    if args.redial_bind2 and (args.redial_bind or args.redial_current):
        raise SystemExit(
            "--redial-bind2 (R7), --redial-bind (R6a) and --redial-current "
            "(R6b) all retarget the --incoming-redial loop guard; pick one."
        )
    if args.redial_bind2 and args.d1_target_wait:
        raise SystemExit(
            "--redial-bind2's bind window (0x01EA77D0..0x01EA782A) "
            "contains the D1 slot-check thunk cave (0x01EA77F0); they "
            "cannot be combined."
        )
    if args.redial_appswap and not args.incoming_redial:
        raise SystemExit(
            "--redial-appswap modifies the --incoming-redial cave (R8) "
            "and adds its CUR window; pass --incoming-redial too."
        )
    if args.redial_appswap and (args.redial_bind or args.redial_current
                                or args.redial_bind2):
        raise SystemExit(
            "--redial-appswap (R8), --redial-bind2 (R7), --redial-bind "
            "(R6a) and --redial-current (R6b) all retarget the "
            "--incoming-redial loop guard; pick one."
        )
    if args.redial_appswap and args.d1_target_wait:
        raise SystemExit(
            "--redial-appswap's window (0x01EA77D0..0x01EA783A) contains "
            "the D1 slot-check thunk cave (0x01EA77F0); they cannot be "
            "combined."
        )
    if args.led_probe and args.PTT2 != "BT-PTT2" and args.OD_PTT != "BT-PTT2":
        raise SystemExit(
            "--led-probe rides on the BT-PTT2 cave (handler-tail redirect); "
            "pass --PTT2=BT-PTT2 or --OD-PTT=BT-PTT2 too."
        )
    if args.led_probe and (args.incoming_redial or args.incoming_mode3
                           or args.incoming_hfp or args.cmd5_target
                           or args.gate_close or args.r1_conditional_kill
                           or args.r1_walker_kill or args.d1_target_wait
                           or args.serial_hello):
        raise SystemExit(
            "--led-probe's fire routine (0x01EA7722..0x01EA774E) overlaps "
            "the gate/R1/redial cave windows; they cannot be combined."
        )
    if args.serial_hello and (args.led_probe or args.bind_c or args.jabra_keep
                              or args.incoming_redial or args.incoming_mode3
                              or args.incoming_hfp or args.cmd5_target
                              or args.gate_close or args.r1_conditional_kill
                              or args.r1_walker_kill or args.d1_target_wait):
        raise SystemExit(
            "--serial-hello's cave (0x01EA7722..0x01EA779C) overlaps the "
            "gate/R1/R3-R8/bind-c/led-probe/jabra-keep windows; they cannot "
            "be combined."
        )
    if args.nor_dump and not args.serial_hello:
        raise SystemExit(
            "--nor-dump v11 reuses the --serial-hello hooks (serialhook "
            "0x01E794A2, tailvfo 0x01E75E50) and the serial2 cave slot; "
            "pass --serial-hello too."
        )
    if args.nor_dump and (args.redial_appswap or args.redial_bind
                          or args.redial_current or args.redial_bind2
                          or args.incoming_redial or args.incoming_mode3
                          or args.incoming_hfp):
        raise SystemExit(
            "--nor-dump's caves (0x01EA7722..0x01EA7849) overlap the "
            "R5-R8 redial/appswap cave windows; they cannot be combined."
        )
    if args.bind_c and (args.incoming_redial or args.incoming_mode3
                        or args.incoming_hfp or args.cmd5_target
                        or args.gate_close or args.r1_conditional_kill
                        or args.r1_walker_kill or args.d1_target_wait
                        or args.led_probe or args.serial_hello):
        raise SystemExit(
            "--bind-c shares the tbh hook 0x01E61270 and the cave run "
            "0x01EA7722..0x01EA7844 with the gate/R1/R3-R8/led-probe "
            "options; they cannot be combined."
        )
    if args.jabra_keep and (args.bind_c or args.incoming_redial
                            or args.incoming_mode3 or args.incoming_hfp
                            or args.cmd5_target or args.gate_close
                            or args.r1_conditional_kill
                            or args.r1_walker_kill or args.d1_target_wait
                            or args.led_probe or args.redial_bind
                            or args.redial_current or args.redial_bind2
                            or args.redial_appswap or args.serial_hello):
        raise SystemExit(
            "--jabra-keep shares the tbh hook 0x01E61270 and the cave run "
            "0x01EA7722..0x01EA7844 with the gate/R1/R3-R8/bind-c/led-probe "
            "options; they cannot be combined."
        )
    if args.serial_console and (args.serial_hello or args.nor_dump
                                or args.led_probe or args.bind_c
                                or args.jabra_keep or args.incoming_redial
                                or args.incoming_mode3 or args.incoming_hfp
                                or args.cmd5_target or args.gate_close
                                or args.r1_conditional_kill
                                or args.r1_walker_kill
                                or args.d1_target_wait or args.redial_bind
                                or args.redial_current
                                or args.redial_bind2
                                or args.redial_appswap):
        raise SystemExit(
            "--serial-console's cave (0x01EA7722..0x01EA77F1), its RX taps "
            "(0x01E5C0C6/0x01E717D4) overlap "
            "the hello/nor-dump/gate/R1/R3-R8/bind-c/led-probe/jabra-keep "
            "windows; they cannot be combined."
        )

    if args.btlog:
        if not args.serial_console:
            raise SystemExit(
                "--btlog requires --serial-console: the ring logger's only "
                "readout is the console r-command (ring @0x1C100, pointer "
                "@0x1C178)."
            )
        if "BT-PTT2" in (ptt_action, a7, a8):
            raise SystemExit(
                "--btlog refuses the BT-PTT2 action: its press/release "
                "handler occupies the same bottom cave region (0x01EA76DE, "
                "pfcave bt2 state) as the logger stubs."
            )

    PATCHES = build_patches(args.bluetooth_mode, a7, a8, args.conn_num,
                            args.no_kick, args.force_page_scan,
                            args.force_role_keep, args.no_disconnect_13,
                            args.no_pairing_kick, args.no_cleanup_kick,
                            args.no_l2cap_teardown, args.no_spp_close,
                            args.no_l2cap_disconnect, args.gate_close,
                            args.no_cmd5_kill, args.r1_conditional_kill,
                            args.r1_walker_kill, args.cmd5_handle,
                            args.cmd5_target, args.d1_target_wait,
                            args.incoming_mode3,
                            args.incoming_hfp,
                            args.incoming_redial, args.redial_bind,
                            args.redial_current, args.redial_bind2,
                            args.redial_appswap, args.led_probe,
                            args.bind_c, args.jabra_keep,
                             args.serial_hello, args.nor_dump,
                             args.serial_console, args.btlog)

    raw, app, app_start = load_app(args.src)
    print("source: %s (%d bytes)" % (args.src, len(raw)))
    print(
        "app region: container 0x%X-0x%X, flash 0x%X, chipkey 0x%04X\n"
        % (app_start, app_start + APP_LEN, FLASH_BASE, CHIPKEY)
    )
    extra = ""
    if args.conn_num is not None:
        extra += " --conn-num=%d (multipoint)" % args.conn_num
    if args.no_kick:
        extra += " --no-kick (multipoint)"
    if args.force_page_scan:
        extra += " --force-page-scan (multipoint)"
    if args.force_role_keep:
        extra += " --force-role-keep (multipoint)"
    if args.no_disconnect_13:
        extra += " --no-disconnect-13 (multipoint)"
    if args.no_pairing_kick:
        extra += " --no-pairing-kick (multipoint)"
    if args.no_cleanup_kick:
        extra += " --no-cleanup-kick (multipoint)"
    if args.no_l2cap_teardown:
        extra += " --no-l2cap-teardown (multipoint)"
    if args.no_spp_close:
        extra += " --no-spp-close (multipoint)"
    if args.no_l2cap_disconnect:
        extra += " --no-l2cap-disconnect (multipoint)"
    if args.gate_close:
        extra += " --gate-close (multipoint F3)"
    if args.no_cmd5_kill:
        extra += " --no-cmd5-kill (multipoint F4)"
    if args.r1_conditional_kill:
        extra += " --r1-conditional-kill (multipoint R1-a)"
    if args.r1_walker_kill:
        extra += " --r1-walker-kill (multipoint R1-b)"
    if args.cmd5_handle:
        extra += " --cmd5-handle (multipoint R1-c)"
    if args.incoming_hfp:
        extra += " --incoming-hfp (multipoint R4)"
    if args.incoming_redial:
        extra += " --incoming-redial (multipoint R5)"
    if args.redial_bind:
        extra += " --redial-bind (multipoint R6a)"
    if args.redial_current:
        extra += " --redial-current (multipoint R6b)"
    if args.redial_bind2:
        extra += " --redial-bind2 (multipoint R7)"
    if args.redial_appswap:
        extra += " --redial-appswap (multipoint R8)"
    if args.led_probe:
        extra += " --led-probe (LED debug probe, ch. 36)"
    if args.serial_hello:
        extra += " --serial-hello (USB CDC serial Hello, ch. 43)"
    if args.nor_dump:
        extra += " --nor-dump (res_nor dump on PTT, ch. 44)"
    if args.serial_console:
        extra += " --serial-console (USB CDC debug console, ch. 45)"
        if args.btlog: extra += " --btlog (BT event ring logger, ch. 47)"
    if args.bind_c:
        extra += " --bind-c (compiled-C bind routine, ch. 37)"
    print("configuration: --bluetooth-mode %d --PTT=%s --PTT2=%s --OD-PTT=%s%s\n"
          % (args.bluetooth_mode, ptt_action, a7, a8, extra))

    if args.show or not (args.dst or args.sectors):
        show(app)
        if not (args.dst or args.sectors) and not args.show:
            print("No output file given; nothing written.")
        return 0

    before = bytes(app)
    if args.only:
        wanted = list(args.only)
        if args.PTT is not None:
            wanted += PTT_KEY_PATCHES[ptt_action]
        if args.PTT2 is not None or args.OD_PTT is not None:
            wanted += pf_combo_patches(a7, a8)
    else:
        wanted = list(DEFAULT_PATCHES)
        wanted += PTT_KEY_PATCHES[ptt_action]
        wanted += pf_combo_patches(a7, a8)
    if args.conn_num is not None:
        wanted += ["connum"]
    if args.no_kick:
        wanted += ["nokick"]
    if args.force_page_scan:
        wanted += ["pagescan"]
    if args.force_role_keep:
        wanted += ["rolekeep"]
    if args.no_disconnect_13:
        wanted += ["disc13"]
    if args.no_pairing_kick:
        wanted += ["pairkickall", "pairkickone"]
    if args.no_cleanup_kick:
        wanted += ["cleanupkickvar", "cleanupkickorphan", "cleanupkickprof"]
    if args.no_l2cap_teardown:
        wanted += ["l2capteardownui", "l2capteardownmode", "l2capteardownapp"]
    if args.no_spp_close:
        wanted += ["sppclose"]
    if args.no_l2cap_disconnect:
        wanted += ["l2capdiscbranch", "l2capdiscentry"]
    if args.gate_close:
        wanted += ["gatespptramp", "gatel2captramp", "gatecave"]
    if args.no_cmd5_kill:
        wanted += ["cmd5kill"]
    if args.r1_conditional_kill:
        wanted += ["r1condkill", "r1cave"]
    if args.r1_walker_kill:
        wanted += ["cmd5kill", "r1condkill", "r1bhook", "r1bcave"]
    if args.cmd5_handle:
        wanted += ["cmd5handle"]
    if args.cmd5_target:
        wanted += ["presstore", "presstcave", "cmd5target", "cmd5tcave"]
    if args.d1_target_wait:
        wanted += ["d1wait1", "d1wait2", "d1thunk"]
    if args.incoming_mode3:
        wanted += ["incmode3", "incmode3cave"]
    if args.incoming_hfp:
        wanted += ["inchfp", "inchfpcave", "inchfpbail"]
    if args.incoming_redial:
        wanted += ["inchrdl", "inchrdlcave"]
    if args.redial_current:
        wanted += ["inchrdlcurcave"]
    if args.redial_bind2:
        wanted += ["inchrdlcurcave"]
    if args.redial_appswap:
        wanted += ["inchrdlcurcave"]
    if args.led_probe:
        wanted += ["ledprobefire"]
    if args.serial_hello:
        wanted += ["serialcave", "serialtail", "serialhook"]
    if args.nor_dump:
        wanted += ["nordumpcave", "rx2hook"]
    if args.serial_console:
        wanted += ["concave", "rxhook", "rx2hook"]
    if args.btlog:
        wanted += ["pfcave", "tbhlog"]
    if args.bind_c:
        wanted += ["bindchook", "bindccave", "bindcdial", "inchfpbail"]
    if args.jabra_keep:
        wanted += ["jkcave", "jkhook"]
    wanted = list(dict.fromkeys(wanted))
    if ({"pfbody7", "pfbody8", "pfrelease", "pflabels"} & set(wanted)
            and PF_LITERAL_PATCHES & set(wanted)):
        raise SystemExit(
            "the legacy scanner patches pf1down/pf1up/pf2down/pf2up take "
            "over PTT2 and OD PTT on one key before the menu action runs, "
            "so they cannot be combined with the menu action patches."
        )
    # A swapped press table comes from the obsolete swap model: value 7 runs
    # body B and value 8 runs body A, so rewriting the bodies at their native
    # addresses would label them for the wrong option. Refuse; the user must
    # start from a stock image.
    toff = va_to_off(PF_TBB_78_VA)
    if bytes(app[toff:toff + 2]) == PF_TBB_78_SWAPPED:
        raise SystemExit(
            "the PF press dispatch table at VA 0x%08X is swapped "
            "(values 7/8 exchange their bodies). That comes from the "
            "obsolete swap model of this tool; the current model rewrites "
            "the bodies in place and cannot be applied on top of it. Start "
            "from an unpatched firmware image."
            % PF_TBB_78_VA
        )
    print("patches: %s\n" % ", ".join(wanted))

    changed_any = False
    for name in wanted:
        changed_any |= apply_patch(app, name)
        print()

    if not changed_any:
        print("Nothing to do; image already carries the requested patches.")
        return 0

    changed = sum(1 for x, y in zip(before, app) if x != y)
    print("plaintext bytes changed: %d" % changed)

    enc = sfc_enc_decrypt(bytes(app), 0, CHIPKEY)
    assert sfc_enc_decrypt(enc, 0, CHIPKEY) == bytes(app), "round-trip failed"

    out = bytearray(raw)
    out[app_start : app_start + APP_LEN] = enc

    diff = [i for i in range(len(raw)) if raw[i] != out[i]]
    print("ciphertext bytes changed: %d" % len(diff), end="")
    print("  (0x%X - 0x%X)" % (diff[0], diff[-1]) if diff else "")
    print()

    if args.sectors:
        export_sectors(raw, out, app_start, args.sectors)
        print()

    if args.dst:
        with open(args.dst, "wb") as f:
            f.write(out)
        print("wrote %s (%d bytes)" % (args.dst, len(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
