"""Contract implemented by automation mode modules."""

from abc import ABC, abstractmethod

from roomcore.core.models import PlaybackPlan


class ModeModule(ABC):
    """A mode that validates its settings and describes desired playback."""

    mode: str

    @abstractmethod
    def plan(self) -> PlaybackPlan:
        """Return the playback action for this mode or raise a RoomCoreError."""
        raise NotImplementedError
