# Complete JRDU4311 OpenWrt Installation Guide

This guide walks through the exact, verified **Bank-2 dual-boot installation** used to install OpenWrt `6.18.41` + LuCI on the Comtrend / Jio JRDU4311 while preserving stock firmware untouched in Bank 1.

> [!CAUTION]
> **Read Before Flashing:**
> - **Do not lose power** while writing `/dev/mtd6`, `/dev/mtd7`, `/dev/mtd8`, or `/dev/mtd10`.
> - Use a **3.3V USB-to-TTL adapter** with **TX, RX, and GND only** (never connect VCC).
> - Connect Ethernet to **Yellow Ports 1–7** (never plug 24V passive PoE gear into **Port 8 Blue**).

---

## Step 1 — Prerequisites & Host Setup

1. Clone or download this repository and install `pyserial`:
   ```powershell
   pip install pyserial
   ```
2. Verify the SHA-256 checksums of the 4 binaries in `firmware/downloads/` ([firmware/README.md](../firmware/README.md)).
3. Connect your **3.3V USB-to-TTL adapter** to **`JC1`** ([UART Connection Guide](UART-CONNECTION.md)) and note the Windows COM port in **Device Manager** (for example `COM3`) or Linux `/dev/ttyUSB0`.
4. Connect a patch cable from your computer's Ethernet port to an unused **Yellow port (`1–7`)** on the JRDU4311 (or to the **LAN / Data** port of your Reverse-PoE injector).
5. On your computer's Ethernet adapter, set a **temporary static IPv4 address**:
   - **IP Address:** `192.168.33.2`
   - **Subnet Mask:** `255.255.255.0`
   - *(No VLAN tag is required on your PC once OpenWrt initramfs boots.)*

---

## Step 2 — RAM-Boot OpenWrt `initramfs` Over UART

Close any open serial terminal holding the COM port, then run (replace `COM3` with your port):

```powershell
python tools/uart/ramboot_jrdu4311.py --port COM3
```

When prompted, **power-cycle** the JRDU4311 via its Reverse-PoE injector. The script will:
1. Catch `<RealTek>` at `38400 8N1`.
2. Load the fast MIPS UART stub into RAM (`0xA0900100`).
3. Upload `openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-initramfs-kernel.bin` (`4,918,466` bytes) at `115200 8N1` (~7–8 minutes).
4. Return to `38400 8N1` and boot OpenWrt in RAM (`J 80a00010`).

Wait ~35 seconds after `Booting OpenWrt initramfs`, then confirm connectivity:

```powershell
ping 192.168.33.1
```

---

## Step 3 — Upload the Bank-2 Flash Images

From your PC, upload the **3 flash binaries** to `/tmp/` on the RAM-booted OpenWrt device using legacy SCP (`-O`) with rate limiting (`-l 4000` kbps, verified reliable on `rtl819x-eth`):

```powershell
scp -O -l 4000 `
  firmware/downloads/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-rootfs.bin `
  firmware/downloads/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-ubi.bin `
  firmware/downloads/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-kernel.bin `
  root@192.168.33.1:/tmp/
```

Verify their checksums inside the router (`/tmp/`):

```sh
ssh root@192.168.33.1 "sha256sum /tmp/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-*.bin"
```

Compare the hashes against [firmware/SHA256SUMS](../firmware/SHA256SUMS) before continuing.

---

## Step 4 — Permanently Flash Bank 2 (`mtd7`, `mtd8`, `mtd6`)

> [!WARNING]
> **Do not touch `/dev/mtd0` through `/dev/mtd5`.** Only write `/dev/mtd7`, `/dev/mtd8`, and `/dev/mtd6`, and **do not unplug power** during these commands.

Connect over SSH (`ssh root@192.168.33.1`) or the UART console (`38400 8N1`) and run:

### 4.1 Flash Root Filesystem (`/dev/mtd7`)

```sh
jrdu4311-nandwrite write /dev/mtd7 0x0 /tmp/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-rootfs.bin
```

Confirm output ends with `WRITE+VERIFY OK: /dev/mtd7 ...`.

### 4.2 Format & Flash UBI Overlay (`/dev/mtd8`)

