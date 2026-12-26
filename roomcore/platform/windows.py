"""Windows path conventions, kept behind the platform adapter."""

import os
from pathlib import Path
from typing import Mapping, Optional

from roomcore.platform.base import PlatformAdapter


class WindowsPlatformAdapter(PlatformAdapter):
    """Use LOCALAPPDATA with a conservative home-directory fallback."""

    def __init__(
        self,
        env: Optional[Mapping[str, str]] = None,
        home: Optional[Path] = None,
    ) -> None:
        self._env = os.environ if env is None else env
        self._home = Path.home() if home is None else Path(home)

    @property
    def name(self) -> str:
        return "windows"

    def user_data_dir(self, app_name: str = "RoomCore") -> Path:
        local_app_data = self._env.get("LOCALAPPDATA")
        base = (
            Path(local_app_data)
            if local_app_data
            else self._home / "AppData" / "Local"
        )
        return base / app_name
