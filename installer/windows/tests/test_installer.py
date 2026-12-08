#!/usr/bin/env python3
"""
Comprehensive 20-scenario automated host-side unit/integration test suite for JRDU4311Installer.
Uses mocked Serial, Network/SSH/SCP, Download, and ConsoleIO backends (zero hardware writes).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WIN_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = WIN_ROOT.parents[1]
sys.path.insert(0, str(WIN_ROOT))

import installer as inst_mod  # noqa: E402
from tools import ramboot_jrdu4311 as rb_mod  # noqa: E402


# ---------------------------------------------------------------------------
# Fakes / Mocks
# ---------------------------------------------------------------------------

class FakeIO:
    def __init__(self, answers: list[str] | None = None) -> None:
        self.answers = list(answers or [])
        self.outputs: list[str] = []

    def print(self, msg: str = "") -> None:
        self.outputs.append(msg)

    def input(self, prompt: str = "") -> str:
        self.outputs.append(prompt)
        if not self.answers:
            raise AssertionError(f"FakeIO ran out of scripted inputs at prompt: {prompt!r}")
        return self.answers.pop(0)


class FakeSerialPort:
    def __init__(self, port: str, baud: int, scenario: dict) -> None:
        self.port = port
        self._baud = baud
        self.scenario = scenario
        self.rx_buf = bytearray()
        self.closed = False
        self.stage = scenario.setdefault("uart_phase", "pre_boot")
        self.chunk_rx = bytearray()
        self.expected_total = None
        self.received_bytes = 0
        self.waiting_size = False

        if self.stage == "pre_boot":
            # Feed ROM + Stage-2 bootloader text immediately if configured
            self.rx_buf.extend(scenario.get("boot_bytes", b""))
        elif self.stage == "at_prompt":
            self.rx_buf.extend(b"<RealTek>")
        elif self.stage == "perm_boot":
            self.rx_buf.extend(scenario.get("perm_boot_bytes", b""))

    @property
    def in_waiting(self) -> int:
        return len(self.rx_buf)

    @property
    def baudrate(self) -> int:
        return self._baud

    @baudrate.setter
    def baudrate(self, value: int) -> None:
        self._baud = value

    def reset_input_buffer(self) -> None:
        if self.scenario.get("keep_buf_on_reset"):
            return
        self.rx_buf.clear()

    def write(self, data: bytes) -> int:
        if self._baud == 115200:
            if self.scenario.get("ramboot_timeout_115200"):
                return len(data)
            if data == b"S":
                self.rx_buf.extend(b"R")
                self.waiting_size = True
                return len(data)
            if self.waiting_size and len(data) == 4:
                self.expected_total = int.from_bytes(data, "little")
                self.waiting_size = False
                self.rx_buf.extend(b"G")
                return len(data)
            if data in (b"A", b"N"):
                if self.received_bytes < (self.expected_total or 0):
                    self.rx_buf.extend(b"G")
                else:
                    self.scenario["uart_phase"] = "post_upload"
                return len(data)
            self.chunk_rx.extend(data)
            chunk_sz = min(4096, (self.expected_total or 0) - self.received_bytes)
            if len(self.chunk_rx) >= chunk_sz > 0:
                s = sum(self.chunk_rx[:chunk_sz]) & 0xFFFFFFFF
                self.received_bytes += chunk_sz
                self.chunk_rx.clear()
                self.rx_buf.extend(s.to_bytes(4, "little"))
            return len(data)

        # 38400 baud Stage-2 / OpenWrt console simulation
        line_buf = self.scenario.setdefault("cmd_accum", bytearray())
        line_buf.extend(data)
        if b"\x1b" in data and self.scenario.get("catch_on_esc", True):
            self.rx_buf.extend(b"\r\n---Escape booting by user\r\n---Ethernet init Okay!\r\n<RealTek>")
            self.scenario["uart_phase"] = "at_prompt"
            line_buf.clear()
            return len(data)
        if b"\r" in data:
            cmd = bytes(line_buf).strip().decode("ascii", "ignore")
            line_buf.clear()
            if cmd == "":
                if self.scenario["uart_phase"] == "at_prompt":
                    self.rx_buf.extend(b"<RealTek>")
            elif cmd.startswith("EW "):
                self.rx_buf.extend(b"\r\n<RealTek>")
            elif cmd == "DW A0900100 4":
                self.rx_buf.extend(b"\r\nA0900100: 3C08B814 35087000 910B0014 316B0060\r\n<RealTek>")
            elif cmd == "DW A09002a0 6":
                self.rx_buf.extend(b"\r\nA09002A0: A10B0000 A1000004 240B0007 A10B000C 03E00008 00000000\r\n<RealTek>")
            elif cmd == "J A0900100":
                self.scenario["uart_phase"] = "stub_115200"
            elif cmd == "DW A0a00000 8":
                self.rx_buf.extend(b"\r\nA0A00000: 63723663 80A00000 00900000 004B0BE0\r\n<RealTek>")
            elif cmd == "J 80a00010":
                if not self.scenario.get("ramboot_kernel_timeout"):
                    self.rx_buf.extend(b"\r\nLinux version 6.18.41\r\nMIPS: machine is Comtrend JRDU4311\r\nprocd: - init -\r\nroot@OpenWrt:/# ")
                self.scenario["uart_phase"] = "openwrt_initramfs"
            elif "ip -4 -br addr" in cmd:
                self.rx_buf.extend(b"\r\nbr-lan UP 192.168.33.1/24\r\nroot@OpenWrt:/# ")
        return len(data)

    def flush(self) -> None:
        pass

    def read(self, size: int = 1) -> bytes:
        out = bytes(self.rx_buf[:size])
        del self.rx_buf[:size]
        return out

    def close(self) -> None:
        self.closed = True


class FakeSerialBackend:
    def __init__(self, ports: list[tuple[str, str]], scenario: dict | None = None, open_error: Exception | None = None) -> None:
        self.ports = ports
        self.scenario = scenario if scenario is not None else {}
        self.open_error = open_error
        self.opened_ports: list[str] = []

    def list_ports(self) -> list[tuple[str, str]]:
        return list(self.ports)

    def open(self, port: str, baud: int, timeout: float = 0.5) -> FakeSerialPort:
        if self.open_error is not None:
            raise self.open_error
        self.opened_ports.append(port)
        return FakeSerialPort(port, baud, self.scenario)


class FakeNetworkBackend:
    def __init__(self, cfg: dict | None = None) -> None:
        self.cfg = cfg or {}
        self.ssh_commands: list[str] = []
        self.scp_calls: list[list[str]] = []

    def reset_known_hosts(self) -> None:
        pass

    def ping(self, host: str, count: int = 2) -> bool:
        return self.cfg.get("ping_ok", True)

    def http_get(self, url: str, timeout: float = 5.0) -> tuple[int, str]:
        return self.cfg.get("http_status", 200), self.cfg.get("http_body", "<title>OpenWrt | Overview</title>")

    def scp_upload(self, local_files: list[Path], host: str, remote_dir: str, timeout: int = 180) -> inst_mod.CmdResult:
        self.scp_calls.append([p.name for p in local_files])
        if self.cfg.get("scp_fail"):
            return inst_mod.CmdResult(1, "", "scp connection lost")
        return inst_mod.CmdResult(0, "", "")

    def ssh_run(self, host: str, command: str, timeout: int = 60, allow_interactive: bool = False) -> inst_mod.CmdResult:
        self.ssh_commands.append(command)
        if self.cfg.get("ssh_fail"):
            return inst_mod.CmdResult(255, "", "Connection refused")
        if command.startswith("echo SSH_READY"):
            return inst_mod.CmdResult(0, "SSH_READY\nComtrend JRDU4311 (Jio RMDU Bank 2 UBIFS)\n", "")
        if command.startswith("sha256sum"):
            lines = []
            for p_str in command.split()[1:]:
                fn = Path(p_str).name
                lines.append(f"{self.cfg['hashes'][fn]}  {p_str}")
            return inst_mod.CmdResult(0, "\n".join(lines) + "\n", "")
        if "===MODEL===" in command and "===MTD===" in command:
            return inst_mod.CmdResult(0, self.cfg.get("preflash_out", ""), "")
        if "jrdu4311-nandwrite write /dev/mtd7" in command:
            if self.cfg.get("nand_fail_mtd7"):
                return inst_mod.CmdResult(1, "VERIFY MISMATCH at /dev/mtd7", "write error")
            return inst_mod.CmdResult(0, "WRITE+VERIFY OK: /dev/mtd7 @ 0x00000000, 2867202 bytes verified", "")
        if "ubiformat /dev/mtd8" in command:
            if self.cfg.get("ubi_fail"):
                return inst_mod.CmdResult(1, "ubiattach: error 22", "Invalid argument")
            return inst_mod.CmdResult(0, "Volume ID: 0, Name: rootfs_data\n", "")
        if "jrdu4311-nandwrite write /dev/mtd6" in command:
            if self.cfg.get("nand_fail_mtd6"):
                return inst_mod.CmdResult(1, "WRITE MISMATCH", "")
            return inst_mod.CmdResult(0, "WRITE+VERIFY OK: /dev/mtd6 @ 0x00000000, 2192898 bytes verified", "")
        if "jrdu4311-bootcfg set_bank 1" in command:
            return inst_mod.CmdResult(0, "mtd=/dev/mtd10\nbootbank=1\nbootmaxcnt=10\nbootcnt=0\n", "")
        if "===BOOTCFG===" in command and "===SW===" in command:
            return inst_mod.CmdResult(0, self.cfg.get("verify_out", ""), "")
        return inst_mod.CmdResult(0, "", "")


class FakeDownloadBackend:
    def __init__(self, online: bool = True, sources: dict[str, bytes] | None = None, fail_first: int = 0) -> None:
        self.online = online
        self.sources = sources or {}
        self.fail_first = fail_first
        self.calls: list[str] = []

    def check_internet(self, url: str) -> bool:
        return self.online

    def download_file(self, url: str, dest: Path, expected_sha256: str, expected_size: int | None = None) -> None:
        self.calls.append(url)
        if self.fail_first > 0:
            self.fail_first -= 1
            # Simulate interrupted .part download before succeeding or raising
            part = dest.with_name(dest.name + ".part")
            part.write_bytes(b"partial")
            raise RuntimeError("Simulated interrupted download")
        fn = dest.name
        data = self.sources.get(fn)
        if data is None:
            raise RuntimeError(f"No fake payload for {fn}")
        actual = hashlib.sha256(data).hexdigest()
        if actual.lower() != expected_sha256.lower():
            raise ValueError(f"SHA-256 mismatch for {fn}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)


# ---------------------------------------------------------------------------
# Workspace Helper
# ---------------------------------------------------------------------------

def make_temp_installer(with_binaries: bool = True, bad_hash_for: str = "") -> tuple[tempfile.TemporaryDirectory, Path, dict[str, str]]:
    td = tempfile.TemporaryDirectory()
    root = Path(td.name) / "windows"
    for d in ("firmware/downloads", "checksums", "tools", "diagrams", "logs"):
        (root / d).mkdir(parents=True, exist_ok=True)

    shutil.copy2(WIN_ROOT / "checksums" / "runtime-checksums.json", root / "checksums" / "runtime-checksums.json")
    shutil.copy2(WIN_ROOT / "tools" / "ramboot_jrdu4311.py", root / "tools" / "ramboot_jrdu4311.py")

    # Small synthetic valid-header binaries for ultra-fast unit test execution
    blobs = {
        "openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-initramfs-kernel.bin": b"cr6c" + b"\x00" * 5116,
        "openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-kernel.bin": b"cr6c" + b"\x00" * 2044,
        "openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-rootfs.bin": b"hsqs" + b"\x00" * 2044,
        "openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-ubi.bin": b"UBI#" + b"\x00" * 2044,
        "openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2.manifest": b"kernel - 6.18.41\n",
    }
    hashes = {}
    files_json = []
    for name, payload in blobs.items():
        h = hashlib.sha256(payload).hexdigest()
        hashes[name] = h
        files_json.append({
            "filename": name,
            "path": f"firmware/downloads/{name}",
            "size_bytes": len(payload),
            "sha256": h,
        })
        if with_binaries:
            data_to_write = (b"CORRUPT" + payload[7:]) if name == bad_hash_for else payload
            (root / "firmware" / "downloads" / name).write_bytes(data_to_write)

    (root / "firmware" / "manifest.json").write_text(json.dumps({"files": files_json}), encoding="utf-8")
    return td, root, hashes


GOOD_PREFLASH_INITRAMFS = """===MODEL===
Comtrend JRDU4311 (Jio RMDU Bank 2 UBIFS)
===UNAME===
Linux OpenWrt 6.18.41 #0 mips GNU/Linux
===MOUNT===
rootfs on / type rootfs (rw)
===MTD===
mtd0: 00500000 00020000 "boot"
mtd1: 00300000 00020000 "setting"
mtd2: 00600000 00020000 "linux_stock"
mtd3: 01a00000 00020000 "rootfs_stock"
mtd4: 00500000 00020000 "boot2"
mtd5: 00300000 00020000 "setting2"
mtd6: 00600000 00020000 "kernel"
mtd7: 00600000 00020000 "rootfs"
mtd8: 01400000 00020000 "ubi"
mtd9: 00800000 00020000 "stock_data"
mtd10: 00100000 00020000 "CFG"
mtd11: 01000000 00020000 "fw-backup"
mtd12: 00100000 00020000 "MP_DATA"
===DMESG_NAND===
spi-nand spi0.0: Winbond SPI NAND was found.
spi-nand spi0.0: 128 MiB, block size: 128 KiB, page size: 2048, OOB size: 64
===TOOLS===
/usr/sbin/jrdu4311-nandwrite
/usr/sbin/jrdu4311-bootcfg
/usr/sbin/ubiformat
/usr/sbin/ubiattach
===BOOTCFG===
mtd=/dev/mtd10
bootbank=0
bootmaxcnt=10
bootcnt=0
bootver=SDK3414B-v1.1
is_fw_dual_image=0x1
"""

GOOD_VERIFY_OUT = """===MODEL===
Comtrend JRDU4311 (Jio RMDU Bank 2 UBIFS)
===UNAME===
Linux OpenWrt 6.18.41 #0 mips GNU/Linux
===BOOTCFG===
mtd=/dev/mtd10
bootbank=1
bootmaxcnt=10
bootcnt=0
===DMESG===
spi-nand spi0.0: Winbond SPI NAND was found.
rtl8367b switch: RTL8370B chip found (num:6368 ver:0010)
===SW===
enable_vlan: 1
VLAN 960: Ports: '012345679', members=02ff, untag=02ff, fid=0
===NET===
br-lan 8000.001122334455 no eth0
br-lan Link encap:Ethernet
===MOUNT===
/dev/ubi0_0 on /overlay type ubifs (rw,noatime)
"""

GOOD_PERM_BOOT_BYTES = (
    b"enable spi-nand\r\nbootbank = 1 ,bootcnt=1\r\n"
    b"[    0.000000] Linux version 6.18.41\r\n"
    b"[    1.52] spi-nand spi0.0: Winbond SPI NAND was found.\r\n"
    b"[    3.29] rtl8367b switch: RTL8370B chip found (num:6368 ver:0010)\r\n"
    b'[   48.61] UBIFS (ubi0:0): mounted UBI device 0, volume 0, name "rootfs_data"\r\n'
    b"[  136.55] br-lan: port 1(eth0) entered forwarding state\r\n"
)


# ---------------------------------------------------------------------------
# All 20 Phase-9 Scenarios
# ---------------------------------------------------------------------------

class TestJRDU4311Installer(unittest.TestCase):
    def _noop_sleep(self, _sec: float) -> None:
        pass

    # Scenarios 1-3: Host bootstrap runtime checks (script presence + isolated PATH test + checksum manifest)
    def test_01_02_03_bootstrap_runtime_manifest_and_locks(self) -> None:
        ps1 = (WIN_ROOT / "install.ps1").read_text(encoding="utf-8")
        bat = (WIN_ROOT / "START-HERE.bat").read_text(encoding="utf-8")
        lock = (WIN_ROOT / "requirements.lock").read_text(encoding="utf-8")
        rt = json.loads((WIN_ROOT / "checksums" / "runtime-checksums.json").read_text(encoding="utf-8"))
        self.assertIn("portable-python", ps1)
        self.assertIn("pyserial", ps1)
        self.assertIn("install.ps1", bat)
        self.assertIn(rt["python_embed"]["sha256"], lock)
        self.assertIn(rt["pyserial"]["sha256"], lock)
        ps_bin = shutil.which("powershell.exe") or shutil.which("pwsh")
        if ps_bin:
            ps1_path = str(WIN_ROOT / "install.ps1").replace("'", "''")
            ps_cmd = (
                f"$errs=$null; [void][System.Management.Automation.Language.Parser]::"
                f"ParseFile('{ps1_path}', [ref]$null, [ref]$errs); "
                f"if ($errs -and $errs.Count -gt 0) {{ exit 1 }}"
            )
            ps_err = subprocess.run([ps_bin, "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True)
            self.assertEqual(ps_err.returncode, 0, ps_err.stderr)

    # Scenario 4: Missing firmware auto-downloaded & verified
    def test_04_missing_firmware_auto_download(self) -> None:
        td, root, hashes = make_temp_installer(with_binaries=False)
        with td:
            sources = {
                "openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-initramfs-kernel.bin": b"cr6c" + b"\x00" * 5116,
                "openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-kernel.bin": b"cr6c" + b"\x00" * 2044,
                "openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-rootfs.bin": b"hsqs" + b"\x00" * 2044,
                "openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-ubi.bin": b"UBI#" + b"\x00" * 2044,
                "openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2.manifest": b"kernel - 6.18.41\n",
            }
            dl = FakeDownloadBackend(online=True, sources=sources)
            ser = FakeSerialBackend([("COM3", "USB Serial")])
            io = FakeIO(["y"])
            inst = inst_mod.JRDU4311Installer(root, io=io, serial_be=ser, dl_be=dl, net_be=FakeNetworkBackend(), sleep_fn=self._noop_sleep)
            inst.stage1_preflight()
            self.assertEqual(len(dl.calls), 5)

    # Scenario 5: Interrupted download leaves no corrupt file and errors clearly when offline/exhausted
    def test_05_interrupted_download_rejected(self) -> None:
        td, root, _ = make_temp_installer(with_binaries=False)
        with td:
            dl = FakeDownloadBackend(online=True, sources={}, fail_first=5)
            ser = FakeSerialBackend([("COM3", "USB Serial")])
            inst = inst_mod.JRDU4311Installer(root, io=FakeIO([]), serial_be=ser, dl_be=dl, net_be=FakeNetworkBackend(), sleep_fn=self._noop_sleep)
            with self.assertRaises(inst_mod.InstallerError) as ctx:
                inst.stage1_preflight()
            self.assertEqual(ctx.exception.stage, "preflight")
            self.assertFalse((root / "firmware" / "downloads" / "openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-initramfs-kernel.bin").exists())

    # Scenario 6: Incorrect SHA-256 checksum rejected offline
    def test_06_bad_sha256_rejected(self) -> None:
        td, root, _ = make_temp_installer(with_binaries=True, bad_hash_for="openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-kernel.bin")
        with td:
            dl = FakeDownloadBackend(online=False)
            inst = inst_mod.JRDU4311Installer(root, io=FakeIO([]), serial_be=FakeSerialBackend([]), dl_be=dl, net_be=FakeNetworkBackend(), sleep_fn=self._noop_sleep)
            with self.assertRaises(inst_mod.InstallerError):
                inst.stage1_preflight()

    # Scenario 7: No COM port available
    def test_07_no_com_port(self) -> None:
        td, root, _ = make_temp_installer(with_binaries=True)
        with td:
            io = FakeIO(["Q"])
            inst = inst_mod.JRDU4311Installer(root, io=io, serial_be=FakeSerialBackend([]), dl_be=FakeDownloadBackend(False), net_be=FakeNetworkBackend(), sleep_fn=self._noop_sleep)
            with self.assertRaises(inst_mod.InstallerError) as ctx:
                inst.stage1_preflight()
            self.assertIn("no COM port", str(ctx.exception))

    # Scenario 8: Multiple COM ports require explicit user selection
    def test_08_multiple_com_ports(self) -> None:
        td, root, _ = make_temp_installer(with_binaries=True)
        with td:
            ser = FakeSerialBackend([("COM2", "Prolific USB-Serial"), ("COM7", "CP2102 USB-UART")])
            io = FakeIO(["2"])
            inst = inst_mod.JRDU4311Installer(root, io=io, serial_be=ser, dl_be=FakeDownloadBackend(False), net_be=FakeNetworkBackend(), sleep_fn=self._noop_sleep)
            inst.stage1_preflight()
            self.assertEqual(inst.selected_port, "COM7")

    # Scenario 9: UART connection open failure
    def test_09_uart_open_failure(self) -> None:
        td, root, _ = make_temp_installer(with_binaries=True)
        with td:
            ser = FakeSerialBackend([("COM3", "USB")], open_error=OSError("Access denied"))
            io = FakeIO(["", "Q"])  # retry once then quit
            inst = inst_mod.JRDU4311Installer(root, com_port="COM3", io=io, serial_be=ser, dl_be=FakeDownloadBackend(False), net_be=FakeNetworkBackend(), sleep_fn=self._noop_sleep)
            with self.assertRaises(inst_mod.InstallerError) as ctx:
                inst.stage2_hardware_connection()
            self.assertEqual(ctx.exception.stage, "hardware_connection")

    # Scenario 10: Bootloader not detected -> safe retry + quit
    def test_10_bootloader_not_detected(self) -> None:
        td, root, _ = make_temp_installer(with_binaries=True)
        with td:
            ser = FakeSerialBackend([("COM3", "USB")], scenario={"uart_phase": "pre_boot", "boot_bytes": b""})
            io = FakeIO(["q"])
            inst = inst_mod.JRDU4311Installer(
                root, com_port="COM3", io=io, serial_be=ser, dl_be=FakeDownloadBackend(False),
                net_be=FakeNetworkBackend(), bootloader_wait_sec=0, sleep_fn=self._noop_sleep
            )
            with self.assertRaises(inst_mod.InstallerError) as ctx:
                inst.stage3_catch_bootloader()
            self.assertEqual(ctx.exception.stage, "bootloader_catch")

    # Scenario 11: RAM boot timeout at 115200 sync
    def test_11_ramboot_timeout(self) -> None:
        td, root, _ = make_temp_installer(with_binaries=True)
        with td:
            scen = {"uart_phase": "at_prompt", "ramboot_timeout_115200": True}
            ser = FakeSerialBackend([("COM3", "USB")], scenario=scen)
            inst = inst_mod.JRDU4311Installer(root, com_port="COM3", io=FakeIO([]), serial_be=ser, dl_be=FakeDownloadBackend(False), net_be=FakeNetworkBackend(), sleep_fn=self._noop_sleep)
            inst._load_manifests()
            with self.assertRaises(inst_mod.InstallerError) as ctx:
                inst.stage4_ram_boot()
            self.assertEqual(ctx.exception.stage, "ram_boot")

    # Scenario 12: SSH unavailable
    def test_12_ssh_unavailable(self) -> None:
        td, root, _ = make_temp_installer(with_binaries=True)
        with td:
            net = FakeNetworkBackend({"ping_ok": True, "ssh_fail": True})
            inst = inst_mod.JRDU4311Installer(root, target_ip="192.168.33.1", io=FakeIO(["q"]), serial_be=FakeSerialBackend([]), net_be=net, dl_be=FakeDownloadBackend(False), sleep_fn=self._noop_sleep)
            with self.assertRaises(inst_mod.InstallerError) as ctx:
                inst.stage5_network_ssh()
            self.assertEqual(ctx.exception.stage, "network_ssh")

    # Scenario 13: Incorrect device identity aborted in Stage 7
    def test_13_wrong_device_model_aborted(self) -> None:
        td, root, _ = make_temp_installer(with_binaries=True)
        with td:
            bad_out = GOOD_PREFLASH_INITRAMFS.replace("Comtrend JRDU4311", "Unknown Vendor XYZ")
            net = FakeNetworkBackend({"preflash_out": bad_out})
            inst = inst_mod.JRDU4311Installer(root, target_ip="192.168.33.1", io=FakeIO([]), serial_be=FakeSerialBackend([]), net_be=net, dl_be=FakeDownloadBackend(False), sleep_fn=self._noop_sleep)
            with self.assertRaises(inst_mod.InstallerError) as ctx:
                inst.stage7_preflash_validation()
            self.assertIn("Device model mismatch", str(ctx.exception))

    # Scenario 14: Incorrect NAND partition layout aborted
    def test_14_wrong_partition_layout_aborted(self) -> None:
        td, root, _ = make_temp_installer(with_binaries=True)
        with td:
            bad_out = GOOD_PREFLASH_INITRAMFS.replace('mtd8: 01400000 00020000 "ubi"', 'mtd8: 00800000 00020000 "data"')
            net = FakeNetworkBackend({"preflash_out": bad_out})
            inst = inst_mod.JRDU4311Installer(root, target_ip="192.168.33.1", io=FakeIO([]), serial_be=FakeSerialBackend([]), net_be=net, dl_be=FakeDownloadBackend(False), sleep_fn=self._noop_sleep)
            with self.assertRaises(inst_mod.InstallerError) as ctx:
                inst.stage7_preflash_validation()
            self.assertIn("Partition layout mismatch", str(ctx.exception))

    # Scenario 15: Wrong firmware profile/magic rejected in Stage 1
    def test_15_wrong_firmware_profile_rejected(self) -> None:
        td, root, _ = make_temp_installer(with_binaries=True)
        with td:
            # Replace kernel file + manifest hash with wrong header magic
            bad_bytes = b"KE32" + b"\x00" * 100
            fn = "openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-kernel.bin"
            (root / "firmware" / "downloads" / fn).write_bytes(bad_bytes)
            m = json.loads((root / "firmware" / "manifest.json").read_text(encoding="utf-8"))
            for e in m["files"]:
                if e["filename"] == fn:
                    e["size_bytes"] = len(bad_bytes)
                    e["sha256"] = hashlib.sha256(bad_bytes).hexdigest()
            (root / "firmware" / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
            inst = inst_mod.JRDU4311Installer(root, io=FakeIO([]), serial_be=FakeSerialBackend([]), dl_be=FakeDownloadBackend(False), net_be=FakeNetworkBackend(), sleep_fn=self._noop_sleep)
            with self.assertRaises(inst_mod.InstallerError) as ctx:
                inst.stage1_preflight()
            self.assertIn("Unexpected kernel header", str(ctx.exception))

    # Scenario 16: NAND writer failure stops immediately before bootcfg
    def test_16_nand_writer_failure_aborts_before_bootcfg(self) -> None:
        td, root, _ = make_temp_installer(with_binaries=True)
        with td:
            net = FakeNetworkBackend({"nand_fail_mtd7": True})
            io = FakeIO(["FLASH JRDU4311 BANK 2"])
            inst = inst_mod.JRDU4311Installer(root, target_ip="192.168.33.1", io=io, serial_be=FakeSerialBackend([]), net_be=net, dl_be=FakeDownloadBackend(False), sleep_fn=self._noop_sleep)
            inst._load_manifests()
            with self.assertRaises(inst_mod.InstallerError) as ctx:
                inst.stage8_flash_bank2()
            self.assertEqual(ctx.exception.stage, "flash")
            self.assertFalse(any("set_bank" in c for c in net.ssh_commands))

    # Scenario 17: UBI format/attach failure stops before kernel write & bootcfg
    def test_17_ubi_failure_aborts_before_kernel(self) -> None:
        td, root, _ = make_temp_installer(with_binaries=True)
        with td:
            net = FakeNetworkBackend({"ubi_fail": True})
            io = FakeIO(["FLASH JRDU4311 BANK 2"])
            inst = inst_mod.JRDU4311Installer(root, target_ip="192.168.33.1", io=io, serial_be=FakeSerialBackend([]), net_be=net, dl_be=FakeDownloadBackend(False), sleep_fn=self._noop_sleep)
            inst._load_manifests()
            with self.assertRaises(inst_mod.InstallerError) as ctx:
                inst.stage8_flash_bank2()
            self.assertIn("UBI", str(ctx.exception))
            self.assertFalse(any("/dev/mtd6" in c for c in net.ssh_commands))

    # Scenario 18: Interrupted installation during NAND flash blocks blind --resume
    def test_18_interrupted_nand_blocks_blind_resume(self) -> None:
        td, root, _ = make_temp_installer(with_binaries=True)
        with td:
            state_path = root / "logs" / "install_state.json"
            state_path.write_text(json.dumps({
                "completed_stages": ["preflight", "hardware_connection", "ram_boot", "network_ssh", "transfer", "preflash_validation"],
                "flash_started": True,
                "flash_completed": False,
                "failed_stage": "flash",
            }), encoding="utf-8")
            inst = inst_mod.JRDU4311Installer(root, mode="resume", io=FakeIO([]), serial_be=FakeSerialBackend([]), net_be=FakeNetworkBackend(), dl_be=FakeDownloadBackend(False), sleep_fn=self._noop_sleep)
            rc = inst.run()
            self.assertEqual(rc, 1)
            self.assertTrue(any("Cannot blindly resume NAND writes" in o for o in inst.io.outputs))

    # Scenario 19: Already-installed device warns & safely aborts if declined
    def test_19_already_installed_warns_and_stops(self) -> None:
        td, root, _ = make_temp_installer(with_binaries=True)
        with td:
            perm_out = GOOD_PREFLASH_INITRAMFS.replace(
                "rootfs on / type rootfs (rw)",
                "/dev/ubi0_0 on /overlay type ubifs (rw,noatime)"
            )
            net = FakeNetworkBackend({"preflash_out": perm_out})
            inst = inst_mod.JRDU4311Installer(root, target_ip="192.168.33.1", io=FakeIO(["n"]), serial_be=FakeSerialBackend([]), net_be=net, dl_be=FakeDownloadBackend(False), sleep_fn=self._noop_sleep)
            with self.assertRaises(inst_mod.InstallerError) as ctx:
                inst.stage7_preflash_validation()
            self.assertIn("already permanently installed", str(ctx.exception))

    # Scenario 20: Verify-only mode passes cleanly without writing anything
    def test_20_verify_only_pass(self) -> None:
        td, root, _ = make_temp_installer(with_binaries=True)
        with td:
            net = FakeNetworkBackend({"verify_out": GOOD_VERIFY_OUT})
            inst = inst_mod.JRDU4311Installer(root, mode="verify-only", target_ip="192.168.5.1", io=FakeIO([]), serial_be=FakeSerialBackend([]), net_be=net, dl_be=FakeDownloadBackend(False), sleep_fn=self._noop_sleep)
            rc = inst.run()
            self.assertEqual(rc, 0)
            self.assertEqual(net.scp_calls, [])
            self.assertFalse(any("nandwrite" in c or "ubiformat" in c or "set_bank" in c for c in net.ssh_commands))

    # Bonus full end-to-end 10-stage mocked happy-path run
    def test_21_full_10_stage_mock_happy_path_and_dry_run(self) -> None:
        td, root, hashes = make_temp_installer(with_binaries=True)
        with td:
            scen = {
                "uart_phase": "pre_boot",
                "boot_bytes": b"enable spi-nand\r\nRealtek RTL8197F-VG boot code v3.4.14b (996MHz)\r\nis_boot_stop = 0x00000000\r\n",
                "keep_buf_on_reset": True,
            }
            ser = FakeSerialBackend([("COM3", "Prolific USB-Serial")], scenario=scen)
            net = FakeNetworkBackend({
                "hashes": hashes,
                "preflash_out": GOOD_PREFLASH_INITRAMFS,
                "verify_out": GOOD_VERIFY_OUT,
            })

            # Override open on final permanent boot check by injecting perm_boot_bytes once flash finishes
            orig_open = ser.open
            def open_hook(port: str, baud: int, timeout: float = 0.5):
                if inst.state.get("flash_completed"):
                    scen["uart_phase"] = "perm_boot"
                    scen["perm_boot_bytes"] = GOOD_PERM_BOOT_BYTES
                return orig_open(port, baud, timeout)
            ser.open = open_hook  # type: ignore

            # Scripted user inputs:
            # 1) confirm COM3 ('y')
            # 2) wiring ready (ENTER)
            # 3) confirm FLASH phrase ('FLASH JRDU4311 BANK 2')
            # 4) confirm final power-cycle (ENTER)
            # 5) decline optional 192.168.5.1 switch ('n')
            io = FakeIO(["y", "", "FLASH JRDU4311 BANK 2", "", "n"])
            inst = inst_mod.JRDU4311Installer(
                root, mode="install", io=io, serial_be=ser, net_be=net,
                dl_be=FakeDownloadBackend(False), bootloader_wait_sec=2,
                ramboot_wait_sec=2, permboot_wait_sec=2, sleep_fn=self._noop_sleep
            )
            rc = inst.run()
            self.assertEqual(rc, 0)
            self.assertTrue(inst.state["flash_completed"])
            self.assertIn("verify", inst.state["completed_stages"])

            # Dry-run test
            inst_dry = inst_mod.JRDU4311Installer(root, mode="dry-run", io=FakeIO([]), serial_be=FakeSerialBackend([]), net_be=FakeNetworkBackend(), dl_be=FakeDownloadBackend(False), sleep_fn=self._noop_sleep)
            self.assertEqual(inst_dry.run(), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
