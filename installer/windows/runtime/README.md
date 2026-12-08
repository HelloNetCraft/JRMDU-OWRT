# Portable Python Runtime Directory

When packaged as `JRDU4311-OpenWrt-Installer-Windows.zip`, `portable-python/` contains the official **Windows 64-bit Python 3.12.8 embeddable runtime** (`python-3.12.8-embed-amd64.zip`).

If you run `START-HERE.bat` directly from a `git clone` where `portable-python/` is not yet present, `install.ps1` automatically downloads it from `python.org`, verifies its pinned SHA-256 checksum in `../checksums/runtime-checksums.json`, extracts it here, and configures `python312._pth`.
