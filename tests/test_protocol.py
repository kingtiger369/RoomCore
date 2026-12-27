import json
import unittest

from roomcore.devices.protocol import (
    ESP32_DEVICE_NAME,
    build_ping_request,
    decode_message,
    encode_message,
    validate_pong,
    validate_response_id,
)
from roomcore.errors import DeviceProtocolError


class ProtocolTests(unittest.TestCase):
    def test_encode_produces_one_compact_newline_delimited_json_line(self) -> None:
        encoded = encode_message({"type": "ping", "id": 1})

        self.assertEqual(encoded, b'{"type":"ping","id":1}\n')
        self.assertEqual(encoded.count(b"\n"), 1)
        self.assertEqual(json.loads(encoded.decode("utf-8")), {"type": "ping", "id": 1})

    def test_encode_handles_unicode_and_rejects_invalid_messages(self) -> None:
        encoded = encode_message({"type": "note", "text": "سلام"})
        self.assertTrue(encoded.endswith(b"\n"))
        self.assertEqual(
            json.loads(encoded.decode("utf-8")), {"type": "note", "text": "سلام"}
        )
        for bad in ([], "x", None, {"bad": object()}):
            with self.subTest(bad=bad):
                with self.assertRaises(DeviceProtocolError):
                    encode_message(bad)

    def test_decode_accepts_text_and_bytes_with_trailing_newline(self) -> None:
        expected = {"type": "pong", "id": 1, "device": "ESP32"}
        line = b'{"type":"pong","id":1,"device":"ESP32"}\r\n'
        self.assertEqual(decode_message(line), expected)
        self.assertEqual(decode_message(line.decode("utf-8")), expected)

    def test_decode_rejects_malformed_or_non_object_messages(self) -> None:
        invalid_lines = [
            b"",
            "   ",
            b"not json\n",
            b"[]\n",
            b'"string"\n',
            b"null\n",
            b"\xff\xfe\n",
            5,
            None,
        ]
        for line in invalid_lines:
            with self.subTest(line=line):
                with self.assertRaises(DeviceProtocolError):
                    decode_message(line)

    def test_build_ping_request_validates_integer_id(self) -> None:
        self.assertEqual(build_ping_request(7), {"type": "ping", "id": 7})
        for bad in (True, "1", None, 1.0):
            with self.subTest(bad=bad):
                with self.assertRaises(DeviceProtocolError):
                    build_ping_request(bad)

    def test_validate_pong_accepts_exact_esp32_response(self) -> None:
        response = {"type": "pong", "id": 1, "device": ESP32_DEVICE_NAME}
        self.assertEqual(validate_pong(response, 1), response)

    def test_validate_pong_rejects_type_id_and_device_mismatches(self) -> None:
        good = {"type": "pong", "id": 1, "device": "ESP32"}
        invalid = [
            ({"type": "pong", "id": 2, "device": "ESP32"}, 1),
            ({"type": "pong", "id": True, "device": "ESP32"}, 1),
            ({"type": "pong", "id": "1", "device": "ESP32"}, 1),
            ({"type": "pong", "device": "ESP32"}, 1),
            ({"type": "ping", "id": 1, "device": "ESP32"}, 1),
            ({"type": "pong", "id": 1, "device": "ESP8266"}, 1),
            ({"type": "pong", "id": 1}, 1),
            (["not", "object"], 1),
        ]
        for response, request_id in invalid:
            with self.subTest(response=response, request_id=request_id):
                with self.assertRaises(DeviceProtocolError):
                    validate_pong(response, request_id)
        self.assertEqual(validate_pong(good, 1), good)

    def test_validate_response_id_checks_exact_integer_match(self) -> None:
        validate_response_id({"id": 5}, 5)
        for response, request_id in (
            ({"id": 6}, 5),
            ({"id": "5"}, 5),
            ({"id": True}, 1),
            ({}, 5),
            ({"id": 5}, True),
        ):
            with self.subTest(response=response, request_id=request_id):
                with self.assertRaises(DeviceProtocolError):
                    validate_response_id(response, request_id)


if __name__ == "__main__":
    unittest.main()
