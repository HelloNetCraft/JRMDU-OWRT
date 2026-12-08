# Recovery Guide

Because OpenWrt is installed strictly into **Bank 2** (`mtd6`, `mtd7`, `mtd8`), **Bank 1** (`mtd2` `"linux_stock"`, `mtd3` `"rootfs_stock"`) and both bootloaders (`mtd0` `"boot"`, `mtd4` `"boot2"`) remain untouched on flash.

## Recovery Method Status

| Method | Verification Status | When to Use |
| :--- | :--- | :--- |
| **UART RAM-Boot (`ramboot_jrdu4311.py`)** | **Tested & verified on hardware** | Broken Bank-2 network config, corrupt Bank-2 kernel/rootfs/UBI, or re-flashing Bank 2 |
| **Switch Back to Stock Bank 1 (`bootbank=0`)** | **Verified mechanism (`jrdu4311-bootcfg` writes `CFG` / `mtd10`; Bank 1 preserved untouched)** | Return the unit to original Jio/Comtrend Bank-1 firmware |
| **Bootloader Automatic 10-Fail Fallback** | **Bootloader behavior observed (`bootmaxcnt=10`, `bootcnt` increments each boot)** | Automatic safety net if Bank 2 fails to boot 10 times consecutively (not relied on as primary recovery) |
| **OpenWrt Failsafe (`[f]` + Enter on UART)** | **Boot prompt printed during boot (`Press the [f] key...`)** | Built into OpenWrt; interactive failsafe repair was not needed/tested separately during this install |

---

## Scenario A: Broken Network Config or Bad Bank-2 Flash (UART RAM-Boot)

1. Connect the 3.3V USB-to-TTL adapter to **`JC1`** ([UART Connection Guide](UART-CONNECTION.md)).
2. Run:
   ```powershell
   python tools/uart/ramboot_jrdu4311.py --port COM3
   ```
3. Power-cycle the JRDU4311. Wait for OpenWrt `initramfs` to boot in RAM (~35s after `J 80a00010`).
4. From the RAM-booted OpenWrt shell, choose one of:
   - **Re-format corrupted UBI overlay (`/dev/mtd8`):**
     Upload `squashfs-ubi.bin` to `/tmp/` and run:
     ```sh
     [ -e /dev/ubi0 ] && jrdu4311-nandwrite ubidetach 0 || true
     ubiformat /dev/mtd8 -y -f /tmp/openwrt-rtl819x-rtl8197f-comtrend_jrdu4311-bank2-squashfs-ubi.bin
     ```
   - **Reset config on existing UBI overlay (if only UCI network/firewall settings broke):**
     ```sh
     ubiattach -p /dev/mtd8
     mkdir -p /tmp/fix_ubi && mount -t ubifs /dev/ubi0_0 /tmp/fix_ubi
     # Inspect or remove broken /tmp/fix_ubi/upper/etc/config/* files, then:
     sync && umount /tmp/fix_ubi
     ```
   - **Re-flash Bank 2 completely:** Follow Steps 3–5 of [INSTALLATION.md](INSTALLATION.md).

---

## Scenario B: Switch Boot Selection Back to Preserved Stock Bank 1

> [!WARNING]
> Only switch back to Bank 1 if you remember how to access your stock firmware (stock Jio firmware typically isolates ports and requires **VLAN 960** + static `192.168.33.2` on your PC). Also note `mtd0`–`mtd3` were preserved untouched by the Bank-2 install, though live reverting all the way to stock was not executed after the final Bank-2 flash.

From a RAM-booted or permanent OpenWrt shell:

```sh
insmod mtd-rw i_want_a_brick=1
jrdu4311-bootcfg set_bank 0
jrdu4311-bootcfg set_cnt 0
jrdu4311-bootcfg get_all
reboot
```

Confirm `bootbank=0` and `bootcnt=0` before running `reboot`.
