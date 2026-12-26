"""Select the platform adapter for the running operating system."""

import os

from roomcore.platform.base import PlatformAdapter
from roomcore.platform.posix import PosixPlatformAdapter
from roomcore.platform.windows import WindowsPlatformAdapter


def create_platform_adapter() -> PlatformAdapter:
    """Return the adapter matching the current host."""
    if os.name == "nt":
        return WindowsPlatformAdapter()
    return PosixPlatformAdapter()
