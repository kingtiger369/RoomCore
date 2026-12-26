"""POSIX (Linux/macOS) path conventions, kept behind the platform adapter."""

import os
from pathlib import Path
from typing import Mapping, Optional

from roomcore.platform.base import PlatformAdapter


class PosixPlatformAdapter(PlatformAdapter):
    """Use XDG_DATA_HOME when absolute, otherwise ~/.local/share."""

    def __init__(
        self,
        env: Optional[Mapping[str, str]] = None,
        home: Optional[Path] = None,
    ) -> None:
        self._env = os.environ if env is None else env
        self._home = Path.home() if home is None else Path(home)

    @property
    def name(self) -> str:
        return "posix"

    def user_data_dir(self, app_name: str = "RoomCore") -> Path:
        xdg_data_home = self._env.get("XDG_DATA_HOME")
        if xdg_data_home and Path(xdg_data_home).is_absolute():
            base = Path(xdg_data_home)
        else:
            base = self._home / ".local" / "share"
        return base / app_name.lower()
