# JRMDU-OWRT — OpenWrt for Comtrend / Jio JRDU4311 RMDU

Beginner-friendly, hardware-verified installation guide, UART wiring diagrams, firmware binaries, and recovery tools for installing **OpenWrt (`Linux 6.18.41` + LuCI Web UI)** onto **Bank 2** of the **Comtrend / Jio JRDU4311** 8-Port Reverse-PoE Managed Switch while leaving stock firmware intact in Bank 1.

[![Validate Repository](https://github.com/HelloNetCraft/JRMDU-OWRT/actions/workflows/validate.yml/badge.svg)](https://github.com/HelloNetCraft/JRMDU-OWRT/actions/workflows/validate.yml)

---

## Supported Hardware

| Item | Verified Specification |
| :--- | :--- |
| **Device** | Comtrend / Jio **JRDU4311** RMDU (`HW_BOARD_VER=1`) |
| **Processor** | Realtek **RTL8197F** (`MIPS 24Kc` @ `996 MHz`, `mipsel_24kc`) |
| **RAM** | `64 MiB` DDR2 |
| **SPI NAND Flash** | **Winbond W25N01GV** (`128 MiB`, JEDEC ID `0xEFAA21`, `2048 B` page / `128 KiB` block) |
| **Ethernet Switch** | Realtek **RTL8370MB / RTL8370B** (`0x6368`, 8x 1GbE ports + RGMII CPU port `9`) |
| **Wi-Fi** | None (wired switch/router platform) |

![JRDU4311 Board Overview](images/board/jrdu4311-board-overview.png)

> [!WARNING]
> **PoE Hardware Remains Active:** Ports **1–7 (Yellow)** are Reverse-PoE **Inputs (PD)** and **Port 8 (Blue)** has **Active 48V–54V PoE Output (PSE)** managed by an onboard TI MSP430 controller (`0xBB82`), not by OpenWrt software. Use **Yellow Ports 1–7** for your PC/router Ethernet connection, and **never** connect 24V passive PoE devices to **Port 8 (Blue)**. See [Hardware Reference](hardware/README.md).

---

## Recommended: One-Click Windows Installer

For most users on Windows 10/11 (64-bit), the easiest and safest way to install OpenWrt is the **self-contained Windows installer package**:

1. Download **`JRDU4311-OpenWrt-Installer-Windows.zip`** from **[GitHub Releases](https://github.com/HelloNetCraft/JRMDU-OWRT/releases/latest)**.
2. Extract the ZIP archive to a local folder.
3. Connect your **USB-to-TTL serial adapter** to the `JC1` UART header and connect an Ethernet cable from your PC to **Yellow Port 1–7** (never Blue Port 8).
4. Double-click **`START-HERE.bat`** and follow the guided on-screen instructions (power-cycling only when prompted).

No Python installation, PATH setup, or manual `scp`/`mtd`/`bootcfg` typing is required — the bundle embeds verified portable Python 3.12.8, `pyserial` 3.5, all verified OpenWrt images, SHA-256 verification, safety gates, and `--verify-only` / `--resume` recovery modes.

> See [docs/AUTOMATIC-INSTALLER.md](docs/AUTOMATIC-INSTALLER.md) and [installer/windows/README.md](installer/windows/README.md) for full details, CLI options, and troubleshooting.

---

## Firmware Downloads

All 4 required binaries from the final verified build (`OpenWrt r0-82e2e4f`, `Linux 6.18.41`, profile `comtrend_jrdu4311-bank2`) are hosted directly in [`firmware/downloads/`](firmware/downloads/) and verified via [`firmware/SHA256SUMS`](firmware/SHA256SUMS):

| File | Purpose | Size | SHA-256 |
| :--- | :--- | ---: | :--- |
| [`openwrt-...-bank2-initramfs-kernel.bin`](firmware/downloads/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-initramfs-kernel.bin) | Temporary RAM-boot image (UART upload) | `4,918,466` B | `ff8ad53db585f74eb3775ca3dadeca5ad8d75543404c8dca7811b00b02c598bc` |
| [`openwrt-...-bank2-squashfs-rootfs.bin`](firmware/downloads/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-rootfs.bin) | Permanent RootFS + LuCI (`/dev/mtd7`) | `2,867,202` B | `5aeeeba5eb844504a4e638ca6fda8d1a9ab387c0802b5a8c923283a24cc14a91` |
| [`openwrt-...-bank2-squashfs-ubi.bin`](firmware/downloads/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-ubi.bin) | Persistent UBIFS overlay (`/dev/mtd8`) | `1,966,080` B | `948d569bdf04b25e3c6f655446f8dd1f4156e28323c028298b18f7c7ee2ed864` |
| [`openwrt-...-bank2-squashfs-kernel.bin`](firmware/downloads/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-kernel.bin) | Permanent Linux `6.18.41` kernel (`/dev/mtd6`) | `2,192,898` B | `4e6f9a7ee19d615a456da9ca28b612f6bc6f33e21548749d49db68c0300c8152` |

See [`firmware/manifest.json`](firmware/manifest.json) and [`firmware/README.md`](firmware/README.md) for package manifests and verification status.

---

## Manual Installation Overview (Advanced / Linux / CLI)

> Prefer the automated Windows flow above unless you want full manual control or are flashing from Linux/macOS. For the complete manual walkthrough and plug-and-play switch configuration, see [docs/MANUAL-INSTALLATION.md](docs/MANUAL-INSTALLATION.md) (or [docs/INSTALLATION.md](docs/INSTALLATION.md)).

### Step 1 — Identify Your Device
Confirm the bottom label says **JRDU4311** and the open PCB matches the board photo above (`RTL8197F` + `RTL8370MB` + 7 Yellow RJ45 ports + 1 Blue RJ45 port). **Do not use these files on a different board.**

### Step 2 — Prepare the Required Hardware
You need:
1. A **3.3V USB-to-TTL serial adapter** (`CP2102`, `FT232RL`, `PL2303`, or `CH340` set to `3.3V`).
2. Python 3 with `pyserial` (`pip install pyserial`).
3. The JRDU4311 Reverse-PoE power injector (54V) plugged into any **Yellow port (`1–7`)**.
4. An Ethernet cable from your PC to another **Yellow port (`1–7`)** (set PC Ethernet temporarily to static IP **`192.168.33.2`**, mask **`255.255.255.0`**; no PC VLAN ID needed).

![JRDU4311 UART Location](images/uart/jrdu4311-uart-location.png)

![JRDU4311 JC1 UART Pinout](images/uart/jrdu4311-uart-pinout-annotated.png)

![USB-to-TTL Wiring Diagram](images/uart/uart-usb-ttl-wiring-diagram.png)

| JRDU4311 `JC1` Pin | Connect To Adapter |
| :--- | :--- |
| **TX** (Top-Right, white corner) | **RXD** |
| **RX** (Top-Left) | **TXD** |
| **GND** (Bottom-Right, square pad) | **GND** |
| **VCC 3.3V** (Bottom-Left) | **DO NOT CONNECT** |

### Step 3 — Connect to the Bootloader
1. Plug the USB-to-TTL adapter into your PC and find its port in **Device Manager -> Ports (COM & LPT)** (e.g. `COM3`).
2. Close any terminal programs using that COM port.
3. Initial bootloader console settings are **`38400` baud, `8N1`, no flow control**.

### Step 4 — Verify Firmware Checksums
Clone this repository (or download [`firmware/`](firmware/) + [`tools/uart/ramboot_jrdu4311.py`](tools/uart/ramboot_jrdu4311.py)) and check SHA-256 hashes:

```powershell
Get-FileHash .\firmware\downloads\* | Format-Table Algorithm, Hash, Path -AutoSize
```

Compare against [`firmware/SHA256SUMS`](firmware/SHA256SUMS).

### Step 5 — Install OpenWrt

> [!CAUTION]
> **Do not power off the JRDU4311 while flashing NAND.** Only write `/dev/mtd7`, `/dev/mtd8`, `/dev/mtd6`, and `CFG` (`/dev/mtd10`). Never touch `/dev/mtd0`–`/dev/mtd5`.

1. **RAM-boot OpenWrt over UART** (replace `COM3` with your COM port, then power-cycle the JRDU4311 when prompted):
   ```powershell
   python tools/uart/ramboot_jrdu4311.py --port COM3
   ```
   The script catches `<RealTek>` at `38400`, switches briefly to `115200` to upload `initramfs` (~7–8 min), then boots OpenWrt in RAM at `38400`. Wait ~35s and verify `ping 192.168.33.1`.

2. **Upload the 3 permanent Bank-2 images** to `/tmp/` using legacy SCP (`-O`) rate-limited to `4000` kbps:
   ```powershell
   scp -O -l 4000 `
     firmware/downloads/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-rootfs.bin `
     firmware/downloads/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-ubi.bin `
     firmware/downloads/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-kernel.bin `
     root@192.168.33.1:/tmp/
   ```

3. **Flash Bank 2 and enable Bank-2 boot** (run inside `ssh root@192.168.33.1`):
   ```sh
   jrdu4311-nandwrite write /dev/mtd7 0x0 /tmp/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-rootfs.bin
   [ -e /dev/ubi0 ] && jrdu4311-nandwrite ubidetach 0 || true
   ubiformat /dev/mtd8 -y -f /tmp/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-ubi.bin
   ubiattach -p /dev/mtd8 && ubinfo -a
   jrdu4311-nandwrite write /dev/mtd6 0x0 /tmp/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-kernel.bin

   insmod mtd-rw i_want_a_brick=1
   jrdu4311-bootcfg set_bank 1
   jrdu4311-bootcfg set_cnt 0
   jrdu4311-bootcfg get_all
   reboot
   ```
   Wait ~50–60 seconds for OpenWrt to boot permanently from NAND.

### Step 6 — First Boot, Access & Optional Plug-and-Play Switch Setup
- Out of the box, Bank-2 OpenWrt comes up at **`http://192.168.33.1/`** (`ssh root@192.168.33.1`, no password set initially — set one immediately with `passwd`).
- **Recommended Plug-and-Play Mode (`192.168.5.1` + DHCP, untagged across all 8 ports):** Follow [Step 6 in docs/INSTALLATION.md](docs/INSTALLATION.md#step-6--configure-plug-and-play-switch-mode-19216851--dhcp-optional) to move the router to **`192.168.5.1/24`** with DHCP enabled (`192.168.5.100–249`) and restore your PC Ethernet adapter to automatic **DHCP**.

### Step 7 — Verify Installation
Run these checks via SSH (`root@192.168.33.1` or `root@192.168.5.1`):

```sh
cat /etc/openwrt_release                 # OpenWrt SNAPSHOT r0-82e2e4f
uname -a                                 # Linux OpenWrt 6.18.41 mips
cat /tmp/sysinfo/model                   # Comtrend JRDU4311 (Jio RMDU Bank 2 UBIFS)
dmesg | grep -i -E "Winbond|rtl8367b"    # Winbond SPI NAND (128 MiB) + RTL8370B (0x6368)
cat /proc/mtd                            # 13 partitions (mtd6 kernel, mtd7 rootfs, mtd8 ubi)
jrdu4311-bootcfg get_all                 # bootbank=1, bootcnt=0
mount | grep -E "ubi|overlay"            # /dev/ubi0_0 on /overlay type ubifs
ping -c 3 192.168.5.1                    # Verify network connectivity
```

Full expected outputs are documented in [docs/VERIFICATION.md](docs/VERIFICATION.md).

---

## Tested Features & Status

| Feature | Status | Notes |
| :--- | :--- | :--- |
| Bank-2 SPI NAND Boot (`mtd6` / `mtd7` / `mtd8`) | **Tested & working** | Preserves Stock Bank 1 (`mtd2` / `mtd3`) untouched |
| Persistent UBIFS `/overlay` & `/etc/init.d/jrdu4311-bootcfg` | **Tested & working** | Verified across consecutive cold reboots with zero ECC errors |
| 8-Port `RTL8370MB`/`RTL8370B` Gigabit Switch + `eth0` | **Tested & working** | Verified 1 Gbps full-duplex, LuCI `:80`, SSH `:22`, DHCP |
| Plug-and-Play `192.168.5.1` Untagged Mode (`eth0`) | **Tested & working** | Keep `enable_vlan='1'` with `ports='0 1 2 3 4 5 6 7 9'` |
| `sysupgrade` & `fwupg` images | **Not live-tested** | Omitted from recommended downloads |
| MSP430 Reverse-PoE I2C daemon (`/proc/comtrend`) | **Unsupported** | Hardware MSP430 runs autonomously; no userspace daemon in OpenWrt |

---

## Documentation Index

| Guide | Description |
| :--- | :--- |
| [docs/AUTOMATIC-INSTALLER.md](docs/AUTOMATIC-INSTALLER.md) | Recommended one-click Windows installer workflow, safety checks, and recovery modes |
| [docs/MANUAL-INSTALLATION.md](docs/MANUAL-INSTALLATION.md) | Complete step-by-step manual installation & plug-and-play `192.168.5.1` + DHCP configuration |
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | Legacy/direct link to the manual installation guide |
| [installer/windows/README.md](installer/windows/README.md) | Windows installer package layout, CLI flags, checksum verification, and build info |
| [docs/UART-CONNECTION.md](docs/UART-CONNECTION.md) | USB-to-TTL hardware, `JC1` pinout, Windows COM setup, and baud rates |
| [docs/BOOTLOADER.md](docs/BOOTLOADER.md) | Realtek `SDK3414B-v1.1` bootloader commands & `CFG` dual-bank metadata |
| [docs/NAND-PARTITIONS.md](docs/NAND-PARTITIONS.md) | 128 MiB Winbond `W25N01GV` partition map, bad blocks, and UBI notes |
| [docs/VERIFICATION.md](docs/VERIFICATION.md) | Observed verification outputs from the installed device |
| [docs/RECOVERY.md](docs/RECOVERY.md) | UART RAM-boot recovery, fixing broken UBI configs, and Bank-1 fallback |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Common serial, `ubiformat`, `scp`, switch VLAN, and SSH fixes |
| [docs/BUILD.md](docs/BUILD.md) | Developer build reproduction, OpenWrt commit, patches, and drivers |
| [docs/SOURCES.md](docs/SOURCES.md) | Detailed upstream sources, file-level attribution, and licenses |
| [hardware/README.md](hardware/README.md) | Hardware chips, RJ45 port mapping, and Reverse-PoE / PSE safety rules |
| [tools/README.md](tools/README.md) | Host UART loader, NAND flasher, `bootcfg`, and Windows helpers |

---

## License

OpenWrt target patches, Linux kernel drivers, and JRDU4311 utilities in this repository are licensed under **GPL-2.0-only** ([LICENSE](LICENSE)). Modified upstream and third-party files retain their original copyright notices and SPDX license headers; see [docs/SOURCES.md](docs/SOURCES.md) for full details.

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
