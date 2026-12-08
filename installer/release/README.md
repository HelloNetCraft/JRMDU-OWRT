# JRDU4311 Windows Installer Release Packaging

To keep large binary archives out of Git history, the all-in-one offline Windows bundle **`JRDU4311-OpenWrt-Installer-Windows.zip`** is distributed through **GitHub Releases** and built reproducibly by [`build-installer-zip.ps1`](build-installer-zip.ps1).

## What the Release ZIP Bundles (~22 MiB)

- `START-HERE.bat`, `install.ps1`, `installer.py`, `requirements.lock`
- Portable 64-bit **Python 3.12.8** embeddable runtime (`runtime/portable-python/`)
- Vendored **pyserial 3.5** (`vendor/pyserial/`)
- All 4 verified JRDU4311 Bank-2 OpenWrt `6.18.41` firmware binaries + `manifest.json` + `SHA256SUMS`
- `ramboot_jrdu4311.py` + `jrdu4311_nandwrite.c` + `jrdu4311_bootcfg.c`
- Annotated JRDU4311 UART photographs and wiring diagrams (`diagrams/`)

## Building the Release ZIP Locally

```powershell
powershell -ExecutionPolicy Bypass -File .\installer\release\build-installer-zip.ps1
```

Outputs `JRDU4311-OpenWrt-Installer-Windows.zip` and `JRDU4311-OpenWrt-Installer-Windows.zip.sha256`.
