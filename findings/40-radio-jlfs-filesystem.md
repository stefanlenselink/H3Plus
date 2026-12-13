# 40. The radio's JLFS resource filesystem — config.dat parsed, paging-policy verdict (2026-11-21)

← [Index](Findings.md) · prompted by §38.26-7 (tmon.ch field report: `config.dat` =
patch-without-code door on his BR28 soundbox) · tool: `tools/jl_jlfs.py`

## §40.1 Question

User: the tmon.ch headphones dump unpacked to a real filesystem
(`uboot.boot`, `app.bin`, `config.dat`, `tone/*.mp3` …). Is our radio dump the same,
what is the listing, does it have a `config.dat`, and is the **paging policy** in it?

## §40.2 YES — a real JLFS resource chain, exactly as §24.6 predicted

Walking `work/app_dec.bin` (plaintext app region; flash = offset + `0x5000`) from the
resource tail gives a contiguous JLFS entry chain at **`0xC2C60..0xC3696`**
(flash `0xC7C60`), 16-byte-header variant:

```
[u32 datacrc][u32 data_off][u32 block_size_incl_hdr][u8 flags][u8 resvd][u16 index] + name[16]
```

| Entry | hdr | data | size | flags | crc32 |
|---|---|---|---|---|---|
| `cfg_tool.bin` | `0xC2C60` | `0xC2C80` | 969 B | `0x82` | `0x67ed45d6` |
| `eq_cfg_hw.bin` | `0xC3049` | `0xC3069` | 1149 B | `0x82` | `0xb5ea4c44` |
| `config.dat` | `0xC34E6` | `0xC3506` | 336 B | `0x82` | `0xa34ab13f` |
| `md5.bin` | `0xC3656` | `0xC3676` | 32 B | `0x82` | `0x1e9df4ba` |

That is the WHOLE filesystem: 4 files. **No `tone/` dir, no `.mp3`, no
`uboot.boot`, no `p11_code.bin`** in this region — the radio is not a soundbox
distribution. `app.bin` itself is the JLFS container head (§24.6: `app_dir_head`
@`0x5000`, `app.bin` @`0x5100` 797,536 B); the chain above is its resource tail.

## §40.3 config.dat — COMPLETE parse (JCRT TLV container)

Header (32 B): magic `JCRT`, u32 hash `0xdbabb697`, u32 total-size 336, **u16 count 6**
@+0x0C. Then 6 × 32 B records
`[u16 idx][u16 type][u32 val_off][u32 val_len][u16 crc16][u16 ffff] + name[16]`
(names **0xFF-padded**, not NUL). Values at `base + val_off`:

| # | key | type | len | value |
|---|---|---|---|---|
| 0 | `ver_info` | bytes | 6 | `00 02 00 5f 00 00` |
| 1 | `ver_info_ext` | str | 22 | `hE9yfseX6UdK7rFh,jl_v8` |
| 2 | `reset_io` | str | 1 | `1` |
| 3 | `pilot_lamp_io` | str | 4 | `PB03` |
| 4 | `link_key` | bytes | 16 | `06 77 5f 87 91 8d d4 23 00 5d f1 d8 cf 0c 14 2b` |
| 5 | `power_io` | str | 6 | `PC03_1` |

Findings:

