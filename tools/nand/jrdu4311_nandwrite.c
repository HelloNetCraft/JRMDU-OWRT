/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * jrdu4311_nandwrite.c — Bad-block-aware SPI-NAND flasher & verifier for
 * Comtrend JRDU4311 running stock Linux 3.10.90 (mtdchar + MEMGETBADBLOCK).
 *
 * Refuses to write/erase any MTD partition other than Bank 2 (/dev/mtd6 linux2,
 * /dev/mtd7 rootfs2) unless --force-mtd is explicitly passed, protecting
 * bootloader (mtd0/mtd4), calibration (mtd1/mtd5), and stock Bank 1 (mtd2/mtd3).
 */

#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include <errno.h>
#include <fcntl.h>
#include <mtd/mtd-user.h>
#include <mtd/ubi-user.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>

static int is_bank2_dev(const char *dev)
{
	return strcmp(dev, "/dev/mtd6") == 0 ||
	       strcmp(dev, "/dev/mtd7") == 0 ||
	       strcmp(dev, "/dev/mtd8") == 0;
}

static int is_all_ff(const uint8_t *buf, size_t len)
{
	for (size_t i = 0; i < len; i++) {
		if (buf[i] != 0xff)
			return 0;
	}
	return 1;
}

static uint32_t crc32_buf(uint32_t crc, const uint8_t *buf, size_t len)
{
	crc = ~crc;
	for (size_t i = 0; i < len; i++) {
		crc ^= buf[i];
		for (int b = 0; b < 8; b++)
			crc = (crc >> 1) ^ (0xedb88320u & -(crc & 1u));
	}
	return ~crc;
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

static int block_is_bad(int fd, uint64_t off)
{
	int64_t loff = (int64_t)off;
	int ret = ioctl(fd, MEMGETBADBLOCK, &loff);
	if (ret < 0) {
		perror("ioctl(MEMGETBADBLOCK)");
		return -1;
	}
	return ret > 0 ? 1 : 0;
}

static int cmd_erase(const char *mtd_dev, uint64_t start, uint64_t length)
{
	struct mtd_info_user info;
	int fd = open(mtd_dev, O_RDWR | O_SYNC);
	if (fd < 0) {
		perror("open mtd");
		return 1;
	}
	if (ioctl(fd, MEMGETINFO, &info) < 0) {
		perror("ioctl(MEMGETINFO)");
		close(fd);
		return 1;
	}
	if ((start % info.erasesize) != 0 || (length % info.erasesize) != 0 ||
	    start + length > info.size) {
		fprintf(stderr, "Error: range 0x%llx+0x%llx unaligned or past size 0x%x (eb=0x%x)\n",
			(unsigned long long)start, (unsigned long long)length,
			info.size, info.erasesize);
		close(fd);
		return 1;
	}

	uint64_t erased = 0, bad = 0;
	for (uint64_t off = start; off < start + length; off += info.erasesize) {
		int is_bad = block_is_bad(fd, off);
		if (is_bad < 0) {
			close(fd);
			return 1;
		}
		if (is_bad) {
			printf("Skipping bad block at 0x%08llx\n", (unsigned long long)off);
			bad++;
			continue;
		}
		struct erase_info_user ei = { .start = (uint32_t)off, .length = info.erasesize };
		if (ioctl(fd, MEMERASE, &ei) < 0) {
			perror("ioctl(MEMERASE)");
			close(fd);
			return 1;
		}
		erased++;
	}
	printf("Erased %llu block(s), skipped %llu bad block(s) on %s\n",
	       (unsigned long long)erased, (unsigned long long)bad, mtd_dev);
	close(fd);
	return 0;
}

static int cmd_write_or_verify(const char *mtd_dev, uint64_t start, const char *img_path, int do_write)
{
	struct mtd_info_user info;
	struct stat st;
	int mtd_fd = open(mtd_dev, do_write ? (O_RDWR | O_SYNC) : O_RDONLY);
	if (mtd_fd < 0) {
		perror("open mtd");
		return 1;
	}
	if (ioctl(mtd_fd, MEMGETINFO, &info) < 0) {
		perror("ioctl(MEMGETINFO)");
		close(mtd_fd);
		return 1;
	}
	if ((start % info.erasesize) != 0) {
		fprintf(stderr, "Error: start offset 0x%llx must align to erasesize 0x%x\n",
			(unsigned long long)start, info.erasesize);
		close(mtd_fd);
		return 1;
	}

	int img_fd = open(img_path, O_RDONLY);
	if (img_fd < 0) {
		perror("open image");
		close(mtd_fd);
		return 1;
	}
	if (fstat(img_fd, &st) < 0 || st.st_size <= 0) {
		perror("fstat image");
		close(img_fd);
		close(mtd_fd);
		return 1;
	}
	uint64_t img_size = (uint64_t)st.st_size;
	uint8_t *eb_buf = malloc(info.erasesize);
	uint8_t *rb_buf = malloc(info.erasesize);
	if (!eb_buf || !rb_buf) {
		fprintf(stderr, "Out of memory\n");
		free(eb_buf);
		free(rb_buf);
		close(img_fd);
		close(mtd_fd);
		return 1;
	}

	uint64_t mtd_off = start;
	uint64_t img_rem = img_size;
	uint32_t img_crc = 0, read_crc = 0;

	while (img_rem > 0) {
		while (mtd_off < info.size) {
			int bad = block_is_bad(mtd_fd, mtd_off);
			if (bad < 0)
				goto fail;
			if (!bad)
				break;
			printf("Skipping bad block at 0x%08llx\n", (unsigned long long)mtd_off);
			mtd_off += info.erasesize;
		}
		if (mtd_off + info.erasesize > info.size) {
			fprintf(stderr, "Error: out of space on %s at offset 0x%llx\n",
				mtd_dev, (unsigned long long)mtd_off);
			goto fail;
		}

		size_t chunk = img_rem < info.erasesize ? (size_t)img_rem : info.erasesize;
		memset(eb_buf, 0xff, info.erasesize);
		if (read_full(img_fd, eb_buf, chunk) != (ssize_t)chunk) {
			perror("read image");
			goto fail;
		}
		size_t aligned_len = ((chunk + info.writesize - 1) / info.writesize) * info.writesize;
		img_crc = crc32_buf(img_crc, eb_buf, chunk);

		if (do_write) {
			struct erase_info_user ei = {
				.start = (uint32_t)mtd_off,
				.length = info.erasesize
			};
			if (ioctl(mtd_fd, MEMERASE, &ei) < 0) {
				perror("ioctl(MEMERASE)");
				goto fail;
			}
			for (size_t p = 0; p < aligned_len; p += info.writesize) {
				if (is_all_ff(eb_buf + p, info.writesize))
					continue;
				if (lseek(mtd_fd, (off_t)(mtd_off + p), SEEK_SET) < 0 ||
				    write_full(mtd_fd, eb_buf + p, info.writesize) < 0) {
					fprintf(stderr, "Write failed at 0x%08llx: %s\n",
						(unsigned long long)(mtd_off + p), strerror(errno));
					goto fail;
				}
			}
		}

		if (lseek(mtd_fd, (off_t)mtd_off, SEEK_SET) < 0 ||
		    read_full(mtd_fd, rb_buf, aligned_len) != (ssize_t)aligned_len) {
			fprintf(stderr, "Readback failed at 0x%08llx: %s\n",
				(unsigned long long)mtd_off, strerror(errno));
			goto fail;
		}
		if (memcmp(eb_buf, rb_buf, aligned_len) != 0) {
			fprintf(stderr, "VERIFY MISMATCH at %s offset 0x%08llx!\n",
				mtd_dev, (unsigned long long)mtd_off);
			goto fail;
		}
		read_crc = crc32_buf(read_crc, rb_buf, chunk);
		mtd_off += info.erasesize;
		img_rem -= chunk;
	}

	printf("%s OK: %s @ 0x%08llx, %llu bytes verified (CRC32=0x%08x)\n",
	       do_write ? "WRITE+VERIFY" : "VERIFY",
	       mtd_dev, (unsigned long long)start,
	       (unsigned long long)img_size, read_crc);
	free(eb_buf);
	free(rb_buf);
	close(img_fd);
	close(mtd_fd);
	return 0;

fail:
	free(eb_buf);
	free(rb_buf);
	close(img_fd);
	close(mtd_fd);
	return 1;
}

static void usage(const char *prog)
{
	fprintf(stderr,
		"Usage:\n"
		"  %s write     [/dev/mtd6|/dev/mtd7|/dev/mtd8] <offset_hex> <image_file> [--force]\n"
		"  %s verify    [/dev/mtdX] <offset_hex> <image_file>\n"
		"  %s erase     [/dev/mtd6|/dev/mtd7|/dev/mtd8] <offset_hex> <size_hex> [--force]\n"
		"  %s ubidetach <ubi_dev_num>\n",
		prog, prog, prog, prog);
}

int main(int argc, char **argv)
{
	if (argc == 3 && strcmp(argv[1], "ubidetach") == 0) {
		int32_t ubi_num = (int32_t)strtol(argv[2], NULL, 0);
		int fd = open("/dev/ubi_ctrl", O_RDONLY);
		if (fd < 0) {
			perror("open /dev/ubi_ctrl");
			return 1;
		}
		if (ioctl(fd, UBI_IOCDET, &ubi_num) < 0) {
			perror("ioctl(UBI_IOCDET)");
			close(fd);
			return 1;
		}
		close(fd);
		printf("Detached ubi%d\n", ubi_num);
		return 0;
	}

	int force = (argc == 6 && strcmp(argv[5], "--force") == 0);
	if (argc != 5 && !force) {
		usage(argv[0]);
		return 2;
	}
	const char *cmd = argv[1];
	const char *dev = argv[2];
	uint64_t off = strtoull(argv[3], NULL, 16);

	if (!is_bank2_dev(dev) && !force && strcmp(cmd, "verify") != 0) {
		fprintf(stderr, "Safety block: write/erase restricted to Bank 2 (/dev/mtd6..8) without --force, got %s\n", dev);
		return 3;
	}

	if (strcmp(cmd, "write") == 0)
		return cmd_write_or_verify(dev, off, argv[4], 1);
	if (strcmp(cmd, "verify") == 0)
		return cmd_write_or_verify(dev, off, argv[4], 0);
	if (strcmp(cmd, "erase") == 0)
		return cmd_erase(dev, off, strtoull(argv[4], NULL, 16));

	usage(argv[0]);
	return 2;
}
