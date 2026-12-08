/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * jrdu4311_bootcfg.c — Inspect & safely update Realtek "hwbt" bootinfo in CFG
 * partition on Comtrend JRDU4311 (SPI-NAND W25N01GV).
 *
 * Layout verified from stock /hardware/bins/boot-cfg disassembly:
 *   0x00..0x03: "hwbt"
 *   0x04..0x07: uint32_t magic/ver (4)
 *   0x08:       uint8_t  bootbank   (0 = Bank 1, 1 = Bank 2)
 *   0x09:       uint8_t  bootmaxcnt (default 10)
 *   0x0a:       uint8_t  bootcnt
 *   0x0b:       uint8_t  bootmode
 *   0x0c..0x2b: char     bootver[32]
 */

#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <mtd/mtd-user.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#define HWBT_MAGIC "hwbt"
#define OFF_BOOTBANK 8
#define OFF_BOOTMAXCNT 9
#define OFF_BOOTCNT 10
#define OFF_BOOTMODE 11
#define OFF_BOOTVER 12

static int find_cfg_mtd(char *devbuf, size_t len)
{
	FILE *f = fopen("/proc/mtd", "r");
	if (!f) {
		perror("fopen /proc/mtd");
		return -1;
	}
	char line[256];
	int found = -1;
	while (fgets(line, sizeof(line), f)) {
		int idx = -1;
		unsigned int sz = 0, eb = 0;
		char name[128] = {0};
		if (sscanf(line, "mtd%d: %x %x \"%127[^\"]\"", &idx, &sz, &eb, name) == 4) {
			if (strcmp(name, "CFG") == 0) {
				snprintf(devbuf, len, "/dev/mtd%d", idx);
				found = 0;
				break;
			}
		}
	}
	fclose(f);
	return found;
}

static int is_all_ff(const uint8_t *buf, size_t len)
{
	for (size_t i = 0; i < len; i++) {
		if (buf[i] != 0xff)
			return 0;
	}
	return 1;
}

static ssize_t read_full(int fd, void *buf, size_t len)
{
	uint8_t *p = (uint8_t *)buf;
	size_t done = 0;
	while (done < len) {
		ssize_t r = read(fd, p + done, len - done);
		if (r < 0 && errno == EINTR)
			continue;
		if (r <= 0)
			return r < 0 ? -1 : (ssize_t)done;
		done += (size_t)r;
	}
	return (ssize_t)done;
}

static int write_full(int fd, const void *buf, size_t len)
{
	const uint8_t *p = (const uint8_t *)buf;
	size_t done = 0;
	while (done < len) {
		ssize_t w = write(fd, p + done, len - done);
		if (w < 0 && errno == EINTR)
			continue;
		if (w <= 0)
			return -1;
		done += (size_t)w;
	}
	return 0;
}

