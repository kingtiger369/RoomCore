"""Shared core data models and volume bounds."""

from dataclasses import dataclass
from pathlib import Path

MIN_VOLUME = 0
MAX_VOLUME = 100


@dataclass(frozen=True)
class PlaybackPlan:
    """Concrete playback action requested by a mode module."""

    mode: str
    track: Path
    volume: int
