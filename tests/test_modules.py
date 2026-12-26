import tempfile
import unittest
from pathlib import Path

from roomcore.config.manager import ModeConfig
from roomcore.errors import ConfigurationError, ModeNotConfiguredError
from roomcore.modules.sleep import SleepModule
from roomcore.modules.wake import WAKE_VOLUME_CAP, WakeModule


class ModuleTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp_dir.cleanup)
        self.root = Path(self._temp_dir.name)
        self.track = self.root / "track.mp3"
        self.track.write_bytes(b"placeholder audio file for planning tests")

    def test_sleep_plans_configured_track_and_volume(self) -> None:
        plan = SleepModule(ModeConfig(track=self.track, volume=45)).plan()

        self.assertEqual(plan.mode, "sleep")
        self.assertEqual(plan.track, self.track)
        self.assertEqual(plan.volume, 45)

    def test_wake_applies_volume_cap(self) -> None:
        for requested in (0, 10, WAKE_VOLUME_CAP, WAKE_VOLUME_CAP + 1, 100):
            with self.subTest(requested=requested):
                plan = WakeModule(
                    ModeConfig(track=self.track, volume=requested)
                ).plan()

                self.assertEqual(plan.mode, "wake")
                self.assertEqual(plan.track, self.track)
                self.assertEqual(plan.volume, min(requested, WAKE_VOLUME_CAP))

    def test_wake_cap_is_conservative(self) -> None:
        self.assertGreater(WAKE_VOLUME_CAP, 0)
        self.assertLessEqual(WAKE_VOLUME_CAP, 30)

    def test_missing_track_configuration_is_rejected(self) -> None:
        for module_class in (SleepModule, WakeModule):
            with self.subTest(module=module_class.__name__):
                with self.assertRaises(ModeNotConfiguredError):
                    module_class(ModeConfig(track=None, volume=20)).plan()

    def test_missing_track_file_is_rejected(self) -> None:
        missing = self.root / "missing.mp3"
        for module_class in (SleepModule, WakeModule):
            with self.subTest(module=module_class.__name__):
                with self.assertRaises(ModeNotConfiguredError):
                    module_class(ModeConfig(track=missing, volume=20)).plan()

    def test_out_of_range_volumes_are_rejected_by_modules(self) -> None:
        for module_class in (SleepModule, WakeModule):
            for volume in (-1, 101):
                with self.subTest(module=module_class.__name__, volume=volume):
                    with self.assertRaises(ConfigurationError):
                        module_class(
                            ModeConfig(track=self.track, volume=volume)
                        ).plan()


if __name__ == "__main__":
    unittest.main()
