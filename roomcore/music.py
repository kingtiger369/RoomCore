"""Music folder scanning, format filtering, and random track selection."""

import random
from pathlib import Path
from typing import List, Optional

from roomcore.errors import ModeNotConfiguredError

SUPPORTED_AUDIO_EXTENSIONS = (".mp3", ".wav")
_SYSTEM_RANDOM = random.SystemRandom()


def is_supported_audio(path: Path) -> bool:
    """Return True if *path* is a file RoomCore can play (MP3 or WAV)."""
    candidate = Path(path)
    return candidate.is_file() and candidate.suffix.lower() in SUPPORTED_AUDIO_EXTENSIONS


def list_supported_tracks(directory: Path) -> List[Path]:
    """Return supported audio files directly inside *directory*, sorted by name."""
    folder = Path(directory)
    try:
        if not folder.is_dir():
            return []
        entries = list(folder.iterdir())
    except OSError:
        return []
    tracks = [entry for entry in entries if is_supported_audio(entry)]
    return sorted(tracks, key=lambda item: item.name.lower())


def select_random_track(
    mode: str,
    music_dir: Optional[Path],
    legacy_track: Optional[Path],
    rng: Optional[random.Random] = None,
) -> Path:
    """Pick one random folder track, falling back to a legacy ``track`` path.

    *mode* is the lowercase mode name (``sleep`` or ``wake``) used in errors.
    """
    title = mode.capitalize()
    if music_dir is not None:
        tracks = list_supported_tracks(music_dir)
        if tracks:
            chooser = rng if rng is not None else _SYSTEM_RANDOM
            return chooser.choice(tracks)

    if legacy_track is not None:
        if not legacy_track.is_file():
            raise ModeNotConfiguredError(
                "{0} track file was not found: {1}".format(title, legacy_track)
            )
        if legacy_track.suffix.lower() not in SUPPORTED_AUDIO_EXTENSIONS:
            raise ModeNotConfiguredError(
                "{0} track format is not supported (use MP3 or WAV): {1}".format(
                    title, legacy_track
                )
            )
        return legacy_track

    if music_dir is not None:
        raise ModeNotConfiguredError(
            "{0} music folder has no supported MP3 or WAV files: {1}".format(
                title, music_dir
            )
        )
    raise ModeNotConfiguredError("{0} mode has no track configured.".format(title))
