# JRDU4311 UART Header (`JC1`) Pinout

The serial console header on the Comtrend / Jio JRDU4311 is the **2x2 (4-pin) male header labeled `JC1` (`Con`)** in the corner of the main PCB next to `J20` (`UART - 3.3V`) and the corner mounting screw.

## Annotated Hardware Photograph

![JRDU4311 JC1 UART Pinout](../../images/uart/jrdu4311-uart-pinout-annotated.png)

*(Unmodified reference photo: [jrdu4311-uart-pinout-original.jpg](../../hardware/uart/jrdu4311-uart-pinout-original.jpg))*

## Exact 2x2 Header Orientation & Pin Mapping

Hold the board with the **corner mounting screw at bottom-left** and **`J20` / `ME193-315A-2` silkscreen to the right/bottom** (matching the photograph above):

| `JC1` Position | PCB Cue | Board Signal | Connect To USB-to-TTL Pin | Required? |
| :--- | :--- | :--- | :--- | :--- |
| **Top-Left** | Trace toward pullup resistors / `U5` | **Board RX** | **Adapter TXD** | **Yes** |
| **Top-Right** | White silkscreen corner bracket | **Board TX** | **Adapter RXD** | **Yes** |
| **Bottom-Left** | Closest to corner screw | **VCC (+3.3V)** | **Leave Disconnected** | **NO — DO NOT CONNECT** |
| **Bottom-Right** | Adjacent to square copper test pad & `J20` | **GND** | **Adapter GND** | **Yes** |

## Serial Parameters

| Parameter | Value |
| :--- | :--- |
| **Logic Level** | **3.3V TTL ONLY** (never use 5V RS-232 or 5V TTL) |
| **Initial Baud Rate** | **38400** |
| **RAM Upload Baud Rate** | **115200** (switched temporarily by `ramboot_jrdu4311.py` stub, then automatically restored to `38400`) |
| **Data / Parity / Stop** | **8N1** (8 data bits, No parity, 1 stop bit) |
| **Flow Control** | **None** (XON/XOFF off, RTS/CTS off) |

> [!CAUTION]
> **Never connect the USB-to-TTL adapter's `VCC` / `3V3` / `5V` pin to `JC1`.** Power the JRDU4311 exclusively through its Reverse-PoE injector on a Yellow RJ45 port (`1–7`). Connecting external adapter power while Reverse-PoE is active can damage the USB-UART adapter or board regulators.
