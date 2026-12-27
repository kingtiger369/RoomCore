"""Audio boundary used by the core engine."""

from abc import ABC, abstractmethod
from pathlib import Path


class AudioInterface(ABC):
    """Playback contract implemented by audio backends."""

    @abstractmethod
    def play(self, track: Path, volume: int) -> None:
        """Start *track* at *volume* (0-100), replacing any current playback.

        Concrete implementations must stop/replace any active track so the
        core engine does not need to know which audio backend is in use.
        Playback is one-shot: it must never loop or repeat.
        """
        raise NotImplementedError

    @abstractmethod
    def stop(self) -> None:
        """Stop any current playback and release its resources. Idempotent."""
        raise NotImplementedError

    @abstractmethod
    def is_playing(self) -> bool:
        """Return True while audio is still playing and clean up on finish."""
        raise NotImplementedError
