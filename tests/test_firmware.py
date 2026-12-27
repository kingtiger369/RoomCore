import importlib.util
import json
import unittest
from pathlib import Path

FIRMWARE_PATH = (
    Path(__file__).resolve().parents[1] / "firmware" / "esp32" / "main.py"
)


def load_firmware_module():
    spec = importlib.util.spec_from_file_location("roomcore_esp32_firmware", FIRMWARE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FirmwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.firmware = load_firmware_module()

    def test_ping_line_returns_pong_with_id_and_device(self) -> None:
        response = self.firmware.handle_line(json.dumps({"type": "ping", "id": 1}) + "\n")

        self.assertEqual(
            response, {"type": "pong", "id": 1, "device": "ESP32"}
        )

    def test_bytes_input_and_request_id_are_preserved(self) -> None:
        response = self.firmware.handle_line(b'{"type":"ping","id":42}\r\n')

        self.assertEqual(response["id"], 42)
        self.assertEqual(response["device"], "ESP32")

    def test_malformed_and_unknown_messages_return_none_without_crashing(self) -> None:
        invalid_lines = [
            "",
            "   ",
            "not json\n",
            "[]\n",
            '{"type":"unknown","id":1}\n',
            '{"id":1}\n',
            b"\xff\xfe\n",
            None,
            5,
        ]
        for line in invalid_lines:
            with self.subTest(line=line):
                self.assertIsNone(self.firmware.handle_line(line))

    def test_handle_message_rejects_non_dict(self) -> None:
        self.assertIsNone(self.firmware.handle_message(["ping", 1]))
        self.assertIsNone(self.firmware.handle_message(None))


if __name__ == "__main__":
    unittest.main()
