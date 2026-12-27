import builtins
import sys
import time
import types
import unittest
from unittest.mock import patch

from roomcore.config.manager import SerialConfig
from roomcore.devices.serial_adapter import SerialDevice
from roomcore.errors import (
    DeviceProtocolError,
    DeviceTimeoutError,
    DeviceUnavailableError,
)


class FakeSerial:
    def __init__(self, responses=None) -> None:
        self.responses = list(responses or [])
        self.written = []
        self.flushes = 0
        self.resets = 0
        self.is_open = True
        self.closed = False
        self.fail_write = False
        self.fail_read = False
        self.fail_reset = False

    def write(self, data):
        if self.fail_write:
            raise OSError("simulated write disconnect")
        self.written.append(data)
        return len(data)

    def flush(self):
        self.flushes += 1

    def reset_input_buffer(self):
        self.resets += 1
        if self.fail_reset:
            raise OSError("simulated reset failure")

    def readline(self):
        if self.fail_read:
            raise OSError("simulated read disconnect")
        if self.responses:
            return self.responses.pop(0)
        return b""

    def close(self):
        self.closed = True
        self.is_open = False


class FakeFactory:
    def __init__(self, serials=None, fail=False) -> None:
        self.serials = list(serials or [])
        self.fail = fail
        self.calls = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise OSError("simulated port missing")
        if self.serials:
            return self.serials.pop(0)
        return FakeSerial()


def pong_line(request_id=1, device="ESP32"):
    return (
        '{{"type":"pong","id":{0},"device":"{1}"}}\n'.format(
            request_id, device
        ).encode("utf-8")
    )


