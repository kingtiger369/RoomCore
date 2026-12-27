"""Minimal RoomCore ESP32 firmware: newline-delimited JSON over USB serial.

Upload this file to the ESP32 as ``main.py`` using Thonny. It uses only
MicroPython built-ins, does not require Wi-Fi, and replies to ping requests.
"""

import sys
import time

try:
    import ujson as json
except ImportError:
    import json

DEVICE_NAME = "ESP32"


def handle_message(message):
    """Handle one decoded JSON message; return a response dict or None."""
    if not isinstance(message, dict):
        return None
    if message.get("type") != "ping":
        return None
    return {
        "type": "pong",
        "id": message.get("id"),
        "device": DEVICE_NAME,
    }


def handle_line(line):
    """Decode and handle one newline-delimited JSON line safely."""
    if isinstance(line, (bytes, bytearray)):
        try:
            line = line.decode("utf-8")
        except Exception:
            return None
    if not isinstance(line, str):
        return None
    text = line.strip()
    if not text:
        return None
    try:
        message = json.loads(text)
    except Exception:
        return None
    return handle_message(message)


def send_response(response):
    """Write one JSON response line (never called for malformed input)."""
    payload = json.dumps(response) + "\n"
    sys.stdout.write(payload)
    try:
        sys.stdout.flush()
    except AttributeError:
        pass


def main():
    """Listen on USB serial forever; errors never stop the loop."""
    while True:
        try:
            line = sys.stdin.readline()
        except Exception:
            continue
        if not line:
            try:
                time.sleep_ms(10)
            except AttributeError:
                time.sleep(0.01)
            continue
        response = handle_line(line)
        if response is not None:
            try:
                send_response(response)
            except Exception:
                pass


if __name__ == "__main__":
    main()
