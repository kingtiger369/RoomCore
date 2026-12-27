import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from roomcore.app import create_app
from roomcore.audio.base import AudioInterface
from roomcore.cli import build_parser, main
from roomcore.control import request_stop, stop_request_path
from roomcore.modules.wake import WAKE_VOLUME_CAP
from roomcore.state.store import AppState
from tests.test_serial_adapter import FakeFactory, FakeSerial, pong_line


class FakeCliAudio(AudioInterface):
    def __init__(self, stay_playing: bool = False, fail: bool = False) -> None:
        self.calls = []
        self.stop_calls = 0
        self.stay_playing = stay_playing
        self.fail = fail
        self.playing = False

    def play(self, track: Path, volume: int) -> None:
        self.calls.append((track, volume))
        if self.fail:
            from roomcore.errors import AudioPlaybackError

            raise AudioPlaybackError("simulated CLI playback failure")
        self.playing = self.stay_playing

    def stop(self) -> None:
        self.stop_calls += 1
        self.playing = False

    def is_playing(self) -> bool:
        return self.playing


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp_dir.cleanup)
        self.root = Path(self._temp_dir.name)
        self.config_path = self.root / "config.local.json"
        self.state_path = self.root / "state" / "state.json"

    def _run(self, *args: str):
        out = io.StringIO()
        err = io.StringIO()
        code = main(list(args), stdout=out, stderr=err)
        return code, out.getvalue(), err.getvalue()

    def _write_config(self, data) -> None:
        self.config_path.write_text(json.dumps(data), encoding="utf-8")

    def _make_config_file(self, data) -> Path:
        path = self.root / "custom-config.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def _make_track(self, name: str) -> Path:
        path = self.root / "audio" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"placeholder audio file for CLI tests")
        return path

    def test_no_command_prints_help(self) -> None:
        code, out, err = self._run()

        self.assertEqual(code, 0)
        self.assertIn("usage:", out)
        self.assertEqual(err, "")

    def test_status_without_config_reports_defaults_without_writing_state(self) -> None:
        code, out, err = self._run(
            "--config",
            str(self.root / "missing.json"),
            "--state",
            str(self.state_path),
            "status",
        )

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("Platform:", out)
        self.assertIn("Serial: enabled=no, port=not configured, baud=115200", out)
        self.assertIn("Active mode: none", out)
        self.assertIn("sleep: track=not configured", out)
        self.assertIn("wake: track=not configured", out)
        self.assertFalse(self.state_path.exists())

    def test_plan_sleep_prints_configured_track_and_volume(self) -> None:
        self._write_config(
            {"sleep": {"track": "audio/sleep.mp3", "volume": 35}}
        )
        track = self._make_track("sleep.mp3")

        code, out, err = self._run(
            "--config",
            str(self.config_path),
            "--state",
            str(self.state_path),
            "plan",
            "sleep",
        )

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("Mode: sleep\n", out)
        self.assertIn("Track: {0}\n".format(track.resolve()), out)
        self.assertIn("Volume: 35%\n", out)
        self.assertFalse(self.state_path.exists())

    def test_plan_wake_reports_capped_volume(self) -> None:
        self._write_config({"wake": {"track": "audio/wake.mp3", "volume": 95}})
        self._make_track("wake.mp3")

        code, out, err = self._run(
            "--config",
            str(self.config_path),
            "--state",
            str(self.state_path),
            "plan",
            "wake",
        )

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("Mode: wake\n", out)
        self.assertIn("Volume: {0}%\n".format(WAKE_VOLUME_CAP), out)

    def test_plan_without_configured_track_returns_clean_error(self) -> None:
        code, out, err = self._run(
            "--config",
            str(self.root / "missing.json"),
            "--state",
            str(self.state_path),
            "plan",
            "sleep",
        )

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("error: Sleep music folder has no supported", err)

    def _make_app(self, audio: AudioInterface, serial_factory=None):
        app = create_app(
            config_path=self.config_path,
            state_path=self.state_path,
            audio=audio,
            serial_factory=serial_factory,
        )
        return app

    def _run_with_app(self, app, *args: str):
        out = io.StringIO()
        err = io.StringIO()
        with patch("roomcore.cli.create_app", return_value=app):
            code = main(list(args), stdout=out, stderr=err)
        return code, out.getvalue(), err.getvalue()

    def test_help_lists_phase_two_and_device_commands(self) -> None:
        parser = build_parser()
        help_text = parser.format_help()
        for command in ("status", "plan", "start", "trigger", "stop", "device"):
            self.assertIn(command, help_text)
        test_args = parser.parse_args(["device", "test", "--port", "COM9"])
        self.assertEqual(test_args.device_command, "test")
        self.assertEqual(test_args.port, "COM9")
        status_args = parser.parse_args(["device", "status"])
        self.assertEqual(status_args.device_command, "status")
        self.assertIsNone(status_args.port)

    def test_device_status_reports_disabled_default_without_opening_port(self) -> None:
        self._write_config({})
        factory = FakeFactory()
        app = self._make_app(FakeCliAudio(), serial_factory=factory)

        code, out, err = self._run_with_app(app, "device", "status")

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("Serial enabled: no", out)
        self.assertIn("Port: not configured", out)
        self.assertIn("Baud rate: 115200", out)
        self.assertIn("Timeout: 1s", out)
        self.assertIn("Connection: disabled", out)
        self.assertEqual(factory.calls, [])
        self.assertFalse(self.state_path.exists())

    def test_device_test_reports_disabled_configuration_cleanly(self) -> None:
        self._write_config({})
        factory = FakeFactory()
        app = self._make_app(FakeCliAudio(), serial_factory=factory)

        code, out, err = self._run_with_app(app, "device", "test")

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("Serial device is disabled", err)
        self.assertEqual(factory.calls, [])

    def test_device_test_uses_configured_port_and_ping_protocol(self) -> None:
        self._write_config(
            {
                "serial": {
                    "enabled": True,
                    "port": "COM4",
                    "baud_rate": 57600,
                    "timeout": 0.25,
                    "startup_delay": 0.0,
                }
            }
        )
        serial_obj = FakeSerial([pong_line(1)])
        factory = FakeFactory([serial_obj])
        app = self._make_app(FakeCliAudio(), serial_factory=factory)

        code, out, err = self._run_with_app(app, "device", "test")

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("Pong OK: device=ESP32, id=1, type=pong", out)
        self.assertEqual(
            factory.calls,
            [
                {
                    "port": "COM4",
                    "baudrate": 57600,
                    "timeout": 0.25,
                    "write_timeout": 0.25,
                }
            ],
        )
        self.assertEqual(serial_obj.written, [b'{"type":"ping","id":1}\n'])
        self.assertTrue(serial_obj.closed)
        self.assertFalse(self.state_path.exists())

    def test_device_test_port_argument_overrides_config_and_enables_port(self) -> None:
        self._write_config(
            {
                "serial": {
                    "enabled": False,
                    "port": None,
                    "baud_rate": 57600,
                    "startup_delay": 0.0,
                }
            }
        )
        factory = FakeFactory([FakeSerial([pong_line(1)])])
        app = self._make_app(FakeCliAudio(), serial_factory=factory)

        code, out, err = self._run_with_app(
            app, "device", "test", "--port", " COM9 "
        )

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("Pong OK: device=ESP32, id=1", out)
        self.assertEqual(factory.calls[0]["port"], "COM9")
        self.assertEqual(factory.calls[0]["baudrate"], 57600)
        self.assertEqual(factory.calls[0]["timeout"], 1.0)

    def test_device_status_reports_connected_and_unavailable(self) -> None:
        self._write_config(
            {
                "serial": {
                    "enabled": True,
                    "port": "COM4",
                    "startup_delay": 0.0,
                }
            }
        )
        serial_obj = FakeSerial([pong_line(1)])
        app = self._make_app(FakeCliAudio(), serial_factory=FakeFactory([serial_obj]))

        code, out, err = self._run_with_app(app, "device", "status")

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("Serial enabled: yes", out)
        self.assertIn("Port: COM4", out)
        self.assertIn("Connection: connected (device=ESP32, id=1)", out)
        self.assertTrue(serial_obj.closed)

        app = self._make_app(FakeCliAudio(), serial_factory=FakeFactory(fail=True))
        code, out, err = self._run_with_app(app, "device", "status")
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        self.assertIn("Connection: unavailable", out)
        self.assertIn("COM4", out)

    def test_device_test_ignores_boot_noise_and_malformed_lines(self) -> None:
        self._write_config(
            {
                "serial": {
                    "enabled": True,
                    "port": "COM4",
                    "startup_delay": 2.0,
                }
            }
        )
        serial_obj = FakeSerial(
            [
                b"\r\n",
                b"ets Jun  8 2016 00:22:57\r\n",
                b"rst:0x1 (POWERON_RESET),boot:0x13\r\n",
                b"MicroPython v1.23 on 2024-01-01; ESP32 module\r\n",
                b"not-json\n",
                b'{"type":"pong","id":99,"device":"ESP32"}\n',
                pong_line(1),
            ]
        )
        app = self._make_app(
            FakeCliAudio(), serial_factory=FakeFactory([serial_obj])
        )

        with patch(
            "roomcore.devices.serial_adapter.time.sleep"
        ) as sleep_mock:
            code, out, err = self._run_with_app(app, "device", "test")

        sleep_mock.assert_called_once_with(2.0)
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("Pong OK: device=ESP32, id=1, type=pong", out)
        self.assertTrue(serial_obj.closed)

    def test_device_test_reports_timeout_and_malformed_response(self) -> None:
        self._write_config(
            {
                "serial": {
                    "enabled": True,
                    "port": "COM4",
                    "timeout": 0.05,
                    "startup_delay": 0.0,
                }
            }
        )
        timeout_serial = FakeSerial([])
        app = self._make_app(
            FakeCliAudio(), serial_factory=FakeFactory([timeout_serial])
        )

        code, out, err = self._run_with_app(app, "device", "test")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("Timed out", err)
        self.assertTrue(timeout_serial.closed)

        malformed_serial = FakeSerial(
            [b"booting...\n", b"not-json\n"]
        )
        app = self._make_app(
            FakeCliAudio(), serial_factory=FakeFactory([malformed_serial])
        )
        code, out, err = self._run_with_app(app, "device", "test")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("Timed out", err)
        self.assertTrue(malformed_serial.closed)

    def test_device_test_times_out_when_only_wrong_request_id_arrives(self) -> None:
        self._write_config(
            {
                "serial": {
                    "enabled": True,
                    "port": "COM4",
                    "timeout": 0.05,
                    "startup_delay": 0.0,
                }
            }
        )
        serial_obj = FakeSerial([pong_line(99)])
        app = self._make_app(
            FakeCliAudio(), serial_factory=FakeFactory([serial_obj])
        )

        code, out, err = self._run_with_app(app, "device", "test")

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("Timed out", err)
        self.assertTrue(serial_obj.closed)

    def test_status_reports_schedule_times_and_music_dirs(self) -> None:
        config = self._make_config_file(
            {"sleep": {"time": "21:30"}, "wake": {"time": "05:45"}}
        )
        code, out, err = self._run_with_app(
            create_app(
                config_path=config,
                state_path=self.state_path,
                audio=FakeCliAudio(),
            ),
            "status",
        )

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("time=21:30", out)
        self.assertIn("time=05:45", out)
        self.assertIn("music_dir={0}".format((self.root / "music" / "sleep").resolve()), out)
        self.assertIn("music_dir={0}".format((self.root / "music" / "wake").resolve()), out)

    def test_trigger_sleep_plays_one_track_once_and_finishes(self) -> None:
        self._write_config({"sleep": {"track": "audio/sleep.mp3", "volume": 35}})
        track = self._make_track("sleep.mp3")
        audio = FakeCliAudio()
        app = self._make_app(audio)

        code, out, err = self._run_with_app(app, "trigger", "sleep")

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(audio.calls, [(track.resolve(), 35)])
        self.assertIn("Playing sleep:", out)
        self.assertIn("Playback finished.", out)
        self.assertEqual(len(audio.calls), 1)
        self.assertIsNone(app.state.load().active_mode)

    def test_trigger_wake_enforces_volume_cap(self) -> None:
        self._write_config({"wake": {"track": "audio/wake.mp3", "volume": 95}})
        track = self._make_track("wake.mp3")
        audio = FakeCliAudio()
        app = self._make_app(audio)

        code, out, err = self._run_with_app(app, "trigger", "wake")

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(audio.calls, [(track.resolve(), WAKE_VOLUME_CAP)])
        self.assertIn("at {0}%".format(WAKE_VOLUME_CAP), out)

    def test_trigger_uses_random_supported_file_from_music_folder(self) -> None:
        self._write_config(
            {"sleep": {"music_dir": "my-sleep", "volume": 20}}
        )
        folder = self.root / "my-sleep"
        folder.mkdir()
        (folder / "a.mp3").write_bytes(b"a")
        (folder / "b.wav").write_bytes(b"b")
        (folder / "ignore.txt").write_bytes(b"x")
        audio = FakeCliAudio()
        app = self._make_app(audio)

        code, out, err = self._run_with_app(app, "trigger", "sleep")

        self.assertEqual(code, 0)
        self.assertEqual(len(audio.calls), 1)
        self.assertIn(audio.calls[0][0].name, ("a.mp3", "b.wav"))
        self.assertEqual(audio.calls[0][1], 20)

    def test_trigger_reports_empty_folder_and_playback_errors_cleanly(self) -> None:
        empty = self.root / "empty"
        empty.mkdir()
        self._write_config({"sleep": {"music_dir": "empty"}})
        app = self._make_app(FakeCliAudio())

        code, out, err = self._run_with_app(app, "trigger", "sleep")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("no supported MP3 or WAV files", err)

        self._write_config({"sleep": {"track": "audio/sleep.mp3"}})
        self._make_track("sleep.mp3")
        app = self._make_app(FakeCliAudio(fail=True))
        code, out, err = self._run_with_app(app, "trigger", "sleep")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("simulated CLI playback failure", err)

    def test_trigger_can_be_stopped_by_stop_request(self) -> None:
        self._write_config({"sleep": {"track": "audio/sleep.mp3"}})
        self._make_track("sleep.mp3")
        audio = FakeCliAudio(stay_playing=True)
        app = self._make_app(audio)

        def sleep_and_request_stop(seconds: float) -> None:
            request_stop(self.state_path)

        with patch("roomcore.cli.time.sleep", side_effect=sleep_and_request_stop):
            code, out, err = self._run_with_app(app, "trigger", "sleep")

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("Playback stopped.", out)
        self.assertEqual(audio.stop_calls, 1)
        self.assertIsNone(app.state.load().active_mode)

    def test_stop_writes_marker_and_clears_active_state(self) -> None:
        self._write_config({})
        audio = FakeCliAudio()
        app = self._make_app(audio)
        app.state.save(
            AppState(
                active_mode="sleep", last_triggered={"sleep": "2026-01-01"}
            )
        )

        code, out, err = self._run_with_app(app, "stop")

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("Stop requested.", out)
        self.assertEqual(audio.stop_calls, 1)
        self.assertTrue(stop_request_path(self.state_path).exists())
        self.assertIsNone(app.state.load().active_mode)

    def test_start_runs_scheduler_and_handles_interrupt(self) -> None:
        self._write_config({"sleep": {"time": "21:30"}, "wake": {"time": "05:45"}})
        audio = FakeCliAudio()
        app = self._make_app(audio)
        captured = {}

        class FakeScheduler:
            def __init__(self, **kwargs):
                captured.update(kwargs)

            def run_forever(self):
                raise KeyboardInterrupt

        with patch("roomcore.cli.Scheduler", FakeScheduler):
            code, out, err = self._run_with_app(app, "start")

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("Scheduler started", out)
        self.assertIn("Scheduler stopped.", out)
        self.assertEqual(audio.stop_calls, 1)
        self.assertEqual(
            captured["schedules"].keys(), {"sleep", "wake"}
        )
        self.assertEqual(captured["schedules"]["sleep"].strftime("%H:%M"), "21:30")
        self.assertEqual(captured["schedules"]["wake"].strftime("%H:%M"), "05:45")
        self.assertTrue(callable(captured["on_error"]))

    def test_malformed_config_returns_clean_error(self) -> None:
        self.config_path.write_text("{not valid json", encoding="utf-8")

        code, out, err = self._run(
            "--config",
            str(self.config_path),
            "--state",
            str(self.state_path),
            "status",
        )

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("error: Invalid JSON", err)


if __name__ == "__main__":
    unittest.main()
