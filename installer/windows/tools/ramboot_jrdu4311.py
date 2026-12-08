#!/usr/bin/env python3
"""
Fast UART RAM-boot loader for Comtrend / Jio JRDU4311 (RTL8197F Stage-2 <RealTek>).

Workflow (verified on live hardware):
  1. Opens serial port at 38400 8N1 (using 9600->38400 transition to avoid USB-UART glitches).
  2. Catches Stage-2 bootloader (<RealTek>) by sending ESC when Stage-2 begins.
  3. Uploads a tiny MIPS UART receiver stub to 0xA0900100 via `EW` commands and verifies it.
  4. Jumps to the stub (`J A0900100`), temporarily switches host serial to 115200 8N1,
     and streams the initramfs image in 4 KiB checksummed chunks into RAM (0xA0A00000).
  5. Returns to 38400 8N1, verifies RAM header (`DW A0a00000 8`), and boots (`J 80a00010`).

Dependencies:
  pip install pyserial
"""
import argparse
import re
import struct
import sys
import time
from pathlib import Path

try:
    import serial
except ImportError:
    sys.stderr.write("Error: pyserial is required. Install it with: pip install pyserial\n")
    sys.exit(1)

DEFAULT_IMAGE = (
    Path(__file__).resolve().parents[2]
    / "firmware"
    / "downloads"
    / "openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-initramfs-kernel.bin"
)

# Exact MIPS UART loader stub verified on JRDU4311 Stage-2 bootloader
# DIV_LOW = 0x36 -> 100 MHz / (16 * 54) = 115740 baud (~0.47% vs 115200)
DIV_LOW = 0x36
EW_WORDS = [
    (0xA0900100, [0x3C08B814, 0x35087000, 0x910B0014, 0x316B0060]),
    (0xA0900110, [0x24190060, 0x1579FFFC, 0x00000000, 0x240B0083]),
    (0xA0900120, [0xA10B000C, 0x240B0000 | DIV_LOW, 0xA10B0000, 0xA1000004]),
    (0xA0900130, [0x240B0003, 0xA10B000C, 0x240B0007, 0xA10B0008]),
    (0xA0900140, [0x910B0014, 0x31790001, 0x1320FFFD, 0x00000000]),
    (0xA0900150, [0x910B0000, 0x24190053, 0x1579FFF9, 0x00000000]),
    (0xA0900160, [0x240B0052, 0xA10B0000, 0x3C04A090, 0x248900F0]),
    (0xA0900170, [0x240C0004, 0x910B0014, 0x31790001, 0x1320FFFD]),
    (0xA0900180, [0x00000000, 0x910B0000, 0xA12B0000, 0x25290001]),
    (0xA0900190, [0x258CFFFF, 0x1580FFF7, 0x00000000, 0x8C8A00F0]),
    (0xA09001A0, [0x3C09A0A0, 0x11400036, 0x00000000, 0x240E1000]),
    (0xA09001B0, [0x014EC82B, 0x13200002, 0x00000000, 0x01407021]),
    (0xA09001C0, [0x01207821, 0x01E04821, 0x01C06021, 0x00006821]),
    (0xA09001D0, [0x0000C021, 0x910B0014, 0x31790020, 0x1320FFFD]),
    (0xA09001E0, [0x00000000, 0x240B0047, 0xA10B0000, 0x910B0014]),
    (0xA09001F0, [0x31790001, 0x1320FFFD, 0x00000000, 0x3179000E]),
    (0xA0900200, [0x0319C025, 0x910B0000, 0xA12B0000, 0x01AB6821]),
    (0xA0900210, [0x25290001, 0x258CFFFF, 0x1580FFF4, 0x00000000]),
    (0xA0900220, [0x13000002, 0x00000000, 0x39AD5555, 0x240C0004]),
    (0xA0900230, [0x910B0014, 0x31790020, 0x1320FFFD, 0x00000000]),
    (0xA0900240, [0xA10D0000, 0x000D6A02, 0x258CFFFF, 0x1580FFF8]),
    (0xA0900250, [0x00000000, 0x910B0014, 0x31790001, 0x1320FFFD]),
    (0xA0900260, [0x00000000, 0x910B0000, 0x24190041, 0x1579FFD5]),
    (0xA0900270, [0x00000000, 0x014E5023, 0x1000FFCA, 0x00000000]),
    (0xA0900280, [0x910B0014, 0x316B0060, 0x24190060, 0x1579FFFC]),
    (0xA0900290, [0x00000000, 0x240B0087, 0xA10B000C, 0x240B00A2]),
    (0xA09002A0, [0xA10B0000, 0xA1000004, 0x240B0007, 0xA10B000C]),
    (0xA09002B0, [0x03E00008, 0x00000000]),
]

