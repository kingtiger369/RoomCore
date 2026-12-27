# RoomCore ESP32 firmware (MicroPython)

This folder contains the minimal ESP32 firmware for RoomCore Phase 3. It:

- uses USB serial at **115200 baud**;
- reads newline-delimited JSON messages;
- replies to `{"type":"ping","id":1}` with `{"type":"pong","id":1,"device":"ESP32"}`;
- ignores malformed or unknown messages and keeps listening;
- needs no Wi-Fi, sensors, or external MicroPython libraries.

The host protocol is implemented in `roomcore/devices/protocol.py`; the host
serial adapter is in `roomcore/devices/serial_adapter.py`.

## Upload with Thonny (development laptop)

1. Connect the ESP32 to the laptop with a USB **data** cable.
2. Install Thonny on the laptop if needed and select the MicroPython (ESP32)
   interpreter in **Run > Configure interpreter**.
3. If the board has no MicroPython firmware yet, use Thonny's
   **Tools > Options > Interpreter > Install or update firmware** to install a
   MicroPython ESP32 build.
4. Open `firmware/esp32/main.py` in Thonny.
5. Choose **File > Save copy... > MicroPython device** and save it as
   `main.py` in the device root. Confirm overwriting an existing `main.py` if
   prompted.
6. Press the ESP32 reset button (or reconnect USB). The board starts
   `main.py` automatically; `main.py` is the standard MicroPython boot file.
7. Close Thonny or disconnect its serial connection before testing from
   RoomCore. Only one program can own the COM port at a time.

There are no extra files to upload. `main.py` is self-contained.

## Test firmware from Thonny

You can inspect or edit `main.py` through Thonny, but the RoomCore ping test is
normally run from the host (laptop or mini PC) after Thonny releases the port:

```powershell
cd <RoomCore checkout>
py -3.11 -m roomcore device test --port COM3
```

Replace `COM3` with the ESP32's actual port. On Windows, look it up in
**Device Manager > Ports (COM & LPT)**; the port can change when the board is
re-plugged. On the mini PC, set it in `config.local.json` under `serial.port`
or pass `--port`.

The expected successful output is similar to:

```text
Pong OK: device=ESP32, id=1, type=pong
```

If a serial terminal is used for a manual check instead, configure it for
115200 baud, send a line such as `{"type":"ping","id":1}` followed by a newline,
and expect the pong JSON line. Malformed input is ignored without resetting or
crashing the firmware.

## Troubleshooting

- **Permission/port busy error**: close Thonny, Arduino IDE, or any serial
  terminal that may still hold the COM port; reconnect USB and try again.
- **No COM port appears**: use a data-capable USB cable and check the Windows
  device driver/port entry.
- **Timeouts**: confirm the board is running `main.py` at 115200 baud and that
  the selected COM port is the ESP32, not another device.
- **Mini PC**: RoomCore runs on the mini PC with Python + pySerial only.
  Thonny and the Arduino IDE are needed only on the laptop used to flash/upload
  the ESP32; they are not required on the mini PC.
