# Changelog

All notable changes to the Comtrend / Jio JRDU4311 OpenWrt project are documented here.

## [1.0.0] - 2026-12-08

### Verified Hardware & Firmware Release
- Published tested OpenWrt `6.18.41` (`r0-82e2e4f`, target `rtl819x/rtl8197f`, profile `comtrend_jrdu4311-bank2`) images for Bank-2 dual-boot installation on the JRDU4311 RMDU.
- Verified Winbond `W25N01GV` (`0xEFAA21`, 128 MiB SPI NAND) driver (`spi-rtl819x-snafc.c`), permanent UBI/UBIFS `/overlay` (`rootfs_data` on `/dev/mtd8`), and automatic Realtek `CFG` (`bootcnt=0`) boot-counter maintenance (`jrdu4311-bootcfg`).
- Verified `RTL8370MB` / `RTL8370B` (`0x6368` rev `0010`) 8-port Gigabit switch + `EXT1` RGMII CPU port (`Port 9`) bringup, LuCI Web UI, and SSH access.
- Verified flat plug-and-play switch + DHCP server setup (`192.168.5.1/24`, untagged `eth0` across all 8 RJ45 ports).
- Added verified UART PCB photos, annotated `JC1` 2x2 pinout, wiring diagrams, automated UART RAM-boot utility (`ramboot_jrdu4311.py`), SPI-NAND flashing/CFG utilities, developer patches, and GitHub Actions CI validation workflow.
