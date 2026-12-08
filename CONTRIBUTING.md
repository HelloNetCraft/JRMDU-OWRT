# Contributing

Contributions that improve clarity, safety, hardware documentation, or OpenWrt driver support for the Comtrend / Jio JRDU4311 RMDU are welcome.

## Safety & Accuracy Guidelines

1. **Never publish unverified pinouts or partition offsets.** Every GPIO, UART pin, or flash offset must be backed by hardware evidence or captured boot logs.
2. **Protect Bank 1 and Bootloaders.** Do not submit instructions that overwrite `boot` (`mtd0`), `setting` (`mtd1`), `boot2` (`mtd4`), `setting2` (`mtd5`), or stock Bank 1 (`mtd2`/`mtd3`) unless explicitly documented as a separate advanced/experimental procedure.
3. **Separate Tested vs. Experimental Status.** Clearly label anything that was not verified on live JRDU4311 hardware.
4. **Zero Sensitive Data.** Never commit factory backups (`hw.bin`, `mtd*.bin`), device serial numbers (`RSN`), personal MAC addresses, SSH private keys, passwords, or raw personal logs.
5. **Run Validation Before Opening a PR.** Ensure all JSON, `SHA256SUMS`, image links, Markdown links, Python, shell, and PowerShell syntax checks pass cleanly.

## License

Contributions to OpenWrt target patches, kernel drivers, and utilities must comply with **GPL-2.0-only** ([LICENSE](LICENSE)).
