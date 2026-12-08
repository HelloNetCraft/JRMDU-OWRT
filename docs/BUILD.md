# Developer Build & Source Modification Guide

This document explains how the published JRDU4311 OpenWrt `6.18.41` Bank-2 firmware was built, which source files were added/modified, and how developers can reproduce the build.

> [!NOTE]
> Regular users installing OpenWrt **do not need to build anything** — verified binaries are ready in [firmware/downloads/](../firmware/downloads/).

## 1. Upstream OpenWrt Base & Toolchain

Extracted directly from `source/device-config/` (`version.buildinfo`, `feeds.buildinfo`, `openwrt-bank2.config`):

| Item | Value |
| :--- | :--- |
| **OpenWrt Base Commit** | [`82e2e4f492d58b5b6afaf5b55d8286c58da9c224`](https://github.com/openwrt/openwrt/commit/82e2e4f492d58b5b6afaf5b55d8286c58da9c224) (`r0-82e2e4f`, 2026-08-11) |
| **Feeds (`packages`)** | `https://git.openwrt.org/feed/packages.git^712ee13a837449fd91b5279048303d3a790d691b` |
| **Feeds (`luci`)** | `https://git.openwrt.org/project/luci.git^4c0a4eda5ea17f9e81fc860366d7d04ce3c21b8e` |
| **Linux Kernel** | `6.18.41` |
| **Target / Subtarget / Profile** | `rtl819x` / `rtl8197f` / `DEVICE_comtrend_jrdu4311-bank2` |
| **Architecture / Toolchain** | `mipsel_24kc`, `GCC 14.4.0`, `musl 1.2.6`, `apk-mbedtls 3.0.5` |

For complete file-by-file origin, modified vs. original code attribution, and licenses, see [SOURCES.md](SOURCES.md).

## 2. Architecture & JRDU4311 Modifications

The `rtl819x` subtarget structure builds on [`Elengal/openwrt-rx23302`](https://github.com/Elengal/openwrt-rx23302), adapted and extended specifically for the **Comtrend JRDU4311** SPI NAND + RTL8370B hardware:

1. **SPI NAND Controller Driver ([`spi-rtl819x-snafc.c`](../source/patches/target-rtl819x/drivers/spi-rtl819x-snafc.c)):**
   - Linux `6.18` `spi_mem` driver for Realtek's `0x1801a400` SNAFC controller, supporting Winbond `W25N01GV` (`0xEFAA21`) 2 KiB pages, 64 B OOB, DMA/PIO transfers, and hardware ECC.
2. **External Switch Driver ([`rtl8367b.c`](../source/patches/target-rtl819x/drivers/rtl8367b.c) & [`rtl8366_smi.h`](../source/patches/target-rtl819x/drivers/rtl8366_smi.h)):**
   - Added `RTL8367B_CHIP_RTL8370B` (`0x6368`, 10 ports, CPU `Port 9` / `EXT1`).
   - Loads the `1332`-byte `RTL8370B_EXT_FW` blob (`0xe000..0xe533`) and configures `0x1dc1`, `0x1b33`, `0x1b24`, `0x1b25`, `0x1d92`, and `0x088c` so `EXT1` RGMII links cleanly with the `RTL8197F` SoC.
3. **SoC Internal Switch / Ethernet ([`rtl819x_eth.c`](../source/patches/target-rtl819x/drivers/rtl819x_eth.c)):**
   - Configures `P0GMIICR` (`0xBB80414C = 0x00037D44`), RGMII TX mux/drive (`0x18000850`), and registers `VID 960` (`rtl819x_intsw_zapis_vlan(960, ...)`) so frames between `eth0` and `RTL8370B` `Port 9` forward cleanly.
4. **Bank-2 DTS & Partition Map ([`rtl8197f_comtrend_jrdu4311-bank2.dts`](../source/device-config/dts/rtl8197f_comtrend_jrdu4311-bank2.dts)):**
   - Keeps `boot`, `setting`, `linux_stock`, `rootfs_stock`, `boot2`, `setting2`, `stock_data`, `CFG`, `fw-backup`, and `MP_DATA` read-only while dedicating `mtd6` (`kernel`), `mtd7` (`rootfs`), and `mtd8` (`ubi`) to OpenWrt.
5. **Image Builder & Checksum Trailer ([`jrdu4311-image.py`](../source/patches/target-rtl819x/jrdu4311-image.py), [`rtl8197f.mk`](../source/patches/target-rtl819x/image/rtl8197f.mk)):**
   - Prepends the 16-byte `cr6c` header (`start=0x80A00000`, `burn=0x00900000`) with 16-bit BE zero-sum kernel checksum.
   - Pads SquashFS to 4 KiB + 2 bytes, writes the `len - 640` stamp at offset `8`, and appends the 16-bit BE zero-sum trailer required by `SDK3414B-v1.1`.
   - Builds the UBI volume image (`MKUBIFS_OPTS="-m 2048 -e 126976 -c 140"`, `UBINIZE_OPTS="-m 2048 -p 128KiB"`).
6. **Target Flashing & Boot Counter Tools:**
   - [`jrdu4311_nandwrite.c`](../tools/nand/jrdu4311_nandwrite.c) and [`jrdu4311_bootcfg.c`](../tools/nand/jrdu4311_bootcfg.c), paired with `/etc/init.d/jrdu4311-bootcfg` (`START=99`) to reset `bootcnt` to `0` once UBIFS `/overlay` mounts.
7. **Core OpenWrt Tree Patch ([`openwrt-core.patch`](../source/patches/openwrt-core.patch)):**
   - Enables `tools/cvimg`, `feeds-patches/` support in `include/package.mk`, `wext` backend toggle for `rtl819x` in `iwinfo`, and fixes `netifd/utils.uc` EOF loop handling.

## 3. Reproducing the Build (Ubuntu / Debian / WSL)

1. Check out OpenWrt at commit `82e2e4f492d58b5b6afaf5b55d8286c58da9c224`:
   ```bash
   git clone https://github.com/openwrt/openwrt.git
   cd openwrt
   git checkout 82e2e4f492d58b5b6afaf5b55d8286c58da9c224
   ```
2. Apply [`source/patches/openwrt-core.patch`](../source/patches/openwrt-core.patch) and copy target files (`target/linux/rtl819x/`, `feeds-patches/`, `scripts/jrdu4311-image.py`, `tools/cvimg/` — noting `tools/cvimg` and shared `rx23302` target files originate from `Elengal/openwrt-rx23302`).
3. Configure feeds from [`source/device-config/feeds.buildinfo`](../source/device-config/feeds.buildinfo):
   ```bash
   cp ../source/device-config/feeds.buildinfo feeds.conf
   ./scripts/feeds update -a
   ./scripts/feeds install -a
   ```
4. Apply [`source/device-config/openwrt-bank2.config`](../source/device-config/openwrt-bank2.config) as `.config`, run `make defconfig`, and build:
   ```bash
   cp ../source/device-config/openwrt-bank2.config .config
   make defconfig
   make -j$(nproc)
   ```

Outputs appear under `bin/targets/rtl819x/rtl8197f/`.
