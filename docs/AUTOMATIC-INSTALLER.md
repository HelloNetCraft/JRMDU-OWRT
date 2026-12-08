# Automatic Windows Installer Guide

The recommended way to install OpenWrt `6.18.41` + LuCI on the Comtrend / Jio JRDU4311 from Windows is the one-click **`JRDU4311-OpenWrt-Installer-Windows.zip`** package.

## Why Use the Automatic Installer?

- **Zero Prerequisites:** Bundles official **Windows x64 Portable Python 3.12.8** and **pyserial 3.5** inside the ZIP (no system Python install, `PATH` edits, or Administrator prompt required).
- **Offline + Online Ready:** Includes all 4 verified Bank-2 firmware images and verifies every binary's SHA-256 checksum automatically (or fetches missing files from official GitHub Releases with SHA-256 verification if run from a `git clone`).
- **Enforced Safety Gates:** Checks device model (`JRDU4311`), kernel (`6.18`), Winbond `128 MiB` SPI NAND, 13-partition Bank-2 `/proc/mtd` layout, and requires typing `FLASH JRDU4311 BANK 2` before any write.
- **Automated Verification & Recovery Guard:** Captures permanent cold boot over UART, runs a 10-point hardware/network/LuCI verification report, and refuses blind auto-resume if a NAND write was interrupted.

---

## Step-by-Step Usage

1. **Download & Extract:** Download **`JRDU4311-OpenWrt-Installer-Windows.zip`** from the [GitHub Releases](https://github.com/HelloNetCraft/JRMDU-OWRT/releases) page and extract it to a local folder (e.g. `C:\JRDU4311-Installer`).
2. **Connect Hardware:**
   - Wire your **3.3V USB-to-TTL adapter** (`TX -> RX`, `RX -> TX`, `GND -> GND`, **never VCC**) to `JC1` ([UART Connection Guide](UART-CONNECTION.md)).
   - Connect an Ethernet cable from your PC to any **Yellow port (`1–7`)** on the JRDU4311 (never plug 24V passive gear into **Port 8 Blue**).
   - Keep the JRDU4311 Reverse-PoE injector ready on another Yellow port.
3. **Launch:** Double-click **`START-HERE.bat`** and choose `[1] Install OpenWrt on JRDU4311 (Recommended)`.
4. **Follow Guided Prompts:**
   - Confirm your USB-to-TTL COM port (`COMx`).
   - Power-cycle the JRDU4311 when instructed.
   - Wait while `ramboot_jrdu4311.py` loads `initramfs` into RAM (~7–8 minutes).
   - If your PC Ethernet is not yet on `192.168.33.x`, assign static IP `192.168.33.2` / `255.255.255.0` when prompted.
   - Review Stage 7 pre-flash checks and type **`FLASH JRDU4311 BANK 2`** to confirm.
   - Power-cycle once more when Stage 9 prints confirmation so Stage 10 can run all 10 verification checks.
   - Optionally accept `[y]` at the end to convert the unit into a plug-and-play `192.168.5.1` + DHCP switch.

---

## Supported Modes (`START-HERE.bat`)

| Option / CLI Flag | Purpose |
| :--- | :--- |
| `[1]` / `--install` | Full 10-stage Bank-2 OpenWrt installation |
| `[2]` / `--resume` | Safely resumes non-destructive stages if interrupted before NAND writes. Blocks blind resume if interrupted mid-flash |
| `[3]` / `--verify-only` | Read-only 10-point check against an already-installed JRDU4311 (`192.168.5.1` or `192.168.33.1`) |
| `[4]` / `--dry-run` | Walks through all 10 stages without touching the device |

---

## Supported Systems

- **Windows 10 / Windows 11 (64-bit / x64)**.
- Uses built-in Windows `OpenSSH` (`C:\Windows\System32\OpenSSH\`); if missing, automatically downloads verified `PowerShell/Win32-OpenSSH` (`OpenSSH-Win64.zip`).

---

## Offline Installation Notes

When extracted from **`JRDU4311-OpenWrt-Installer-Windows.zip`**, `runtime/portable-python/`, `vendor/pyserial/`, `firmware/downloads/`, `tools/`, and `diagrams/` are all included inside the archive. No internet connection is needed once downloaded (provided built-in Windows `OpenSSH` is already present on Windows 10/11).

---

## Installer Troubleshooting & Recovery

- **No COM port detected:** Check **Device Manager -> Ports (COM & LPT)**, install your USB-to-TTL driver (`CP2102`/`FT232`/`CH340`/`PL2303`), and press `ENTER` to rescan.
- **Port in use / access denied:** Close PuTTY, Tera Term, Tabby, or Arduino Serial Monitor before running `START-HERE.bat`.
- **Bootloader not caught:** Verify `TX <-> RX` cross-wiring and `GND`, keep `VCC` disconnected, and power-cycle only **after** Stage 3 instructs you to.
- **Interrupted before Stage 8:** Run `START-HERE.bat --resume` to continue cleanly without re-downloading verified files.
- **Interrupted during Stage 8 (NAND write):** Do **not** blindly resume NAND writes. Keep UART connected, inspect the timestamped log in `installer\windows\logs\`, and follow [RECOVERY.md](RECOVERY.md) (UART RAM-boot via Stage 3–4 + fresh Stage 7 validation).

---

## Known Limitations

- Requires physical UART wiring (`JC1`) and two manual power-cycles (cannot switch power automatically without external controllable hardware).
- Ethernet IP (`192.168.33.2/24` during RAM-boot) must be configured on the connected Ethernet adapter if not already reachable.
- Same firmware hardware status as manual install: `sysupgrade` runtime, `rtl819x-hwnat`, custom board LEDs, and `/proc/comtrend` TI MSP430 daemon are untested/unsupported.

For manual step-by-step commands without using the automated installer, see [MANUAL-INSTALLATION.md](MANUAL-INSTALLATION.md).
