#!/usr/bin/env python3
"""
JRDU4311 OpenWrt Automated Windows Installer (10-Stage Safe Engine).

Supports:
  --install      Full 10-stage guided UART + SSH + Bank-2 NAND installation (default)
  --resume       Safely resume interrupted non-destructive stages (blocks auto-resume after NAND writes start)
  --verify-only  Read-only 10-point hardware/OS/network/LuCI verification on an installed unit
  --dry-run      Full walkthrough simulation without serial/SSH/NAND mutations
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Protocol

try:
    import serial
    import serial.tools.list_ports
except ImportError:  # Allow mock-injected unit tests even if pyserial is absent in test runner
    serial = None  # type: ignore

# Add tools/ directory so we can import the verified UART stub & constants directly
ROOT_DEFAULT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT_DEFAULT / "tools"))
try:
    import ramboot_jrdu4311 as ramboot_mod
except ImportError:
    ramboot_mod = None  # type: ignore


BOOTLOADER_SIGNATURES = (
    b"enable spi-nand",
    b"00efaa21",
    b"Realtek RTL8197F-VG boot code",
    b"996MHz",
    b"RT8370",
    b"is_boot_stop",
    b"<RealTek>",
)

REQUIRED_MTD_PARTITIONS = {
    0: "boot",
    2: "linux_stock",
    3: "rootfs_stock",
    6: "kernel",
    7: "rootfs",
    8: "ubi",
    10: "CFG",
}

FLASH_CONFIRM_PHRASE = "FLASH JRDU4311 BANK 2"


# ---------------------------------------------------------------------------
# Abstractions for testable I/O, Serial, SSH/SCP, HTTP Download, and Clock
# ---------------------------------------------------------------------------

class ConsoleIO(Protocol):
    def print(self, msg: str = "") -> None: ...
    def input(self, prompt: str = "") -> str: ...


class StdConsoleIO:
    def print(self, msg: str = "") -> None:
        print(msg, flush=True)

    def input(self, prompt: str = "") -> str:
        return input(prompt)


class SerialPortLike(Protocol):
    @property
    def in_waiting(self) -> int: ...
    @property
    def baudrate(self) -> int: ...
    @baudrate.setter
    def baudrate(self, value: int) -> None: ...
    def reset_input_buffer(self) -> None: ...
    def write(self, data: bytes) -> int: ...
    def flush(self) -> None: ...
    def read(self, size: int = 1) -> bytes: ...
    def close(self) -> None: ...


class SerialBackend(Protocol):
    def list_ports(self) -> list[tuple[str, str]]: ...
    def open(self, port: str, baud: int, timeout: float = 0.5) -> SerialPortLike: ...


class RealSerialBackend:
    def list_ports(self) -> list[tuple[str, str]]:
        if serial is None:
            return []
        ports = []
        for p in serial.tools.list_ports.comports():
            desc = p.description or p.manufacturer or "USB Serial Device"
            ports.append((p.device, desc))
        return sorted(ports, key=lambda x: x[0])

    def open(self, port: str, baud: int, timeout: float = 0.5) -> SerialPortLike:
        if serial is None:
            raise RuntimeError("pyserial is not available")
        init_baud = 9600 if baud != 9600 else 19200
        s = serial.Serial(port, init_baud, timeout=timeout, write_timeout=5.0)
        time.sleep(0.05)
        s.baudrate = baud
        time.sleep(0.05)
        return s


@dataclasses.dataclass
class CmdResult:
    returncode: int
    stdout: str
    stderr: str


class NetworkBackend(Protocol):
    def ping(self, host: str, count: int = 2) -> bool: ...
    def http_get(self, url: str, timeout: float = 5.0) -> tuple[int, str]: ...
    def ssh_run(self, host: str, command: str, timeout: int = 60, allow_interactive: bool = False) -> CmdResult: ...
    def scp_upload(self, local_files: list[Path], host: str, remote_dir: str, timeout: int = 180) -> CmdResult: ...


class RealNetworkBackend:
    def __init__(self, ssh_exe: str, scp_exe: str, known_hosts_file: Path) -> None:
        self.ssh_exe = ssh_exe
        self.scp_exe = scp_exe
        self.known_hosts_file = known_hosts_file
        self.known_hosts_file.parent.mkdir(parents=True, exist_ok=True)
        if not self.known_hosts_file.exists():
            self.known_hosts_file.write_text("", encoding="utf-8")

    def reset_known_hosts(self) -> None:
        self.known_hosts_file.write_text("", encoding="utf-8")

    def _ssh_base_opts(self, connect_timeout: int = 6) -> list[str]:
        return [
            "-o", "StrictHostKeyChecking=no",
            "-o", f"UserKnownHostsFile={self.known_hosts_file}",
            "-o", f"ConnectTimeout={connect_timeout}",
        ]

    def ping(self, host: str, count: int = 2) -> bool:
        flag = "-n" if os.name == "nt" else "-c"
        wait_flag = ["-w", "1000"] if os.name == "nt" else ["-W", "1"]
        proc = subprocess.run(
            ["ping", flag, str(count), *wait_flag, host],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return proc.returncode == 0

    def http_get(self, url: str, timeout: float = 5.0) -> tuple[int, str]:
        req = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read(65536).decode("utf-8", "replace")
                return resp.status, body
        except urllib.error.HTTPError as e:
            return e.code, ""
        except Exception:
            return 0, ""

    def ssh_run(self, host: str, command: str, timeout: int = 60, allow_interactive: bool = False) -> CmdResult:
        cmd = [self.ssh_exe, *self._ssh_base_opts(), f"root@{host}", command]
        stdin_mode = None if allow_interactive else subprocess.DEVNULL
        try:
            proc = subprocess.run(
                cmd,
                stdin=stdin_mode,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return CmdResult(proc.returncode, proc.stdout or "", proc.stderr or "")
        except subprocess.TimeoutExpired:
            return CmdResult(124, "", f"SSH command timed out after {timeout}s")

    def scp_upload(self, local_files: list[Path], host: str, remote_dir: str, timeout: int = 180) -> CmdResult:
        cmd = [
            self.scp_exe,
            "-O",
            "-l", "4000",
            *self._ssh_base_opts(),
            *[str(p) for p in local_files],
            f"root@{host}:{remote_dir}",
        ]
        try:
            proc = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return CmdResult(proc.returncode, proc.stdout or "", proc.stderr or "")
        except subprocess.TimeoutExpired:
            return CmdResult(124, "", f"SCP transfer timed out after {timeout}s")


class DownloadBackend(Protocol):
    def check_internet(self, url: str) -> bool: ...
    def download_file(self, url: str, dest: Path, expected_sha256: str, expected_size: int | None = None) -> None: ...


class RealDownloadBackend:
    def check_internet(self, url: str) -> bool:
        try:
            req = urllib.request.Request(url, method="HEAD")
            with urllib.request.urlopen(req, timeout=6) as r:
                return 200 <= r.status < 400
        except Exception:
            return False

    def download_file(
        self,
        url: str,
        dest: Path,
        expected_sha256: str,
        expected_size: int | None = None,
    ) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        last_err: Exception | None = None

        for attempt in range(1, 4):
            try:
                existing = part.stat().st_size if part.exists() else 0
                headers = {}
                mode = "wb"
                if existing > 0 and expected_size and existing < expected_size:
                    headers["Range"] = f"bytes={existing}-"
                    mode = "ab"
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=30) as resp:
                    status = getattr(resp, "status", 200)
                    if mode == "ab" and status != 206:
                        mode = "wb"
                        existing = 0
                    with open(part, mode) as out:
                        while True:
                            chunk = resp.read(65536)
                            if not chunk:
                                break
                            out.write(chunk)
                actual = sha256_file(part)
                if actual.lower() != expected_sha256.lower():
                    part.unlink(missing_ok=True)
                    raise ValueError(
                        f"SHA-256 mismatch for {dest.name}: expected {expected_sha256}, got {actual}"
                    )
                if expected_size is not None and part.stat().st_size != expected_size:
                    part.unlink(missing_ok=True)
                    raise ValueError(
                        f"Size mismatch for {dest.name}: expected {expected_size}, got {part.stat().st_size}"
                    )
                shutil.move(str(part), str(dest))
                return
            except Exception as exc:
                last_err = exc
                if attempt < 3:
                    time.sleep(1.5)
        raise RuntimeError(f"Failed downloading {dest.name} from {url}: {last_err}")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(131072)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Installer Engine
# ---------------------------------------------------------------------------

class InstallerError(RuntimeError):
    def __init__(self, stage: str, message: str, recovery_hint: str = "") -> None:
        super().__init__(message)
        self.stage = stage
        self.recovery_hint = recovery_hint


class JRDU4311Installer:
    def __init__(
        self,
        root: Path,
        mode: str = "install",
        ssh_exe: str = "ssh",
        scp_exe: str = "scp",
        target_ip: str = "",
        com_port: str = "",
        io: ConsoleIO | None = None,
        serial_be: SerialBackend | None = None,
        net_be: NetworkBackend | None = None,
        dl_be: DownloadBackend | None = None,
        open_diagrams_cb: Callable[[list[Path]], None] | None = None,
        bootloader_wait_sec: int = 85,
        ramboot_wait_sec: int = 40,
        permboot_wait_sec: int = 75,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.root = root.resolve()
        self.mode = mode  # "install" | "resume" | "verify-only" | "dry-run"
        self.ssh_exe = ssh_exe
        self.scp_exe = scp_exe
        self.target_ip = target_ip
        self.selected_port = com_port
        self.io = io or StdConsoleIO()
        self.serial_be = serial_be or RealSerialBackend()
        self.logs_dir = self.root / "logs"
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.state_file = self.logs_dir / "install_state.json"
        self.known_hosts_file = self.logs_dir / "installer_known_hosts"
        self.log_file = self.logs_dir / f"install-{datetime.now().strftime('%Y%m%d-%H%M%S')}.log"
        self.net_be = net_be or RealNetworkBackend(ssh_exe, scp_exe, self.known_hosts_file)
        self.dl_be = dl_be or RealDownloadBackend()
        self.open_diagrams_cb = open_diagrams_cb or self._default_open_diagrams
        self.bootloader_wait_sec = bootloader_wait_sec
        self.ramboot_wait_sec = ramboot_wait_sec
        self.permboot_wait_sec = permboot_wait_sec
        self.sleep = sleep_fn
        self.manifest: dict[str, Any] = {}
        self.runtime_meta: dict[str, Any] = {}
        self.state: dict[str, Any] = self._load_or_init_state()

    def _log(self, msg: str, echo: bool = True) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        with open(self.log_file, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {msg}\n")
        if echo:
            self.io.print(msg)

    def _load_or_init_state(self) -> dict[str, Any]:
        default_state = {
            "completed_stages": [],
            "flash_started": False,
            "flash_completed": False,
            "failed_stage": "",
            "selected_port": "",
            "target_ip": "192.168.33.1",
            "updated_at": "",
        }
        if self.state_file.exists():
            try:
                loaded = json.loads(self.state_file.read_text(encoding="utf-8"))
                default_state.update(loaded)
            except Exception:
                pass
        return default_state

    def _save_state(self) -> None:
        self.state["updated_at"] = datetime.now().isoformat(timespec="seconds")
        self.state_file.write_text(json.dumps(self.state, indent=2) + "\n", encoding="utf-8")

    def _mark_stage_done(self, name: str) -> None:
        if name not in self.state["completed_stages"]:
            self.state["completed_stages"].append(name)
        self.state["failed_stage"] = ""
        self._save_state()

    def _default_open_diagrams(self, paths: list[Path]) -> None:
        if os.name == "nt":
            for p in paths:
                if p.exists():
                    try:
                        os.startfile(str(p))  # type: ignore[attr-defined]
                    except Exception:
                        pass

    def _load_manifests(self) -> None:
        manifest_path = self.root / "firmware" / "manifest.json"
        if not manifest_path.is_file():
            raise InstallerError("preflight", f"Missing firmware manifest: {manifest_path}")
        self.manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        rt_path = self.root / "checksums" / "runtime-checksums.json"
        if not rt_path.is_file():
            raise InstallerError("preflight", f"Missing runtime checksums: {rt_path}")
        self.runtime_meta = json.loads(rt_path.read_text(encoding="utf-8"))

    def _firmware_file_path(self, filename: str) -> Path:
        return self.root / "firmware" / "downloads" / filename

    def _get_manifest_entry(self, suffix: str) -> dict[str, Any]:
        for e in self.manifest.get("files", []):
            if e["filename"].endswith(suffix):
                return e
        raise InstallerError("preflight", f"Firmware entry ending with {suffix!r} missing from manifest.json")

    def _send_paced(self, ser: SerialPortLike, text: str, delay: float = 0.015) -> None:
        for b in (text + "\r").encode("ascii"):
            ser.write(bytes([b]))
            if delay > 0:
                self.sleep(delay)

    # -----------------------------------------------------------------------
    # Stage 1: System Preflight + Automatic Verified Firmware Download
    # -----------------------------------------------------------------------

    def stage1_preflight(self) -> None:
        self._log("\n================================================")
        self._log("       JRDU4311 OPENWRT INSTALLER")
        self._log("================================================\n")
        self._log("[1/10] System preflight & firmware verification .... IN PROGRESS")

        # Disk space check (>= 80 MiB free)
        usage = shutil.disk_usage(self.root)
        free_mb = usage.free // (1024 * 1024)
        if free_mb < 80:
            raise InstallerError("preflight", f"Insufficient free disk space ({free_mb} MB < 80 MB required).")

        if self.mode in ("install", "resume"):
            if os.name == "nt" and not shutil.which(self.ssh_exe) and not Path(self.ssh_exe).is_file():
                raise InstallerError("preflight", f"SSH client not found: {self.ssh_exe}")
            if os.name == "nt" and not shutil.which(self.scp_exe) and not Path(self.scp_exe).is_file():
                raise InstallerError("preflight", f"SCP client not found: {self.scp_exe}")

        self._load_manifests()
        mirrors = self.runtime_meta.get("firmware_mirrors", {})
        rel_base = mirrors.get("release_base_url", "").rstrip("/")
        raw_base = mirrors.get("raw_base_url", "").rstrip("/")
        probe_url = f"{rel_base}/SHA256SUMS" if rel_base else (f"{raw_base}/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2.manifest" if raw_base else "")
        online = self.dl_be.check_internet(probe_url) if probe_url else False
        self._log(f"  Disk free: {free_mb} MiB | GitHub connectivity: {'Online' if online else 'Offline mode'}")

        # Verify / download required firmware files
        for entry in self.manifest.get("files", []):
            fn = entry["filename"]
            expected_sha = entry["sha256"]
            expected_sz = entry["size_bytes"]
            dst = self._firmware_file_path(fn)
            valid = dst.is_file() and dst.stat().st_size == expected_sz and sha256_file(dst).lower() == expected_sha.lower()
            if not valid:
                if dst.is_file():
                    self._log(f"  [WARN] Local file {fn} failed SHA-256 or size check; rejecting and re-downloading.")
                    dst.unlink(missing_ok=True)
                if not online:
                    raise InstallerError(
                        "preflight",
                        f"Required file missing or corrupted and offline mode cannot download: {dst}",
                        "Connect to the internet or use the full offline release ZIP.",
                    )
                if self.mode == "dry-run":
                    self._log(f"  [DRY-RUN] Would download {fn} ({expected_sz} bytes)")
                else:
                    downloaded = False
                    errs = []
                    for base in (rel_base, raw_base):
                        if not base:
                            continue
                        try:
                            self._log(f"  Downloading {fn} from {base}/{fn} ...")
                            self.dl_be.download_file(f"{base}/{fn}", dst, expected_sha, expected_sz)
                            downloaded = True
                            break
                        except Exception as e:
                            errs.append(str(e))
                    if not downloaded:
                        raise InstallerError(
                            "preflight",
                            f"Failed to download verified {fn}: {'; '.join(errs)}",
                            "Check internet/GitHub Releases availability and retry.",
                        )
            else:
                # Extra header sanity on binary images
                with open(dst, "rb") as f:
                    magic = f.read(4)
                if fn.endswith(("initramfs-kernel.bin", "squashfs-kernel.bin")) and magic != b"cr6c":
                    raise InstallerError("preflight", f"Unexpected kernel header {magic!r} in {fn}")
                if fn.endswith("squashfs-rootfs.bin") and magic != b"hsqs":
                    raise InstallerError("preflight", f"Unexpected SquashFS magic {magic!r} in {fn}")
                if fn.endswith("squashfs-ubi.bin") and magic != b"UBI#":
                    raise InstallerError("preflight", f"Unexpected UBI magic {magic!r} in {fn}")
            self._log(f"  [OK] {fn} ({expected_sz} B, SHA-256 verified)")

        # COM port detection (skip mandatory selection only in verify-only if target IP already supplied or dry-run without ports)
        if self.mode == "verify-only":
            self._log("[1/10] System preflight ...................... PASS")
            return

        if not self.selected_port:
            while True:
                ports = self.serial_be.list_ports()
                if not ports:
                    if self.mode == "dry-run":
                        self.selected_port = "COM_SIMULATED"
                        self._log("  [DRY-RUN] No physical COM ports detected; simulating COM3.")
                        break
                    self._log("  [WARN] No USB-to-TTL COM ports detected.")
                    ans = self.io.input("  Plug in your 3.3V USB-to-TTL adapter and press ENTER to rescan (or type Q to quit): ").strip()
                    if ans.upper() == "Q":
                        raise InstallerError("preflight", "Aborted: no COM port selected.")
                    continue
                if len(ports) == 1:
                    port_dev, desc = ports[0]
                    self._log(f"  UART adapter detected: {port_dev} ({desc})")
                    ans = self.io.input(f"  Use {port_dev}? [Y/n/rescan]: ").strip().lower()
                    if ans in ("", "y", "yes"):
                        self.selected_port = port_dev
                        break
                    if ans in ("n", "no"):
                        raise InstallerError("preflight", "User declined detected COM port.")
                    continue
                self._log("  Multiple serial ports detected:")
                for idx, (port_dev, desc) in enumerate(ports, 1):
                    self._log(f"    [{idx}] {port_dev} - {desc}")
                choice = self.io.input(f"  Select the JRDU4311 USB-to-TTL COM port [1-{len(ports)}] (or R to rescan, Q to quit): ").strip()
                if choice.upper() == "Q":
                    raise InstallerError("preflight", "Aborted by user.")
                if choice.upper() == "R":
                    continue
                if choice.isdigit() and 1 <= int(choice) <= len(ports):
                    self.selected_port = ports[int(choice) - 1][0]
                    break
                self._log("  Invalid selection.")

        self.state["selected_port"] = self.selected_port
        self._mark_stage_done("preflight")
        self._log(f"[1/10] System preflight ...................... PASS ({self.selected_port})")

    # -----------------------------------------------------------------------
    # Stage 2: Hardware Connection & Serial Port Smoke Test
    # -----------------------------------------------------------------------

    def stage2_hardware_connection(self) -> None:
        self._log("\n[2/10] Hardware UART connection ................ IN PROGRESS")
        self._log("  Connect your 3.3V USB-to-TTL adapter to header JC1 on the JRDU4311:")
        self._log("    - Board TX  (Top-Right, white corner)   -> Adapter RXD")
        self._log("    - Board RX  (Top-Left)                  -> Adapter TXD")
        self._log("    - Board GND (Bottom-Right, square pad)  -> Adapter GND")
        self._log("    - Board VCC (Bottom-Left)               -> DO NOT CONNECT!")
        self._log("  Serial settings: 3.3V TTL logic | 38400 baud initial | 8N1 | No flow control")
        self._log("  Also plug an Ethernet cable from your PC to any YELLOW port (1-7).")
        self._log("  (Do NOT plug non-PoE gear / 24V passive into Port 8 Blue.)")

        diag_paths = [
            self.root / "diagrams" / "uart-location.png",
            self.root / "diagrams" / "uart-pinout.png",
            self.root / "diagrams" / "uart-wiring.png",
        ]
        self._log(f"  UART diagrams available in: {self.root / 'diagrams'}")

        if self.mode == "dry-run":
            self._log("  [DRY-RUN] Skipping serial port open check.")
            self._log("[2/10] Hardware UART connection ................ PASS (DRY-RUN)")
            return

        while True:
            ans = self.io.input("  Press ENTER when wiring is ready (or type D to open diagrams, Q to quit): ").strip()
            if ans.upper() == "Q":
                raise InstallerError("hardware_connection", "User aborted at wiring check.")
            if ans.upper() == "D":
                self.open_diagrams_cb(diag_paths)
                continue
            try:
                s = self.serial_be.open(self.selected_port, 38400, timeout=0.3)
                s.reset_input_buffer()
                s.close()
                break
            except Exception as exc:
                self._log(f"  [ERROR] Could not open {self.selected_port}: {exc}")
                self._log("  Close PuTTY/Tera Term/Tabby if open, check USB cable, then press ENTER to retry.")

        self._mark_stage_done("hardware_connection")
        self._log("[2/10] Hardware UART connection ................ PASS")

    # -----------------------------------------------------------------------
    # Stage 3: Power-Cycle & Realtek Bootloader Detection
    # -----------------------------------------------------------------------

    def stage3_catch_bootloader(self) -> None:
        self._log("\n[3/10] Waiting for Realtek bootloader .......... IN PROGRESS")
        if self.mode == "dry-run":
            self._log("  [DRY-RUN] Would instruct power-cycle and catch <RealTek> at 38400 8N1.")
            self._log("[3/10] Realtek bootloader detection ............ PASS (DRY-RUN)")
            return

        while True:
            self._log("\n------------------------------------------------")
            self._log("POWER-CYCLE REQUIRED")
            self._log("------------------------------------------------")
            self._log("Your UART connection is ready. Now power-cycle the JRDU4311:")
            self._log("  1. Turn OFF your JRDU4311 (unplug Reverse-PoE power).")
            self._log("  2. Wait 5 seconds.")
            self._log("  3. Turn it ON.")
            self._log("  4. Keep the UART adapter connected.\n")

            s = self.serial_be.open(self.selected_port, 38400, timeout=0.05)
            try:
                s.reset_input_buffer()
                s.write(b"\r")
                self.sleep(0.25)
                buf = s.read(4096)
                if b"<RealTek>" in buf:
                    self._log("  Already at Stage-2 <RealTek> prompt!")
                    self._mark_stage_done("bootloader_caught")
                    self._log("[3/10] Realtek bootloader detection ............ PASS")
                    return

                stage2 = bool(re.search(rb"Watchdog|996MHz|RT8370|GPIOG|is_boot_stop|is_uboot", buf))
                escaped = bool(re.search(rb"Escape|Ethernet init|<RealTek>", buf))
                caught = b"<RealTek>" in buf
                rom_seen = any(sig in buf for sig in BOOTLOADER_SIGNATURES)
                t0 = time.monotonic()
                while not caught and time.monotonic() - t0 < self.bootloader_wait_sec:
                    n = s.in_waiting
                    if n:
                        chunk = s.read(n)
                        buf += chunk
                        if any(sig in buf for sig in BOOTLOADER_SIGNATURES):
                            rom_seen = True
                        if not stage2 and re.search(rb"Watchdog|996MHz|RT8370|GPIOG|is_boot_stop|is_uboot", buf):
                            stage2 = True
                            self._log("  Stage-2 bootloader detected; sending ESC...")
                        if stage2 and re.search(rb"Escape|Ethernet init|<RealTek>", buf):
                            escaped = True
                        if stage2 and b"<RealTek>" in buf:
                            caught = True
                            self.sleep(0.15)
                            if s.in_waiting:
                                buf += s.read(s.in_waiting)
                            break
                    if stage2 and not escaped:
                        s.write(b"\x1b")
                        self.sleep(0.025)
                    else:
                        self.sleep(0.02)

                if caught:
                    self._mark_stage_done("bootloader_caught")
                    self._log("[3/10] Realtek bootloader detection ............ PASS")
                    return

                self._log(f"  [ERROR] Bootloader <RealTek> prompt was not caught within {self.bootloader_wait_sec}s.")
                if not rom_seen:
                    self._log("  No Realtek boot ROM/Stage-2 signatures received.")
                    self._log("  Likely causes: TX/RX swapped on JC1, wrong COM port, 5V adapter, or board unpowered.")
                else:
                    self._log("  Boot text seen, but Stage-2 escaped/prompt detection missed timing window.")
            finally:
                s.close()

            retry = self.io.input("  Type R to retry power-cycle detection, or Q to quit [R/q]: ").strip().lower()
            if retry in ("q", "quit"):
                raise InstallerError("bootloader_catch", "Bootloader <RealTek> prompt not detected.")

    # -----------------------------------------------------------------------
    # Stage 4: Automatic RAM Boot via Verified Fast UART Stub
    # -----------------------------------------------------------------------

    def stage4_ram_boot(self) -> None:
        self._log("\n[4/10] RAM-booting OpenWrt initramfs ........... IN PROGRESS")
        init_entry = self._get_manifest_entry("bank2-initramfs-kernel.bin")
        img_path = self._firmware_file_path(init_entry["filename"])

        if self.mode == "dry-run":
            self._log(f"  [DRY-RUN] Would upload MIPS stub (EW) + stream {init_entry['filename']} at 115200 8N1 and boot J 80a00010.")
            self._log("[4/10] RAM-booting OpenWrt initramfs ........... PASS (DRY-RUN)")
            return

        if ramboot_mod is None:
            raise InstallerError("ram_boot", "Missing tools/ramboot_jrdu4311.py module.")

        data = img_path.read_bytes()
        s = self.serial_be.open(self.selected_port, 38400, timeout=0.05)
        try:
            s.reset_input_buffer()
            s.write(b"\r")
            self.sleep(0.25)
            if b"<RealTek>" not in s.read(4096):
                raise InstallerError(
                    "ram_boot",
                    "Device is no longer at <RealTek> prompt.",
                    "Re-run Stage 3 power-cycle detection.",
                )

            self._log(f"  Loading verified MIPS UART receiver stub ({len(ramboot_mod.EW_LINES)} lines)...")
            for idx, line in enumerate(ramboot_mod.EW_LINES):
                ok = False
                last_resp = ""
                for _ in range(6):
                    if s.in_waiting:
                        _ = s.read(s.in_waiting)
                    self._send_paced(s, line, 0.020)
                    resp = b""
                    for _w in range(30):
                        self.sleep(0.05)
                        if s.in_waiting:
                            resp += s.read(s.in_waiting)
                            if b"<RealTek>" in resp:
                                break
                    last_resp = resp.decode("ascii", "replace")
                    if "<RealTek>" in last_resp and not any(x in last_resp for x in ("Unknown", "Invalid", "?", "\ufffd")):
                        ok = True
                        break
                    s.write(b"\r")
                    self.sleep(0.3)
                if not ok:
                    raise InstallerError("ram_boot", f"Stub upload EW failed at line {idx}: {last_resp!r}")

            s.reset_input_buffer()
            self._send_paced(s, "DW A0900100 4", 0.012)
            self.sleep(0.25)
            v1 = s.read(4096).decode("ascii", "replace")
            if not re.search(r"3C08B814\s+35087000\s+910B0014\s+316B0060", v1):
                raise InstallerError("ram_boot", f"Stub verify V1 mismatch: {v1!r}")

            s.reset_input_buffer()
            self._send_paced(s, "DW A09002a0 6", 0.012)
            self.sleep(0.25)
            v2 = s.read(4096).decode("ascii", "replace")
            if not re.search(r"A10B0000\s+A1000004\s+240B0007\s+A10B000C", v2) or not re.search(r"03E00008\s+00000000", v2):
                raise InstallerError("ram_boot", f"Stub verify V2 mismatch: {v2!r}")

            self._log("  Stub verified. Switching to 115200 8N1 for initramfs transfer...")
            self._send_paced(s, "J A0900100", 0.012)
            self.sleep(0.2)
        finally:
            s.close()

        s2 = self.serial_be.open(self.selected_port, 115200, timeout=5.0)
        try:
            s2.reset_input_buffer()
            s2.write(b"S")
            r = s2.read(1)
            if r != b"R":
                raise InstallerError("ram_boot", f"115200 sync failed (expected b'R', got {r!r})")

            total = len(data)
            s2.write(struct.pack("<I", total))
            off = 0
            retries = 0
            chunk_idx = 0
            t_start = time.monotonic()
            while off < total:
                chunk = data[off : off + 4096]
                expected_sum = sum(chunk) & 0xFFFFFFFF
                while True:
                    bad = 0
                    while True:
                        g = s2.read(1)
                        if not g:
                            raise InstallerError("ram_boot", f"Timeout waiting for 'G' at offset {off}")
                        if g == b"G":
                            break
                        bad += 1
                        if bad > 16:
                            raise InstallerError("ram_boot", f"Unexpected byte {g!r} at offset {off}")
                    for k in range(0, len(chunk), 256):
                        s2.write(chunk[k : k + 256])
                        s2.flush()
                        self.sleep(0.002)
                    sbuf = b""
                    while len(sbuf) < 4:
                        part = s2.read(4 - len(sbuf))
                        if not part:
                            raise InstallerError("ram_boot", f"Timeout reading 4-byte checksum at offset {off}")
                        sbuf += part
                    if struct.unpack("<I", sbuf)[0] == expected_sum:
                        s2.write(b"A")
                        break
                    retries += 1
                    s2.write(b"N")
                off += len(chunk)
                chunk_idx += 1
                if chunk_idx % 100 == 0 or off == total:
                    pct = 100.0 * off / total
                    self._log(f"  RAM upload: {off}/{total} bytes ({pct:.1f}%, {time.monotonic() - t_start:.1f}s, retries={retries})")
        finally:
            s2.close()

        s3 = self.serial_be.open(self.selected_port, 38400, timeout=0.5)
        try:
            self.sleep(0.3)
            _ = s3.read(4096)
            s3.reset_input_buffer()
            self._send_paced(s3, "DW A0a00000 8", 0.012)
            self.sleep(0.25)
            ram_hdr = s3.read(4096).decode("ascii", "replace")
            if not re.search(r"63723663|A0A00000", ram_hdr, re.I):
                raise InstallerError("ram_boot", f"RAM verification header check failed: {ram_hdr!r}")

            self._log("  Booting OpenWrt initramfs (J 80a00010)... Waiting for OpenWrt console...")
            s3.reset_input_buffer()
            self._send_paced(s3, "J 80a00010", 0.012)

            boot_buf = b""
            t_boot = time.monotonic()
            openwrt_ok = False
            while time.monotonic() - t_boot < self.ramboot_wait_sec:
                n = s3.in_waiting
                if n:
                    boot_buf += s3.read(n)
                    if b"Linux version 6.18" in boot_buf and b"procd: - init -" in boot_buf:
                        openwrt_ok = True
                        self.sleep(2.0)
                        if s3.in_waiting:
                            boot_buf += s3.read(s3.in_waiting)
                        break
                self.sleep(0.1)

            boot_txt = boot_buf.decode("utf-8", "replace")
            self._log(f"  UART RAM-boot captured {len(boot_buf)} bytes.", echo=False)
            if not openwrt_ok and "Linux version 6.18" not in boot_txt:
                raise InstallerError(
                    "ram_boot",
                    "Timed out waiting for OpenWrt initramfs Linux 6.18 boot.",
                    "Power-cycle the JRDU4311 and retry from Stage 3.",
                )

            # Query live IP over UART console so we never guess
            s3.reset_input_buffer()
            self._send_paced(s3, "", 0.01)
            self.sleep(0.3)
            self._send_paced(s3, "ip -4 -br addr show dev br-lan", 0.01)
            self.sleep(0.8)
            ip_out = s3.read(4096).decode("utf-8", "replace")
            m = re.search(r"(\d+\.\d+\.\d+\.\d+)/\d+", ip_out)
            if m:
                self.target_ip = m.group(1)
            elif not self.target_ip:
                self.target_ip = "192.168.33.1"
            self.state["target_ip"] = self.target_ip
        finally:
            s3.close()

        self._mark_stage_done("ram_boot")
        self._log(f"[4/10] RAM-booting OpenWrt initramfs ........... PASS (IP: {self.target_ip})")

    # -----------------------------------------------------------------------
    # Stage 5: Network & SSH Verification
    # -----------------------------------------------------------------------

    def stage5_network_ssh(self) -> None:
        self._log("\n[5/10] Verifying Ethernet & SSH ................ IN PROGRESS")
        if not self.target_ip:
            self.target_ip = self.state.get("target_ip") or "192.168.33.1"
        if hasattr(self.net_be, "reset_known_hosts"):
            self.net_be.reset_known_hosts()  # type: ignore

        if self.mode == "dry-run":
            self._log(f"  [DRY-RUN] Would verify ping & SSH to root@{self.target_ip}.")
            self._log("[5/10] Verifying Ethernet & SSH ................ PASS (DRY-RUN)")
            return

        while True:
            if not self.net_be.ping(self.target_ip, count=2):
                self._log(f"  [WARN] Cannot ping {self.target_ip} over Ethernet.")
                self._log("  Ensure an Ethernet cable connects your PC to any YELLOW port (1-7) on the JRDU4311,")
                self._log("  and assign static IPv4 192.168.33.2 / mask 255.255.255.0 on ONLY that Ethernet adapter.")
                ans = self.io.input("  Press ENTER to re-test ping (or Q to quit): ").strip().lower()
                if ans in ("q", "quit"):
                    raise InstallerError("network_ssh", f"Device unreachable at {self.target_ip}.")
                continue

            res = self.net_be.ssh_run(self.target_ip, "echo SSH_READY && cat /tmp/sysinfo/model", timeout=10)
            if res.returncode == 0 and "SSH_READY" in res.stdout:
                self._log(f"  SSH connected cleanly to root@{self.target_ip}")
                break

            # Allow interactive SSH password check if device already has password set
            self._log(f"  Non-interactive SSH returned rc={res.returncode}; testing interactive SSH...")
            res2 = self.net_be.ssh_run(self.target_ip, "echo SSH_READY && cat /tmp/sysinfo/model", timeout=20, allow_interactive=True)
            if res2.returncode == 0 and "SSH_READY" in res2.stdout:
                break

            self._log(f"  [ERROR] SSH failed to root@{self.target_ip}: {res.stderr.strip() or res2.stderr.strip()}")
            ans = self.io.input("  Press ENTER to retry SSH, or Q to quit: ").strip().lower()
            if ans in ("q", "quit"):
                raise InstallerError("network_ssh", f"SSH unavailable on root@{self.target_ip}.")

        self._mark_stage_done("network_ssh")
        self._log("[5/10] Verifying Ethernet & SSH ................ PASS")

    # -----------------------------------------------------------------------
    # Stage 6: Automatic Verified SCP Upload (`scp -O -l 4000`)
    # -----------------------------------------------------------------------

    def stage6_transfer_files(self) -> None:
        self._log("\n[6/10] Uploading Bank-2 images (scp -O -l 4000) IN PROGRESS")
        files_to_send = [
            self._get_manifest_entry("bank2-squashfs-rootfs.bin"),
            self._get_manifest_entry("bank2-squashfs-ubi.bin"),
            self._get_manifest_entry("bank2-squashfs-kernel.bin"),
        ]
        local_paths = [self._firmware_file_path(e["filename"]) for e in files_to_send]

        if self.mode == "dry-run":
            for p in local_paths:
                self._log(f"  [DRY-RUN] Would run: scp -O -l 4000 {p.name} root@{self.target_ip}:/tmp/")
            self._log("[6/10] Uploading Bank-2 images ................. PASS (DRY-RUN)")
            return

        res = self.net_be.scp_upload(local_paths, self.target_ip, "/tmp/", timeout=180)
        if res.returncode != 0:
            raise InstallerError(
                "transfer",
                f"SCP upload failed (rc={res.returncode}): {res.stderr.strip()}",
                "Verify Ethernet link and SSH access, then retry.",
            )

        remote_paths = " ".join(f"/tmp/{e['filename']}" for e in files_to_send)
        chk = self.net_be.ssh_run(self.target_ip, f"sha256sum {remote_paths}", timeout=30)
        if chk.returncode != 0:
            raise InstallerError("transfer", f"Remote sha256sum failed: {chk.stderr.strip()}")

        for e in files_to_send:
            expected_line = f"{e['sha256']}  /tmp/{e['filename']}"
            if e["sha256"].lower() not in chk.stdout.lower():
                raise InstallerError(
                    "transfer",
                    f"Remote checksum mismatch for /tmp/{e['filename']}! Expected {expected_line}",
                )
            self._log(f"  [OK] Verified remote /tmp/{e['filename']} SHA-256")

        self._mark_stage_done("transfer")
        self._log("[6/10] Uploading Bank-2 images ................. PASS")

    # -----------------------------------------------------------------------
    # Stage 7: Mandatory Pre-Flash Safety Validation
    # -----------------------------------------------------------------------

    def stage7_preflash_validation(self) -> None:
        self._log("\n[7/10] Pre-flash safety validation ............. IN PROGRESS")
        if self.mode == "dry-run":
            self._log("  [DRY-RUN] Would verify model=JRDU4311, kernel=6.18.41, Winbond 128 MiB NAND, 13-partition Bank-2 map, tools, CFG, and /tmp hashes.")
            self._log("[7/10] Pre-flash safety validation ............. PASS (DRY-RUN)")
            return

        probe_cmd = (
            "echo ===MODEL===; cat /tmp/sysinfo/model; "
            "echo ===UNAME===; uname -a; "
            "echo ===MOUNT===; mount; "
            "echo ===MTD===; cat /proc/mtd; "
            "echo ===DMESG_NAND===; dmesg | grep -i -E 'Winbond|spi-nand|SPI NAND' || true; "
            "echo ===TOOLS===; which jrdu4311-nandwrite jrdu4311-bootcfg ubiformat ubiattach; "
            "echo ===BOOTCFG===; jrdu4311-bootcfg get_all"
        )
        res = self.net_be.ssh_run(self.target_ip, probe_cmd, timeout=20)
        if res.returncode != 0:
            raise InstallerError("preflash_validation", f"Pre-flash probe failed (rc={res.returncode}): {res.stderr.strip()}")

        out = res.stdout
        if "JRDU4311" not in out:
            raise InstallerError("preflash_validation", f"Device model mismatch! Expected JRDU4311, got:\n{out}")

        if "6.18" not in out:
            raise InstallerError("preflash_validation", f"Unexpected kernel version! Expected Linux 6.18.x:\n{out}")

        if "Winbond" not in out or "128 MiB" not in out:
            raise InstallerError("preflash_validation", f"Winbond 128 MiB SPI NAND not detected in dmesg:\n{out}")

        # Verify exact partition table and Bank-2 sizes
        mtd_lines = {}
        for m in re.finditer(r'^mtd(\d+):\s+([0-9a-fA-F]+)\s+([0-9a-fA-F]+)\s+"([^"]+)"', out, re.M):
            mtd_lines[int(m.group(1))] = (m.group(2).lower(), m.group(4))

        for idx, expected_name in REQUIRED_MTD_PARTITIONS.items():
            if idx not in mtd_lines or mtd_lines[idx][1] != expected_name:
                raise InstallerError(
                    "preflash_validation",
                    f"Partition layout mismatch at mtd{idx}: expected {expected_name!r}, found {mtd_lines.get(idx)}",
                )
        if mtd_lines[6][0] != "00600000" or mtd_lines[7][0] != "00600000" or mtd_lines[8][0] != "01400000":
            raise InstallerError(
                "preflash_validation",
                f"Unexpected Bank-2 partition sizes (mtd6={mtd_lines[6]}, mtd7={mtd_lines[7]}, mtd8={mtd_lines[8]}).",
            )

        for tool in ("jrdu4311-nandwrite", "jrdu4311-bootcfg", "ubiformat", "ubiattach"):
            if tool not in out:
                raise InstallerError("preflash_validation", f"Required target utility missing: {tool}")

        if "bootbank=" not in out or "bootcnt=" not in out:
            raise InstallerError("preflash_validation", f"CFG hwbt metadata invalid or unreadable:\n{out}")

        # Warn explicitly if device already has permanent UBIFS overlay mounted
        if re.search(r"on /overlay type ubifs", out):
            self._log("  [WARN] Target appears to already be running permanent Bank-2 UBIFS (/overlay).")
            ans = self.io.input("  Continue anyway (requires typing confirmation in Stage 8)? [y/N]: ").strip().lower()
            if ans not in ("y", "yes"):
                raise InstallerError("preflash_validation", "Stopped safely because OpenWrt is already permanently installed.")

        self._mark_stage_done("preflash_validation")
        self._log("  [OK] Model: JRDU4311 | NAND: Winbond 128 MiB | Bank-2 MTD map & tools verified | Bank-1 protected")
        self._log("[7/10] Pre-flash safety validation ............. PASS")

    # -----------------------------------------------------------------------
    # Stage 8: Explicit Confirmation & Verified Bank-2 Flashing
    # -----------------------------------------------------------------------

    def stage8_flash_bank2(self) -> None:
        self._log("\n[8/10] Flashing OpenWrt to Bank 2 NAND ......... PENDING CONFIRMATION")
        rfs_fn = self._get_manifest_entry("bank2-squashfs-rootfs.bin")["filename"]
        ubi_fn = self._get_manifest_entry("bank2-squashfs-ubi.bin")["filename"]
        krn_fn = self._get_manifest_entry("bank2-squashfs-kernel.bin")["filename"]

        self._log("  The following Bank-2 partitions will be written (Stock Bank 1 mtd0..mtd5 untouched):")
        self._log(f"    1. /dev/mtd7 (rootfs)  <- /tmp/{rfs_fn}")
        self._log(f"    2. /dev/mtd8 (ubi)     <- ubiformat /tmp/{ubi_fn}")
        self._log(f"    3. /dev/mtd6 (kernel)  <- /tmp/{krn_fn}")
        self._log("    4. /dev/mtd10 (CFG)    <- bootbank=1, bootcnt=0")
        self._log("  WARNING: DO NOT disconnect power or close this window during flashing!")

        if self.mode == "dry-run":
            self._log("  [DRY-RUN] Would require confirmation phrase and execute Bank-2 writes in verified order.")
            self._log("[8/10] Flashing OpenWrt to Bank 2 NAND ......... PASS (DRY-RUN)")
            return

        typed = self.io.input(f"  Type literally '{FLASH_CONFIRM_PHRASE}' to begin flashing: ").strip()
        if typed != FLASH_CONFIRM_PHRASE:
            raise InstallerError("flash", "Confirmation phrase did not match. No NAND writes were performed.")

        # Mark flash_started BEFORE first destructive write so interrupted runs never blindly auto-resume
        self.state["flash_started"] = True
        self.state["flash_completed"] = False
        self.state["failed_stage"] = "flash"
        self._save_state()

        steps = [
            (
                "Write RootFS (/dev/mtd7)",
                f"jrdu4311-nandwrite write /dev/mtd7 0x0 /tmp/{rfs_fn}",
                "WRITE+VERIFY OK: /dev/mtd7",
                120,
            ),
            (
                "Detach any existing UBI + Format UBI (/dev/mtd8)",
                f"[ -e /dev/ubi0 ] && jrdu4311-nandwrite ubidetach 0 || true; ubiformat /dev/mtd8 -y -f /tmp/{ubi_fn} && ubiattach -p /dev/mtd8 && ubinfo -a",
                "rootfs_data",
                180,
            ),
            (
                "Write Kernel (/dev/mtd6)",
                f"jrdu4311-nandwrite write /dev/mtd6 0x0 /tmp/{krn_fn}",
                "WRITE+VERIFY OK: /dev/mtd6",
                120,
            ),
            (
                "Select Bank 2 & Reset Boot Counter (/dev/mtd10 CFG)",
                "(lsmod | grep -q '^mtd_rw ' || insmod mtd-rw i_want_a_brick=1) && jrdu4311-bootcfg set_bank 1 && jrdu4311-bootcfg set_cnt 0 && jrdu4311-bootcfg get_all",
                "bootbank=1",
                45,
            ),
        ]

        for label, cmd, expected_marker, tmo in steps:
            self._log(f"  -> {label} ...")
            res = self.net_be.ssh_run(self.target_ip, cmd, timeout=tmo)
            self._log(res.stdout.strip(), echo=False)
            if res.stderr.strip():
                self._log(f"  [stderr] {res.stderr.strip()}", echo=False)
            if res.returncode != 0 or expected_marker not in res.stdout:
                raise InstallerError(
                    "flash",
                    f"NAND operation failed during '{label}' (rc={res.returncode}). Output:\n{res.stdout}\n{res.stderr}",
                    "Do NOT power-cycle blindly if kernel/rootfs only partially wrote; keep UART open and consult docs/RECOVERY.md.",
                )
            if "bootbank=1" in expected_marker and "bootcnt=0" not in res.stdout:
                raise InstallerError("flash", f"bootcnt failed to reset to 0:\n{res.stdout}")
            self._log(f"  [OK] {label}")

        self.state["flash_completed"] = True
        self._mark_stage_done("flash")
        self._log("[8/10] Flashing OpenWrt to Bank 2 NAND ......... PASS")

    # -----------------------------------------------------------------------
    # Stage 9: Final Power-Cycle Instructions
    # -----------------------------------------------------------------------

    def stage9_final_power_cycle(self) -> None:
        self._log("\n[9/10] Final power-cycle for permanent boot .... IN PROGRESS")
        self._log("OpenWrt installation and NAND verification completed. The device is ready for its first permanent boot.")
        self._log("\n  1. Turn OFF the JRDU4311.")
        self._log("  2. Wait 5 seconds.")
        self._log("  3. Turn it ON again.")
        self._log("  4. Keep the UART adapter connected until the new boot is confirmed.")

        if self.mode == "dry-run":
            self._log("  [DRY-RUN] Would wait for user power-cycle confirmation.")
            self._log("[9/10] Final power-cycle ....................... PASS (DRY-RUN)")
            return

        ans = self.io.input("  Press ENTER immediately after turning the JRDU4311 back ON (or Q to skip): ").strip()
        if ans.upper() == "Q":
            raise InstallerError("final_power_cycle", "Stopped before Stage 10 boot verification.")

        # Monitor UART for permanent Bank-2 boot
        s = self.serial_be.open(self.selected_port, 38400, timeout=0.1)
        try:
            boot_buf = b""
            t0 = time.monotonic()
            bank2_seen = False
            ubifs_seen = False
            while time.monotonic() - t0 < self.permboot_wait_sec:
                n = s.in_waiting
                if n:
                    boot_buf += s.read(n)
                    if b"bootbank = 1" in boot_buf:
                        bank2_seen = True
                    if b'name "rootfs_data"' in boot_buf or b"switching to ubifs overlay" in boot_buf:
                        ubifs_seen = True
                    if bank2_seen and ubifs_seen and (b"entered forwarding state" in boot_buf or b"Please press Enter" in boot_buf):
                        self.sleep(3.0)
                        if s.in_waiting:
                            boot_buf += s.read(s.in_waiting)
                        break
                self.sleep(0.15)
            txt = boot_buf.decode("utf-8", "replace")
            self._log(f"  Captured {len(boot_buf)} bytes of permanent boot log.", echo=False)
            if "Linux version 6.18" not in txt or "bootbank = 1" not in txt:
                raise InstallerError(
                    "final_power_cycle",
                    "Permanent Bank-2 cold boot was not confirmed over UART.",
                    "Check UART output in logs/ and consult docs/RECOVERY.md.",
                )
        finally:
            s.close()

        self._mark_stage_done("final_power_cycle")
        self._log("[9/10] Final power-cycle ....................... PASS")

    # -----------------------------------------------------------------------
    # Stage 10: Final Automatic 10-Point Verification (Also used by --verify-only)
    # -----------------------------------------------------------------------

    def stage10_verify(self) -> dict[str, bool]:
        self._log("\n[10/10] Running comprehensive verification ..... IN PROGRESS")
        if not self.target_ip:
            self.target_ip = self.state.get("target_ip") or self._discover_installed_ip()

        if self.mode == "dry-run":
            self._log(f"  [DRY-RUN] Would run 10 verification checks against {self.target_ip}.")
            self._log("[10/10] Verification ........................... PASS (DRY-RUN)")
            return {"dry_run": True}

        if hasattr(self.net_be, "reset_known_hosts"):
            self.net_be.reset_known_hosts()  # type: ignore

        checks: dict[str, bool] = {}

        # 8. LAN ping
        ping_ok = self.net_be.ping(self.target_ip, count=3)
        checks["LAN ping"] = ping_ok

        # 9. SSH + remote inspection checks 1..7
        verify_cmd = (
            "echo ===MODEL===; cat /tmp/sysinfo/model; "
            "echo ===UNAME===; uname -a; "
            "echo ===BOOTCFG===; jrdu4311-bootcfg get_all; "
            "echo ===DMESG===; dmesg | grep -i -E 'Winbond|rtl8367b|ECC|-77|ubi0: error' || true; "
            "echo ===SW===; swconfig dev switch0 show | grep -E 'enable_vlan|VLAN|ports:|link:'; "
            "echo ===NET===; brctl show; ifconfig br-lan; "
            "echo ===MOUNT===; mount | grep -E 'ubi|overlay'"
        )
        res = self.net_be.ssh_run(self.target_ip, verify_cmd, timeout=25)
        if res.returncode != 0:
            res = self.net_be.ssh_run(self.target_ip, verify_cmd, timeout=30, allow_interactive=True)

        ssh_ok = res.returncode == 0
        checks["SSH accessible"] = ssh_ok
        out = res.stdout if ssh_ok else ""

        checks["Device model (JRDU4311)"] = ssh_ok and ("JRDU4311" in out)
        checks["Kernel version (6.18.41)"] = ssh_ok and ("6.18.41" in out)
        checks["Active Bank 2 (bootbank=1, bootcnt=0)"] = ssh_ok and ("bootbank=1" in out and "bootcnt=0" in out)
        checks["Winbond SPI NAND detected"] = ssh_ok and ("Winbond" in out)
        checks["RTL8370B switch detected"] = ssh_ok and ("RTL8370B" in out or "num:6368" in out) and ("VLAN 960" in out)
        checks["Ethernet & br-lan bridge"] = ssh_ok and ("br-lan" in out and "eth0" in out)
        checks["Persistent UBIFS /overlay (0 ECC errs)"] = (
            ssh_ok
            and ("on /overlay type ubifs" in out)
            and ("ubi0: error" not in out)
            and ("-77" not in out)
        )

        # 10. LuCI HTTP verification
        code_root, _ = self.net_be.http_get(f"http://{self.target_ip}/")
        code_luci, body_luci = self.net_be.http_get(f"http://{self.target_ip}/cgi-bin/luci/")
        checks["LuCI Web UI accessible (HTTP 200)"] = (code_root == 200) and (code_luci == 200) and ("OpenWrt" in body_luci or "LuCI" in body_luci)

        self._log("\n---------------- FINAL VERIFICATION REPORT ----------------")
        all_pass = True
        for label, ok in checks.items():
            status = "PASS" if ok else "FAIL"
            if not ok:
                all_pass = False
            self._log(f"  {label:<44} [{status}]")
        self._log("-----------------------------------------------------------")

        if not all_pass:
            raise InstallerError(
                "verify",
                "One or more verification checks failed.",
                f"Review report above and {self.log_file}.",
            )

        self._mark_stage_done("verify")
        self._log(f"[10/10] Verification ........................... PASS (http://{self.target_ip}/)")
        return checks

    def _discover_installed_ip(self) -> str:
        # Check common installed IPs cleanly (plug-and-play 192.168.5.1 first, then default 192.168.33.1)
        for candidate in ("192.168.5.1", "192.168.33.1"):
            if self.net_be.ping(candidate, count=1):
                return candidate
        entered = self.io.input("Enter the IP address of your installed JRDU4311 (e.g. 192.168.5.1 or 192.168.33.1): ").strip()
        return entered or "192.168.5.1"

    def _offer_plug_and_play_switch(self) -> None:
        if self.mode not in ("install", "resume") or self.target_ip == "192.168.5.1":
            return
        ans = self.io.input(
            "\nOptional: Convert to plug-and-play switch + DHCP mode (192.168.5.1, untagged eth0)? [y/N]: "
        ).strip().lower()
        if ans not in ("y", "yes"):
            self._log(f"Keeping default IP {self.target_ip}. Set a root password in LuCI or with `passwd` over SSH.")
            return
        cmd = (
            "uci set network.lan.ipaddr='192.168.5.1/24'; "
            "uci set network.@device[0].ports='eth0'; "
            "uci set network.@switch[0].enable_vlan='1'; "
            "uci set network.@switch[0].enable_vlan4k='1'; "
            "uci set network.@switch_vlan[0].vlan='960'; "
            "uci set network.@switch_vlan[0].ports='0 1 2 3 4 5 6 7 9'; "
            "uci -q delete dhcp.lan.ignore; "
            "uci set dhcp.lan.dhcpv4='server'; "
            "uci set dhcp.lan.start='100'; "
            "uci set dhcp.lan.limit='150'; "
            "uci set dhcp.lan.leasetime='12h'; "
            "uci set dhcp.lan.force='1'; "
            "uci commit network && uci commit dhcp && sync && reboot"
        )
        res = self.net_be.ssh_run(self.target_ip, cmd, timeout=15)
        if res.returncode != 0:
            self._log(f"[WARN] Could not apply plug-and-play switch mode automatically: {res.stderr.strip()}")
            return
        self._log("Applied plug-and-play 192.168.5.1 + DHCP configuration and rebooted JRDU4311.")
        self._log("Set your Windows Ethernet adapter back to DHCP, wait ~45s, then open http://192.168.5.1/")

    # -----------------------------------------------------------------------
    # Orchestration Entry
    # -----------------------------------------------------------------------

    def run(self) -> int:
        try:
            if self.mode == "verify-only":
                self.stage1_preflight()
                self.stage10_verify()
                return 0

            if self.mode == "resume":
                if self.state.get("flash_started") and not self.state.get("flash_completed"):
                    raise InstallerError(
                        "resume_guard",
                        "Previous run was interrupted DURING destructive NAND flashing.",
                        "Cannot blindly resume NAND writes! Reset state, RAM-boot via Stage 3-4, run fresh Stage 7 validation, or consult docs/RECOVERY.md.",
                    )

            done = set(self.state.get("completed_stages", [])) if self.mode == "resume" else set()
            if self.mode == "install":
                # Fresh install clears prior non-flash progress cleanly
                self.state["completed_stages"] = []
                self.state["flash_started"] = False
                self.state["flash_completed"] = False
                self._save_state()

            if "preflight" not in done:
                self.stage1_preflight()
            else:
                self._load_manifests()
                self.selected_port = self.selected_port or self.state.get("selected_port", "")
                self._log(f"[RESUME] Skipping verified preflight (using {self.selected_port}).")

            if "hardware_connection" not in done:
                self.stage2_hardware_connection()

            if "ram_boot" not in done:
                if "bootloader_caught" not in done:
                    self.stage3_catch_bootloader()
                self.stage4_ram_boot()
            else:
                self.target_ip = self.target_ip or self.state.get("target_ip", "192.168.33.1")
                self._log(f"[RESUME] Skipping RAM boot (expecting OpenWrt at {self.target_ip}).")

            self.stage5_network_ssh()
            if "transfer" not in done:
                self.stage6_transfer_files()
            self.stage7_preflash_validation()

            if "flash" not in done:
                self.stage8_flash_bank2()
            else:
                self._log("[RESUME] Bank-2 flash already completed previously.")

            if "final_power_cycle" not in done:
                self.stage9_final_power_cycle()

            self.stage10_verify()
            self._offer_plug_and_play_switch()
            return 0

        except InstallerError as exc:
            self.state["failed_stage"] = exc.stage
            self._save_state()
            self._log(f"\n[FAILED at stage '{exc.stage}'] {exc}")
            if exc.recovery_hint:
                self._log(f"Recovery guidance: {exc.recovery_hint}")
            self._log(f"Detailed log saved to: {self.log_file}")
            return 1


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="JRDU4311 Automated OpenWrt Installer")
    ap.add_argument("--root", default=str(ROOT_DEFAULT), help="Installer root directory")
    ap.add_argument("--ssh-exe", default="ssh", help="Path to ssh.exe")
    ap.add_argument("--scp-exe", default="scp", help="Path to scp.exe")
    ap.add_argument("--target-ip", default="", help="Override device IP address")
    ap.add_argument("--port", default="", help="Preselect UART COM port")
    mode_grp = ap.add_mutually_exclusive_group()
    mode_grp.add_argument("--install", action="store_true", help="Full 10-stage installation")
    mode_grp.add_argument("--resume", action="store_true", help="Resume interrupted non-destructive run")
    mode_grp.add_argument("--verify-only", action="store_true", help="Read-only verification mode")
    mode_grp.add_argument("--dry-run", action="store_true", help="Simulated dry-run without touching device")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    mode = "install"
    if args.verify_only:
        mode = "verify-only"
    elif args.dry_run:
        mode = "dry-run"
    elif args.resume:
        mode = "resume"

    inst = JRDU4311Installer(
        root=Path(args.root),
        mode=mode,
        ssh_exe=args.ssh_exe,
        scp_exe=args.scp_exe,
        target_ip=args.target_ip,
        com_port=args.port,
    )
    return inst.run()


if __name__ == "__main__":
    raise SystemExit(main())
