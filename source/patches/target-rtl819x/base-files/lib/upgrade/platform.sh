# SPDX-License-Identifier: GPL-2.0-only
#
# sysupgrade для ELECTRA RX23302 (Ротек RX-23302).
#
# Образ sysupgrade.bin = full.bin + метаданные fwtool:
#   0x000000  ядро с заголовком KE32 (cvimg), добито 0xFF до 0x2d0000
#   0x2d0000  rootfs (squashfs + 2 байта суммы загрузчика)
# Во флеше это разделы kernel (0x30000) и rootfs (0x300000); настройки
# живут отдельно, в rootfs_data (0x600000), а не за rootfs.
#
# Порядок записи выбран так, чтобы прерванное обновление (выключили свет)
# не превращало роутер в кирпич:
#   1. стереть kernel - с этой секунды набор 1 для загрузчика негоден;
#   2. записать rootfs;
#   3. записать kernel - последним.
# Если запись оборвётся на шагах 1-3, загрузчик не найдёт годного ядра,
# скопирует заводскую прошивку из второго банка (0x830000) и загрузит её.
# Старое ядро с новым rootfs (или наоборот) не загрузится никогда.
#
# sysupgrade for the RX23302. The image is full.bin plus fwtool metadata.
# Order: erase kernel, write rootfs, write kernel last - an interrupted
# upgrade leaves no valid kernel, and the bootloader restores the stock
# firmware from bank 2 instead of booting a mismatched kernel/rootfs pair.

REQUIRE_IMAGE_METADATA=1

platform_image_size() {
	fwtool -q -T -i /dev/null "$1" | wc -c
}

platform_check_image() {
	local img="$1"
	local size magic burn sq expected_magic expected_burn ksize rsize

	[ "$#" -gt 1 ] && return 1

	case "$(board_name)" in
	comtrend,jrdu4311|comtrend,jrdu4311-bank2)
		expected_magic="63723663"
		expected_burn="00900000"
		ksize=$((0x600000))
		rsize=$((0x600000))
		;;
	electra,rx23302)
		expected_magic="4b453332"
		expected_burn="00030000"
		ksize=$((0x2d0000))
		rsize=$((0x300000))
		;;
	*)
		v "Unsupported board $(board_name)."
		return 1
		;;
	esac

	magic=$(get_magic_long "$img")
	[ "$magic" = "$expected_magic" ] || {
		v "Invalid kernel header magic $magic (expected $expected_magic)."
		return 1
	}

	burn=$(dd if="$img" bs=1 skip=8 count=4 2>/dev/null | hexdump -v -n 4 -e '1/1 "%02x"')
	[ "$burn" = "$expected_burn" ] || {
		v "Kernel burn address $burn is not $expected_burn - wrong image."
		return 1
	}

	sq=$(dd if="$img" bs=4096 skip=$((ksize / 4096)) count=1 2>/dev/null | \
		hexdump -v -n 4 -e '1/1 "%02x"')
	case "$sq" in
	68737173|73717368) ;;
	*)
		v "No squashfs at offset $ksize (got $sq) - this is not a full image."
		return 1
		;;
	esac

	size=$(platform_image_size "$img")
	[ "$size" -gt "$ksize" ] && \
	[ "$size" -le $((ksize + rsize)) ] || {
		v "Image size $size is out of range."
		return 1
	}

	return 0
}

platform_do_upgrade() {
	local img="$1"
	local ksize kblocks

	case "$(board_name)" in
	comtrend,jrdu4311|comtrend,jrdu4311-bank2)
		ksize=$((0x600000))
		;;
	*)
		ksize=$((0x2d0000))
		;;
	esac
	kblocks=$((ksize / 4096))

	# Хвост метаданных во флеш не нужен.
	fwtool -q -t -i /dev/null "$img"

	sync
	echo 3 > /proc/sys/vm/drop_caches

	v "Invalidating kernel..."
	mtd erase kernel || exit 1

	if grep -q '"ubi"' /proc/mtd; then
		local ubidev
		ubidev=$(awk -F: '/"ubi"/ {print $1}' /proc/mtd)
		if [ -n "$ubidev" ]; then
			[ -e /dev/ubi0 ] && ubidetach -p "/dev/$ubidev" 2>/dev/null || true
			v "Resetting UBI overlay partition..."
			mtd erase ubi || exit 1
			ubiformat "/dev/$ubidev" -y || exit 1
			ubiattach -p "/dev/$ubidev" || exit 1
			ubimkvol /dev/ubi0 -N rootfs_data -m || exit 1
		fi
	elif grep -q '"rootfs_data"' /proc/mtd; then
		v "Erasing rootfs_data..."
		mtd erase rootfs_data || exit 1
	fi

	v "Writing rootfs..."
	dd if="$img" bs=4096 skip=$kblocks 2>/dev/null | mtd write - rootfs || exit 1

	v "Writing kernel..."
	dd if="$img" bs=4096 count=$kblocks 2>/dev/null | mtd write - kernel || exit 1
}

# Сохранённые настройки кладём в чистый rootfs_data файлом sysupgrade.tgz;
# mount_root перенесёт его в overlay, а preinit распакует при загрузке.
platform_copy_config() {
	if grep -q '"ubi"' /proc/mtd; then
		v "Saving config to UBIFS rootfs_data..."
		mkdir -p /tmp/ubifs_cfg
		if mount -t ubifs /dev/ubi0_0 /tmp/ubifs_cfg; then
			cp -af "$UPGRADE_BACKUP" /tmp/ubifs_cfg/sysupgrade.tgz
			sync
			umount /tmp/ubifs_cfg
		fi
		rmdir /tmp/ubifs_cfg 2>/dev/null || true
	else
		v "Saving config to rootfs_data..."
		mtd jffs2write "$UPGRADE_BACKUP" rootfs_data
	fi
}
