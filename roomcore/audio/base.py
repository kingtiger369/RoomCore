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
        """
        raise NotImplementedError
