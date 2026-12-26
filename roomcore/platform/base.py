"""Platform adapter boundary."""

from abc import ABC, abstractmethod
from pathlib import Path


class PlatformAdapter(ABC):
    """Operations that differ between operating systems."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Short, stable platform identifier for diagnostics."""
        raise NotImplementedError

    @abstractmethod
    def user_data_dir(self, app_name: str = "RoomCore") -> Path:
        """Return the conventional per-user data directory for *app_name*."""
        raise NotImplementedError
