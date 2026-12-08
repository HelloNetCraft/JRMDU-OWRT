# SPI NAND Flash & Dual-Bank Partition Layout

The JRDU4311 uses a **128 MiB (`134,217,728` byte) Winbond W25N01GV** SPI NAND chip (`rdid=0x00efaa21`) connected to the RTL8197F SNAFC controller at `0x1801a400`.

![JRDU4311 NAND Bank-2 Partition Layout](../hardware/diagrams/nand-bank-layout.svg)

## 1. Verified NAND Geometry

Captured from live OpenWrt `6.18.41` kernel (`spi-nand spi0.0: Winbond SPI NAND was found`) and stock `/proc/nandinfo`:

- **Total Capacity:** `128 MiB` (`134,217,728` bytes, `1024` eraseblocks)
- **Page Size (`writesize`):** `2048` bytes (`2 KiB`)
- **OOB Size (`oobsize`):** `64` bytes
- **Eraseblock Size (`erasesize`):** `131,072` bytes (`128 KiB`, `64` pages per block)
- **ECC:** `8` bits/page (on-die Winbond ECC)
- **Reserved Block Area (`RBA`):** `51` blocks at the end of flash for NAND bad-block management

## 2. Active Bank-2 DTS Partition Table (`rtl8197f_comtrend_jrdu4311-bank2.dts`)

OpenWrt `comtrend_jrdu4311-bank2` exposes **13 fixed partitions** on `spi0.0`:

| MTD | DTS Label | Offset (Hex) | Size (Hex) | Size (MiB) | Access | Purpose |
| :--- | :--- | :--- | :--- | ---: | :--- | :--- |
| `mtd0` | `boot` | `0x0000000` | `0x0500000` | `5.0` | Read-Only | Bank 1 bootloader & BBT |
| `mtd1` | `setting` | `0x0500000` | `0x0300000` | `3.0` | Read-Only | Bank 1 stock YAFFS2 MIBs (`hw.bin`) |
| `mtd2` | `linux_stock` | `0x0800000` | `0x0600000` | `6.0` | Read-Only | **Preserved Stock Bank-1 Kernel** |
| `mtd3` | `rootfs_stock` | `0x0e00000` | `0x1a00000` | `26.0` | Read-Only | **Preserved Stock Bank-1 RootFS** |
| `mtd4` | `boot2` | `0x2800000` | `0x0500000` | `5.0` | Read-Only | Bank 2 bootloader mirror |
| `mtd5` | `setting2` | `0x2d00000` | `0x0300000` | `3.0` | Read-Only | Bank 2 stock MIBs |
| **`mtd6`** | **`kernel`** | `0x3000000` | `0x0600000` | **`6.0`** | **Read-Write** | **OpenWrt Bank-2 Kernel (`cr6c`)** |
| **`mtd7`** | **`rootfs`** | `0x3600000` | `0x0600000` | **`6.0`** | **Read-Write** | **OpenWrt Bank-2 SquashFS + BE trailer** |
| **`mtd8`** | **`ubi`** | `0x3c00000` | `0x1400000` | **`20.0`** | **Read-Write** | **OpenWrt Bank-2 UBIFS Overlay (`rootfs_data`)** |
| `mtd9` | `stock_data` | `0x5000000` | `0x0800000` | `8.0` | Read-Only | Vendor JFFS2 `data` partition |
| `mtd10` | `CFG` | `0x5800000` | `0x0100000` | `1.0` | Read-Only* | Realtek `"hwbt"` bootbank / bootcnt metadata |
| `mtd11` | `fw-backup` | `0x5900000` | `0x1000000` | `16.0` | Read-Only | Vendor JFFS2 backup MIBs |
| `mtd12` | `MP_DATA` | `0x6900000` | `0x0100000` | `1.0` | Read-Only | Factory MP data |

*\*`mtd10` (`CFG`) is read-only in DTS to prevent accidental edits; `mtd-rw i_want_a_brick=1` is loaded briefly only when updating `bootbank` or `bootcnt` with `jrdu4311-bootcfg`.*

## 3. Why Bank 2 Uses `ubi` + `rootfs_data` Separately

The Realtek Stage-2 bootloader validates:
1. A 16-byte `cr6c` header and 16-bit big-endian checksum on `kernel` (`mtd6`), and
2. A SquashFS length stamp at offset `8` plus a 2-byte big-endian zero-sum trailer at `stamp + 642` on `rootfs` (`mtd7`).

Placing writable user configuration inside a separate **20 MiB `ubi` partition (`mtd8`)** keeps `mtd7` completely static so the bootloader's rootfs checksum never breaks when files change in `/etc` or `/overlay`.

## 4. Critical NAND Flashing & Bad-Block Rules

1. **Always skip bad blocks cleanly:** Real SPI NAND chips commonly have factory-marked bad blocks (for example, the verified unit had 4 bad blocks in `/dev/mtd8` at `0x60000`, `0x80000`, `0xa0000`, and `0x180000`). Both `jrdu4311-nandwrite` and `ubiformat` check `MEMGETBADBLOCK` and skip them automatically. **Never** write raw `dd` directly to `/dev/mtdX`.
2. **Always use `ubiformat` (not `jrdu4311-nandwrite`) for `/dev/mtd8`:** Writing the ~1.97 MiB `squashfs-ubi.bin` with `jrdu4311-nandwrite` leaves stale UBI erase-counter headers in later blocks of the 20 MiB partition and causes `ubiattach` to fail (`bad image sequence number`). Running `ubiformat /dev/mtd8 -y -f ...` formats all good blocks in `/dev/mtd8` properly.
3. **Never write `mtd0`, `mtd1`, `mtd2`, `mtd3`, `mtd4`, or `mtd5`:** Stock Bank 1 remains intact as your safety net if anything ever goes wrong in Bank 2.
