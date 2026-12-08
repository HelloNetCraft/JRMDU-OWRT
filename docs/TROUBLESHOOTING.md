# Troubleshooting

## 1. No Serial Output or Garbled Characters on Windows (`COMx`)

- **Check TX/RX Cross-Wiring:** `JC1 TX` (top-right pin with white corner mark) goes to adapter `RXD`; `JC1 RX` (top-left) goes to adapter `TXD`; `JC1 GND` (bottom-right next to square pad) goes to adapter `GND`.
- **Check Logic Level & Baud Rate:** Must be **3.3V TTL** at **`38400 8N1`**, flow control **None** (NOT 115200 for normal console output).
- **Windows USB-UART Driver Lockup:** Some Prolific PL2303/CH340 drivers on Windows fail to latch `38400` unless toggled from `9600` first. `tools/uart/ramboot_jrdu4311.py` does this automatically (`open_port()`). Close PuTTY/Tabby before running the Python script.

## 2. `ramboot_jrdu4311.py` Misses Stage-2 `<RealTek>` Prompt

- Power-cycle the JRDU4311 **after** `ramboot_jrdu4311.py` prints `Listening on COMx at 38400 8N1...`.
- Verify the Reverse-PoE injector is connected to a **Yellow port (`1–7`)** and powering the board.

## 3. `ubiattach -p /dev/mtd8` Fails With `Invalid argument` (`bad image sequence number`)

- **Cause:** Flashing the ~1.97 MiB `squashfs-ubi.bin` using `jrdu4311-nandwrite` only overwrites the first ~15 eraseblocks of the 20 MiB `/dev/mtd8` partition, leaving old UBI headers in later PEBs.
- **Fix:** Always flash `/dev/mtd8` with **`ubiformat`**:
  ```sh
  [ -e /dev/ubi0 ] && jrdu4311-nandwrite ubidetach 0 || true
  ubiformat /dev/mtd8 -y -f /tmp/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-ubi.bin
  ubiattach -p /dev/mtd8
  ```

## 4. `scp` Fails or Stalls Uploading Firmware Images

- Modern OpenSSH `scp` defaults to SFTP, which is omitted from minimal OpenWrt builds. Always pass **`-O`** (legacy SCP protocol).
- Add **`-l 4000`** (rate limit 4000 kbps) so large transfers do not overrun the NIC RX ring during `initramfs` flash staging:
  ```powershell
  scp -O -l 4000 firmware/downloads/*.bin root@192.168.33.1:/tmp/
  ```

## 5. Ethernet Link Up (`1000baseT`), But `ping` Fails After Configuring Switch Mode

- **Cause:** Setting `network.@switch[0].enable_vlan='0'` disables `Port 6 <-> Port 9` RGMII CPU forwarding on the `RTL8370B`.
- **Fix (over `38400` UART console):** Keep VLAN 4K enabled in untagged mode on all ports:
  ```sh
  uci set network.@device[0].ports='eth0'
  uci set network.@switch[0].enable_vlan='1'
  uci set network.@switch[0].enable_vlan4k='1'
  uci set network.@switch_vlan[0].vlan='960'
  uci set network.@switch_vlan[0].ports='0 1 2 3 4 5 6 7 9'
  uci commit network
  /etc/init.d/network reload
  ```

## 6. Router Switches Back to Stock Firmware After Several Reboots

- **Cause:** `bootcnt` reached `bootmaxcnt` (`10`) in `/dev/mtd10` (`CFG`) without being reset to `0`.
- **Check:** Run `jrdu4311-bootcfg get_all` and confirm `/etc/init.d/jrdu4311-bootcfg` is enabled (`/etc/rc.d/S99jrdu4311-bootcfg`) and `/overlay` is mounted as `ubifs`.

## 7. SSH Warning: `REMOTE HOST IDENTIFICATION HAS CHANGED`

- If your laptop previously connected to `192.168.33.1` or `192.168.5.1` on stock firmware, `ramboot`, or another router, Dropbear's host key changed. Remove the stale entry:
  ```powershell
  ssh-keygen -R 192.168.33.1
  ssh-keygen -R 192.168.5.1
  ```
