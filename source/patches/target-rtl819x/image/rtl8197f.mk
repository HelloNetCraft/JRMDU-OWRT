#
# RTL8197F device profiles
#

# ELECTRA RX23302 — роутер Ростелекома на RTL8197FH-VG.
#
# Адреса подтверждены выводом собственного bootcode устройства:
#   "Jump to image start=0x80a00000"   → CVIMG_LOADER_START_ADDR
#   dual boot utility: linux_offset=0x30000 → CVIMG_KERNEL_BURN_ADDR
# IMAGE_SIZE = банк 8 МБ минус 0x30000 под bootcode+hwconfig.
define Device/comtrend_jrdu4311
  SOC := rtl8197f
  DEVICE_VENDOR := Comtrend
  DEVICE_MODEL := JRDU4311
  BLOCKSIZE := 128k
  KERNEL_SIZE := 6144k
  IMAGE_SIZE := 12288k
  CVIMG_KERNEL_BURN_ADDR := 0x00900000
  CVIMG_LOADER_START_ADDR := 0x80A00000
  CVIMG_CUSTOM_SIGNATURE := cr6c
  IMAGES := sysupgrade.bin kernel.bin rootfs.bin fwupg.bin
  IMAGE/sysupgrade.bin := jrdu4311-sysupgrade | append-metadata
  IMAGE/fwupg.bin := jrdu4311-fwupg
endef
TARGET_DEVICES += comtrend_jrdu4311

define Device/comtrend_jrdu4311-bank2
  SOC := rtl8197f
  DEVICE_VENDOR := Comtrend
  DEVICE_MODEL := JRDU4311
  DEVICE_VARIANT := Bank2
  DEVICE_PACKAGES := ubi-utils
  BLOCKSIZE := 128k
  MKUBIFS_OPTS := -m 2048 -e 126976 -c 140
  UBINIZE_OPTS := -m 2048 -p 128KiB
  KERNEL_SIZE := 6144k
  IMAGE_SIZE := 12288k
  CVIMG_KERNEL_BURN_ADDR := 0x00900000
  CVIMG_LOADER_START_ADDR := 0x80A00000
  CVIMG_CUSTOM_SIGNATURE := cr6c
  IMAGES := sysupgrade.bin kernel.bin rootfs.bin fwupg.bin ubi.bin
  IMAGE/sysupgrade.bin := jrdu4311-sysupgrade | append-metadata
  IMAGE/fwupg.bin := jrdu4311-fwupg
  IMAGE/ubi.bin := jrdu4311-ubi
endef
TARGET_DEVICES += comtrend_jrdu4311-bank2

define Device/electra_rx23302
  SOC := rtl8197f
  DEVICE_VENDOR := ELECTRA
  DEVICE_MODEL := RX23302
  IMAGE_SIZE := 7936k
  CVIMG_KERNEL_BURN_ADDR := 0x30000
  CVIMG_LOADER_START_ADDR := 0x80A00000
  CVIMG_CUSTOM_SIGNATURE := KE32
endef
TARGET_DEVICES += electra_rx23302