1. **PAGING POLICY: NOT PRESENT.** Grep for
   `page[_ ]?scan|1t2|conn[_ ]?num|multi[_-]?bd|auto[_-]?conn|reconnect|pairing`
   across ALL four extracted files: **zero hits**. The paging/eviction policy is
   compiled code only (known sites: page-scan disable branch `0x01E18B0E`,
   `is_1t2_connection` reader `0x01E1787C`, scan mgmt — ch. 22/26/27). The tmon.ch
   `config.dat` patch-without-code door (§38.26-7) is **CLOSED for the two-device
   goal**: this config store carries no behavior keys. (The TID-PTT's own `config.dat`
   is a different device's file — still worth checking when the Route A dump lands.)
2. `pilot_lamp_io = PB03` — **the exact key/value pair from the tmon.ch article**:
   same cfg_tool schema across JieLi families.
3. **`link_key` surprise**: a fixed 16-byte BR/EDR link key burned into the factory
   image — a factory/default pairing key baked at build time (all units of this image
   share it). Security-relevant; UNVERIFIED whether the stack actually consults it at
   runtime (static follow-up if ever needed).
4. `ver_info_ext` embeds `jl_v8` (SDK soundbox version tag) + a build hash string.

## §40.4 cfg_tool.bin (969 B) — the vendor cfg_tool project file

Magic `be@)`; records: BT name + PIN **`TD-H3 Plus1234`** (= `TD-H3 Plus` / PIN
`1234` — the pairing PIN is IN the image); SDK soundbox bank template names
`jl_soundbox_2`..`jl_soundbox_20`; BLE name **`H3_Plus_BLE`**; then audio/EQ float
parameter blocks (5.0/6.0/3.0/−50.0 …), a u16 level/volume-curve pair table, and the
project tag `soundbox-1.0.0`. Confirms the radio is built from the JieLi **soundbox
SDK** lineage with BT name/PIN/EQ as project data.

## §40.5 eq_cfg_hw.bin (1149 B) — hardware EQ

Header `02 01 00 00 00 fd ff 36`; biquad coefficient structures, per-band gain tables
(repeated float 0.7 `33 33 33 3f`), six channel blocks (@`0x144/0x190/0x1e4/0x244/
0x2a6/0x306`). Tail from `0x370` is high-entropy (compressed/encrypted sub-blob —
unresolved, low value).

## §40.6 md5.bin (32 B) — scope PROVEN

Content = ASCII `60890ad74db1f29b6753a2312959b4f0`. Span test: it is the
**MD5 of `app_dec.bin[0x100:0xC2C60]`** — i.e. `app.bin` (the 797,536 B code image)
plus everything up to the resource chain. Convention: the tail checksum covers the
entire payload BEFORE the resources, not the resource data (MD5 of entry data =
`452621d9…` ≠ stored value — ruled out by test).

## §40.7 Tone table — 393 prompt names, audio ABSENT from the dump

The app carries a resource-name table @`0x86A30..0x87400`: mount strings
(`storage/res_nor`, `storage/fat_nor`, `storage/nor_ui`, `mnt/sdfile/res/`,
`fm_inside`, `nor_fs`, `rec_fs`), decoder args `-tMP1MP2MP3WAVDTS -sn -r`, and
**393 `storage/res_nor/C/tone/<name>.*` wildcard entries** — base set (numbers,
`bt_conn/bt_dconn/bt_mode/fm_mode/call_rem/rx_sound/lock/unlock/welcome/confirm/
cancel/on/off/menu/low_voltage/tx_timeout/channel_m/frequency_m/save_mode/d_sound…`)
plus per-language sets prefixed `cn_ de_ es_ fr_ it_ ru_ th_ tr_` (matches the nine
menu languages of §9C.9).

**But the tone AUDIO is not in the 1 MiB dump**: the VM region `0xC9000+` is
effectively empty (`0xC9000`: 783 non-FF bytes = VM headers; `0xCA000–0xFCFF` all-FF;
`0xFD000`: 9 B BTIF), no RIFF/WAVE (3 incidental hits), no FAT boot signature
anywhere, entropy scan of the whole tail (per-8 KiB) maxes at 7.003 — no audio blob.
OPEN QUESTION (→ ch. 18): where do the voice prompts live? Candidates: the
`res_nor` FAT volume is created empty on first boot and tones fall back silently;
audio shipped in a separate region the dump does not cover; or prompts only play on
variants with the volume written. Not blocking any current route.

## §40.8 Tool

`tools/jl_jlfs.py` (stdlib-only, MIT): walks the chain, extracts to an outdir, parses
the JCRT TLV, `--tones` lists the tone table. Verified 2026-11-21 reproducing this
chapter's tables from `work/app_dec.bin`.

## §40.9 Where the code touches this filesystem (static, 2026-11-22)

**One path primitive for everything:** `FUN_01e24d26(path)` @`0x01E24D26` — the SDK
`fopen`-equivalent on the mounted resource volume (FS context getter `FUN_01e24c82`,
name lookup `FUN_01e24cc6`, read via device ops-table `[ctx+8]+0x18` callback, lock
primitives `func_0x02002bc4/0x02002c3c` on RAM `0x101AC`). **Exactly 12 call sites**:

| Opener | Path | Role |
|---|---|---|
| `FUN_01e2c64e` | `mnt/sdfile/res/cfg_tool.bin` | cfg_tool loader (below) |
| `FUN_01e4fae6` | `mnt/sdfile/res/config.dat` | JCRT key lookup (below) |
| `FUN_01e4fc8a` | `mnt/sdfile/res/md5.bin` | resource-integrity check |
| `FUN_01e4faa8` | `mnt/sdfile/app/exif` | EXIF region read |
| `FUN_01e487d2` / `FUN_01e48812` / `FUN_01e48948` | `mnt/sdfile/res/eq_cfg_hw.bin` ×3 | EQ loaders, registered in the **boot initcall table @`0x01E00B60`** (fn+level pairs: `0x1015`/`0x0B`/`0x100E`…; `FUN_01e48948` via `FUN_01e48b4e`) |
| `FUN_01e3fe50` / `FUN_01e3fed2` / `FUN_01e521de` / `FUN_01e5e4e2` | dynamic `param_1` | tone/prompt openers — build the path from the 393-entry table @`0x01E86A30` (Ghidra misparses that string blob as code `FUN_01e86a30…`) |

**config.dat runtime path:** `FUN_01e4fae6` reads the 32 B JCRT header (record count
u16 @+0xC — matches §40.3), walks the 32 B records, `strcmp` (`func_0x021127b0`) the
key, reads the value into the caller's buffer. Code-side key strings live at
`0x01E9B9E0` (`ver_info`/`reset_io`/`link_key`/`power_io` contiguous block) and
`0x01E9C11A` (`pilot_lamp_io`). Wrapper `FUN_01e4fc42`; consumer `FUN_01e4fe42`
(table ref `0x01E4F824`).

**cfg_tool.bin runtime path — read once at boot, RAM-resident, ID-dispatched:**
- Loader `FUN_01e2c64e`: opens the file, sets RAM cursor `DAT_00010190`=loaded,
  `_DAT_00010194`=data+4, `_DAT_00010198`=size−4 (skips the u32 length prefix); a
  secondary resource via `FUN_01e9c770` (bank check at `+0x200`, cursor `_DAT_000101a0`).
- Source table @`0x01E2DC60..0x01E2DCB4`, stride `0x1C` = `[init, match_id, get, get_ptr]`:
  entry @`+0x00` = secondary record source (`FUN_01e2c964/c9f6/ca0e/ca5e`), entry
  @`0x01E2DC7C` = built-in defaults (`0x01E81806/0x01E81AD8/0x01E5F930/0x01E5FC2A/0x01E81AE6`),
  entry @`0x01E2DC98` = the cfg_tool.bin file source (`FUN_01e2c64e/c71a/c84a`).
- Dispatcher `FUN_01e2c49e(id, buf, len)`: config-ID space partitioned —
  `0x001–0x030`/`0x032–0x063` → defaults; **`0x200–0x2BC` → cfg_tool.bin records**;
  else scan registered sources. Size query `FUN_01e2c52c`. Boot init `FUN_01e2c616`
  (registered @`0x01E2DC44`) calls every entry's init ⇒ loads the file.
- Consumers (app config reads): `FUN_01e01318`, `FUN_01e44e8e`, `FUN_01e5e144`,
  `FUN_01e6058e` (BT init — reads **id `0x56` into RAM `0x11390`** = device-name
  setup), `FUN_01e630c8`, `FUN_01e637ee`, `FUN_01e6b654`, `FUN_01e81b7e`.

**Write verdict: READ-ONLY at runtime.** No `fwrite`/`f_write`/write-mode open exists
anywhere in the decompiled app; the record API only memcpys OUT of the RAM copy
(`FUN_01e2ca0e/ca5e`). `cfg_tool.bin` and `config.dat` are modified only externally —
by the vendor cfg_tool USB workflow (the `be@)` project format) reflashing the
resource chain — never by the running firmware. Practical consequence: patching the
JLFS files (e.g. BT name, PIN, `link_key`) is a **repack-and-reflash** operation
(sector `0xC7000` region), not something the app can be talked into doing.

## 40.10 Sibling filesystems — the mount table (2026-11-22)

The JLFS chain is only ONE of **four registered filesystem instances**. The firmware has a
central mount table @`0x01E93420` (file offset; VA `0x01E93420`), 4 × 20-byte entries
`[fs_name_ptr, dev_ptr, mount_point_ptr, mount_point2_ptr, driver_class_ptr]` (terminator
zeros @`0x93470`), iterated by the mount executor **`FUN_01e4a8ba`** (name `strcmp`
`func_0x021127b8`, mounted-list head RAM `0x1173C` guarded by lock `0x11744`, actual mount
`FUN_01e24e48(dev, path, 3)`, mount record `FUN_01e3106c(0x18)`):

| # | FS name | Mount point(s) | Driver class | Meaning |
|---|---|---|---|---|
| 0 | `sdfile` | `mnt/sdfile` (+ alias `mnt/sdfile/res/`) | `sdfile` | **the JLFS resource chain** — §40.2/40.9 (`cfg_tool.bin`, `config.dat`, `md5.bin`, `eq_cfg_hw.bin` all open via `mnt/sdfile/res/`) |
| 1 | `fat_nor` | `storage/fat_nor` + `storage/fat_nor/C/` | `fat` | NOR **FAT** volume (user/record area) |
| 2 | `res_nor` | `storage/res_nor` + `storage/res_nor/C/` | `nor_sdfile` | NOR resource volume — **the tone files live here by path** (`storage/res_nor/C/tone/…`, §40.7): refines the open question — the tone table resolves to `res_nor`, which is ERASED in the dump (VM span `0xC9000–0xFD000`), i.e. formatted blank at first boot |
| 3 | `nor_ui` | `storage/nor_ui` + `storage/nor_ui/C/` | `nor_sdfile` | NOR UI-asset volume (also erased in the dump) |

Supporting evidence:

- **FAT driver present in app**: inline `FAT` OEM-name compares @`0x26628`/`0x2663C`, and a
  complete **MS FAT32 boot-sector (BPB) template** embedded @`~0x9AD40` (x86 bootstrap stub,
  `LNO NAME    `, `FAT32   ` sig) — the firmware can **format** a FAT32 volume at runtime
  (fresh-boot init of `fat_nor`/`res_nor`/`nor_ui` when erased).
- **Device-name strings** for the block layer @`0x9B4BF–0x9BDB5`: `nor_fs` (NOR block device,
  ops table ref @file `0x2D95C`), `rec_fs` (recording FS device, ops table @`0x2D9D0`),
  `udisk0` + `udisk0_rec` (USB-MSC **client** — radio mounts a USB stick; refs
  `FUN_01e626a2`/`FUN_01e7f40a`), `sd0`/`sd1` (SDK SD-card names — dormant, no HW),
  `fm_inside` (FM resource, ref @`0x63338`), `res.bin`, `/sin.wav`, JLFS dir set
  `res`/`app`/`sys`/`sbc` @`0x9B4D4`.
- **The `app/` directory of the JLFS** maps the tail flash regions into the same tree:
  `mnt/sdfile/app/exif` (@`0x9C66A`, EXIF @flash `0xFE000`, reader `FUN_01e4faa8` §40.9) and
  `mnt/sdfile/app/btif` (@`0x9C770`, BTIF @flash `0xFD000`, refs @`0x2C65E`/`0x2CA9E`) — the
  "secondary source" of the cfg_tool loader (§40.9) is this **`app/btif`** file: the BTIF
  region re-presented as a file inside the JLFS mount, record base `+0x200`.
- Boot mount sequence: initcall table @`0x01E00B60` (§40.9) registers the `eq_cfg_hw.bin`
  readers; `FUN_01e63310` (the BT/audio init task) walks a device list comparing names incl.
  `fm_inside` (`func_0x021127b0(...,0x1e86aa7)`).

**Verdict for the two-device hunt:** all filesystems are resource/user-data stores; none
carries BT policy. The interesting new lead is **BTIF-as-file (`mnt/sdfile/app/btif`, flash
`0xFD000`)** and **EXIF-as-file** being read through the same cfg_tool record dispatcher —
consistent with §40.3's finding that behavior config is minimal; the paging policy remains
compiled code only.

## §40.11 Full file map of the RUNNING-radio dump (2026-11-22)

Source: `Dumps/dump_internal.bin` (1 MiB, md5 `8080a152df6221a538bf3970453953cb`) — taken
from a running, loaded radio, so it contains live runtime state. Every FS from the §40.10
mount table is enumerated below, recursively, with per-file contents + read/write sites.
**Headline: the tail holds exactly ONE live runtime store — the VM record bank at
`0xC9000` — and we cracked its record format (§40.11.3), including the radio's stored
pairing records (BD_ADDR + link keys).**

Non-FF content map of `0xC9000–0x100000` (64 B granularity): VM bank A `0xC9000–0xC948F`
only, plus 9 bytes @`0xFD000` (BTIF header). Everything else — `0xC9500–0xFCFF`,
`0xFE000–0xFFFF` (EXIF, key_mac) — is all-`FF` (erased).

### §40.11.1 `sdfile` — the JLFS tree (flash `0x5000` + tail) — READ-ONLY

```
mnt/sdfile/                       ← sdfile driver, JLFS container (app_dir_head @0x5000)
├── app/
│   ├── exif                      ← flash 0xFE000 — ERASED in dump (all FF)
│   │                                read: FUN_01e4faa8 (§40.9); write: none (reflash-only)
│   └── btif                      ← flash 0xFD000 — 9 live bytes: 81 66 60 00 92 85 e8 59 ff
│                                    (header/seq only; record area @+0x200 all-FF ⇒ ZERO
│                                    BTIF records on this unit)
│                                    read: cfg_tool loader 2nd open (§40.9 refinement —
│                                    the "secondary source" IS this file, base +0x200);
│                                    write: none at runtime
└── res/
    ├── cfg_tool.bin   969 B      ← §40.4: BT name 'TD-H3 Plus' + PIN '1234', BLE name
    │                                  'H3_Plus_BLE', jl_soundbox banks, EQ floats
    │                                read: FUN_01e2c64e once at boot → RAM cursors
    │                                  0x10190/0x10194/0x10198; ID-dispatched 0x200–0x2BC
    │                                write: NONE (verified §40.9)
    ├── eq_cfg_hw.bin  1149 B     ← §40.5: EQ biquads + high-entropy tail @+0x370
    │                                read: FUN_01e487d2/0x01E48812/0x01E48948 (boot
    │                                  initcall table @0x01E00B60)
    │                                write: NONE
    ├── config.dat     336 B      ← §40.3: JCRT TLV, 6 keys (ver_info…power_io, fixed
    │                                  factory link_key); NO paging policy
    │                                read: FUN_01e4fae6 key lookup; write: NONE
    └── md5.bin         32 B      ← §40.6: MD5 of app_dec[0x100:0xC2C60]
                                     read: FUN_01e4fc8a integrity; write: NONE
```

### §40.11.2 NOR volumes `fat_nor` / `res_nor` / `nor_ui` — EMPTY (unformatted)

All three mount via NOR block devices (`nor_fs` ops tables §40.10) into
`storage/<name>/C/`. In this dump **no FAT BPB, no `nor_sdfile` header, no file entries
exist anywhere in `0xC9500–0xFCFF`** — the span is all-`FF`. They are format-on-first-use
volumes (embedded FAT32 BPB template @`~0x9AD40` §40.10) and this unit never used them.
Expected-but-absent content: the 393 tone files (`storage/res_nor/C/tone/…` §40.7 — openers
`FUN_01e3fe50`/`FUN_01e3fed2`/`FUN_01e521de`/`FUN_01e5e4e2` get open-fail → prompts silent,
**closing the §40.7 open question: the tone audio is genuinely not on this radio**); UI
assets on `nor_ui`. Reads: the tone openers + `nor_ui` consumers; writes: format path +
vendor tooling only.

### §40.11.3 The VM record bank @`0xC9000` — the ONLY live runtime FS — format CRACKED

Record framing (brute-forced to a **perfect 54-record tiling** of bank A, validated
against the §9A.8/§12A.7 anchors):

```
bank header (14 B): 55 AA AA 55 | seq u32 (here 0x006068FB) | aa 7c bb 55 | 1f ef
record:  [u8 crcLo][u8 idx][u16 (len<<4)][data × len]     (len = code>>4, ≤ 0x3F? — max seen 35)
crcLo  = LOW BYTE of CRC-16-CCITT (poly 0x1021, init 0x0000, non-reflected) over DATA ONLY
delete = append same idx with all-FF payload (crc of 32×FF = 0xB4 — the old "tombstone")
lookup = append-only log, LAST live record per idx wins; two banks @0xC9000/@0xC9490
```

(The SDK's `vm.h` `struct vm_table {u16 index; u16 value_byte; …}` is the RAM-side API
shape; the on-flash framing above is what the precompiled `cpu.a` VM lib actually writes.
Bank B @`0xC9490` is all-`FF` in this dump — the old §12A.7 'TD-H3-Plus-9320' bank was a
different unit/era read.)

Full bank A listing (idx names from `fw-AC630N_BT_SDK/include_lib/system/syscfg_id.h`;
H3+ deviations marked):

| off | idx | name | len | content |
|---|---|---|---|---|
| `0xC900E` | 101 | `CFG_BT_NAME` | 32 | `TD-H3-Plus-3511` |
| `0xC9032` | 103 | (H3+: **BLE name**) | 32 | `TD-H3-Plus-3511-ble` |
| `0xC9056` | 104 | `CFG_SYS_VOL`? | 6 | `c9 e8 0f 7a 92 d1` |
| `0xC9060` | 92 | `CFG_AAP_MODE_INFO` | 8 | `7c fc 00 f8 7b fc 00 00` |
| `0xC906C` | 90 | `CFG_POR_FLAG` | 1 | `a5` |
| `0xC9071` | 86 | `CFG_USER_RESET_SOURCE` | 1 | `1e` |
| `0xC9076` | 93 | `CFG_DAC_TRIM_INFO` | 29 | `00 00 fb ff fb ff 78 00 78 00 fc ff 0d 00 18 00 7b 00 fb ff 03 02 02 02 02 00 01 04 df` |
| `0xC9097` | **71** | **PAIRING** (AC630N: TWS_INFO) | 32 | ctr `8235 0100` mask `ffff` sub `0003` **addr `bc:54:4a:c8:17:90`** key `07c3b3b0e8cab913c52e06e54cef5e41` |
| `0xC90BB` | **71** | PAIRING rewrite | 32 | ctr `370a 0200`1… same addr+key |
| `0xC90DF` | **71** | PAIRING rewrite | 32 | ctr `549e 0300`… same addr+key |
| `0xC9103`…`0xC922D` | 17 | user-range | 35 | `07 13 <id>` + 32×00, ids `01,23,24,25,26,25,24,d3` (append log) |
| ×13 | 86 | RESET_SOURCE log | 1 | `07 0a 1e 0c 12 1e … 0b 04 01 0c 19 09 00 05 02 1e 07 18 12 1e 02 1e 14` = **one byte per reboot** |
| `0xC927C` | **81** | **PAIRING** (AC630N: DAC_TEST_VOLT — H3+ reuse) | 32 | ctr `9538 0100` mask `ffff` sub `0030` **addr `34:73:e2:4b:5c:74`** key `6c5f6a536df2557ebcfc6f1055202a8e` |
| `0xC92AA` | 81 | deleted (32×FF) | 32 | — |
| `0xC92D3` | **81** | PAIRING rewrite | 32 | ctr `c280 0100` addr `34:73:e2:4b:5c:74` key `5c62b5cfef4cd1ebc8b2e349a2808709` |
| `0xC92FC`–`0xC9440` | 72–81 | deleted slots | 32 | 32×FF each (idx 72,73,74,75,76,77,78,79,80,81) |

Reading of the table:

- **Two paired devices live in the VM**: `bc:54:4a:c8:17:90` (idx 71, one key, rewritten
  3× — append-only counters) and `34:73:e2:4b:5c:74` (idx 81, key rewritten once after a
  delete). §9A.8's "mystery constant" `34:73:e2:4b:5c:74` appears as the idx-81 record's
  ADDR field — consistent with it being **this radio's own BD_ADDR** stamped into its
  pairing records (identity binding), not a remote. OUI of `bc:54:4a` = the remote device.
  The TID-PTT (`6F:E5:E7:FB:12:4F`) is NOT in this dump (predates the PTT pairing era of
  the project).
- idx 86 = per-reboot reset-source log (~20 reboots recorded); idx 17 = app user-range
  event log (`07 13 <id>` events).
- **VM write sites**: precompiled `cpu.a` VM lib (`vm_write`/`vm_delete` per SDK
  `vm.h`); callers = btstack pairing storage (link keys), syscfg config writes, reboot
  logging. **Read sites**: `vm_read` via the same lib at boot (names, trims) and on
  pairing lookups. No app code reads the bank directly — §40.9's file readers are
  separate.
- **Two-device relevance**: the VM holds ONLY keys/ids — no device-type or policy field
  (confirms §9A.8 on a fresh decode). The eviction/bind wall is NOT data here either.

### §40.11.4 Loose tail structures (not filesystems)

| Region | Bytes | What | Read/Write |
|---|---|---|---|
| `0xC8FE0` | 32 | device-specific block (§12A.6): `04 00 … 03 01 1e ff 0d 21 1c 00 67 de 8f 43 4a be 78 00` — survives sector reflashes; candidates MAC/serial/cal | read at boot (bootloader/app); written by factory flow |
| `0xFD000` | 9 | BTIF header `81 66 60 00 92 85 e8 59 ff` (§40.11.1) | via `mnt/sdfile/app/btif` |
| `0xFE000` | — | EXIF — erased | via `mnt/sdfile/app/exif` |
| `0xFF000` | — | key_mac — erased | loader-side |

### §40.11.5 Devices with no content in the dump

`rec_fs` (recordings), `udisk0`/`udisk0_rec` (USB-MSC client), `sd0`/`sd1` (no HW),
`fm_inside` (FM res), `res.bin`, `/sin.wav` — driver strings + ops tables exist (§40.10),
no mounted content: these need external media and are empty/absent by definition.

## §40.12 THE VOICE PROMPTS — where "Bluetooth connected" actually comes from (2026-11-24)

**Question (user, verbatim):** *"when I connect a bluetooth device I hear the words
"Bluetooth connected" and when I disconnect … "Bluetooth disconnected" … where are those
samples coming from? Are they in memory? Compiled inline? … changing the langue in the menu
did not change the words / samples. Also … "Menu" and "Confirmed" and … "Channel mode" and
"Frequency Mode""*

**VERDICT: they are audio FILES, not inline data.** Each prompt is a file opened by path
`storage/res_nor/C/tone/<name>.*` from a per-event pointer table in the app, and the
`res_nor` volume is backed by a **second (external) SPI NOR flash mapped at flash
`0x100000`…`0x300000`** — a region the 1 MiB chip dump and the bootloader's FLASH_CRC
(both masked to the internal chip) have NEVER covered. That is why every earlier scan of
`work/app_dec.bin` and of both full-chip dumps found no audio.

### §40.12.1 The per-event voice pointer table @`0x01E9F1C4`..`0x01E9F294`

Contiguous u32 LE array in `work/app_dec.bin` (file `0x9F1C4`..`0x9F298`); every entry is a
pointer to a path string `storage/res_nor/C/tone/<name>.*` in the pool at file
`0x86B44`..`0x87BA0` (133 strings).

**CORRECTED 2026-11-24 ([ch. 42 §42.1](42-tone-triggers-and-audio-routing.md#421-the-tone-tables--corrected-slot-scheme)):**
the table is **53 absolute slots**; the earlier relative-index scheme (idx rel. `0x9F244`) was
wrong. True slots: 0..28 digits `zero`..`hundred`, 29 NULL, 30 `en_and`, 31 NULL, 32 `d_sound`,
33 `tx_timeout`, 34 `welcome`, 35 `lock`, 36 `unlock`, 37 `save_mode`, 38 `low_voltage`,
**39 `channel_m`, 40 `frequency_m`, 41 `confirm`, 42 `cancel`, 43 `on`, 44 `off`, 45 `menu`,
46 `bt_mode`, 47 `bt_conn` (`0x2f`), 48 `bt_dconn` (`0x30`), 49 `fm_mode`, 50 `call_rem`,
51 `d_sound2`, 52 `rx_sound`**. 8 per-language clones @`0x01EBC9D8 + n*0xD4` (n=0..7) selected
by language byte `DAT_00011342`. The table base has **zero absolute references** — computed
addressing.

### §40.12.2 How a prompt is played (`FUN_01e5e4e2`, the tone runner)

Sequence object: `obj+0x10` → list, `list+0x14` → u32 array, `obj+9` index, `obj+0xb` enable,
`obj+0xc` repeat. Entry class = top 2 bits: `0x80000000` loop/segment marker, `0x40000000`
repeat-count (low 16 bits), **`&0xc0000000 == 0` → FILE PATH POINTER**, `≥0xc0000000` →
built-in beep via callback `FUN_01e807b4` (id → descriptor tables `0x01E9C424`/`0x01E9C434`/
`0x01E9C9FC`/`0x01E9CA1C`/`0x01E9CA3C`/`0x01E9CD8C` — sine/beep only, no speech).
File branch: `FUN_01e24d26(path, "r")` = fopen (mode string `"r"` @`0x01E9B437`), reads the
first 16 bytes, `strncmp(name,"sin",3)` sniff (`"sin"` @`0x01E9B4C7`) → `FUN_01e3fed2`
(header + extension table `PTR_FUN_01e9ce34`) else `FUN_01e3fe50` (plain decoder, 16 kHz);
built-ins use `FUN_01e3fdb8`. **All three return 0 (silence) if fopen fails** — so audible
voice proves the volume and files exist at runtime. Supported extensions list
`wtg`/`mty`/`aac`/`mp3`/`wma` @file `0x86A1C`. Sequence builder example: `FUN_01e7ed80`
(assembles from table @`0x01E9F104` + appends `0x4000ffff`,`0xc0000005`,`0x80000000`,0).

### §40.12.3 Mount table @`0x01E93418` (stride 0x14: name, name, mountpoint, prefix, fs-type)

| volume | mount point | prefix | fs type |
|---|---|---|---|
| `sdfile` | `mnt/sdfile` | `mnt/sdfile/res/` | (sdfile/JLFS — §40.2, flash `0xC2C60`) |
| `fat_nor` | `storage/fat_nor` | `storage/fat_nor/C/` | `fat` |
| **`res_nor`** | **`storage/res_nor`** | **`storage/res_nor/C/`** | **`nor_sdfile`** |
| `nor_ui` | `storage/nor_ui` | `storage/nor_ui/C/` | `nor_sdfile` |

Mounted by `FUN_01e4a978` → `FUN_01e4a8ba(name)` → `FUN_01e24e48(mountpoint, type, 3)` →
`FUN_01e2c3ea(type)` device lookup. `nor_sdfile` driver: init `FUN_01e260f2`, read primitive
`FUN_01e26116` → `FUN_01e2c472(handle,buf,addr,len)`, dir walk `FUN_01e26146` (0x20-byte
entries, head crc16 `FUN_01e4cbea(entry|2,0x1e)`, dir base RAM `_DAT_000412c0`), open
`FUN_01e261ac` (root name check vs `"C"` @`0x01E932EE`), file read `FUN_01e262c0`.

### §40.12.4 ★ The physical base — device table @`0x01E24734` (stride 0xc) ★

| entry | name | device struct | region descriptor | region | ioctl class |
|---|---|---|---|---|---|
| `0x24734` | `"fat_nor"` | `0x01E93484` | `0x01E935EC` | **+0x10 `0x00000000` / +0x14 `0x00100000`** = internal 1 MiB | `0x200` |
| `0x24740` | `"res_nor"` | `0x01E934A4` | `0x01E93604` | **+0x10 `0x00100000` / +0x14 `0x00300000`** = 2 MiB ABOVE 1 MiB | `1` |

Both descriptors carry `{2, 0x17, 0, ptr→"A"}` (port/CS group letter `"A"` @`0x01E9361C`).
res_nor read `FUN_01e4caf0` = `FUN_01e4c386(*(int*)(*(int*)(ctl+4) + 4) + off, 0)` →
**physical = instance base (`0x100000`, loaded from the descriptor) + file offset**; write
`FUN_01e4cb0a` = `FUN_01e4c696(base+off, 0)`; ioctl passes class `1` where the internal chip
passes `0x200` — i.e. a DIFFERENT flash device, not a partition of the internal one.
**Status: statically derived; hardware-confirmed only indirectly** (voice is audible while the
entire internal 1 MiB is CRC-proven free of any tone data).

### §40.12.5 Corroboration from the live radio and the SDK

* Live FLASH_CRC oracle (HID mode, read-only): internal chip holds ONLY VM bank A
  (`0xC9000`, live churn) + 4 KiB content at `0xCA000` (chip `C179` vs dump `E03E`=all-FF) +
  erased `0xCB000`–`0xFDFFF`. Reads at `0x100000`+ **wrap mod 1 MiB** — the bootloader is
  masked to the internal chip, so the wrap does NOT disprove the external flash; it only
  proves the bootloader cannot see it. `crc16(4 KiB FF) = E03E`.
* Uppercase `nor_sdfile` dir-name scan (`BT_CONN`, `BT_DCONN`, `INDEX.IDX`, `CHANNEL_M`,
  `CONFIRM`, `FREQ`) over `Dumps/dump_internal.bin`, `Dumps/dump_pre_ch30.bin`,
  `work/app_dec.bin`: **zero hits** (dir entries store names UPPERCASE —
  `sdfile_str_to_upper`). Consistent: the res dir is not in the internal chip.
* SDK (`fw-AC630N_BT_SDK`) packing: `cpu/bd29/tools/download.bat` →
  `isd_download.exe … -app app.bin cfg_tool.bin **-res tone.cfg**`; `tone.cfg` = packed tone
  container (`index.idx`, `bt_conn.wtg`, `bt_dconn.wtg`, `power_on/off.wtg` + zh labels);
  `conf/source/tone/tone.lua` maps zh/en names → fixed base filenames (`connected`→`bt_conn`)
  and offers formats `wtg`/`msbc`/`sbc`/`sin`/`mty`; sample `extra_tones/bt_conn.wtg` = 960 B
  with a repeating 10-byte record framing (not MP3/WAV/zlib) — explains why audio-magic scans
  could not have found these even if present.
* SDK DWARF (`include_lib/liba/bd29/system.a`, `sdfile_new.c`) gives the exact driver
  structs: `sdfile_file_head {u16 head_crc; u16 data_crc; u32 addr; u32 len; u8 attr,res;
  u16 index; char name[16]}`, `nor_sdfile_hdl {addr_offset; read; write;}`,
  `_sdfile_handle {sfc_base_addr; app_addr; app_part_addr; res_part_addr; dir_addr;
  vm_end_addr}`, symbols `__initcall_sdfile_init`, `tone_saddr`,
  `sdfile_flash_addr2cpu_addr`/`sdfile_cpu_addr2flash_addr`.

### §40.12.6 Answers to the sub-questions

* **"Are they in memory / compiled inline?"** No. Not in the app plaintext, not in the VM,
  not in either full-chip dump. They are files in a filesystem (`nor_sdfile`) on the external
  NOR at `0x100000`+; the app only carries the *paths* (§40.12.1) and the decoder code.
* **"Why doesn't the language menu change them?"** The menu localises UI text only. The tone
  filenames are FIXED English base names baked into the pointer table (`bt_conn`, `menu`,
  `confirm`, `channel_m`, `frequency_m`), and the res bank holds a single set — the SDK's
  `addToneNameMapLang("en", …)` mechanism renames labels, not files, and TIDRADIO shipped one
  bank. (Static inference from the table + SDK; the bank contents themselves unread.)
* **Per-event mapping** (corrected slots, ch. 42): connect→47 `bt_conn`, disconnect→48
  `bt_dconn`, menu open→45 `menu`, confirm→41 `confirm`, channel-mode→39 `channel_m`,
  frequency-mode→40 `frequency_m`. Issue sites traced in
  [ch. 42 §42.3](42-tone-triggers-and-audio-routing.md#423--the-bt_connbt_dconn-issue-sites--the-bt-task-main-loop-fun_01e60e44).
* **Corollary for §40.11.2/§40.11.5:** those sections' "NOR volumes empty / `res.bin` no
  content" statements remain true **for the internal 1 MiB chip**; `res_nor` is NOT empty —
  its content was simply never addressable from the bootloader. The "128 Mb external
  storage" vendor claim (findings/18) is now explained: the app addresses `[0x100000,
  0x300000)` through the class-1 flash device.
* **To get the bytes** ~~(future work, UNTESTED)~~ **DONE 2026-12-09 via ch. 44 `--nor-dump` v11
  — see §40.13**: the class-1 device is reachable only from the
  app. Candidates: an MSC/`udisk` or AT/RCSP-side file dump of `storage/res_nor/C/tone/*`, or
  a code-cave that calls `FUN_01e26116`/`FUN_01e4c386` and ships bytes out over SPP. The
  uboot HID/MSC path cannot read it (masked to 1 MiB).

## §40.13 res_nor CONTENTS DECODED — the first full dump (2026-12-09)

The ch. 44 `--nor-dump` v11 task emitter (FIELD PASS §44.23) captured the whole
res_nor window; the payload decoded as a **`nor_sdfile`/JLFS volume** (the ch. 40 SDK
DWARF struct, 32 B entries — NOT the 16 B-entry resource chain of §40.1):

```c
struct sdfile_file_head {  /* 32 B */
  u16 head_crc; u16 data_crc;
  u32 addr;   /* offset within the volume */
  u32 len;
  u8  attr;   /* 0x02 = file, volume header = 0x83 */
  u8  res;
  u16 index;
  char name[16];
};
```

### Volume layout (name "tone")
* **vol+0x00** volume header: `vol_size = 0x2B0BF0` = **2,821,104 B (2.82 MiB)**,
  `dir_start = 0x20`.
* **vol+0x20..0x9FF** directory: **79 entries** = `index.idx` + **78 tone files**.
* **vol+0xA00..0x2B0BEA** file data, contiguous, no gaps.
* ★★ **TRUNCATION**: 2.82 MiB volume > the 2 MiB dump window `[0x100000, 0x300000)`.
  **58 files FULL** + `thirteen.wav` partial (15,680/38,122 B in window) +
  **20 files entirely OUT** (`fourteen`..`twenty`, `thirty`..`ninety`, `hundred`,
  `en_and`, `cn_10`, `cn_bai`, `cn_call_rem`, `call_rem` = 701,384 B beyond
  `0x300000`; last entry ends vol+0x2B0BEA). The device-table region `+0x10/+0x14`
  (`0x100000`/`0x300000`, §40.12.4) is **not a hard read bound** — `_norflash_read`
  is base+off unchecked and the chip is 16 MiB ⇒ full coverage = window
  `[0x100000, 0x3C0000)` = 0x2C0000 B (v11.2 proposal, ch. 44 §44.23 addendum).

### index.idx — the TIDX tone table (1114 B @vol+0xA00)
Magic `TIDX`, ver `0x12D1`, count = **78**. Records: `[u16 ?| 0x0C | u8 seq | UTF-8
label | 0x00]` (u16 purpose unknown). The 78 labels = the **complete bilingual prompt
table**: 英文0-9 · 中文0-9 · welcome/欢迎使用 · lock/键盘锁定 · unlock/键盘开锁 ·
save_mode/省电模式 · low_voltage/电量不足 · channel_mode/信道模式 ·
frequency_mode/频率模式 · confirm/确定 · cancel/取消 · on/开启 · off/关闭 ·
menu/菜单设置 · 提示音滴 · Bluetooth connected/蓝牙已连接 · Bluetooth
disconnected/蓝牙已断开 · FM mode/FM模式-中文 · bt_mode/蓝牙模式-中文 ·
PTT发射超时 · 英文10-20 · 英文30-90 · 英文百 · 英文and · 中文10 · 中文百 ·
中文-来电提示 · 英文-来电提示 — matches the ch. 42 per-event slot scheme.

### File inventory (79 files; full table + per-file WAV info: `work/ch40_resnor/MANIFEST.txt`)
* **71 × WAV** — RIFF/WAVE, `af=1` **PCM, 2 ch, 16-bit**; English tones **11025 Hz**,
  cn digits + `tx_timeout` **22050 Hz**; durations 0.39–1.54 s. Names: digits
  (`zero`..`twelve` EN, `cn_0`..`cn_9`), `welcome`, `lock`, `unlock`, `save_mode`,
  `channel_m`, `frequency_m`, `confirm`, `cancel`, `off`, `menu`, `bt_conn`,
  `bt_dconn`, `fm_mode`, `bt_mode`, `tx_timeout` + `cn_` variants.
* **4 × wtg** (JieLi tone format, 10-B record framing, ch. 40 SDK; magic
  `78 4a f5 06 00 6f dd 00`): `low_voltage.wtg` 990 B, `cn_low_volt.wtg` 930 B,
  `on.wtg` 380 B, `cn_on.wtg` 700 B.
* **1 × SBC**: `d_sound.sbc` 16,068 B — sync `0x9C`, ~1004 valid frames (key/dial sound).
* Open (non-blocking): `data_crc` ≠ crc32(data)&0xFFFF — CRC variant unidentified;
  `head_crc`/`data_crc` semantics unproven.

### Method + artifacts
Extraction was ad-hoc python over the v11 capture payload (copy:
`/tmp/opencode/resnor.bin`); **`tools/jl_jlfs.py` does NOT parse this volume** (it
walks the 16 B-entry resource chain, a different format). Artifacts:
`work/ch40_resnor/` = 59 extracted files + `MANIFEST.txt` (179 lines: volume header,
full 79-entry directory table with addr/len/state/type/WAV info, 78 TIDX labels,
truncation list, totals). Payload determinism: two captures, byte-identical
(sha256 `028bb1ed…`, ch. 44 §44.23).

### §40.13 addendum — the volumes-beyond-tone question (2026-12-10)

The 2 MiB window cut the "tone" volume at `0x300000` with 20 files (701,384 B)
beyond it. **v11.2 (ch. 44 §44.24, BUILT + STAGED 2026-12-10, field UNTESTED)
dumps the ENTIRE external NOR `[0x000000, 0x1000000)` = 16 MiB** — driver
`_norflash_read` is gate-free and the chip is 16 MiB, so the full-chip capture
settles definitively whether ANY other JLFS volume / partition structure / factory
data exists on the chip (and whether the `[0x0, 0x100000)` prefix is erased or
holds data). After a FULL capture: scan the payload for JLFS volume headers beyond
the known `0x100000` one + cross-check `0x100000` against the v11 first16
`89 46 50 6a 20 00 00 00 f0 0b 2b 00 83 ff 00 00`. The internal-flash artifacts
(`cfg_tool.bin`, `config.dat`, `eq_cfg_hw.bin`, `md5.bin`, ch. 40 §40.0) are
**app-image offsets, not external-NOR data** — they are not expected in this dump.
**RESULT 2026-12-10: the v11.2 capture is COMPLETE (FULL 16 MiB, FIELD PASS) and the
scan above is done — the full external-NOR map and the answer (YES, two tone banks +
config/state regions + one unidentified blob) are in §40.14.**

## §40.14 THE COMPLETE EXTERNAL-NOR MAP — full 16 MiB capture (2026-12-10)

**Source:** `work/ch44_nor_cap11_2.bin` — the ch. 44 `--nor-dump` **v11.2 full-chip
capture (FIELD PASS, §44.24)**: 16,777,239 B = 23 B header `NORDUMP 000000 1000000\n`
+ **exactly 0x1000000 (16 MiB) payload**. Whole-file sha256
`b0ab0bbe9b52a07b3136a9af5ccf8c8bbce691cd9095d43c3e25a3e8f31ec7de`. This is the first
and only COMPLETE dump of the external NOR, and it settles the volumes-beyond-tone
question (§40.13 addendum) definitively.

**HEADLINE ANSWER — "are there more volumes?": YES.** The external NOR is NOT one tone
volume. It holds **TWO filesystem volumes** — a **FAT12 MP3 tone bank at offset 0** and
the **JLFS WAV/wtg/SBC "tone" volume at 0x100000** — plus **one unidentified 3.1 MiB
vendor asset blob** and **three loose config/state regions** (a BT device-name cache,
channel/frequency memory, and DTMF/CTCSS tone tables). The remaining ~12.5 MiB is
erased (all `0xFF`). Nothing else is present; no other JLFS/FAT volume headers exist
anywhere in the 16 MiB.

### §40.14.0 Partition / volume map — there is NO MBR

The external NOR has **no MBR and no partition table** — offset `0x0` is a FAT boot
sector directly. Complete region map (non-`0xFF` spans, 4 KiB granularity):

| NOR range | size | content |
|---|---|---|
| `[0x000000, 0x00100000)` | 1.00 MiB | **REGION 1 — FAT12 volume** (`fat_nor`): 16 MP3 tone files |
| `[0x00100000, 0x003B1000)` | 2.69 MiB | **REGION 2 — JLFS "tone" volume** (`res_nor`): 79 files (§40.13) |
| `[0x003B1000, 0x00400000)` | 316 KiB | erased |
| `[0x00400000, 0x00717000)` | 3.16 MiB | **REGION 3 — unidentified vendor asset blob** (magic `0xAABBCCDD`, 8 indexed sections, entropy 7.77) |
| `[0x00717000, 0x00800000)` | 954 KiB | erased |
| `[0x00800000, 0x00803000)` | 12 KiB | **REGION 4 — BT device-name cache** (TID-PTT / Jabra names) |
| `[0x00805000, 0x00806000)` + `[0x00808000, 0x00809000)` | 4 KiB ea. | sparse record remnants (`wndkp` / `gw.ad`) |
| `[0x00900000, 0x00902000)` | 8 KiB | **REGION 5 — channel / frequency memory** (`Channel1/2/3`, version strings, float freq values) |
| `[0x00903000, 0x00904000)` + `[0x00905000, 0x00906000)` | 4 KiB ea. | **REGION 6 — DTMF / CTCSS tone config tables** (`NOCALL`/`WIDE1`/`WIDE2`, charset tables) |
| `[0x00906000, 0x1000000)` | 7.00 MiB | erased |

**Device-table correspondence (§40.12.4):** `fat_nor` declares region `[0x0, 0x100000)`
and `res_nor` declares `[0x100000, 0x300000)` — both match the observed volumes exactly.
This confirms **`fat_nor` and `res_nor` are two partitions on this single external NOR
chip** (the region descriptor is a chip offset). *(This supersedes §40.12.4's "internal
1 MiB" annotation for `fat_nor`: the dump proves `fat_nor`'s `[0, 0x100000)` region is a
FAT12 volume on the EXTERNAL NOR, not the internal flash.)* The `0x400000` blob and the
`0x800000` / `0x900000` config regions lie **beyond both declared volumes** — vendor
factory / calibration / runtime-state space the mount table does not name.

### §40.14.1 REGION 1 — FAT12 volume @ `0x000000` (`fat_nor`, 1 MiB)

A complete FAT12 filesystem (volume label `NO NAME`, serial `0x00000000`).
**BPB:** bytes/sector 512, sectors/cluster 1, reserved sectors 1, FATs 1, root entries
512, total sectors 2048 (= 1.00 MiB), media `0xF8`, FAT length 7 sectors. OEM
`MSDOS5.0`, version `FAT `, boot signature `0x55AA` @ `0x1FE`. **Layout:** FAT @ `0x200`,
root directory @ `0x1000` (32 sectors = 512 entries), data @ `0x5000`; clusters 2..2009
(2008 data clusters). The 4 top-level directories use short names only (no LFN); the MP3
files carry LFN entries.

**Root directory = 4 subdirectories `1`, `2`, `3`, `4`** (root order 4,3,2,1). **16 MP3
files, 169,066 B total.** Every file decodes as **MPEG2 Layer III, 32 kbps, 16000 Hz,
144-byte frames** — vendor tone masters. 15 of 16 carry an ID3v2.3 tag (6328 B;
`bt_dconn` 7274 B) with embedded **Adobe XMP** (Adobe Audition CC 2017.0 / Windows,
created 2019-11-18/20, `dc:format="audio/mpeg"`, 16 kHz); `bt.mp3` is untagged.

Full listing (path | cluster | size | first-extent NOR offset | duration | comment):

| path | clus | size | NOR offset | dur | comment |
|---|---|---|---|---|---|
| `/4/bt_dconn.mp3` | 3 | 14890 | `0x005200` | 1.87s | ID3 7274 B + XMP — Bluetooth-DISCONNECT tone master |
| `/4/con_fail.mp3` | 33 | 11064 | `0x008E00` | 1.15s | ID3 + XMP — connect-FAIL tone |
| `/4/con_ok.mp3` | 55 | 11352 | `0x00BA00` | 1.22s | ID3 + XMP — connect-OK tone |
| `/4/fm.mp3` | 78 | 11064 | `0x00E800` | 1.15s | ID3 + XMP — FM tone |
| `/3/8.mp3` | 101 | 9912 | `0x011600` | 0.86s | ID3 + XMP — digit 8 |
| `/3/9.mp3` | 121 | 9912 | `0x013E00` | 0.86s | ID3 + XMP — digit 9 |
| `/3/bt.mp3` | 141 | 5472 | `0x016600` | 1.37s | **no ID3** — raw MPEG, Bluetooth tone |
| `/3/bt_conn.mp3` | 152 | 13656 | `0x017C00` | 1.80s | ID3 + XMP — Bluetooth-CONNECT tone master |
| `/2/4.mp3` | 180 | 10056 | `0x01B400` | 0.90s | ID3 + XMP — digit 4 |
| `/2/5.mp3` | 200 | 10488 | `0x01DC00` | 1.01s | ID3 + XMP — digit 5 |
| `/2/6.mp3` | 221 | 10200 | `0x020600` | 0.94s | ID3 + XMP — digit 6 |
| `/2/7.mp3` | 241 | 10344 | `0x022E00` | 0.97s | ID3 + XMP — digit 7 |
| `/1/0.mp3` | 263 | 10344 | `0x025A00` | 0.97s | ID3 + XMP — digit 0 |
| `/1/1.mp3` | 284 | 9912 | `0x028400` | 0.86s | ID3 + XMP — digit 1 |
| `/1/2.mp3` | 304 | 10488 | `0x02AC00` | 1.01s | ID3 + XMP — digit 2 |
| `/1/3.mp3` | 325 | 9912 | `0x02D600` | 0.86s | ID3 + XMP — digit 3 |

**Interpretation.** This is a **second, MP3-format tone bank** (digits 0-9 +
`bt`/`bt_conn`/`bt_dconn`/`con_ok`/`con_fail`/`fm`). It overlaps the JLFS bank's name
space but is MP3 (not WAV/wtg) and **adds `con_ok`/`con_fail`, which the JLFS bank does
not have**. The app's tone runner (§40.12.2) opens `storage/res_nor/C/tone/<name>.*` —
i.e. it plays the **JLFS/res_nor** bank, so this FAT12/`fat_nor` bank is **not referenced
by the tone table**; it is a vendor master / asset store (the Adobe-Audition-2019 XMP
stamps mark it as the original tone-master source) or serves a different playback path.

### §40.14.2 REGION 2 — JLFS "tone" volume @ `0x00100000` (`res_nor`)

The §40.13 volume, now **fully covered** (the 2 MiB v11 window had cut it at `0x300000`).
Volume header @ `0x100000`: `head_crc 0x4689`, `data_crc 0x6A50`, `addr(dir_start) 0x20`,
`vol_size 0x2B0BF0` (2,821,104 B), `attr 0x83`, name `tone`. First 16 bytes
`89 46 50 6a 20 00 00 00 f0 0b 2b 00 83 ff 00 00` = **v11 cross-check MATCH**. Directory
= **exactly 79 entries** (`sdfile_file_head`, 32 B, attr `0x02`) @ `vol+0x20..0x9FF`;
entry 79 @ `vol+0xA00` is the `index.idx` TIDX data (termination). `call_rem.wav` is the
only entry with a non-zero `index` field (idx = 1). Last file `call_rem.wav` ends at
`vol+0x2B0BEA` = the declared volume end. **All 20 files that were beyond the old
`0x300000` window are now present** (`forty`..`hundred`, `en_and`, `cn_10`, `cn_bai`,
`cn_call_rem`, `call_rem`).

Content mix: **71 WAV** (RIFF/WAVE, PCM 2 ch / 16-bit; English prompts + digits at
**11025 Hz**, cn digits + `tx_timeout` + `cn_10` + `cn_bai` at **22050 Hz**), **4 wtg**
(JieLi tone: `low_voltage` 990 B, `cn_low_volt` 930 B, `on` 380 B, `cn_on` 700 B),
**1 SBC** (`d_sound.sbc` 16,068 B), **1 TIDX** (`index.idx` 1114 B, the 78-label
bilingual prompt table). Full 79-entry table (data offset is vol-relative; NOR offset =
`0x100000` + data offset):

| file | data addr (vol) | NOR offset | len | idx | content |
|---|---|---|---|---|---|
| `index.idx` | `0x000A00` | `0x0100A00` | 1114 | 0 | TIDX tone-label table (78 bilingual labels) |
| `zero.wav` | `0x000E60` | `0x0100E60` | 30058 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.68s |
| `one.wav` | `0x0083D0` | `0x01083D0` | 23146 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.52s |
| `two.wav` | `0x00DE40` | `0x010DE40` | 21994 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.50s |
| `three.wav` | `0x013430` | `0x0113430` | 25450 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.58s |
| `four.wav` | `0x0197A0` | `0x01197A0` | 23146 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.52s |
| `five.wav` | `0x01F210` | `0x011F210` | 21994 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.50s |
| `six.wav` | `0x024800` | `0x0124800` | 27754 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.63s |
| `seven.wav` | `0x02B470` | `0x012B470` | 27754 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.63s |
| `eight.wav` | `0x0320E0` | `0x01320E0` | 20842 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.47s |
| `nine.wav` | `0x037250` | `0x0137250` | 23146 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.52s |
| `cn_0.wav` | `0x03CCC0` | `0x013CCC0` | 41578 | 0 | WAV PCM 2ch/16-bit 22050Hz 0.47s |
| `cn_1.wav` | `0x046F30` | `0x0146F30` | 36970 | 0 | WAV PCM 2ch/16-bit 22050Hz 0.42s |
| `cn_2.wav` | `0x04FFA0` | `0x014FFA0` | 41578 | 0 | WAV PCM 2ch/16-bit 22050Hz 0.47s |
| `cn_3.wav` | `0x05A210` | `0x015A210` | 43882 | 0 | WAV PCM 2ch/16-bit 22050Hz 0.50s |
| `cn_4.wav` | `0x064D80` | `0x0164D80` | 43882 | 0 | WAV PCM 2ch/16-bit 22050Hz 0.50s |
| `cn_5.wav` | `0x06F8F0` | `0x016F8F0` | 41578 | 0 | WAV PCM 2ch/16-bit 22050Hz 0.47s |
| `cn_6.wav` | `0x079B60` | `0x0179B60` | 41578 | 0 | WAV PCM 2ch/16-bit 22050Hz 0.47s |
| `cn_7.wav` | `0x083DD0` | `0x0183DD0` | 43882 | 0 | WAV PCM 2ch/16-bit 22050Hz 0.50s |
| `cn_8.wav` | `0x08E940` | `0x018E940` | 36970 | 0 | WAV PCM 2ch/16-bit 22050Hz 0.42s |
| `cn_9.wav` | `0x0979B0` | `0x01979B0` | 41578 | 0 | WAV PCM 2ch/16-bit 22050Hz 0.47s |
| `welcome.wav` | `0x0A1C20` | `0x01A1C20` | 68074 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.54s |
| `cn_welcome.wav` | `0x0B2610` | `0x01B2610` | 68074 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.54s |
| `lock.wav` | `0x0C3000` | `0x01C3000` | 21994 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.50s |
| `cn_lock.wav` | `0x0C85F0` | `0x01C85F0` | 47338 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.07s |
| `unlock.wav` | `0x0D3EE0` | `0x01D3EE0` | 31210 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.71s |
| `cn_unlock.wav` | `0x0DB8D0` | `0x01DB8D0` | 49642 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.12s |
| `save_mode.wav` | `0x0E7AC0` | `0x01E7AC0` | 41578 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.94s |
| `cn_save_mod.wav` | `0x0F1D30` | `0x01F1D30` | 49642 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.12s |
| `low_voltage.wtg` | `0x0FDF20` | `0x01FDF20` | 990 | 0 | wtg (JieLi tone, 10-B record framing) |
| `cn_low_volt.wtg` | `0x0FE300` | `0x01FE300` | 930 | 0 | wtg (JieLi tone, 10-B record framing) |
| `channel_m.wav` | `0x0FE6B0` | `0x01FE6B0` | 41578 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.94s |
| `cn_chann_m.wav` | `0x108920` | `0x0208920` | 45034 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.02s |
| `frequency_m.wav` | `0x113910` | `0x0213910` | 49642 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.12s |
| `cn_freq_m.wav` | `0x11FB00` | `0x021FB00` | 47338 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.07s |
| `confirm.wav` | `0x12B3F0` | `0x022B3F0` | 31210 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.71s |
| `cn_confirm.wav` | `0x132DE0` | `0x0232DE0` | 31210 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.71s |
| `cancel.wav` | `0x13A7D0` | `0x023A7D0` | 30058 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.68s |
| `cn_cancel.wav` | `0x141D40` | `0x0241D40` | 31210 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.71s |
| `on.wtg` | `0x149730` | `0x0249730` | 380 | 0 | wtg (JieLi tone, 10-B record framing) |
| `cn_on.wtg` | `0x1498B0` | `0x02498B0` | 700 | 0 | wtg (JieLi tone, 10-B record framing) |
| `off.wav` | `0x149B70` | `0x0249B70` | 17386 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.39s |
| `cn_off.wav` | `0x14DF60` | `0x024DF60` | 27754 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.63s |
| `menu.wav` | `0x154BD0` | `0x0254BD0` | 27754 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.63s |
| `cn_menu.wav` | `0x15B840` | `0x025B840` | 49642 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.12s |
| `d_sound.sbc` | `0x167A30` | `0x0267A30` | 16068 | 0 | SBC audio (key/dial sound) |
| `bt_conn.wav` | `0x16B900` | `0x026B900` | 55402 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.26s |
| `cn_bt_conn.wav` | `0x179170` | `0x0279170` | 54250 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.23s |
| `bt_dconn.wav` | `0x186560` | `0x0286560` | 61162 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.39s |
| `cn_bt_dconn.wav` | `0x195450` | `0x0295450` | 54250 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.23s |
| `fm_mode.wav` | `0x1A2840` | `0x02A2840` | 45034 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.02s |
| `cn_fm_mode.wav` | `0x1AD830` | `0x02AD830` | 49642 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.12s |
| `bt_mode.wav` | `0x1B9A20` | `0x02B9A20` | 49642 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.12s |
| `cn_bt_mode.wav` | `0x1C5C10` | `0x02C5C10` | 45034 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.02s |
| `tx_timeout.wav` | `0x1D0C00` | `0x02D0C00` | 99178 | 0 | WAV PCM 2ch/16-bit 22050Hz 1.12s |
| `ten.wav` | `0x1E8F70` | `0x02E8F70` | 23146 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.52s |
| `eleven.wav` | `0x1EE9E0` | `0x02EE9E0` | 30058 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.68s |
| `twelve.wav` | `0x1F5F50` | `0x02F5F50` | 25450 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.58s |
| `thirteen.wav` | `0x1FC2C0` | `0x02FC2C0` | 38122 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.86s |
| `fourteen.wav` | `0x2057B0` | `0x03057B0` | 32362 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.73s |
| `fifteen.wav` | `0x20D620` | `0x030D620` | 32362 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.73s |
| `sixteen.wav` | `0x215490` | `0x0315490` | 36970 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.84s |
| `seventeen.wav` | `0x21E500` | `0x031E500` | 40426 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.92s |
| `eighteen.wav` | `0x2282F0` | `0x03282F0` | 31210 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.71s |
| `nineteen.wav` | `0x22FCE0` | `0x032FCE0` | 38122 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.86s |
| `twenty.wav` | `0x2391D0` | `0x03391D0` | 30058 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.68s |
| `thirty.wav` | `0x240740` | `0x0340740` | 27754 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.63s |
| `forty.wav` | `0x2473B0` | `0x03473B0` | 27754 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.63s |
| `fifty.wav` | `0x24E020` | `0x034E020` | 30058 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.68s |
| `sixty.wav` | `0x255590` | `0x0355590` | 36970 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.84s |
| `seventy.wav` | `0x25E600` | `0x035E600` | 32362 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.73s |
| `eighty.wav` | `0x266470` | `0x0366470` | 23146 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.52s |
| `ninety.wav` | `0x26BEE0` | `0x036BEE0` | 30058 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.68s |
| `hundred.wav` | `0x273450` | `0x0373450` | 30058 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.68s |
| `en_and.wav` | `0x27A9C0` | `0x037A9C0` | 20842 | 0 | WAV PCM 2ch/16-bit 11025Hz 0.47s |
| `cn_10.wav` | `0x27FB30` | `0x037FB30` | 46186 | 0 | WAV PCM 2ch/16-bit 22050Hz 0.52s |
| `cn_bai.wav` | `0x28AFA0` | `0x038AFA0` | 41578 | 0 | WAV PCM 2ch/16-bit 22050Hz 0.47s |
| `cn_call_rem.wav` | `0x295210` | `0x0395210` | 54250 | 0 | WAV PCM 2ch/16-bit 11025Hz 1.23s |
| `call_rem.wav` | `0x2A2600` | `0x03A2600` | 58858 | 1 | WAV PCM 2ch/16-bit 11025Hz 1.33s |

### §40.14.3 REGIONS 3-6 — loose vendor / config / state data (not filesystems)

None of these carry a JLFS or FAT header; they are raw vendor data regions beyond the
two declared volumes.

**REGION 3 — unidentified vendor asset blob `[0x400000, 0x717000)` (3.16 MiB).**
Magic `dd cc bb aa` (= LE `0xAABBCCDD`) @ `0x400000`, followed by a **u32 index table**
of 8 valid section offsets + 7 zero terminators: `0x100, 0x2A908, 0x2AA08, 0x8C460,
0xB6E68, 0xBB080, 0x171EE8, 0x1A4D20` (all < blob size = valid intra-blob section
offsets). Section heads: `+0x100` = u16 pairs (`a4 00 e8 a1 a7 00 ec a1 ...`),
`+0x2AA08` = small values, `+0x2A908` onward high-entropy. Whole-region entropy **7.768**
(compressed / encrypted). Trailing strings are random garbage. **UNIDENTIFIED** — a
vendor asset / resource container with 8 indexed sections. Exactly **one** reference to
the `dd cc bb aa` magic exists in the app plaintext (`work/app_dec.bin` file `0x6cd54`
= VA `0x01E6CD54`, inside a code/data table — possibly a loader/validator; not traced).

**REGION 4 — BT device-name cache `[0x800000, 0x803000)` (12 KiB).** Starts with
`HW101`, then a **bonded-device name/record region**: strings `TIDE3`,
**`Jabra Evolve 654s`**, **`TID-PTT0cd28a-BO`**, **`TID-PTT-PC`**, then many `wndkp`
filler records. Entropy 0.082 (mostly sparse). This is an **external-NOR device-name
cache** — note it holds BOTH the Jabra headset AND the TID-PTT button names (the
two-device set), distinct from the internal-flash VM pairing bank (§40.11.3). The two
4 KiB islands at `0x805000` / `0x808000` are sparse remnants of the same record scheme
(`wndkp` / `gw.ad`).

**REGION 5 — channel / frequency memory `[0x900000, 0x902000)` (8 KiB).** Strings
`V0.01.02.0002`, `V2.01.02`, `V3.01.03B3` (firmware/version records) and
`Channel1`, `Channel2`, `Channel3`, interleaved with repeating **float32 patterns**
(`50 62 15 44`, `50 62 56 44` = frequency values). Entropy 0.734. = the radio's stored
channel/frequency memory + version stamps.

**REGION 6 — DTMF / CTCSS tone config tables `[0x903000, 0x904000)` +
`[0x905000, 0x906000)` (4 KiB each).** Strings `NOCALL`, `WIDE1`, `WIDE2`, `12345`,
plus **CTCSS/DTMF character-set tables** (the `^a`chejgliloorqtsv...` runs = XOR'd /
offset tone-letter tables). = signalling-tone (CTCSS/DCS/DTMF) configuration tables.

### §40.14.4 Gap check — what is NOT there

Verified all-`0xFF` (erased): `[0x3B1000,0x400000)` (316 KiB), `[0x717000,0x800000)`
(954 KiB), the `0x800000`-region inter-island gaps, and **`[0x906000,0x1000000)` =
7 MiB**. So ~12.5 MiB of the 16 MiB chip is unused. **No other volume header, no hidden
partition, no additional filesystem exists anywhere in the capture.**

### §40.14.5 Method + artifacts

Analysis tool: `work/ch40_noranalyze.py` (FAT12 BPB/cluster/dir walk + LFN decode +
MP3 frame eval; JLFS vol-header/79-entry dir scan + content sniff; mystery-region span
probe; gap check) → output `work/ch40_noranalysis.txt` (273 lines). MP3 deep-decode +
blob index: `work/ch40_norprobe3.py`. JLFS 79-entry detail + per-file WAV info also in
`work/ch40_resnor/MANIFEST.txt` (§40.13). Capture determinism: the v11.2 payload is the
first full-chip capture; the `0x100000` volume header matches the v11 capture
byte-for-byte.

### §40.14.6 Answers to the standing questions

* **"Are there more volumes than the tone JLFS volume?"** **YES — two.** FAT12 MP3 bank
  @ `0x0` (`fat_nor`) + JLFS WAV/wtg/SBC tone bank @ `0x100000` (`res_nor`). Plus one
  unidentified 3.1 MiB blob and three config/state regions.
* **"Where are the other tones / what plays them?"** The app's tone runner plays the
  **res_nor JLFS** bank (§40.12). The **fat_nor MP3** bank is a vendor master store not
  referenced by the tone table.
* **"Is the `[0, 0x100000)` prefix erased?"** **No** — it is the FAT12 `fat_nor` volume.
* **Internal-flash artifacts** (`cfg_tool.bin`, `config.dat`, `eq_cfg_hw.bin`,
  `md5.bin`) are **app-image offsets, not external-NOR data** — confirmed absent from
  this dump (they live in the internal 1 MiB chip's JLFS resource chain, §40.2).


### §40.14.7 REGION 4 DECODED 2026-12-12 — the BT name cache has exact structure + SURVIVES reflashes

Byte-exact re-read of `work/ch44_nor_cap11_2.bin` (file offset = NOR addr + 23 B header).
Corrects two §40.14.3 regex-merge artifacts and adds the record layout + the persistence
insight.

**Own-identity slots (256 B each):** `HW101` @`0x800000` (radio hardware id) and `TIDE3`
@`0x800100` (product id, TIDRadio E3) — 5-byte ASCII + `0xFF` fill, NO BD_ADDR.
`[0x800200,0x801000)` all-`0xFF`.

**Device records @`0x801000`, fixed 50 B (0x32) stride, exactly 3 records.** Layout per
record: `[byte0 = class flag][byte1 = name length][name (len bytes, NO NUL)][BD_ADDR 6 B
LITTLE-ENDIAN LSB-first][zero-pad to 0x32]`:

| Rec | @ | flag | len | name | BD_ADDR (stored → resolved) |
|---|---|---|---|---|---|
| 1 | `0x801000` | `0x03` (headset/HFP) | 15 | `Jabra Evolve 65` | `34 73 e2 4b 5c 74` → **74:5C:4B:E2:73:34** |
| 2 | `0x801032` | `0x00` (accessory/SPP) | 15 | `TID-PTT0cd28a-B` | `4f 12 fb e7 e5 6f` → **6F:E5:E7:FB:12:4F = THE BUTTON ✓** |
| 3 | `0x801064` | `0x00` | 10 | `TID-PTT-PC` | `a6 e3 55 80 de 90` → **90:DE:80:55:E3:A6** |

- `len` = EXACT name length (Rec2/Rec3: name immediately followed by BD_ADDR, no padding).
  Rec1's device-reported name (`Jabra Evolve 654s`, 17 chars) is **truncated to the 15 B
  field**; the §40.14.3 strings `Jabra Evolve 654s` / `TID-PTT0cd28a-BO` were regex runs
  merging the name + the first 1–2 BD_ADDR bytes that happen to be printable (`4s` =
  `34 73`; `O` = `4f`). Endianness proven via Rec2 (stored = reverse of the known button
  address) — and the button address matches ch.38/39's `6F:E5:E7:FB:12:4F` exactly ⇒ the
  cache is live/current.
- `wndkp` ×3 @`0x802015/0x80202b/0x802041` (stride 0x16) + the `0x805000`/`0x808000`
  islands: separate filler/record scheme, NOT device names (unchanged from §40.14.3).

★ **Persistence insight (the operational finding):** the external NOR is **not touched by
internal-flash reflashes** ⇒ this cache SURVIVES every S1/JK/v44/v45/v45-console flash —
unlike the internal VM bank (@`0xC9000` names+link keys, device bytes @`0xC8FE0`) which a
full-chip restore destroys (the splice discipline, ARTIFACTS §4). The cache holds
name+BD_ADDR ONLY — **no link keys**; the cryptographic bond stays in the VM. So device
names/addresses persist across reflashes but pairing does NOT survive a full reflash.

**Usefulness:** the radio persistently remembers the Jabra AND both TID-PTT identities
(button + PC adapter) independent of our internal-flash work. Read-only — no firmware
conflict. The ch.45 console CANNOT read external NOR (RAM/XIP only); inspection needs the
ch.44 nor-dump route. **Follow-up (UNVERIFIED):** if firmware mirrors this cache into RAM
at boot, the console could read the mirror to see remembered devices instantly — would
need a static pass for the NOR-offset-`0x800000` reader + its RAM target.
