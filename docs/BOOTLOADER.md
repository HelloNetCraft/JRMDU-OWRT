# Realtek Bootloader & Dual-Bank Boot Metadata (`CFG`)

The JRDU4311 runs a two-stage **Realtek `SDK3414B-v1.1`** bootloader (built `2023.12.20-08:16+0000 v3.4.14b`, `996 MHz`), **not** standard U-Boot.

## 1. Boot Flow

1. **Stage-1 ROM / Bootloader (`400 MHz` CPU / `533 MHz` DDR2):**
   - Initializes Winbond `W25N01GV` SPI NAND (`rdid=0x00efaa21`, `128 MiB`).
   - Reads the active bank from `CFG` (`/dev/mtd10`, `"hwbt"` header) and loads Stage-2 (`jump 0xa0500010`).
2. **Stage-2 Bootloader (`996 MHz`, `38400 8N1`):**
   - Prints hardware/BBT status (`Write PLL1=80c00042`, `Realtek RTL8197F-VG boot code ... v3.4.14b (996MHz)`).
   - Briefly checks for the `ESC` (`0x1b`) key (`is_boot_stop = 0x00000000`).
   - If **`ESC`** is received: prints `---Escape booting by user`, initializes `RTL8370B` (`---Ethernet init Okay!`), and drops to the **`<RealTek>`** prompt.
   - Otherwise: validates the active bank's `cr6c` kernel checksum and SquashFS `stamp + 642` checksum trailer, then boots Linux.

## 2. Verified `<RealTek>` Console Commands

Captured directly from Stage-2 `<RealTek>?`:

| Command | Usage | Purpose in This Project |
| :--- | :--- | :--- |
| `EW <addr> <w1> [<w2>]` | `EW A0900100 3c08b814 35087000` | Writes 32-bit words into uncached RAM (`0xA0900100`) to load the fast UART receiver stub |
| `DW <addr> <count>` | `DW A0a00000 8` | Dumps 32-bit memory words to verify stub and uploaded `cr6c` image header |
| `J <addr>` | `J A0900100` / `J 80a00010` | Jumps to MIPS code (`0xA0900100` for UART loader stub; `0x80a00010` to boot `initramfs` past its 16-byte `cr6c` header) |
| `?` | `?` | Lists Stage-2 commands (`db`, `dw`, `eb`, `ew`, `cmp`, `cpy`, `j`, `xmrx`, `tftp`, `snfrd`, `snfse`, etc.) |

> [!NOTE]
> **Why `ramboot_jrdu4311.py` loads via UART (`EW` + `115200`) instead of `tftp`:** The verified installation path uses Stage-2's `EW` + `J` fast UART upload (`4,918,466` bytes in under ~8 minutes at `115200` baud with per-4 KiB checksum retries), which works independently of stock switch VLAN 960 behavior in Stage-2 without needing a TFTP server on Windows.

## 3. Dual-Bank `CFG` Metadata (`/dev/mtd10`, `"hwbt"`)

Stock `boot-cfg` and OpenWrt's [`jrdu4311-bootcfg`](../tools/nand/jrdu4311_bootcfg.c) read and update the `"hwbt"` record at offset `0` of `/dev/mtd10` (`CFG`):

| Byte Offset | Field | Value on Bank-2 OpenWrt | Meaning |
| :--- | :--- | :--- | :--- |
| `0x00..0x03` | Magic | `"hwbt"` | Header signature |
| `0x08` | `bootbank` | `1` (`0` = Bank 1 Stock, `1` = Bank 2 OpenWrt) | Selects which firmware bank Stage-2 boots |
| `0x09` | `bootmaxcnt` | `10` | Maximum failed boots before automatic bank fallback |
| `0x0a` | `bootcnt` | `0` (incremented to `1` by bootloader before each boot) | **Must be reset to `0`** after boot succeeds, or after 10 boots the bootloader switches `bootbank` back |
| `0x0c..0x2b` | `bootver` | `SDK3414B-v1.1` | Bootloader version string |

### Automatic Boot-Counter Maintenance

OpenWrt includes `/etc/init.d/jrdu4311-bootcfg` (`START=99`), which runs at the end of every permanent boot:
- Verifies `"CFG"` exists in `/proc/mtd` and `/overlay` is mounted as `ubifs` (so temporary RAM-boots do **not** touch `CFG`).
- If `bootbank == 1` and `bootcnt != 0`: temporarily loads `mtd-rw i_want_a_brick=1`, runs `jrdu4311-bootcfg set_cnt 0`, and unloads `mtd-rw`.
- Confirmed on live cold boots: bootloader logs `bootbank = 1 ,bootcnt=1` at reset, and once OpenWrt finishes booting `jrdu4311-bootcfg get_all` reports `bootbank=1`, `bootcnt=0`.
