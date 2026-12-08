# Tools & Utilities

This directory contains the host-side scripts and target C source utilities used during the verified JRDU4311 Bank-2 OpenWrt installation.

## Directory Contents

| Path | Runs On | Purpose |
| :--- | :--- | :--- |
| [uart/ramboot_jrdu4311.py](uart/ramboot_jrdu4311.py) | Host PC (Windows / Linux) | Automates catching `<RealTek>` Stage-2 over 38400 baud UART, loading the MIPS stub, uploading `initramfs-kernel.bin` at 115200 baud with per-chunk checksum verification, and jumping to `0x80a00010`. |
| [nand/jrdu4311_nandwrite.c](nand/jrdu4311_nandwrite.c) | JRDU4311 OpenWrt (`/usr/sbin/jrdu4311-nandwrite`) | Bad-block-aware SPI-NAND flasher and CRC32 readback verifier. Restricts writes to Bank 2 (`/dev/mtd6`, `/dev/mtd7`, `/dev/mtd8`) unless `--force` is passed. **Already bundled inside the OpenWrt images.** |
| [nand/jrdu4311_bootcfg.c](nand/jrdu4311_bootcfg.c) | JRDU4311 OpenWrt (`/usr/sbin/jrdu4311-bootcfg`) | Inspects and updates Realtek `hwbt` metadata (`bootbank`, `bootcnt`) in the `CFG` partition (`/dev/mtd10`). **Already bundled inside the OpenWrt images.** |
| [windows/set-windows-vlan.ps1](windows/set-windows-vlan.ps1) | Windows (Admin PowerShell) | Optional helper to switch a Windows Ethernet adapter between untagged DHCP defaults and VLAN 960 (`192.168.33.2/24`). Not required for OpenWrt Bank 2, only useful if interacting with unmodified stock firmware. |

> [!NOTE]
> You do **not** need to cross-compile `jrdu4311_nandwrite.c` or `jrdu4311_bootcfg.c` yourself. Both utilities are already pre-installed in `/usr/sbin/` inside the published OpenWrt `initramfs` and `squashfs-rootfs` images.
