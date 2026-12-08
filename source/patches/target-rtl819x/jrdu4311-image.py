#!/usr/bin/env python3
"""
Build JRDU4311 SPI NAND compatible OpenWrt images:
  - fwupg.bin:      [cr6c kernel] + [r6cr rootfs (with 16-bit trailer)] for stock /bin/fwupg
  - sysupgrade.bin: [cr6c kernel padded to 0x600000] + [checksummed rootfs]

Verified against live stock JRDU4311_R1.0.25 mtd2_linux.bin and mtd3_rootfs.bin:
  * Kernel header: sig=b'cr6c', start=0x80a00000, burn=0x00900000, len=len(payload)
  * Rootfs trailer: padded to 4096 bytes, stamp at offset 8 = padded_len - 640,
    2-byte BE checksum appended so 16-bit BE word sum of rootfs[:padded_len+2] == 0.
"""
import argparse
import struct
from pathlib import Path

KERNEL_PART_SIZE = 0x00600000  # 6 MiB (mtd2 "linux")
ROOTFS_PART_SIZE = 0x00600000  # 6 MiB OpenWrt rootfs slice inside 26 MiB mtd3


def csum16_be(data: bytes) -> int:
    total = 0
    for i in range(0, len(data) - 1, 2):
        total = (total + ((data[i] << 8) | data[i + 1])) & 0xFFFF
    if len(data) % 2:
        total = (total + (data[-1] << 8)) & 0xFFFF
    return total


def make_cvimg_header(sig: bytes, start_addr: int, burn_addr: int, payload: bytes) -> bytes:
    return struct.pack(">4sIII", sig, start_addr, burn_addr, len(payload))


def pad_and_checksum_kernel(raw_kernel: bytes) -> bytes:
    """Ensure kernel payload (after 16-byte cvimg header if already added, or raw) has 16-bit sum == 0."""
    if raw_kernel[:4] in (b"cr6c", b"cs6c"):
        # Re-use payload from existing cvimg-wrapped kernel, ensuring JRDU4311 sig/burnAddr
        payload = bytearray(raw_kernel[16:])
    else:
        payload = bytearray(raw_kernel)
    if len(payload) % 2:
        payload.append(0)
    chk = (-csum16_be(bytes(payload))) & 0xFFFF
    payload.extend(struct.pack(">H", chk))
    hdr = make_cvimg_header(b"cr6c", 0x80A00000, 0x00900000, bytes(payload))
    out = hdr + bytes(payload)
    assert csum16_be(out[16:]) == 0
    return out


def pad_and_checksum_rootfs(raw_sqfs: bytes) -> bytes:
    if raw_sqfs[:4] not in (b"hsqs", b"sqsh"):
        raise ValueError(f"Expected SquashFS superblock, got {raw_sqfs[:4]!r}")
    bytes_used = struct.unpack("<Q", raw_sqfs[40:48])[0]
    padded_len = ((bytes_used + 4095) // 4096) * 4096
    # Stock JRDU4311 mtd3_rootfs.bin appends 2 zero bytes after 4 KiB padding
    # (body_len = padded_len + 2), sets BE u32 @ offset 8 = body_len - 640,
    # and appends the 2-byte BE 16-bit zero-sum trailer at body_len..body_len+2.
    body = bytearray(raw_sqfs[:bytes_used] + b"\x00" * (padded_len + 2 - bytes_used))
    struct.pack_into(">I", body, 8, len(body) - 640)
    chk = (-csum16_be(bytes(body))) & 0xFFFF
    out = bytes(body) + struct.pack(">H", chk)
    assert csum16_be(out) == 0
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kernel", required=True)
    ap.add_argument("--rootfs", required=True)
    ap.add_argument("--fwupg", required=True)
    ap.add_argument("--sysupgrade", required=True)
    args = ap.parse_args()

    k_img = pad_and_checksum_kernel(Path(args.kernel).read_bytes())
    r_img = pad_and_checksum_rootfs(Path(args.rootfs).read_bytes())

    if len(k_img) > KERNEL_PART_SIZE:
        raise RuntimeError(f"Kernel image ({len(k_img)}) exceeds {KERNEL_PART_SIZE}")
    if len(r_img) > ROOTFS_PART_SIZE:
        raise RuntimeError(f"Rootfs image ({len(r_img)}) exceeds {ROOTFS_PART_SIZE}")

    r_hdr = make_cvimg_header(b"r6cr", 0x00000000, 0x00F00000, r_img)
    Path(args.fwupg).write_bytes(k_img + r_hdr + r_img)

    sysup = k_img + b"\xff" * (KERNEL_PART_SIZE - len(k_img)) + r_img
    Path(args.sysupgrade).write_bytes(sysup)
    print(f"Built fwupg={len(k_img + r_hdr + r_img)} bytes, sysupgrade={len(sysup)} bytes")


if __name__ == "__main__":
    main()
