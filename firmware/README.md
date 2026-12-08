# JRDU4311 Bank-2 OpenWrt Firmware Files

This directory contains the final, hardware-verified OpenWrt `6.18.41` (`r0-82e2e4f`) images for the **Comtrend / Jio JRDU4311 RMDU** (`rtl819x/rtl8197f`, profile `comtrend_jrdu4311-bank2`).

> [!IMPORTANT]
> Only the **4 binaries actually required and verified on live JRDU4311 hardware** are published here. Experimental/untested artifacts (such as `squashfs-sysupgrade.bin`, `squashfs-fwupg.bin`, and Bank-1 single-boot builds) are intentionally excluded so new users cannot accidentally flash an untested image.

## Published Files (`firmware/downloads/`)

| Filename | Size (Bytes) | Target MTD / Role | Verification Status |
| :--- | ---: | :--- | :--- |
| `openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-initramfs-kernel.bin` | `4,918,466` | RAM (`0xA0A00000` / `0x80a00010`) — temporary UART boot & recovery | **Tested & verified** |
| `openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-kernel.bin` | `2,192,898` | `/dev/mtd6` (`kernel`, `0x3000000`, 6 MiB, `cr6c` header) | **Tested & verified** |
| `openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-rootfs.bin` | `2,867,202` | `/dev/mtd7` (`rootfs`, `0x3600000`, 6 MiB, SquashFS + BE trailer) | **Tested & verified** |
| `openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-ubi.bin` | `1,966,080` | `/dev/mtd8` (`ubi`, `0x3c00000`, 20 MiB, `ubiformat` `rootfs_data`) | **Tested & verified** |
| `openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2.manifest` | `3,463` | Installed OpenWrt package manifest | **Verified build metadata** |

## Checksums & Metadata

- Human-readable checksum list: [SHA256SUMS](SHA256SUMS)
- Machine-readable metadata: [manifest.json](manifest.json)

### Verify SHA-256 Checksums Before Flashing

**Windows (PowerShell):**

```powershell
cd firmware
Get-FileHash .\downloads\* | Format-Table Algorithm, Hash, Path -AutoSize
```

**Linux / macOS / WSL:**

```bash
cd firmware
sha256sum -c SHA256SUMS
```

Expected output for all 5 files must report `OK` (or match the exact SHA-256 hashes in [SHA256SUMS](SHA256SUMS)).

## Feature Support Matrix (JRDU4311 Bank 2)

| Component | Status | Notes |
| :--- | :--- | :--- |
| CPU (`RTL8197F`, MIPS 24Kc @ 996 MHz, 64 MiB DDR2) | **Tested & working** | `Linux 6.18.41` |
| SPI NAND (`Winbond W25N01GV`, `0xEFAA21`, 128 MiB) | **Tested & working** | `spi-rtl819x-snafc.c`, bad blocks skipped cleanly |
| Persistent UBIFS Overlay (`/dev/ubi0_0` on `/overlay`) | **Tested & working** | ~13.3 MiB usable after resizing to partition PEBs |
| Dual-Bank Metadata (`CFG` `/dev/mtd10`, `jrdu4311-bootcfg`) | **Tested & working** | Auto-resets `bootcnt` to `0` on clean Bank-2 boot |
| Switch ASIC (`RTL8370MB` / `RTL8370B`, `0x6368`) | **Tested & working** | 8x 1GbE ports + CPU `Port 9` (`EXT1` RGMII) |
| LuCI Web UI (`uhttpd` on `:80`) & SSH (`dropbear` on `:22`) | **Tested & working** | Default `192.168.33.1`; plug-and-play `192.168.5.1` + DHCP tested |
| Stock Bank 1 Preservation (`/dev/mtd2`, `/dev/mtd3`) | **Verified preserved** | Bank-2 install never touches Bank 1 or bootloaders |
| `sysupgrade` (`squashfs-sysupgrade.bin`) | **Built / not live-tested** | Implemented in `platform.sh`; omitted from recommended downloads |
| MSP430 Reverse-PoE keepalive daemon (`/proc/comtrend`) | **Unsupported** | Hardware MSP430 runs autonomously; keepalive/telemetry not ported |
| Hardware NAT (`rtl819x-hwnat`) & custom status LEDs | **Experimental / untested** | Standard kernel forwarding works; `rx23302` LED defaults inherited |
