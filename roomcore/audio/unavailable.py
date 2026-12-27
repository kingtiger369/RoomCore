"""Disabled audio adapter for platforms without a supported backend."""

from pathlib import Path

from roomcore.audio.base import AudioInterface
from roomcore.errors import AudioUnavailableError


class UnavailableAudioInterface(AudioInterface):
    """Explicit placeholder used when no audio backend is available."""

    def play(self, track: Path, volume: int) -> None:
        raise AudioUnavailableError(
            "No audio backend is available on this platform."
        )

    def stop(self) -> None:
        return None

    def is_playing(self) -> bool:
        return False
