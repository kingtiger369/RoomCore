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

    def _make_app(self, audio: AudioInterface):
        app = create_app(
            config_path=self.config_path,
            state_path=self.state_path,
            audio=audio,
        )
        return app

    def _run_with_app(self, app, *args: str):
        out = io.StringIO()
        err = io.StringIO()
        with patch("roomcore.cli.create_app", return_value=app):
            code = main(list(args), stdout=out, stderr=err)
        return code, out.getvalue(), err.getvalue()

    def test_help_lists_phase_two_commands(self) -> None:
        help_text = build_parser().format_help()
        for command in ("status", "plan", "start", "trigger", "stop"):
            self.assertIn(command, help_text)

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
