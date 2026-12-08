# Vendored Python Dependencies

When packaged as `JRDU4311-OpenWrt-Installer-Windows.zip`, `pyserial/` contains the unpacked pure-Python **pyserial 3.5** library (`serial/`).

If you run `START-HERE.bat` directly from a `git clone` without pre-bundled packages, `install.ps1` downloads `pyserial-3.5-py2.py3-none-any.whl` from PyPI, verifies its pinned SHA-256 checksum in `../checksums/runtime-checksums.json`, and extracts it here without needing `pip` or Administrator privileges.
