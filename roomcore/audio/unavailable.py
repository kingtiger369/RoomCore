"""Disabled audio adapter used until a backend is evaluated and selected."""

from pathlib import Path

from roomcore.audio.base import AudioInterface
from roomcore.errors import AudioUnavailableError


class UnavailableAudioInterface(AudioInterface):
    """Explicit placeholder: the initial scaffold never plays audio."""

    def play(self, track: Path, volume: int) -> None:
        raise AudioUnavailableError(
            "No audio backend is configured. Audio playback is intentionally "
            "disabled in this development phase."
        )
