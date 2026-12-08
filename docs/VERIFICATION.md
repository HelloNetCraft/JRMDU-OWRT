# Installation Verification Guide

Run these commands after your final cold reboot (`ssh root@192.168.5.1` or `root@192.168.33.1`, or via `38400 8N1` UART) and compare against the actual hardware outputs captured on the verified JRDU4311 unit.

## 1. OpenWrt Release, Kernel Version, and Hardware Model

```sh
cat /etc/openwrt_release
uname -a
cat /tmp/sysinfo/model
```

**Verified reference output:**
- Kernel: `Linux version 6.18.41` (`mips`, `OpenWrt GCC 14.4.0 r0-82e2e4f`)
- Machine / Model: `Comtrend JRDU4311 (Jio RMDU Bank 2 UBIFS)` (`comtrend,jrdu4311-bank2`)

## 2. SPI NAND Detection & Partition Layout

```sh
dmesg | grep -E "spi-nand|Winbond|SPI NAND"
cat /proc/mtd
```

**Verified reference output:**
```text
spi-nand spi0.0: Winbond SPI NAND was found.
spi-nand spi0.0: 128 MiB, block size: 128 KiB, page size: 2048, OOB size: 64
```
`cat /proc/mtd` lists 13 partitions (`mtd0` `"boot"` through `mtd12` `"MP_DATA"`), with Bank 2 OpenWrt on `mtd6` (`"kernel"`), `mtd7` (`"rootfs"`), and `mtd8` (`"ubi"`).

## 3. Switch Chip (`RTL8370B`) & Active Links

```sh
dmesg | grep -i rtl8367b
swconfig dev switch0 show | grep -E "enable_vlan|VLAN|ports:|link:"
```

**Verified reference output:**
- Kernel probe: `rtl8367b switch: RTL8370B chip found (num:6368 ver:0010)` (or `RTL8370B/8367C chip found`)
- Active plug-and-play switch state:
  ```text
  enable_vlan: 1
  enable_vlan4k: 1
  VLAN 960: Ports: '012345679', members=02ff, untag=02ff, fid=0
  port:6 link:up speed:1000baseT full-duplex txflow rxflow auto
  port:9 link:up speed:1000baseT full-duplex txflow rxflow
  ```

## 4. Persistent UBIFS `/overlay` & Zero ECC Errors

```sh
mount | grep -E "ubi|overlay|squashfs"
df -h / /overlay
dmesg | grep -E "ECC|-77|ubi0: error" || echo "ZERO_ECC_ERRORS"
```

**Verified reference output:**
- `UBIFS (ubi0:0): mounted UBI device 0, volume 0, name "rootfs_data"`
- `/dev/ubi0_0` mounted on `/overlay`, `overlayfs:/overlay` on `/`
- `ZERO_ECC_ERRORS`

Quick persistence check across reboot:
```sh
echo ok > /etc/persist_test && sync && reboot
# After reboot:
cat /etc/persist_test && rm -f /etc/persist_test && sync
```

## 5. Active Boot Bank (`bootbank=1`, `bootcnt=0`)

```sh
jrdu4311-bootcfg get_all
```

**Verified reference output:**
```text
mtd=/dev/mtd10
bootbank=1
bootmaxcnt=10
bootcnt=0
bootmode=0
bootver=SDK3414B-v1.1
is_fw_dual_image=0x1
```

## 6. Network, DHCP Lease, LuCI, and SSH

From a client computer connected over standard DHCP to any **Yellow port (`1–7`)**:

```powershell
ping -n 4 192.168.5.1
ping -n 4 -l 1400 192.168.5.1
curl.exe -s -o NUL -w "HTTP=%{http_code}`n" http://192.168.5.1/
```

Expected results (observed on verified hardware):
- Client acquires `192.168.5.x` lease (listed in `/tmp/dhcp.leases` on the RMDU).
- `0% packet loss` on both 32-byte and 1400-byte ICMP pings (`0–1 ms` RTT).
- `http://192.168.5.1/` returns `HTTP=200` and `/cgi-bin/luci/` loads `<title>OpenWrt | Overview</title>`.
- `ssh root@192.168.5.1` logs in cleanly; `brctl show` shows `br-lan` -> `eth0` with zero RX/TX errors in `ifconfig br-lan`.