int main(int argc, char **argv)
{
	if (argc < 2) {
		fprintf(stderr, "Usage: %s [get_all|get_bank|get_cnt|set_cnt <n>|set_bank <0|1>]\n", argv[0]);
		return 2;
	}
	char dev[64];
	if (find_cfg_mtd(dev, sizeof(dev)) < 0) {
		fprintf(stderr, "CFG MTD partition not found in /proc/mtd\n");
		return 1;
	}

	const char *cmd = argv[1];
	int do_write = (strcmp(cmd, "set_cnt") == 0 || strcmp(cmd, "set_bank") == 0);
	if (do_write && argc < 3) {
		fprintf(stderr, "Missing value for %s\n", cmd);
		return 2;
	}

	int fd = open(dev, do_write ? (O_RDWR | O_SYNC) : O_RDONLY);
	if (fd < 0) {
		perror(dev);
		return 1;
	}

	struct mtd_info_user info;
	if (ioctl(fd, MEMGETINFO, &info) < 0) {
		perror("MEMGETINFO");
		close(fd);
		return 1;
	}
	if (info.erasesize < 0x20000 || info.writesize == 0) {
		fprintf(stderr, "Unexpected CFG geometry eb=0x%x page=0x%x\n",
			info.erasesize, info.writesize);
		close(fd);
		return 1;
	}

	uint8_t *eb = malloc(info.erasesize);
	uint8_t *rb = malloc(info.erasesize);
	if (!eb || !rb) {
		free(eb);
		free(rb);
		close(fd);
		return 1;
	}

	if (lseek(fd, 0, SEEK_SET) < 0 || read_full(fd, eb, info.erasesize) != (ssize_t)info.erasesize) {
		perror("read CFG");
		free(eb);
		free(rb);
		close(fd);
		return 1;
	}

	if (memcmp(eb, HWBT_MAGIC, 4) != 0) {
		fprintf(stderr, "Invalid hwbt tag in %s (%02x %02x %02x %02x)\n",
			dev, eb[0], eb[1], eb[2], eb[3]);
		free(eb);
		free(rb);
		close(fd);
		return 1;
	}

	if (strcmp(cmd, "get_bank") == 0) {
		printf("%u\n", eb[OFF_BOOTBANK]);
	} else if (strcmp(cmd, "get_cnt") == 0) {
		printf("%u\n", eb[OFF_BOOTCNT]);
	} else if (strcmp(cmd, "get_all") == 0) {
		uint32_t dual = 0, t1 = 0, t2 = 0, f2 = 0;
		memcpy(&f2, eb + 64, 4);
		memcpy(&t1, eb + 68, 4);
		memcpy(&t2, eb + 72, 4);
		memcpy(&dual, eb + 76, 4);
		printf("mtd=%s\nbootbank=%u\nbootmaxcnt=%u\nbootcnt=%u\nbootmode=%u\nbootver=%.31s\nis_uboot_upgrade_f2=0x%x\nis_fw_upgrade_t1=0x%x\nis_fw_upgrade_t2=0x%x\nis_fw_dual_image=0x%x\n",
		       dev, eb[OFF_BOOTBANK], eb[OFF_BOOTMAXCNT], eb[OFF_BOOTCNT], eb[OFF_BOOTMODE],
		       (char *)(eb + OFF_BOOTVER), f2, t1, t2, dual);
	} else if (do_write) {
		uint8_t val = (uint8_t)strtoul(argv[2], NULL, 0);
		size_t off = (strcmp(cmd, "set_cnt") == 0) ? OFF_BOOTCNT : OFF_BOOTBANK;
		if (strcmp(cmd, "set_bank") == 0 && val > 1) {
			fprintf(stderr, "bootbank must be 0 or 1\n");
			free(eb);
			free(rb);
			close(fd);
			return 2;
		}
		if (eb[off] == val) {
			printf("%s already %u on %s\n", cmd, val, dev);
			free(eb);
			free(rb);
			close(fd);
			return 0;
		}
		eb[off] = val;

		struct erase_info_user ei = { .start = 0, .length = info.erasesize };
		if (ioctl(fd, MEMERASE, &ei) < 0) {
			perror("MEMERASE CFG (load mtd-rw i_want_a_brick=1 if read-only)");
			free(eb);
			free(rb);
			close(fd);
			return 1;
		}
		for (size_t p = 0; p < info.erasesize; p += info.writesize) {
			if (is_all_ff(eb + p, info.writesize))
				continue;
			if (lseek(fd, (off_t)p, SEEK_SET) < 0 || write_full(fd, eb + p, info.writesize) < 0) {
				perror("write CFG");
				free(eb);
				free(rb);
				close(fd);
				return 1;
			}
		}
		if (lseek(fd, 0, SEEK_SET) < 0 || read_full(fd, rb, info.erasesize) != (ssize_t)info.erasesize ||
		    memcmp(eb, rb, info.erasesize) != 0) {
			fprintf(stderr, "CFG verify mismatch after write!\n");
			free(eb);
			free(rb);
			close(fd);
			return 1;
		}
		printf("%s OK: %s -> %u (%s verified)\n", cmd, dev, val, dev);
	} else {
		fprintf(stderr, "Unknown command: %s\n", cmd);
		free(eb);
		free(rb);
		close(fd);
		return 2;
	}

	free(eb);
	free(rb);
	close(fd);
	return 0;
}
