# JRMDU-OWRT — OpenWrt for Comtrend / Jio JRDU4311 RMDU

Hardware-verified **OpenWrt (`Linux 6.18.41` + LuCI Web UI)** firmware, one-click Windows installer, UART wiring diagrams, and recovery utilities for the **Comtrend / Jio JRDU4311** 8-Port Reverse-PoE Managed Switch. Installs safely onto **Bank 2** while leaving stock firmware intact in **Bank 1**.

[![Validate Repository](https://github.com/HelloNetCraft/JRMDU-OWRT/actions/workflows/validate.yml/badge.svg)](https://github.com/HelloNetCraft/JRMDU-OWRT/actions/workflows/validate.yml) [![Latest Release](https://img.shields.io/github/v/release/HelloNetCraft/JRMDU-OWRT)](https://github.com/HelloNetCraft/JRMDU-OWRT/releases/latest)

---

## Supported Hardware

| Component | Verified Specification |
| :--- | :--- |
| **Device** | Comtrend / Jio **JRDU4311** RMDU (`HW_BOARD_VER=1`) |
| **SoC / CPU** | Realtek **RTL8197F** (`MIPS 24Kc` @ `996 MHz`, `mipsel_24kc`) |
| **Memory** | `64 MiB` DDR2 |
| **SPI NAND Flash** | Winbond **W25N01GV** (`128 MiB`, JEDEC ID `0xEFAA21`, `2048 B` page / `128 KiB` block) |
| **Ethernet Switch** | Realtek **RTL8370MB / RTL8370B** (`0x6368`, 8x 1GbE ports + RGMII CPU port `9`) |
| **Wi-Fi** | None (wired managed switch / router platform) |

![JRDU4311 Board Overview](images/board/jrdu4311-board-overview.png)

> [!WARNING]
> **PoE Hardware Remains Active:** Ports **1–7 (Yellow)** are Reverse-PoE **Inputs (PD)** and **Port 8 (Blue)** provides **Active 48V–54V PoE Output (PSE)** controlled by the onboard TI MSP430 (`0xBB82`), not by OpenWrt software. Always plug your PC or upstream router into **Yellow Ports 1–7**, and **never** connect non-PoE or 24V passive PoE devices to **Port 8 (Blue)**. See [Hardware Reference](hardware/README.md).

---

## Installation (Recommended: Automatic Windows Installer)

For Windows 10/11 (`x64`) users, follow the **[Automatic Windows Installer Guide](docs/AUTOMATIC-INSTALLER.md)**. It eliminates manual Python setup, serial terminal timing, `scp` commands, and raw `mtd` / `bootcfg` typing.

### What You Need
- **3.3V USB-to-TTL serial adapter** (`CP2102`, `FT232RL`, `PL2303`, or `CH340` set to `3.3V`)
- **JRDU4311 54V Reverse-PoE injector** + an **Ethernet cable** connected to any **Yellow port (`1–7`)**
- Windows 10 or Windows 11 (`64-bit`)

### Quick Start
1. **Download & Extract:** Grab **`JRDU4311-OpenWrt-Installer-Windows.zip`** from **[GitHub Releases](https://github.com/HelloNetCraft/JRMDU-OWRT/releases/latest)** and extract it to a local folder (e.g. `C:\JRDU4311-Installer`).
2. **Wire UART (`JC1` Header):** Connect only `TX`, `RX`, and `GND` (leave `VCC` disconnected) — see pinout below and diagrams in [UART Connection Guide](docs/UART-CONNECTION.md):

   | JRDU4311 `JC1` Pin | USB-to-TTL Adapter |
   | :--- | :--- |
   | **TX** (Top-Right, white corner) | **RXD** |
   | **RX** (Top-Left) | **TXD** |
   | **GND** (Bottom-Right, square pad) | **GND** |
   | **VCC 3.3V** (Bottom-Left) | **DO NOT CONNECT** |

3. **Run the Installer:** Double-click **`START-HERE.bat`**, select **`[1] Install OpenWrt on JRDU4311`**, and follow the guided prompts:
   - Power-cycle the switch only when instructed so the installer catches `<RealTek>` and boots OpenWrt `initramfs` into RAM.
   - Review the Stage-7 pre-flash device checks and type **`FLASH JRDU4311 BANK 2`** to confirm.
   - Power-cycle once more when Stage 9 finishes so Stage 10 can verify the permanent Bank-2 boot.
   - Optionally let the installer switch OpenWrt to plug-and-play mode (**`192.168.5.1/24` + DHCP** across all 8 ports).

### Installer Modes (`START-HERE.bat`)

| Option / CLI Flag | Purpose |
| :--- | :--- |
| `[1]` / `--install` | Full 10-stage Bank-2 OpenWrt installation |
| `[2]` / `--resume` | Safely resumes interrupted runs before NAND writes (blocks blind resume mid-flash) |
| `[3]` / `--verify-only` | Runs the read-only 10-point verification suite against `192.168.5.1` or `192.168.33.1` |
| `[4]` / `--dry-run` | Walks through all 10 stages offline without touching hardware |

> **Built-in Safeguards:** Embeds SHA-256-verified portable Python `3.12.8` and `pyserial` `3.5`, verifies every firmware checksum before transfer, enforces model/kernel/13-partition NAND checks, leaves Bank 1 untouched, and saves timestamped logs under `installer\windows\logs\`. Full details, troubleshooting, and CLI flags are in **[docs/AUTOMATIC-INSTALLER.md](docs/AUTOMATIC-INSTALLER.md)** and **[installer/windows/README.md](installer/windows/README.md)**.

### Manual Installation (Linux / macOS / Advanced CLI)
If you prefer manual UART/SSH/NAND flashing or are running on Linux/macOS, see the complete step-by-step instructions in **[docs/MANUAL-INSTALLATION.md](docs/MANUAL-INSTALLATION.md)**.

---

## Post-Install Router Setup (Port 2 as WAN, Plug & Play)

After OpenWrt is installed, if you want to use the JRDU4311 as a **plug-and-play NAT router** instead of an all-LAN switch:

| Port / Interface | Role | Details |
| :--- | :--- | :--- |
| **Physical Port 2 (Yellow)** | **`wan` / `wan6`** (`eth0.8`, `VLAN 8`) | DHCP client + firewall NAT masquerading (`fid=1`). Safe for upstream modem/router LAN. |
| **Ports 1, 3–7 (Yellow) & Port 8 (Blue)** | **`br-lan`** (`eth0.960`, `VLAN 960`) | **`192.168.5.1/24`** + DHCPv4 server (`192.168.5.100–249`, `12h` lease). |

1. Open **[docs/wan_config_port2.md](docs/wan_config_port2.md)** and copy the one-step script block.
2. Paste it into the JRDU4311 OpenWrt root shell (**SSH** or **UART `38400 8N1`**) and press **Enter** — it verifies hardware identity, backs up current configs, applies `VLAN 8` / `VLAN 960` + DHCP + NAT firewall rules safely, commits to flash, and reloads services automatically.
3. Plug your upstream router/modem into **Yellow Port 2** (not using `192.168.5.x`), set your PC to **DHCP**, and open **`http://192.168.5.1/`**.

---

## Verified Firmware Files

Verified release images from `OpenWrt SNAPSHOT r0-82e2e4f` (`Linux 6.18.41`, profile `comtrend_jrdu4311-bank2`) are stored in [`firmware/downloads/`](firmware/downloads/) and checksummed in [`firmware/SHA256SUMS`](firmware/SHA256SUMS):

| Image File | Target | Size | SHA-256 |
| :--- | :--- | ---: | :--- |
| [`openwrt-...-bank2-initramfs-kernel.bin`](firmware/downloads/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-initramfs-kernel.bin) | Temporary RAM-boot (UART) | `4,918,466` B | `ff8ad53db585f74eb3775ca3dadeca5ad8d75543404c8dca7811b00b02c598bc` |
| [`openwrt-...-bank2-squashfs-rootfs.bin`](firmware/downloads/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-rootfs.bin) | Permanent RootFS + LuCI (`/dev/mtd7`) | `2,867,202` B | `5aeeeba5eb844504a4e638ca6fda8d1a9ab387c0802b5a8c923283a24cc14a91` |
| [`openwrt-...-bank2-squashfs-ubi.bin`](firmware/downloads/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-ubi.bin) | Persistent UBIFS overlay (`/dev/mtd8`) | `1,966,080` B | `948d569bdf04b25e3c6f655446f8dd1f4156e28323c028298b18f7c7ee2ed864` |
| [`openwrt-...-bank2-squashfs-kernel.bin`](firmware/downloads/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-kernel.bin) | Permanent Linux `6.18.41` kernel (`/dev/mtd6`) | `2,192,898` B | `4e6f9a7ee19d615a456da9ca28b612f6bc6f33e21548749d49db68c0300c8152` |

See [`firmware/manifest.json`](firmware/manifest.json) and [`firmware/README.md`](firmware/README.md) for package manifests.

---

## Feature Status

| Feature | Status | Notes |
| :--- | :--- | :--- |
| Bank-2 SPI NAND Boot (`mtd6` / `mtd7` / `mtd8`) | **Working** | Leaves Stock Bank 1 (`mtd2` / `mtd3`) untouched |
| Persistent UBIFS `/overlay` & `jrdu4311-bootcfg` | **Working** | Verified across cold reboots with zero ECC errors |
| 8-Port `RTL8370MB`/`RTL8370B` Switch + `eth0` | **Working** | 1 Gbps full-duplex, LuCI `:80`, SSH `:22`, DHCP |
| Plug-and-Play `192.168.5.1` Switch Mode | **Working** | Untagged LAN across ports `0 1 2 3 4 5 6 7 9` (`enable_vlan='1'`) |
| `sysupgrade` & `fwupg` images | **Untested** | Not included in release downloads |
| MSP430 Reverse-PoE I2C daemon (`/proc/comtrend`) | **Unsupported** | Hardware MSP430 runs autonomously without OpenWrt daemon |

---

## Documentation

| Guide | Covers |
| :--- | :--- |
| **[docs/AUTOMATIC-INSTALLER.md](docs/AUTOMATIC-INSTALLER.md)** | **Recommended one-click Windows installer workflow, safety checks, and recovery** |
| [docs/MANUAL-INSTALLATION.md](docs/MANUAL-INSTALLATION.md) | Full manual CLI installation & plug-and-play `192.168.5.1` configuration |
| [docs/wan_config_port2.md](docs/wan_config_port2.md) | One-paste shell script to set Physical Port 2 as `wan` and Ports 1, 3–8 as `br-lan` (`192.168.5.1`) |
| [installer/windows/README.md](installer/windows/README.md) | Windows installer layout, CLI flags, checksums, and ZIP packaging |
| [docs/UART-CONNECTION.md](docs/UART-CONNECTION.md) | USB-to-TTL hardware, `JC1` pinout photos, COM setup, and baud rates |
| [docs/BOOTLOADER.md](docs/BOOTLOADER.md) | Realtek `SDK3414B-v1.1` bootloader commands & dual-bank `CFG` layout |
| [docs/NAND-PARTITIONS.md](docs/NAND-PARTITIONS.md) | Winbond `W25N01GV` 128 MiB NAND partition map and UBI notes |
| [docs/VERIFICATION.md](docs/VERIFICATION.md) | Live verification outputs captured from the flashed JRDU4311 |
| [docs/RECOVERY.md](docs/RECOVERY.md) | UART RAM-boot recovery, UBI repair, and Bank-1 fallback |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Common serial, `ubiformat`, `scp`, VLAN, and SSH fixes |
| [docs/BUILD.md](docs/BUILD.md) | Developer OpenWrt build reproduction, commit, patches, and drivers |
| [docs/SOURCES.md](docs/SOURCES.md) | Upstream sources, file-level provenance, and licenses |
| [hardware/README.md](hardware/README.md) | Hardware chips, RJ45 mapping, and Reverse-PoE / PSE safety rules |
| [tools/README.md](tools/README.md) | Host UART loader, NAND flasher, and `bootcfg` utilities |

---

## License

OpenWrt target patches, Linux kernel drivers, and JRDU4311 utilities in this repository are licensed under **GPL-2.0-only** ([LICENSE](LICENSE)). Modified upstream and third-party files retain their original copyright notices and SPDX headers; see [docs/SOURCES.md](docs/SOURCES.md).

---

## Contributors, Credits & Acknowledgements

This project builds upon the work, research, and contributions of developers in the OpenWrt and Realtek RTL8197F communities. We gratefully acknowledge the following projects and their developers for sharing their knowledge, research, and technical work:

- **JRDU4311 Hardware Research & PCB Photography — [`rathneshh/jio-rmdu-switch-conversion`](https://github.com/rathneshh/jio-rmdu-switch-conversion)** (*rathneshh* / *junkmahn*): Credited for JRDU4311 reverse engineering, `38400 8N1` UART header (`JC1`) discovery, stock `VLAN 960` / port-isolation analysis, Reverse-PoE and Port 8 PSE safety findings, and the original reference hardware/UART/port photographs preserved in [`hardware/`](hardware/) and used to create our annotated guides.

- **RTL8197F Linux 6.18 OpenWrt Target — [`Elengal/openwrt-rx23302`](https://github.com/Elengal/openwrt-rx23302)** (*Elengal*, GPL-2.0): Provided the foundational RTL8197F OpenWrt (`Linux 6.18`, commit `82e2e4f4`) target architecture, pinned build methodology, SoC DTSI definitions, `rtl819x_eth` Ethernet driver, `rtl8367b`/`rtl8366_smi` switch drivers, `tools/cvimg`, `feeds-patches`, and core OpenWrt build fixes—reused and extended in `JRMDU-OWRT` with our JRDU4311 SPI-NAND driver, `RTL8370B` `EXT1` support, Bank-2 dual-boot DTS, and flashing utilities.

- **TS-7022 RTL8197F OpenWrt Development — [`rastral-null/openwrt-ts7022`](https://github.com/rastral-null/openwrt-ts7022)** (*rastral-null*, GPL-2.0): Acknowledged for RTL8197F OpenWrt `6.18` fork work, reusable build-system conventions, and transparent source/provenance documentation practices (`docs/sources.md`) that helped guide our documentation structure.

- **ipTIME A2004MU Linux 6.18 OpenWrt Port — [`Putpocket/iptime-a2004mu-openwrt`](https://github.com/Putpocket/iptime-a2004mu-openwrt)** (*Putpocket*, GPL-2.0): Acknowledged for independent Linux `6.18` RTL8197F platform and switch/driver research and 64 MiB stability insights that helped inform community RTL8197F development on OpenWrt `6.18`.

- **RMDU-4301/4311 Reverse-PoE & Telemetry Research — [`dc-voltage/RMDU-4301-8Port-Reverse-PoE-Managed-Switch-Unlock`](https://github.com/dc-voltage/RMDU-4301-8Port-Reverse-PoE-Managed-Switch-Unlock)** (*dc-voltage / DC-Voltage Network*, MIT): Acknowledged for public documentation on Realtek `RTL8197FS`/RMDU `38400 8N1` serial parameters, TI MSP430 (`/proc/comtrend/`) Reverse-PoE telemetry (`P0_mV`–`P6_mV`), and switch/router operation modes.

- **Upstream OpenWrt, Linux Kernel & Driver Authors:** Thanks to the [OpenWrt Project](https://openwrt.org/) (`82e2e4f4`), the OpenWrt `packages` and `luci` feeds, the Linux `6.18` kernel community, and upstream RTL819x/RTL8367 contributors whose copyright headers are preserved in [`source/`](source/) (including Gabor Juhos, Weijie Gao, Gaspare Bruno, `choryuidentify/openwrt-rtl8197f`, `ADCDS/openwrt-dlink-dir842-r1`, and Realtek GPL releases).

For file-by-file provenance, modified vs. original code distinctions, and license details, see **[docs/SOURCES.md](docs/SOURCES.md)**.
