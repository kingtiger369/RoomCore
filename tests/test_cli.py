import io
import json
import tempfile
import unittest
from pathlib import Path

from roomcore.cli import main
from roomcore.modules.wake import WAKE_VOLUME_CAP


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
        self.assertEqual(err, "error: Sleep mode has no track configured.\n")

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