EW_LINES = [
    f"EW {addr + i * 4:08x} " + " ".join(f"{w:08x}" for w in words[i : i + 2])
    for addr, words in EW_WORDS
    for i in range(0, len(words), 2)
]


def open_port(port: str, baud: int, timeout: float = 0.5) -> serial.Serial:
    init_baud = 9600 if baud != 9600 else 19200
    s = serial.Serial(port, init_baud, timeout=timeout, write_timeout=5.0)
    time.sleep(0.05)
    s.baudrate = baud
    time.sleep(0.05)
    return s


def send_paced(s: serial.Serial, text: str, delay: float = 0.018) -> None:
    for b in (text + "\r").encode("ascii"):
        s.write(bytes([b]))
        time.sleep(delay)


def main() -> int:
    ap = argparse.ArgumentParser(description="RAM-boot JRDU4311 OpenWrt initramfs over UART")
    ap.add_argument("--port", required=True, help="Serial port (e.g. COM3 on Windows, /dev/ttyUSB0 on Linux)")
    ap.add_argument("--image", default=str(DEFAULT_IMAGE), help="Path to bank2-initramfs-kernel.bin")
    ap.add_argument("--wait-timeout", type=int, default=90, help="Seconds to wait for Stage-2 <RealTek> prompt")
    ap.add_argument("--log", default="", help="Optional path to save captured boot console output")
    args = ap.parse_args()

    img_path = Path(args.image)
    if not img_path.is_file():
        sys.stderr.write(f"Error: firmware image not found: {img_path}\n")
        return 1

    data = img_path.read_bytes()
    if data[:4] not in (b"cr6c", b"cs6c"):
        sys.stderr.write(f"Error: unexpected image header {data[:4]!r} in {img_path.name}\n")
        return 1

    print(f"Loaded {img_path.name} ({len(data)} bytes). Listening on {args.port} at 38400 8N1...")
    print("If not already at <RealTek>, power-cycle the JRDU4311 now.")

    s = open_port(args.port, 38400, timeout=0.05)
    s.reset_input_buffer()
    s.write(b"\r")
    time.sleep(0.25)
    pre = s.read(4096)
    caught = b"<RealTek>" in pre

    if not caught:
        buf = pre
        stage2 = False
        escaped = False
        t0 = time.time()
        while time.time() - t0 < args.wait_timeout:
            n = s.in_waiting
            if n:
                buf += s.read(n)
                if not stage2 and re.search(b"Watchdog|996MHz|RT8370|GPIOG|is_boot_stop|is_uboot", buf):
                    stage2 = True
                if stage2 and re.search(b"Escape|Ethernet init|<RealTek>", buf):
                    escaped = True
                if stage2 and b"<RealTek>" in buf:
                    caught = True
                    time.sleep(0.15)
                    buf += s.read(s.in_waiting)
                    break
            if stage2 and not escaped:
                s.write(b"\x1b")
                time.sleep(0.025)
            else:
                time.sleep(0.02)
        if not caught:
            s.close()
            raise RuntimeError(f"Timed out waiting for Stage-2 <RealTek> on {args.port}")

    print("Stage-2 <RealTek> prompt caught! Uploading fast UART stub...")
    s.write(b"\r")
    time.sleep(0.2)
    s.read(4096)

    for idx, line in enumerate(EW_LINES):
        ok = False
        last_resp = ""
        for _ in range(6):
            if s.in_waiting:
                _ = s.read(s.in_waiting)
            send_paced(s, line, 0.020)
            resp = b""
            for _w in range(30):
                time.sleep(0.05)
                if s.in_waiting:
                    resp += s.read(s.in_waiting)
                    if b"<RealTek>" in resp:
                        break
            last_resp = resp.decode("ascii", "replace")
            if "<RealTek>" in last_resp and not any(x in last_resp for x in ("Unknown", "Invalid", "?", "\ufffd")):
                ok = True
                break
            s.write(b"\r")
            time.sleep(0.3)
        if not ok:
            s.close()
            raise RuntimeError(f"EW failed on line {idx}: {line} -> {last_resp!r}")

    s.reset_input_buffer()
    send_paced(s, "DW A0900100 4", 0.012)
    time.sleep(0.25)
    v1 = s.read(4096).decode("ascii", "replace")
    if not re.search(r"3C08B814\s+35087000\s+910B0014\s+316B0060", v1):
        s.close()
        raise RuntimeError(f"Stub verification V1 mismatch: {v1!r}")

    s.reset_input_buffer()
    send_paced(s, "DW A09002a0 6", 0.012)
    time.sleep(0.25)
    v2 = s.read(4096).decode("ascii", "replace")
    if not re.search(r"A10B0000\s+A1000004\s+240B0007\s+A10B000C", v2) or not re.search(r"03E00008\s+00000000", v2):
        s.close()
        raise RuntimeError(f"Stub verification V2 mismatch: {v2!r}")

    print("Stub verified. Jumping to 0xA0900100 and switching to 115200 8N1...")
    send_paced(s, "J A0900100", 0.012)
    time.sleep(0.2)
    s.close()

    s2 = open_port(args.port, 115200, timeout=5.0)
    time.sleep(0.05)
    s2.reset_input_buffer()
    s2.write(b"S")
    if s2.read(1) != b"R":
        s2.close()
        raise RuntimeError("Sync failed at 115200 baud (expected 'R')")

    total = len(data)
    print(f"Synced at 115200 8N1! Streaming {total} bytes...")
    s2.write(struct.pack("<I", total))

    off = 0
    retries = 0
    chunk_idx = 0
    t_start = time.time()

    while off < total:
        chunk = data[off : off + 4096]
        expected_sum = sum(chunk) & 0xFFFFFFFF
        while True:
            bad = 0
            while True:
                g = s2.read(1)
                if not g:
                    s2.close()
                    raise RuntimeError(f"Timeout waiting for 'G' at offset {off}")
                if g == b"G":
                    break
                bad += 1
                if bad > 16:
                    s2.close()
                    raise RuntimeError(f"Unexpected byte {g!r} waiting for 'G' at offset {off}")
            for k in range(0, len(chunk), 256):
                s2.write(chunk[k : k + 256])
                s2.flush()
                time.sleep(0.002)
            sbuf = b""
            while len(sbuf) < 4:
                part = s2.read(4 - len(sbuf))
                if not part:
                    s2.close()
                    raise RuntimeError(f"Timeout reading checksum at offset {off}")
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
            print(f"Progress: {off}/{total} bytes ({pct:.1f}%, {time.time() - t_start:.1f}s, retries={retries})", flush=True)

    s2.close()

    s3 = open_port(args.port, 38400, timeout=0.5)
    time.sleep(0.3)
    _ = s3.read(4096)
    s3.reset_input_buffer()
    send_paced(s3, "DW A0a00000 8", 0.012)
    time.sleep(0.25)
    print("RAM header:", s3.read(4096).decode("ascii", "replace").strip())

    print("Booting OpenWrt initramfs (J 80a00010)... Waiting ~35s for console...")
    s3.reset_input_buffer()
    send_paced(s3, "J 80a00010", 0.012)

    boot_buf = b""
    t_boot = time.time()
    while time.time() - t_boot < 40:
        n = s3.in_waiting
        if n:
            boot_buf += s3.read(n)
        time.sleep(0.05)

    if args.log:
        Path(args.log).write_bytes(boot_buf)

    print("=== Boot Tail ===")
    print("\n".join(boot_buf.decode("ascii", "replace").splitlines()[-30:]))
    s3.close()
    print("Done! OpenWrt initramfs should now be reachable on Ethernet at 192.168.33.1.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
