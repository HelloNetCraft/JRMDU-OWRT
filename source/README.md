# Source Tree & Build Information

This directory preserves the exact configuration, Device Tree sources, patches, and JRDU4311 kernel drivers used to compile the published Bank-2 OpenWrt `6.18.41` images.

- [`device-config/`](device-config/) — OpenWrt `.config` (`openwrt-bank2.config`), `jrdu4311.diffconfig`, kernel `config-6.18`, `version.buildinfo`, `feeds.buildinfo`, `config.buildinfo`, and Device Tree sources (`dts/`).
- [`patches/openwrt-core.patch`](patches/openwrt-core.patch) — Diff against OpenWrt commit `82e2e4f492d58b5b6afaf5b55d8286c58da9c224`.
- [`patches/target-rtl819x/`](patches/target-rtl819x/) — JRDU4311 target patches, `spi-rtl819x-snafc.c`, `rtl819x_eth.c`, `rtl8367b.c`, `jrdu4311-image.py`, `rtl8197f.mk`, and `base-files/`.
- [`patches/feeds-patches/`](patches/feeds-patches/) — Feed patches carried from the `rtl819x` reference tree.

For step-by-step build instructions, see [docs/BUILD.md](../docs/BUILD.md). For full component provenance and copyright attribution, see [docs/SOURCES.md](../docs/SOURCES.md).

> [!NOTE]
> Unrelated Realtek Wi-Fi driver blobs (`rtl8192fe`) from the upstream `rx23302` template are excluded here because the JRDU4311 has no wireless radio hardware.
