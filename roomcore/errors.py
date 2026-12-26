"""Application-level exceptions shared across RoomCore components."""


class RoomCoreError(Exception):
    """Base class for expected, user-facing RoomCore errors."""


class ConfigurationError(RoomCoreError):
    """Raised when configuration is malformed or invalid."""


class ModeError(RoomCoreError):
    """Base class for mode-related failures."""


class UnknownModeError(ModeError):
    """Raised when a requested mode is not registered."""


class ModeNotConfiguredError(ModeError):
    """Raised when a mode cannot run because its settings are incomplete."""


class AudioUnavailableError(RoomCoreError):
    """Raised when no usable audio backend is available."""


class StateError(RoomCoreError):
    """Raised when persisted state cannot be read or written."""
