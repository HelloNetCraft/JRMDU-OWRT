// SPDX-License-Identifier: GPL-2.0-only
/*
 * Realtek RTL8197F SPI NAND Flash Controller (SNAFC) driver
 *
 * Register map verified from Comtrend/Jio JRDU4311 stock Linux 3.10.90 kernel
 * (MMIO base 0x1801a400 / KSEG1 0xb801a400):
 *   0x00  SNAFC_CFR   Controller configuration
 *   0x04  SNAFC_CCR   Chip select control (0 = CS# active/low, 1 = CS# high)
 *   0x08  SNAFC_WCMR  Write command/data length & bus width
 *   0x0c  SNAFC_RCMR  Read data length & bus width
 *   0x10  SNAFC_RDR   PIO 32-bit read data FIFO
 *   0x14  SNAFC_WDR   PIO 32-bit write data FIFO
 *   0x18  SNAFC_DTR   DMA trigger / transfer control
 *   0x1c  SNAFC_DLR   DMA length / direction
 *   0x24  SNAFC_DRSAR DMA physical RAM address (& 0x1fffffff)
 *   0x40  SNAFC_SR    Status register (0 = controller idle)
 */

#include <linux/clk.h>
#include <linux/err.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/spi/spi.h>
#include <linux/spi/spi-mem.h>

#define DRIVER_NAME		"rtl819x-snafc"

#define SNAFC_CFR		0x00
#define SNAFC_CCR		0x04
#define SNAFC_WCMR		0x08
#define SNAFC_RCMR		0x0c
#define SNAFC_RDR		0x10
#define SNAFC_WDR		0x14
#define SNAFC_DTR		0x18
#define SNAFC_DLR		0x1c
#define SNAFC_DRSAR		0x24
#define SNAFC_SR		0x40

#define SNAFC_CS_LOW		0x0
#define SNAFC_CS_HIGH		0x1

#define SNAFC_WIDTH_1BIT	0x0
#define SNAFC_WIDTH_2BIT	0x1
#define SNAFC_WIDTH_4BIT	0x2
#define SNAFC_WIDTH_SHIFT	28

#define SNAFC_POLL_TIMEOUT_US	50000

#define SNAFC_SR_CS		BIT(0)	/* 0 = CS# active (low), 1 = CS# high */
#define SNAFC_SR_BUSY		BIT(3)	/* 1 = controller busy, 0 = idle */

struct rtl819x_snafc {
	struct spi_controller *ctlr;
	void __iomem *regs;
	struct device *dev;
};

static inline int snafc_wait_idle(struct rtl819x_snafc *snafc)
{
	u32 val;

	return readl_poll_timeout_atomic(snafc->regs + SNAFC_SR, val,
					 !(val & SNAFC_SR_BUSY), 1,
					 SNAFC_POLL_TIMEOUT_US);
}

static inline void snafc_cs_set(struct rtl819x_snafc *snafc, bool active)
{
	u32 val;

	snafc_wait_idle(snafc);
	writel(active ? SNAFC_CS_LOW : SNAFC_CS_HIGH, snafc->regs + SNAFC_CCR);
	readl_poll_timeout_atomic(snafc->regs + SNAFC_SR, val,
				  active ? !(val & SNAFC_SR_CS) :
					   (val & SNAFC_SR_CS),
				  1, SNAFC_POLL_TIMEOUT_US);
}

static u32 snafc_io_width(u8 buswidth)
{
	switch (buswidth) {
	case 4:
		return SNAFC_WIDTH_4BIT;
	case 2:
		return SNAFC_WIDTH_2BIT;
	default:
		return SNAFC_WIDTH_1BIT;
	}
}

static bool snafc_is_cache_io_op(u8 opcode)
{
	switch (opcode) {
	case 0x03: /* READ_FROM_CACHE */
	case 0x0b: /* READ_FROM_CACHE_FAST */
	case 0x3b: /* READ_FROM_CACHE_X2 */
	case 0x6b: /* READ_FROM_CACHE_X4 */
	case 0xbb: /* READ_FROM_CACHE_DUAL_IO */
	case 0xeb: /* READ_FROM_CACHE_QUAD_IO */
	case 0x02: /* PROGRAM_LOAD */
	case 0x32: /* PROGRAM_LOAD_X4 */
	case 0x84: /* PROGRAM_LOAD_RANDOM */
	case 0x34: /* PROGRAM_LOAD_RANDOM_X4 */
		return true;
	default:
		return false;
	}
}

