# JRDU4311 Automated Windows Installer

One-click guided installer for flashing verified OpenWrt `6.18.41` + LuCI onto **Bank 2** of the Comtrend / Jio JRDU4311 RMDU on Windows 10/11 (64-bit).

## Quick Start

1. Download **`JRDU4311-OpenWrt-Installer-Windows.zip`** from the [GitHub Releases](https://github.com/HelloNetCraft/JRMDU-OWRT/releases) page (recommended — includes portable Python, `pyserial`, and all verified firmware for offline use) and extract it to a normal folder.
2. Connect your **3.3V USB-to-TTL adapter** (`TX`, `RX`, `GND` only — **never VCC**) to `JC1` as shown in `diagrams/`.
3. Connect an Ethernet cable from your PC to any **Yellow port (`1–7`)** on the JRDU4311.
4. Double-click **`START-HERE.bat`** and follow the on-screen stages.

## Modes Supported

Run `START-HERE.bat` interactively or pass flags from Command Prompt / PowerShell:

| Mode | Command | What It Does |
| :--- | :--- | :--- |
| **Install (Default)** | `START-HERE.bat` | Full 10-stage workflow: preflight, COM selection, UART RAM-boot, `scp -O -l 4000`, pre-flash safety gate, Bank-2 flash (`FLASH JRDU4311 BANK 2`), cold boot & 10-point verify |
| **Resume** | `START-HERE.bat --resume` | Safely resumes non-destructive stages if interrupted before NAND writes. Refuses to blindly resume if a previous NAND write was interrupted mid-flash |
| **Verify-Only** | `START-HERE.bat --verify-only` | Read-only 10-point check against an already-installed JRDU4311 (writes nothing) |
| **Dry-Run** | `START-HERE.bat --dry-run` | Walks through all 10 stages without modifying the RMDU |

## Supported Systems & Requirements

- **OS:** Windows 10 or Windows 11 (64-bit / x64).
- **No Python Required:** Portable Python `3.12.8` embeddable + `pyserial 3.5` are bundled in the Release ZIP (and auto-bootstrapped with SHA-256 verification if running directly from a `git clone`).
- **No Admin Required:** Uses the portable runtime; Windows built-in `OpenSSH` (`System32\OpenSSH`) is used automatically (or downloaded from official `PowerShell/Win32-OpenSSH` with SHA-256 verification if absent).

## Offline vs. Online Installation

- **Offline (Recommended):** Extract `JRDU4311-OpenWrt-Installer-Windows.zip` — every dependency and firmware binary is already included and SHA-256 verified locally.
- **Online (Git Clone):** If `runtime/portable-python/`, `vendor/pyserial/`, or `firmware/downloads/*.bin` are missing, `install.ps1` and `installer.py` automatically fetch them from official `python.org`, `pypi.org`, and `HelloNetCraft/JRMDU-OWRT` GitHub Releases with strict SHA-256 checks.
