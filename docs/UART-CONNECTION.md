# UART Serial Connection Guide

Because the JRDU4311 Realtek bootloader does not expose a beginner-safe web recovery page for custom OpenWrt images, you will use a **3.3V USB-to-TTL serial adapter** connected to the **`JC1`** header to RAM-boot OpenWrt `initramfs`.

## 1. Required Serial Hardware

- Any **3.3V logic** USB-to-TTL adapter (`CP2102`, `FT232RL`, `PL2303`, or `CH340G` with jumper/switch set to `3.3V`).
- Three female-to-female DuPont jumper wires.
- **Warning:** Do **not** use a 5V RS-232 cable or a 5V-only TTL adapter.

## 2. Locating Header `JC1`

Open the JRDU4311 enclosure to expose the main PCB. Header **`JC1` (`Con`)** is a 2x2 pin header in the corner beside the mounting screw and `J20` (`UART - 3.3V`).

![UART Header Location](../images/uart/jrdu4311-uart-location.png)

## 3. Exact Wiring (`TX` / `RX` Cross-Connection)

![JRDU4311 JC1 Pinout](../images/uart/jrdu4311-uart-pinout-annotated.png)

![USB-to-TTL Wiring Diagram](../images/uart/uart-usb-ttl-wiring-diagram.png)

| Wire | From JRDU4311 (`JC1`) | To USB-to-TTL Adapter |
| :--- | :--- | :--- |
| 1 | **TX** (Top-Right pin with white corner mark) | **RXD** |
| 2 | **RX** (Top-Left pin) | **TXD** |
| 3 | **GND** (Bottom-Right pin beside square copper pad) | **GND** |
| — | **VCC 3.3V** (Bottom-Left pin near corner screw) | **Leave Unconnected!** |

## 4. Finding the COM Port on Windows

1. Plug the USB-to-TTL adapter into a Windows USB port.
2. Open **Device Manager** (`Win + X` -> **Device Manager**).
3. Expand **Ports (COM & LPT)** and note the assigned port (for example, `COM3` or `COM4`).
4. Close any open terminal emulator (PuTTY, Tera Term, Tabby) **before** running `tools/uart/ramboot_jrdu4311.py`, because only one program can hold the COM port at a time.

## 5. Baud Rates & Serial Settings

| Stage | Baud Rate | Format | Flow Control | Notes |
| :--- | :--- | :--- | :--- | :--- |
| Boot ROM & Stage-2 `<RealTek>` Console | **38400** | `8N1` | None | Default console speed; verified in `Console=ttyS0,38400` |
| `ramboot_jrdu4311.py` Chunked Upload Stub | **115200** | `8N1` | None | Script loads a 44-word MIPS stub to `0xA0900100`, switches briefly to `115200` for fast `4 KiB` checksummed transfer, then returns to `38400` |
| OpenWrt `6.18.41` Runtime Serial Console | **38400** | `8N1` | None | All kernel/userspace console logs run at `38400 8N1` |

> [!TIP]
> **Windows `pyserial` / Prolific PL2303 Driver Note:** Some Windows USB-UART drivers need an initial baud rate toggle (`9600 -> 38400`) after opening the port so DTR/RTS and baud divisors latch cleanly. `tools/uart/ramboot_jrdu4311.py` already handles this automatically (`open_port()`). If you use a manual terminal emulator and see garbled output or no characters, verify `38400 8N1`, `Flow control: None`, or reopen the port after toggling baud rate.
