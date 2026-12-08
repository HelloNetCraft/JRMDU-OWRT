# JRDU4311 Hardware Reference

This document summarizes hardware components verified directly from physical PCB inspection, boot ROM output, stock firmware probes, and OpenWrt `6.18.41` kernel logs.

## Annotated Board & Port Overview

![JRDU4311 Main PCB Overview](../images/board/jrdu4311-board-overview.png)

![JRDU4311 External RJ45 Ports](../images/board/jrdu4311-ports-layout.png)

## Verified Hardware Specifications

| Subsystem | Component / Evidence | Details |
| :--- | :--- | :--- |
| **Device Model** | Comtrend / Jio **JRDU4311** RMDU | Outdoor 8-port Reverse-PoE Managed Distribution Unit (`HW_BOARD_VER=1`, PCB `ME193-315A-2`) |
| **SoC / CPU** | Realtek **RTL8197F** (`U5`) | MIPS 24Kc V8.5, little-endian (`mipsel_24kc`), `400 MHz` in boot ROM -> **`996 MHz`** (`Write PLL1=80c00042` in Stage-2), ~`663–666 BogoMIPS` |
| **RAM** | **64 MiB** DDR2 @ `533 MHz` | Physical range `0x00000000 – 0x03ffffff` (`56,052 KiB` usable under Linux `6.18.41`) |
| **Flash Storage** | **Winbond W25N01GV** (`U6`) SPI NAND | Boot ROM `rdid=0x00efaa21` (`0xEFAA21`), **128 MiB** (`134,217,728` B), `2048` B page, `64` B OOB, `128 KiB` eraseblock, 8-bit ECC, `RBA=51` |
| **NAND Controller** | RTL8197F **SNAFC** | MMIO `0x1801a400`, driven in OpenWrt by `spi-rtl819x-snafc.c` |
| **Switch ASIC** | Realtek **RTL8370MB** (`U9`) | Silkscreen `RTL8370MB`; `rtl8367b` probe reports chip `0x6368` rev `0x0010` (`RTL8370B/8367C` family), 8 GbE ports (`0–7`) + RGMII `EXT1` CPU port (`9`) |
| **Switch Control Bus** | Bit-banged SMI GPIO | `SCK` = `GPIO 56` (`Port H0` / `gpio1 24`), `SDA` = `GPIO 55` (`Port G7` / `gpio1 23`), Reset = `Port H2` / `Port H5` |
| **UART Console** | `ttyS0` (`0x18147000`) on header **`JC1`** | 3.3V TTL, `38400 8N1` (`115200` during scripted fast RAM upload) |
| **Reverse-PoE MCU** | TI **MSP430** (`0xBB82`, fw `4.6`) | Autonomous microcontroller managing Reverse-PoE input (`Ports 1–7`) and Active PSE output (`Port 8` eFuse) |
| **Wi-Fi Radio** | None | Wired Ethernet platform only (no wireless hardware populated) |

## Physical RJ45 Ports & PoE Behavior

| Physical Port | Chassis Color | `switch0` Index | Ethernet Role (Stock / OpenWrt Default) | PoE Hardware Behavior (TI MSP430) |
| :--- | :--- | :--- | :--- | :--- |
| **Port 1 – Port 7** | **Yellow** | `port 0` – `port 6` | LAN / Access (OpenWrt `swconfig`: untagged `VLAN 960`) | **Reverse-PoE INPUT (PD, 48–56V DC)** (`P0_mV`–`P6_mV`). Does **not** output PoE voltage. Safe for PCs & non-PoE router LAN ports. |
| **Port 8** | **Blue** (`🔗` icon) | `port 7` | Stock Uplink (OpenWrt `swconfig`: untagged `VLAN 960` unless split) | **Active PoE OUTPUT (PSE, 48–54V IEEE 802.3af/at)** via MSP430 eFuse. **Never plug 24V passive PoE gear into Port 8.** |

> [!WARNING]
> **PoE Hardware Remains Active Under OpenWrt:** Reverse-PoE power sharing and Port 8 PSE are controlled in hardware by the onboard **TI MSP430** MCU, **not** by OpenWrt software. Flashing OpenWrt does not remove PoE hardware (`ForcePSEEfuseOff` / `mcu_keepalive` are not ported to OpenWrt). Always use **Yellow Ports 1–7** when connecting standard routers or PCs if you want zero PoE-out exposure, and power the unit via a standard 48–54V Reverse-PoE injector (stock adapter rating: `54V DC, 0.56A, 30W`) on an unused Yellow port.

## Original Reference Photographs

Unmodified source images (credited to [`rathneshh/jio-rmdu-switch-conversion`](https://github.com/rathneshh/jio-rmdu-switch-conversion)) are preserved in:
- [jrdu4311-pcb-original.jpg](board/jrdu4311-pcb-original.jpg)
- [jrdu4311-ports-original.jpg](board/jrdu4311-ports-original.jpg)
- [jrdu4311-uart-pinout-original.jpg](uart/jrdu4311-uart-pinout-original.jpg)

Pinout details and vector wiring diagrams:
- [JC1 UART Pinout](pinout/jc1-uart-pinout.md)
- [UART Wiring SVG](diagrams/uart-wiring.svg)
- [NAND Bank Layout SVG](diagrams/nand-bank-layout.svg)
