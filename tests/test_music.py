import random
import tempfile
import unittest
from pathlib import Path

from roomcore.config.manager import ModeConfig
from roomcore.errors import ModeNotConfiguredError
from roomcore.modules.sleep import SleepModule
from roomcore.modules.wake import WAKE_VOLUME_CAP, WakeModule
from roomcore.music import (
    is_supported_audio,
    list_supported_tracks,
    select_random_track,
)


class MusicSelectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp_dir.cleanup)
        self.root = Path(self._temp_dir.name)
        self.folder = self.root / "music"
        self.folder.mkdir()

    def _touch(self, name: str, content: bytes = b"audio") -> Path:
        path = self.folder / name
        path.write_bytes(content)
        return path

    def test_supported_formats_are_mp3_and_wav_case_insensitively(self) -> None:
        supported = [self._touch("a.mp3"), self._touch("B.WAV"), self._touch("c.Mp3")]
        unsupported = [
            self._touch("notes.txt"),
            self._touch("song.ogg"),
            self._touch("song.flac"),
        ]
        folder = self.folder / "nested.mp3"
        folder.mkdir()

        tracks = list_supported_tracks(self.folder)

        self.assertEqual(tracks, sorted(supported, key=lambda p: p.name.lower()))
        for path in supported:
            self.assertTrue(is_supported_audio(path))
        for path in unsupported + [folder, self.folder / "missing.mp3"]:
            self.assertFalse(is_supported_audio(path))

    def test_missing_or_empty_folder_returns_no_tracks(self) -> None:
        self.assertEqual(list_supported_tracks(self.folder), [])
        self.assertEqual(list_supported_tracks(self.root / "missing"), [])

    def test_random_selection_uses_rng_and_selects_one_track(self) -> None:
        tracks = [self._touch("one.mp3"), self._touch("two.wav"), self._touch("three.mp3")]

        selected = select_random_track(
            "sleep", self.folder, None, random.Random(1234)
        )

        self.assertIn(selected, tracks)
        self.assertEqual(selected.suffix, ".mp3" if selected.name != "two.wav" else ".wav")

    def test_selection_varies_with_rng_across_many_draws(self) -> None:
        for index in range(10):
            self._touch("track_{0:02d}.mp3".format(index))
        rng = random.Random(7)
        picks = {
            select_random_track("sleep", self.folder, None, rng)
            for _ in range(40)
        }
        self.assertGreater(len(picks), 1)
        self.assertTrue(picks.issubset(set(list_supported_tracks(self.folder))))

    def test_legacy_track_is_fallback_when_folder_has_no_supported_files(self) -> None:
        legacy = self.root / "legacy.mp3"
        legacy.write_bytes(b"legacy")
        self._touch("unsupported.txt")

        selected = select_random_track("wake", self.folder, legacy, random.Random(1))

        self.assertEqual(selected, legacy)

    def test_folder_takes_precedence_over_legacy_track(self) -> None:
        legacy = self.root / "legacy.mp3"
        legacy.write_bytes(b"legacy")
        folder_track = self._touch("folder.wav")

        selected = select_random_track("sleep", self.folder, legacy, random.Random(1))

        self.assertEqual(selected, folder_track)

    def test_empty_folder_without_legacy_track_raises_clear_error(self) -> None:
        with self.assertRaises(ModeNotConfiguredError) as context:
            select_random_track("sleep", self.folder, None)
        self.assertIn("no supported MP3 or WAV files", str(context.exception))

    def test_missing_or_unsupported_legacy_track_is_rejected(self) -> None:
        missing = self.root / "missing.mp3"
        with self.assertRaises(ModeNotConfiguredError):
            select_random_track("sleep", None, missing)

        bad = self.root / "legacy.ogg"
        bad.write_bytes(b"ogg")
        with self.assertRaises(ModeNotConfiguredError):
            select_random_track("sleep", None, bad)

    def test_modules_select_one_random_track_and_wake_caps_volume(self) -> None:
        self._touch("a.mp3")
        self._touch("b.wav")
        settings = ModeConfig(music_dir=self.folder, volume=100)

        sleep_plan = SleepModule(settings, rng=random.Random(3)).plan()
        wake_plan = WakeModule(settings, rng=random.Random(4)).plan()

        self.assertIn(sleep_plan.track, list_supported_tracks(self.folder))
        self.assertIn(wake_plan.track, list_supported_tracks(self.folder))
        self.assertEqual(sleep_plan.volume, 100)
        self.assertEqual(wake_plan.volume, WAKE_VOLUME_CAP)

    def test_modules_scan_folder_without_any_track_configuration(self) -> None:
        track = self._touch("fresh.mp3")
        settings = ModeConfig(track=None, music_dir=self.folder, volume=30)

        self.assertEqual(SleepModule(settings).plan().track, track)


if __name__ == "__main__":
    unittest.main()
