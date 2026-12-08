# Sources, Attribution & Licenses

This document provides an engineering breakdown of upstream components, reused or modified code, external hardware research, and applicable licenses used in **JRMDU-OWRT**. File-level copyright and `SPDX-License-Identifier` headers inside [source/](../source/) and [tools/](../tools/) remain intact and take precedence.

> [!NOTE]
> JRMDU-OWRT is an independent community project for the Comtrend / Jio JRDU4311 RMDU. Inclusion or acknowledgement of external repositories does **not** imply endorsement, official collaboration, or responsibility by those authors for JRDU4311-specific hardware modifications, flashing procedures, or binaries.

---

## 1. Upstream OpenWrt & Toolchain Base

| Component | Repository / Source | Pinned Version | License |
| :--- | :--- | :--- | :--- |
| **OpenWrt Build System & Base OS** | [openwrt/openwrt](https://github.com/openwrt/openwrt) | Commit `82e2e4f492d58b5b6afaf5b55d8286c58da9c224` (`r0-82e2e4f`) | GPL-2.0-only (+ per-package licenses) |
| **OpenWrt Packages Feed** | [packages.git](https://git.openwrt.org/feed/packages.git) | Commit `712ee13a837449fd91b5279048303d3a790d691b` | Per-package open-source licenses |
| **OpenWrt LuCI Feed** | [luci.git](https://git.openwrt.org/project/luci.git) | Commit `4c0a4eda5ea17f9e81fc860366d7d04ce3c21b8e` | Apache-2.0 |
| **Linux Kernel** | Linux kernel via OpenWrt | `6.18.41` | GPL-2.0 |

---

## 2. External Repositories & Attribution

| Repository | Maintainer / Author(s) | License | Contribution Type & How Used |
| :--- | :--- | :--- | :--- |
| [Elengal/openwrt-rx23302](https://github.com/Elengal/openwrt-rx23302) | **Elengal** | GPL-2.0 | **Modified & Reused Code + Build Methodology:** Provided the RTL8197F OpenWrt `Linux 6.18` target skeleton (`target/linux/rtl819x/`), pinned OpenWrt commit/feeds methodology, SoC DTSI files (`RTL819X.dtsi`, `RTL8197F*.dtsi`), `rtl819x_eth.*` base Ethernet driver, `rtl8367b.c` / `rtl8366_smi.*` switch drivers, `patches-6.18/`, `base-files/` templates (`02_network`, `06_switch_vlan_ids`, `platform.sh`), `tools/cvimg`, `feeds-patches/`, and `openwrt-core.patch` fixes (`include/package.mk`, `netifd/utils.uc`). Extended in JRMDU-OWRT for `comtrend_jrdu4311-bank2` DTS, `RTL8370B` (`0x6368`, `EXT1` RGMII), `VID 960` CPU-port forwarding, and UBIFS Bank-2 sysupgrade support. |
| [rathneshh/jio-rmdu-switch-conversion](https://github.com/rathneshh/jio-rmdu-switch-conversion) | **rathneshh** (README credited to *junkmahn & Antigravity*) | Unspecified *(attribution preserved)* | **Hardware Research + Reference Photographs:** Provided JRDU4311 reverse-engineering documentation, stock `38400 8N1` serial console discovery, `VLAN 960` / port-isolation research, Reverse-PoE (Yellow Ports 1–7 PD) and Port 8 Active PoE Output (TI MSP430 PSE) hardware findings, and the original unmodified reference photographs preserved in [hardware/board/](../hardware/board/) and [hardware/uart/](../hardware/uart/) from which JRMDU-OWRT's annotated PCB/UART diagrams were derived. |
| [rastral-null/openwrt-ts7022](https://github.com/rastral-null/openwrt-ts7022) | **rastral-null** | GPL-2.0 | **Development Reference:** Fork and adaptation of `openwrt-rx23302` for the Transerv TS-7022 (`RTL8197F`, `Linux 6.18.41`). Consulted for RTL8197F build-system structure and clear source/license provenance documentation practices (`docs/sources.md`). No TS-7022 board code or binaries were copied directly. |
| [Putpocket/iptime-a2004mu-openwrt](https://github.com/Putpocket/iptime-a2004mu-openwrt) | **Putpocket** | GPL-2.0 | **Technical Research Reference:** Independent Linux `6.18` OpenWrt port for the ipTIME A2004MU (`RTL8197F` + `RTL8367RB`). Consulted for Linux `6.18` RTL8197F platform/switch integration research, 64 MiB stability lessons, and safety/provenance standards (also studied by `openwrt-rx23302` for CPU-tag/router-mode concepts). No A2004MU source code was copied directly into JRMDU-OWRT. |
| [dc-voltage/RMDU-4301-8Port-Reverse-PoE-Managed-Switch-Unlock](https://github.com/dc-voltage/RMDU-4301-8Port-Reverse-PoE-Managed-Switch-Unlock) | **dc-voltage** (DC-Voltage Network) | MIT | **Hardware & Telemetry Reference:** Investigated during initial hardware discovery for stock Comtrend RMDU-4301/4311 `38400 8N1` UART behavior, `/proc/comtrend/` Reverse-PoE TI MSP430 (`0xBB82`) voltage telemetry (`P0_mV`–`P6_mV`), and port role research. No scripts or binaries were copied into JRMDU-OWRT. |

---

## 3. File-Level Provenance (`source/` and `tools/`)

### Original JRDU4311 Implementations in JRMDU-OWRT (`GPL-2.0-only`)

The following components were authored specifically for **JRMDU-OWRT** based on JRDU4311 hardware/bootloader reverse engineering:

- `source/patches/target-rtl819x/drivers/spi-rtl819x-snafc.c` — Linux `6.18` `spi_mem` driver for Realtek's `0x1801a400` SNAFC SPI-NAND controller (`Winbond W25N01GV`).
- `source/device-config/dts/rtl8197f_comtrend_jrdu4311.dts` & `rtl8197f_comtrend_jrdu4311-bank2.dts` — JRDU4311 hardware & Bank-2 UBIFS partition maps.
- `source/patches/target-rtl819x/jrdu4311-image.py` — Firmware image builder generating `cr6c` kernel headers and `SDK3414B-v1.1` SquashFS length/checksum trailers.
- `tools/nand/jrdu4311_nandwrite.c` & `tools/nand/jrdu4311_bootcfg.c` — Bad-block-aware Bank-2 NAND flasher/verifier and `CFG` (`hwbt`) bootbank/bootcnt utility, paired with `base-files/etc/init.d/jrdu4311-bootcfg`.
- `tools/uart/ramboot_jrdu4311.py` & `tools/windows/set-windows-vlan.ps1` — Host UART fast-RAM loader (`38400 -> 115200` MIPS stub) and Windows Ethernet helper.

### Reused & Modified Upstream / Community Files

| Path in `JRMDU-OWRT` | Original Author / Upstream Origin | License |
| :--- | :--- | :--- |
| `source/patches/target-rtl819x/drivers/rtl8366_smi.{c,h}` | Gabor Juhos (`juhosg@openwrt.org`), updated for Linux 6.x in `Elengal/openwrt-rx23302`; extended with `RTL8367B_CHIP_RTL8370B` enum | GPL-2.0 |
| `source/patches/target-rtl819x/drivers/rtl8367b.c` | Gabor Juhos (`2012`), Elengal (`2026`); extended in JRMDU-OWRT for `RTL8370B` (`0x6368`, `EXT1` RGMII & 8051 firmware table) | GPL-2.0 |
| `source/patches/target-rtl819x/drivers/rtl819x_eth.{c,h}` | Elengal (`openwrt-rx23302`), inspired by OpenWrt `rtl838x_eth.c` and Realtek SDK register specs; updated in JRMDU-OWRT for `P0GMIICR`, `0x18000850` TX drive, and `VID 960` | GPL-2.0-only |
| `source/patches/target-rtl819x/drivers/rtl819x_regs.h` | Elengal (`openwrt-rx23302`), referencing Realtek SDK and `ADCDS/openwrt-dlink-dir842-r1` | GPL-2.0-only |
| `source/device-config/dts/RTL819X.dtsi`, `RTL8197F*.dtsi`, `patches-6.18/*`, `image/Makefile`, `image/rtl8197f.mk`, `base-files/*`, `feeds-patches/*`, `openwrt-core.patch` | Reused from `Elengal/openwrt-rx23302` (building on `choryuidentify/openwrt-rtl8197f`, Weijie Gao, Gaspare Bruno, Gabor Juhos, Realtek GPL `spi-sheipa`) with JRDU4311 additions in `02_network`, `06_switch_vlan_ids`, `platform.sh`, `Makefile`, and `rtl8197f.mk` | GPL-2.0 / GPL-2.0-only *(Apache-2.0 for LuCI feed patch)* |
