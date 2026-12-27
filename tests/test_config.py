import json
import tempfile
import unittest
from pathlib import Path

import datetime

from roomcore.config.manager import (
    DEFAULT_SERIAL_BAUD_RATE,
    DEFAULT_SERIAL_STARTUP_DELAY,
    DEFAULT_SERIAL_TIMEOUT,
    DEFAULT_SLEEP_TIME,
    DEFAULT_SLEEP_VOLUME,
    DEFAULT_WAKE_TIME,
    DEFAULT_WAKE_VOLUME,
    SerialConfig,
    default_config,
    load_config,
    parse_config,
)
from roomcore.errors import ConfigurationError


class ConfigurationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp_dir.cleanup)
        self.root = Path(self._temp_dir.name)

    def _write_config(self, content: str) -> Path:
        path = self.root / "config.local.json"
        path.write_text(content, encoding="utf-8")
        return path

    def test_missing_file_returns_defaults(self) -> None:
        config = load_config(self.root / "missing.json")

        self.assertEqual(config, default_config(self.root))
        self.assertIsNone(config.sleep.track)
        self.assertIsNone(config.wake.track)
        self.assertEqual(config.sleep.volume, DEFAULT_SLEEP_VOLUME)
        self.assertEqual(config.wake.volume, DEFAULT_WAKE_VOLUME)
        self.assertEqual(config.sleep.time, DEFAULT_SLEEP_TIME)
        self.assertEqual(config.wake.time, DEFAULT_WAKE_TIME)
        self.assertEqual(config.sleep.time, datetime.time(20, 15))
        self.assertEqual(config.wake.time, datetime.time(4, 20))
        self.assertEqual(config.sleep.music_dir, (self.root / "music" / "sleep").resolve())
        self.assertEqual(config.wake.music_dir, (self.root / "music" / "wake").resolve())
        self.assertEqual(config.serial, SerialConfig())
        self.assertFalse(config.serial.enabled)
        self.assertIsNone(config.serial.port)
        self.assertEqual(config.serial.baud_rate, DEFAULT_SERIAL_BAUD_RATE)
        self.assertEqual(config.serial.baud_rate, 115200)
        self.assertEqual(config.serial.timeout, DEFAULT_SERIAL_TIMEOUT)
        self.assertEqual(
            config.serial.startup_delay, DEFAULT_SERIAL_STARTUP_DELAY
        )
        self.assertEqual(config.serial.startup_delay, 2.0)

    def test_loads_modes_and_resolves_relative_tracks_from_config_directory(self) -> None:
        config_path = self._write_config(
            json.dumps(
                {
                    "sleep": {"track": "audio/sleep.mp3", "volume": 45},
                    "wake": {"track": "audio/wake.mp3", "volume": 25},
                }
            )
        )

        config = load_config(config_path)

        self.assertEqual(
            config.sleep.track, (self.root / "audio" / "sleep.mp3").resolve()
        )
        self.assertEqual(config.sleep.volume, 45)
        self.assertEqual(
            config.wake.track, (self.root / "audio" / "wake.mp3").resolve()
        )
        self.assertEqual(config.wake.volume, 25)

    def test_absolute_track_path_is_preserved(self) -> None:
        track = self.root / "elsewhere" / "wake.mp3"

        config = parse_config({"wake": {"track": str(track)}}, self.root)

        self.assertEqual(config.wake.track, track.resolve())

    def test_blank_or_null_track_means_not_configured(self) -> None:
        for value in (None, "", "   "):
            with self.subTest(value=value):
                config = parse_config({"sleep": {"track": value}}, self.root)
                self.assertIsNone(config.sleep.track)

    def test_missing_fields_keep_defaults(self) -> None:
        config = parse_config({"wake": {"volume": 10}}, self.root)

        self.assertEqual(config.wake.volume, 10)
        self.assertIsNone(config.wake.track)
        self.assertEqual(config.sleep, default_config(self.root).sleep)

    def test_invalid_volumes_are_rejected(self) -> None:
        for value in (-1, 101, "30", 30.5, True, None):
            with self.subTest(value=value):
                with self.assertRaises(ConfigurationError):
                    parse_config({"sleep": {"volume": value}}, self.root)

    def test_unknown_and_mistyped_fields_are_rejected(self) -> None:
        invalid_documents = [
            [],
            "sleep",
            None,
            {"unknown": {}},
            {"sleep": []},
            {"sleep": None},
            {"sleep": {"speed": 1}},
            {"wake": {"track": 5}},
            {"wake": {"volume": [25]}},
        ]
        for data in invalid_documents:
            with self.subTest(data=data):
                with self.assertRaises(ConfigurationError):
                    parse_config(data, self.root)

    def test_backward_compatible_legacy_track_config_still_loads(self) -> None:
        config = parse_config(
            {
                "sleep": {"track": "audio/sleep.mp3", "volume": 30},
                "wake": {"track": "audio/wake.mp3", "volume": 25},
            },
            self.root,
        )

        self.assertEqual(
            config.sleep.track, (self.root / "audio" / "sleep.mp3").resolve()
        )
        self.assertEqual(config.sleep.time, DEFAULT_SLEEP_TIME)
        self.assertEqual(config.wake.time, DEFAULT_WAKE_TIME)
        self.assertEqual(config.sleep.music_dir, (self.root / "music" / "sleep").resolve())

    def test_custom_times_and_music_dirs_are_resolved(self) -> None:
        absolute_music = self.root / "elsewhere" / "wake-music"
        config = parse_config(
            {
                "sleep": {"time": "23:59", "music_dir": "my-sleep"},
                "wake": {"time": "00:01", "music_dir": str(absolute_music)},
            },
            self.root,
        )

        self.assertEqual(config.sleep.time, datetime.time(23, 59))
        self.assertEqual(config.wake.time, datetime.time(0, 1))
        self.assertEqual(
            config.sleep.music_dir, (self.root / "my-sleep").resolve()
        )
        self.assertEqual(config.wake.music_dir, absolute_music.resolve())

    def test_null_or_blank_music_dir_disables_folder_scanning(self) -> None:
        for value in (None, "", "   "):
            with self.subTest(value=value):
                config = parse_config({"sleep": {"music_dir": value}}, self.root)
                self.assertIsNone(config.sleep.music_dir)

    def test_invalid_times_and_music_dirs_are_rejected(self) -> None:
        invalid_documents = [
            {"sleep": {"time": "24:00"}},
            {"sleep": {"time": "12:60"}},
            {"sleep": {"time": "4:20"}},
            {"sleep": {"time": "20:15:00"}},
            {"sleep": {"time": "ab:cd"}},
            {"sleep": {"time": 2015}},
            {"sleep": {"time": None}},
            {"wake": {"music_dir": 5}},
            {"wake": {"music_dir": []}},
        ]
        for data in invalid_documents:
            with self.subTest(data=data):
                with self.assertRaises(ConfigurationError):
                    parse_config(data, self.root)

    def test_serial_section_parses_and_preserves_sleep_wake_settings(self) -> None:
        config = parse_config(
            {
                "sleep": {"time": "21:00", "volume": 25},
                "wake": {"time": "06:00", "volume": 40},
                "serial": {
                    "enabled": True,
                    "port": "  COM7  ",
                    "baud_rate": 57600,
                    "timeout": 0.5,
                    "startup_delay": 0.75,
                },
            },
            self.root,
        )

        self.assertEqual(config.sleep.time, datetime.time(21, 0))
        self.assertEqual(config.sleep.volume, 25)
        self.assertEqual(config.wake.time, datetime.time(6, 0))
        self.assertEqual(config.wake.volume, 40)
        self.assertEqual(
            config.serial,
            SerialConfig(
                enabled=True,
                port="COM7",
                baud_rate=57600,
                timeout=0.5,
                startup_delay=0.75,
            ),
        )

    def test_partial_or_blank_serial_section_keeps_defaults(self) -> None:
        config = parse_config({"serial": {"enabled": True}}, self.root)
        self.assertTrue(config.serial.enabled)
        self.assertIsNone(config.serial.port)
        self.assertEqual(config.serial.baud_rate, 115200)
        self.assertEqual(config.serial.timeout, 1.0)
        self.assertEqual(config.serial.startup_delay, 2.0)

        config = parse_config({"serial": {"port": "   "}}, self.root)
        self.assertIsNone(config.serial.port)

        config = parse_config({"serial": {"startup_delay": 0}}, self.root)
        self.assertEqual(config.serial.startup_delay, 0.0)

    def test_invalid_serial_settings_are_rejected(self) -> None:
        invalid_documents = [
            {"serial": []},
            {"serial": None},
            {"serial": {"speed": 115200}},
            {"serial": {"enabled": "yes"}},
            {"serial": {"enabled": 1}},
            {"serial": {"port": 5}},
            {"serial": {"port": []}},
            {"serial": {"baud_rate": 0}},
            {"serial": {"baud_rate": -1}},
            {"serial": {"baud_rate": "115200"}},
            {"serial": {"baud_rate": True}},
            {"serial": {"baud_rate": 4000001}},
            {"serial": {"timeout": 0}},
            {"serial": {"timeout": -0.5}},
            {"serial": {"timeout": "1"}},
            {"serial": {"timeout": True}},
            {"serial": {"timeout": 61}},
            {"serial": {"startup_delay": -0.5}},
            {"serial": {"startup_delay": "2"}},
            {"serial": {"startup_delay": True}},
            {"serial": {"startup_delay": 61}},
        ]
        for data in invalid_documents:
            with self.subTest(data=data):
                with self.assertRaises(ConfigurationError):
                    parse_config(data, self.root)

    def test_utf8_bom_from_windows_editor_is_accepted(self) -> None:
        path = self.root / "bom-config.json"
        path.write_text(
            json.dumps({"sleep": {"volume": 25}}),
            encoding="utf-8-sig",
        )

        config = load_config(path)

        self.assertEqual(config.sleep.volume, 25)

    def test_malformed_json_raises_configuration_error(self) -> None:
        path = self._write_config("{not valid json")

        with self.assertRaises(ConfigurationError):
            load_config(path)

    def test_directory_path_raises_configuration_error(self) -> None:
        with self.assertRaises(ConfigurationError):
            load_config(self.root)


if __name__ == "__main__":
    unittest.main()
