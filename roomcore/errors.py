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


class AudioError(RoomCoreError):
    """Base class for audio playback failures."""


class AudioUnavailableError(AudioError):
    """Raised when no usable audio backend is available."""


class AudioPlaybackError(AudioError):
    """Raised when the audio backend cannot play a track."""


class DeviceError(RoomCoreError):
    """Base class for serial device communication failures."""


class DeviceUnavailableError(DeviceError):
    """Raised when a serial device is disabled, missing, or disconnected."""


class DeviceTimeoutError(DeviceError):
    """Raised when a serial device does not respond within its timeout."""


class DeviceProtocolError(DeviceError):
    """Raised when a serial message or response is malformed or mismatched."""


class StateError(RoomCoreError):
    """Raised when persisted state cannot be read or written."""