static int snafc_pio_write(struct rtl819x_snafc *snafc, const u8 *buf,
			   unsigned int len, u8 buswidth, bool le32_words)
{
	u32 width = snafc_io_width(buswidth) << SNAFC_WIDTH_SHIFT;
	unsigned int i = 0;
	int ret;

	/*
	 * Stock snffcn_pio_write_data packs 4-byte cache payloads into SNAFC_WDR
	 * in little-endian word order ([7:0]=buf[0]..[31:24]=buf[3]), matching
	 * the Realtek bootloader (NANDR/NANDW/NANDPIOR), while 1..3-byte
	 * command/address/tail writes use MSB-first packing ([31:24]=buf[0]).
	 */
	while (len - i >= 4) {
		u32 word;

		if (le32_words)
			word = (u32)buf[i] |
			       ((u32)buf[i + 1] << 8) |
			       ((u32)buf[i + 2] << 16) |
			       ((u32)buf[i + 3] << 24);
		else
			word = ((u32)buf[i] << 24) |
			       ((u32)buf[i + 1] << 16) |
			       ((u32)buf[i + 2] << 8) |
			       (u32)buf[i + 3];

		ret = snafc_wait_idle(snafc);
		if (ret)
			return ret;

		writel(width | 3, snafc->regs + SNAFC_WCMR);
		writel(word, snafc->regs + SNAFC_WDR);
		i += 4;
	}

	if (i < len) {
		unsigned int chunk = len - i;
		u32 word = 0;
		unsigned int b;

		for (b = 0; b < chunk; b++)
			word |= ((u32)buf[i + b]) << (24 - b * 8);

		ret = snafc_wait_idle(snafc);
		if (ret)
			return ret;

		writel(width | (chunk - 1), snafc->regs + SNAFC_WCMR);
		writel(word, snafc->regs + SNAFC_WDR);
	}

	return snafc_wait_idle(snafc);
}

static int snafc_pio_read(struct rtl819x_snafc *snafc, u8 *buf,
			  unsigned int len, u8 buswidth, bool le32_words)
{
	u32 width = snafc_io_width(buswidth) << SNAFC_WIDTH_SHIFT;
	unsigned int i = 0;
	int ret;

	/*
	 * Stock snffcn_pio_read_data unpacks 4-byte cache reads from SNAFC_RDR
	 * in little-endian word order ([7:0]=buf[0]..[31:24]=buf[3]), while
	 * 0x9F READ ID and 1-byte reads unpack MSB-first from [31:24] downward.
	 */
	while (len - i >= 4) {
		u32 word;

		ret = snafc_wait_idle(snafc);
		if (ret)
			return ret;

		writel(width | 3, snafc->regs + SNAFC_RCMR);
		ret = snafc_wait_idle(snafc);
		if (ret)
			return ret;

		word = readl(snafc->regs + SNAFC_RDR);
		if (le32_words) {
			buf[i]     = word & 0xff;
			buf[i + 1] = (word >> 8) & 0xff;
			buf[i + 2] = (word >> 16) & 0xff;
			buf[i + 3] = (word >> 24) & 0xff;
		} else {
			buf[i]     = (word >> 24) & 0xff;
			buf[i + 1] = (word >> 16) & 0xff;
			buf[i + 2] = (word >> 8) & 0xff;
			buf[i + 3] = word & 0xff;
		}
		i += 4;
	}

	while (i < len) {
		ret = snafc_wait_idle(snafc);
		if (ret)
			return ret;

		writel(width, snafc->regs + SNAFC_RCMR);
		ret = snafc_wait_idle(snafc);
		if (ret)
			return ret;

		buf[i++] = (readl(snafc->regs + SNAFC_RDR) >> 24) & 0xff;
	}

	return 0;
}