First detach `/dev/ubi0` if already attached, then run `ubiformat` across the whole `/dev/mtd8` partition (skipping any factory bad blocks automatically) and test `ubiattach`:

```sh
[ -e /dev/ubi0 ] && jrdu4311-nandwrite ubidetach 0 || true
ubiformat /dev/mtd8 -y -f /tmp/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-ubi.bin
ubiattach -p /dev/mtd8
ubinfo -a
```

Confirm `ubi0` attaches cleanly and `rootfs_data` auto-resizes without ECC errors.

### 4.3 Flash Kernel (`/dev/mtd6`)

```sh
jrdu4311-nandwrite write /dev/mtd6 0x0 /tmp/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-kernel.bin
```

Confirm output ends with `WRITE+VERIFY OK: /dev/mtd6 ...`.

---

## Step 5 — Enable Permanent Bank-2 Boot (`CFG` / `/dev/mtd10`) & Reboot

Temporarily unlock read-only `CFG` (`/dev/mtd10`), set `bootbank=1` (Bank 2) and `bootcnt=0`, verify, and reboot:

```sh
insmod mtd-rw i_want_a_brick=1
jrdu4311-bootcfg set_bank 1
jrdu4311-bootcfg set_cnt 0
jrdu4311-bootcfg get_all
reboot
```

`jrdu4311-bootcfg get_all` must show `bootbank=1` and `bootcnt=0`. Wait ~50–60 seconds for the device to cold-boot from Bank 2 NAND.

---

## Step 6 — Configure Plug-and-Play Switch Mode (`192.168.5.1` + DHCP, Optional)

Out of the box, the fresh Bank-2 image boots at **`192.168.33.1`** (`eth0.960` in `br-lan`) without a DHCPv4 server active on some setups, requiring your PC to keep `192.168.33.2`.

To make the JRDU4311 work as a **plug-and-play `192.168.5.1` managed switch with DHCP** (all 8 RJ45 ports untagged, no PC VLAN or static IP needed), run the following verified configuration over SSH or UART:

```sh
uci set network.lan.ipaddr='192.168.5.1/24'
uci set network.@device[0].ports='eth0'
uci set network.@switch[0].enable_vlan='1'
uci set network.@switch[0].enable_vlan4k='1'
uci set network.@switch_vlan[0].vlan='960'
uci set network.@switch_vlan[0].ports='0 1 2 3 4 5 6 7 9'

uci -q delete dhcp.lan.ignore
uci set dhcp.lan.dhcpv4='server'
uci set dhcp.lan.start='100'
uci set dhcp.lan.limit='150'
uci set dhcp.lan.leasetime='12h'
uci set dhcp.lan.force='1'

uci commit network
uci commit dhcp
sync
reboot
```

> [!IMPORTANT]
> **Keep `enable_vlan='1'` with `ports='0 1 2 3 4 5 6 7 9'` (all ports untagged):** Do **not** set `enable_vlan='0'` on `switch0`; hardware testing showed disabling `enable_vlan` stops `Port 6 <-> Port 9` forwarding on `RTL8370B`. Bridging raw `eth0` with `VLAN 960` untagged across ports `0 1 2 3 4 5 6 7 9` removes all 802.1Q VLAN tags on the wire while keeping gigabit switching active on every port.

> [!WARNING]
> **Connecting to an Existing Home Router:** If you later connect this unit's Yellow ports to your main home router's LAN, **disable the JRDU4311 DHCP server first** (`uci set dhcp.lan.ignore='1' && uci commit dhcp && /etc/init.d/dnsmasq restart`) so two DHCP servers do not conflict on the same LAN.

After reboot:
1. Restore your PC's Ethernet adapter to **Obtain an IP address automatically (DHCP)** (`tools/windows/set-windows-vlan.ps1 -Mode DhcpDefault` on Windows).
2. Your PC receives a `192.168.5.x` lease automatically.
3. Open **LuCI** in your browser at **`http://192.168.5.1/`** (set a root password under **System -> Administration** or run `passwd` over SSH).

Continue to [Verification Guide](VERIFICATION.md) to run post-install health checks.