class SerialAdapterTests(unittest.TestCase):
    def test_disabled_or_portless_configuration_does_not_open_port(self) -> None:
        factory = FakeFactory()
        disabled = SerialDevice(
            SerialConfig(enabled=False, port="COM7"), serial_factory=factory
        )
        with self.assertRaises(DeviceUnavailableError):
            disabled.connect()
        self.assertFalse(disabled.is_connected)

        portless = SerialDevice(
            SerialConfig(enabled=True, port=None), serial_factory=factory
        )
        with self.assertRaises(DeviceUnavailableError):
            portless.connect()
        self.assertEqual(factory.calls, [])

    def test_connect_passes_port_baud_and_timeouts_to_serial_factory(self) -> None:
        serial_obj = FakeSerial()
        factory = FakeFactory([serial_obj])
        device = SerialDevice(
            SerialConfig(
                enabled=True,
                port="COM7",
                baud_rate=57600,
                timeout=0.75,
                startup_delay=0.0,
            ),
            serial_factory=factory,
        )

        device.connect()

        self.assertEqual(
            factory.calls,
            [
                {
                    "port": "COM7",
                    "baudrate": 57600,
                    "timeout": 0.75,
                    "write_timeout": 0.75,
                }
            ],
        )
        self.assertTrue(device.is_connected)
        self.assertEqual(serial_obj.resets, 1)
        device.connect()
        self.assertEqual(len(factory.calls), 1)
        device.close()
        device.close()
        self.assertTrue(serial_obj.closed)
        self.assertFalse(device.is_connected)

    def test_default_baud_rate_is_115200_and_startup_delay_is_two_seconds(self) -> None:
        self.assertEqual(SerialConfig().baud_rate, 115200)
        self.assertFalse(SerialConfig().enabled)
        self.assertIsNone(SerialConfig().port)
        self.assertEqual(SerialConfig().startup_delay, 2.0)

    def test_connect_waits_startup_delay_before_first_request(self) -> None:
        events = []

        class OrderingSerial(FakeSerial):
            def write(self, data):
                events.append(("write", data))
                return super().write(data)

        serial_obj = OrderingSerial([pong_line(1)])
        factory = FakeFactory([serial_obj])
        device = SerialDevice(
            SerialConfig(
                enabled=True,
                port="COM3",
                baud_rate=115200,
                timeout=1.0,
                startup_delay=2.0,
            ),
            serial_factory=factory,
        )

        with patch(
            "roomcore.devices.serial_adapter.time.sleep",
            side_effect=lambda seconds: events.append(("sleep", seconds)),
        ) as sleep_mock:
            response = device.ping(1)

        self.assertEqual(response, {"type": "pong", "id": 1, "device": "ESP32"})
        sleep_mock.assert_called_once_with(2.0)
        self.assertEqual(
            events,
            [
                ("sleep", 2.0),
                ("write", b'{"type":"ping","id":1}\n'),
            ],
        )

    def test_startup_delay_is_applied_once_per_connection(self) -> None:
        serial_obj = FakeSerial([pong_line(1), pong_line(2)])
        factory = FakeFactory([serial_obj])
        device = SerialDevice(
            SerialConfig(
                enabled=True, port="COM3", startup_delay=2.0
            ),
            serial_factory=factory,
        )

        with patch(
            "roomcore.devices.serial_adapter.time.sleep"
        ) as sleep_mock:
            first = device.ping(1)
            second = device.ping(2)

        self.assertEqual(first["id"], 1)
        self.assertEqual(second["id"], 2)
        sleep_mock.assert_called_once_with(2.0)
        self.assertEqual(len(factory.calls), 1)

    def test_ping_sends_json_and_validates_pong(self) -> None:
        serial_obj = FakeSerial([pong_line(1), pong_line(2)])
        factory = FakeFactory([serial_obj])
        device = SerialDevice(
            SerialConfig(enabled=True, port="COM3", startup_delay=0.0),
            serial_factory=factory,
        )

        first = device.ping(1)
        second = device.ping(2)

        self.assertEqual(first, {"type": "pong", "id": 1, "device": "ESP32"})
        self.assertEqual(second, {"type": "pong", "id": 2, "device": "ESP32"})
        self.assertEqual(
            serial_obj.written,
            [b'{"type":"ping","id":1}\n', b'{"type":"ping","id":2}\n'],
        )
        self.assertEqual(serial_obj.flushes, 2)
        self.assertEqual(serial_obj.resets, 3)
        self.assertEqual(len(factory.calls), 1)
        self.assertTrue(device.is_connected)

    def test_request_validates_generic_request_id(self) -> None:
        serial_obj = FakeSerial(
            [b'{"type":"pong","id":9,"device":"ESP32"}\n']
        )
        device = SerialDevice(
            SerialConfig(enabled=True, port="COM3", startup_delay=0.0),
            serial_factory=FakeFactory([serial_obj]),
        )

        response = device.request({"type": "ping", "id": 9})

        self.assertEqual(response["id"], 9)

    def test_ignores_non_pong_and_wrong_id_json_until_matching_pong(self) -> None:
        serial_obj = FakeSerial(
            [
                b'{"type":"log","id":1}\n',
                pong_line(2),
                pong_line(1),
            ]
        )
        factory = FakeFactory([serial_obj])
        device = SerialDevice(
            SerialConfig(enabled=True, port="COM3", startup_delay=0.0),
            serial_factory=factory,
        )

        self.assertEqual(device.ping(1)["id"], 1)
        self.assertEqual(len(factory.calls), 1)
        self.assertEqual(serial_obj.written, [b'{"type":"ping","id":1}\n'])
        self.assertTrue(device.is_connected)

    def test_malformed_response_lines_are_ignored_until_valid_pong(self) -> None:
        serial_obj = FakeSerial(
            [
                b"not-json\n",
                b'{"broken":\n',
                pong_line(1),
            ]
        )
        factory = FakeFactory([serial_obj])
        device = SerialDevice(
            SerialConfig(enabled=True, port="COM3", startup_delay=0.0),
            serial_factory=factory,
        )

        self.assertEqual(device.ping(1)["device"], "ESP32")
        self.assertEqual(len(factory.calls), 1)
        self.assertTrue(device.is_connected)

    def test_boot_noise_before_pong_is_ignored(self) -> None:
        serial_obj = FakeSerial(
            [
                b"\r\n",
                b"   \r\n",
                b"ets Jun  8 2016 00:22:57\r\n",
                b"rst:0x1 (POWERON_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)\r\n",
                b"MicroPython v1.23 on 2024-01-01; ESP32 module\r\n",
                pong_line(1),
            ]
        )
        device = SerialDevice(
            SerialConfig(
                enabled=True,
                port="COM3",
                baud_rate=115200,
                startup_delay=2.0,
            ),
            serial_factory=FakeFactory([serial_obj]),
        )

        with patch(
            "roomcore.devices.serial_adapter.time.sleep"
        ) as sleep_mock:
            response = device.ping(1)

        sleep_mock.assert_called_once_with(2.0)
        self.assertEqual(response, {"type": "pong", "id": 1, "device": "ESP32"})
        self.assertEqual(serial_obj.written, [b'{"type":"ping","id":1}\n'])

    def test_only_boot_noise_and_malformed_lines_time_out(self) -> None:
        first = FakeSerial(
            [b"booting...\n", b"not-json\n", b'{"still":\n']
        )
        second = FakeSerial([pong_line(1)])
        factory = FakeFactory([first, second])
        device = SerialDevice(
            SerialConfig(
                enabled=True, port="COM3", timeout=0.05, startup_delay=0.0
            ),
            serial_factory=factory,
        )

        started = time.monotonic()
        with self.assertRaises(DeviceTimeoutError):
            device.ping(1)
        elapsed = time.monotonic() - started

        self.assertLess(elapsed, 1.0)
        self.assertTrue(first.closed)
        self.assertFalse(device.is_connected)
        self.assertEqual(device.ping(1)["id"], 1)
        self.assertEqual(len(factory.calls), 2)

    def test_timeout_raises_timeout_error_closes_port_and_allows_reconnect(self) -> None:
        first = FakeSerial([])
        second = FakeSerial([pong_line(1)])
        factory = FakeFactory([first, second])
        device = SerialDevice(
            SerialConfig(
                enabled=True, port="COM3", timeout=0.05, startup_delay=0.0
            ),
            serial_factory=factory,
        )

        started = time.monotonic()
        with self.assertRaises(DeviceTimeoutError):
            device.ping(1)
        elapsed = time.monotonic() - started

        self.assertLess(elapsed, 1.0)
        self.assertTrue(first.closed)
        self.assertFalse(device.is_connected)
        self.assertEqual(device.ping(1)["id"], 1)
        self.assertEqual(len(factory.calls), 2)

    def test_disconnected_device_raises_unavailable_error(self) -> None:
        factory = FakeFactory(fail=True)
        device = SerialDevice(
            SerialConfig(enabled=True, port="COM8"), serial_factory=factory
        )

        with self.assertRaises(DeviceUnavailableError) as context:
            device.ping(1)

        self.assertIn("COM8", str(context.exception))
        self.assertFalse(device.is_connected)
        self.assertEqual(len(factory.calls), 1)

    def test_write_or_read_failure_closes_port_and_reconnects_on_next_ping(self) -> None:
        for failure_attr in ("fail_write", "fail_read"):
            with self.subTest(failure_attr=failure_attr):
                first = FakeSerial([pong_line(1)])
                setattr(first, failure_attr, True)
                second = FakeSerial([pong_line(1)])
                factory = FakeFactory([first, second])
                device = SerialDevice(
                    SerialConfig(
                        enabled=True, port="COM3", startup_delay=0.0
                    ),
                    serial_factory=factory,
                )

                with self.assertRaises(DeviceUnavailableError):
                    device.ping(1)
                self.assertTrue(first.closed)
                self.assertFalse(device.is_connected)
                self.assertEqual(device.ping(1)["id"], 1)
                self.assertEqual(len(factory.calls), 2)

    def test_reset_failure_during_connect_is_cleaned_up(self) -> None:
        serial_obj = FakeSerial()
        serial_obj.fail_reset = True
        device = SerialDevice(
            SerialConfig(enabled=True, port="COM3", startup_delay=0.0),
            serial_factory=FakeFactory([serial_obj]),
        )

        with self.assertRaises(DeviceUnavailableError):
            device.connect()
        self.assertTrue(serial_obj.closed)
        self.assertFalse(device.is_connected)

    def test_invalid_outgoing_message_does_not_open_port(self) -> None:
        factory = FakeFactory()
        device = SerialDevice(
            SerialConfig(enabled=True, port="COM3", startup_delay=0.0),
            serial_factory=factory,
        )

        with self.assertRaises(DeviceProtocolError):
            device.request(["not", "a", "mapping"])
        with self.assertRaises(DeviceProtocolError):
            device.ping(True)
        self.assertEqual(factory.calls, [])

    def test_with_port_keeps_factory_and_can_enable_override(self) -> None:
        serial_obj = FakeSerial([pong_line(1)])
        factory = FakeFactory([serial_obj])
        device = SerialDevice(
            SerialConfig(enabled=False, port=None, startup_delay=0.0),
            serial_factory=factory,
        )

        override = device.with_port("COM9", enabled=True)
        response = override.ping(1)

        self.assertEqual(response["id"], 1)
        self.assertEqual(factory.calls[0]["port"], "COM9")
        self.assertEqual(factory.calls[0]["baudrate"], 115200)
        self.assertFalse(device.enabled)
        self.assertTrue(override.enabled)

    def test_default_factory_uses_pyserial_serial_class_lazily(self) -> None:
        created = {}

        class FakePyserialSerial(FakeSerial):
            def __init__(self, **kwargs):
                super().__init__([pong_line(1)])
                created["kwargs"] = kwargs

        fake_module = types.SimpleNamespace(Serial=FakePyserialSerial)
        with patch.dict(sys.modules, {"serial": fake_module}):
            device = SerialDevice(
                SerialConfig(
                    enabled=True,
                    port="COM5",
                    baud_rate=115200,
                    startup_delay=0.0,
                )
            )
            self.assertEqual(device.ping(1)["device"], "ESP32")

        self.assertEqual(
            created["kwargs"],
            {
                "port": "COM5",
                "baudrate": 115200,
                "timeout": 1.0,
                "write_timeout": 1.0,
            },
        )

    def test_missing_pyserial_gives_clear_unavailable_error(self) -> None:
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "serial":
                raise ImportError("simulated missing pyserial")
            return real_import(name, *args, **kwargs)

        device = SerialDevice(SerialConfig(enabled=True, port="COM5"))
        with patch("builtins.__import__", side_effect=fake_import):
            with self.assertRaises(DeviceUnavailableError) as context:
                device.connect()
        self.assertIn("pySerial is not installed", str(context.exception))


if __name__ == "__main__":
    unittest.main()