static bool rtl819x_snafc_supports_op(struct spi_mem *mem,
				      const struct spi_mem_op *op)
{
	if (!spi_mem_default_supports_op(mem, op))
		return false;

	if (op->cmd.dtr || op->addr.dtr || op->dummy.dtr || op->data.dtr)
		return false;

	return op->cmd.buswidth == 1;
}

static int rtl819x_snafc_exec_op(struct spi_mem *mem,
				   const struct spi_mem_op *op)
{
	struct rtl819x_snafc *snafc = spi_controller_get_devdata(mem->spi->controller);
	u8 hdr[8];
	unsigned int hdr_len = 0;
	int i, ret;

	hdr[hdr_len++] = op->cmd.opcode;

	if (op->addr.nbytes) {
		for (i = op->addr.nbytes - 1; i >= 0; i--)
			hdr[hdr_len++] = (op->addr.val >> (i * 8)) & 0xff;
	}

	snafc_cs_set(snafc, true);

	ret = snafc_pio_write(snafc, &hdr[0], 1, op->cmd.buswidth, false);
	if (ret)
		goto out;

	if (op->addr.nbytes) {
		ret = snafc_pio_write(snafc, &hdr[1], op->addr.nbytes,
				      op->addr.buswidth, false);
		if (ret)
			goto out;
	}

	if (op->dummy.nbytes) {
		u8 dummy[8] = { 0 };
		unsigned int rem = op->dummy.nbytes;

		while (rem) {
			unsigned int chunk = min_t(unsigned int, rem, sizeof(dummy));
			ret = snafc_pio_write(snafc, dummy, chunk,
					      op->dummy.buswidth, false);
			if (ret)
				goto out;
			rem -= chunk;
		}
	}

	if (op->data.nbytes) {
		bool le32_words = snafc_is_cache_io_op(op->cmd.opcode);

		if (op->data.dir == SPI_MEM_DATA_IN)
			ret = snafc_pio_read(snafc, op->data.buf.in,
					     op->data.nbytes, op->data.buswidth,
					     le32_words);
		else
			ret = snafc_pio_write(snafc, op->data.buf.out,
					      op->data.nbytes, op->data.buswidth,
					      le32_words);
	}

out:
	snafc_cs_set(snafc, false);
	return ret;
}

static const struct spi_controller_mem_ops rtl819x_snafc_mem_ops = {
	.supports_op = rtl819x_snafc_supports_op,
	.exec_op = rtl819x_snafc_exec_op,
};

static int rtl819x_snafc_probe(struct platform_device *pdev)
{
	struct spi_controller *ctlr;
	struct rtl819x_snafc *snafc;

	ctlr = devm_spi_alloc_host(&pdev->dev, sizeof(*snafc));
	if (!ctlr)
		return -ENOMEM;

	snafc = spi_controller_get_devdata(ctlr);
	snafc->ctlr = ctlr;
	snafc->dev = &pdev->dev;

	snafc->regs = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(snafc->regs))
		return PTR_ERR(snafc->regs);

	ctlr->dev.of_node = pdev->dev.of_node;
	ctlr->num_chipselect = 1;
	ctlr->mode_bits = SPI_RX_DUAL | SPI_RX_QUAD | SPI_TX_QUAD;
	ctlr->mem_ops = &rtl819x_snafc_mem_ops;

	return devm_spi_register_controller(&pdev->dev, ctlr);
}

static const struct of_device_id rtl819x_snafc_of_match[] = {
	{ .compatible = "realtek,rtl819x-snafc" },
	{ /* sentinel */ }
};
MODULE_DEVICE_TABLE(of, rtl819x_snafc_of_match);

static struct platform_driver rtl819x_snafc_driver = {
	.probe = rtl819x_snafc_probe,
	.driver = {
		.name = DRIVER_NAME,
		.of_match_table = rtl819x_snafc_of_match,
	},
};
module_platform_driver(rtl819x_snafc_driver);

MODULE_DESCRIPTION("Realtek RTL8197F SPI NAND Flash Controller (SNAFC) driver");
MODULE_LICENSE("GPL");
MODULE_ALIAS("platform:" DRIVER_NAME);
