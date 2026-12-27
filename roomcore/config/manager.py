"""Load, validate, and resolve RoomCore configuration."""

import datetime
import json
from collections.abc import Mapping as MappingABC
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from roomcore.core.models import MAX_VOLUME, MIN_VOLUME
from roomcore.errors import ConfigurationError

DEFAULT_CONFIG_FILENAME = "config.local.json"
DEFAULT_SLEEP_VOLUME = 30
DEFAULT_WAKE_VOLUME = 20
DEFAULT_SLEEP_TIME = datetime.time(20, 15)
DEFAULT_WAKE_TIME = datetime.time(4, 20)
DEFAULT_MUSIC_DIRNAME = "music"
DEFAULT_SERIAL_ENABLED = False
DEFAULT_SERIAL_BAUD_RATE = 115200
DEFAULT_SERIAL_TIMEOUT = 1.0
DEFAULT_SERIAL_STARTUP_DELAY = 2.0
MAX_SERIAL_BAUD_RATE = 4000000
MAX_SERIAL_TIMEOUT = 60.0
MAX_SERIAL_STARTUP_DELAY = 60.0
_ALLOWED_ROOT_KEYS = frozenset(("sleep", "wake", "serial"))
_ALLOWED_MODE_KEYS = frozenset(("track", "volume", "time", "music_dir"))
_ALLOWED_SERIAL_KEYS = frozenset(
    ("enabled", "port", "baud_rate", "timeout", "startup_delay")
)


@dataclass(frozen=True)
class ModeConfig:
    """Validated settings for one mode. An unconfigured track is ``None``."""

    track: Optional[Path] = None
    volume: int = MIN_VOLUME
    time: Optional[datetime.time] = None
    music_dir: Optional[Path] = None


@dataclass(frozen=True)
class SerialConfig:
    """Validated serial device settings; disabled and portless by default."""

    enabled: bool = DEFAULT_SERIAL_ENABLED
    port: Optional[str] = None
    baud_rate: int = DEFAULT_SERIAL_BAUD_RATE
    timeout: float = DEFAULT_SERIAL_TIMEOUT
    startup_delay: float = DEFAULT_SERIAL_STARTUP_DELAY


@dataclass(frozen=True)
class AppConfig:
    """Top-level configuration for Sleep, Wake, and optional serial device."""

    sleep: ModeConfig
    wake: ModeConfig
    serial: SerialConfig = field(default_factory=SerialConfig)


def default_music_dir(base_dir: Path, mode: str) -> Path:
    """Return the default music folder ``<base_dir>/music/<mode>``."""
    return (Path(base_dir) / DEFAULT_MUSIC_DIRNAME / mode).resolve(strict=False)


def default_config(base_dir: Optional[Path] = None) -> AppConfig:
    """Return a default configuration.

    When *base_dir* is given, default music folders are resolved beneath it.
    """
    sleep_music = default_music_dir(base_dir, "sleep") if base_dir is not None else None
    wake_music = default_music_dir(base_dir, "wake") if base_dir is not None else None
    return AppConfig(
        sleep=ModeConfig(
            track=None,
            volume=DEFAULT_SLEEP_VOLUME,
            time=DEFAULT_SLEEP_TIME,
            music_dir=sleep_music,
        ),
        wake=ModeConfig(
            track=None,
            volume=DEFAULT_WAKE_VOLUME,
            time=DEFAULT_WAKE_TIME,
            music_dir=wake_music,
        ),
        serial=SerialConfig(),
    )


def load_config(path: Path) -> AppConfig:
    """Load *path*, returning defaults only when the file does not exist."""
    config_path = Path(path).expanduser()
    if not config_path.exists():
        return default_config(config_path.resolve().parent)

    try:
        # utf-8-sig accepts UTF-8 with or without a byte-order mark.
        raw_text = config_path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ConfigurationError(
            "Could not read configuration file {0}: {1}".format(config_path, exc)
        )

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ConfigurationError(
            "Invalid JSON in configuration file {0}: {1}".format(config_path, exc)
        )

    return parse_config(data, config_path.resolve().parent)


def parse_config(data: Any, base_dir: Path) -> AppConfig:
    """Validate decoded JSON data and resolve paths against *base_dir*."""
    if not isinstance(data, MappingABC):
        raise ConfigurationError("Configuration root must be a JSON object.")

    unknown_root_keys = sorted(set(data.keys()) - _ALLOWED_ROOT_KEYS)
    if unknown_root_keys:
        raise ConfigurationError(
            "Unknown configuration key(s): {0}.".format(", ".join(unknown_root_keys))
        )

    defaults = default_config(base_dir)
    sleep_settings = (
        _parse_mode_section("sleep", data["sleep"], defaults.sleep, base_dir)
        if "sleep" in data
        else defaults.sleep
    )
    wake_settings = (
        _parse_mode_section("wake", data["wake"], defaults.wake, base_dir)
        if "wake" in data
        else defaults.wake
    )
    serial_settings = (
        _parse_serial_section(data["serial"], defaults.serial)
        if "serial" in data
        else defaults.serial
    )
    return AppConfig(
        sleep=sleep_settings, wake=wake_settings, serial=serial_settings
    )


def _parse_mode_section(
    mode: str, raw_section: Any, defaults: ModeConfig, base_dir: Path
) -> ModeConfig:
    if not isinstance(raw_section, MappingABC):
        raise ConfigurationError(
            "{0} configuration must be a JSON object.".format(mode.capitalize())
        )

    unknown_keys = sorted(set(raw_section.keys()) - _ALLOWED_MODE_KEYS)
    if unknown_keys:
        raise ConfigurationError(
            "Unknown {0} configuration key(s): {1}.".format(mode, ", ".join(unknown_keys))
        )

    track = (
        _parse_optional_path(mode, "track", raw_section["track"], base_dir)
        if "track" in raw_section
        else defaults.track
    )
    volume = (
        _parse_volume(mode, raw_section["volume"])
        if "volume" in raw_section
        else defaults.volume
    )
    scheduled_time = (
        _parse_time(mode, raw_section["time"])
        if "time" in raw_section
        else defaults.time
    )
    music_dir = (
        _parse_music_dir(mode, raw_section["music_dir"], base_dir)
        if "music_dir" in raw_section
        else defaults.music_dir
    )
    return ModeConfig(
        track=track, volume=volume, time=scheduled_time, music_dir=music_dir
    )


def _parse_optional_path(
    mode: str, field: str, raw_value: Any, base_dir: Path
) -> Optional[Path]:
    if raw_value is None:
        return None
    if not isinstance(raw_value, str):
        raise ConfigurationError(
            "{0} {1} must be a string or null.".format(mode.capitalize(), field)
        )

    value = raw_value.strip()
    if not value:
        return None

    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        candidate = Path(base_dir) / candidate
    return candidate.resolve(strict=False)


def _parse_music_dir(mode: str, raw_value: Any, base_dir: Path) -> Optional[Path]:
    """Parse an explicit music_dir; null/blank disables folder scanning."""
    return _parse_optional_path(mode, "music_dir", raw_value, base_dir)


def _parse_time(mode: str, raw_value: Any) -> datetime.time:
    if not isinstance(raw_value, str):
        raise ConfigurationError(
            "{0} time must be a string in HH:MM 24-hour format.".format(
                mode.capitalize()
            )
        )
    value = raw_value.strip()
    parts = value.split(":")
    if (
        len(parts) != 2
        or len(parts[0]) != 2
        or len(parts[1]) != 2
        or not parts[0].isdigit()
        or not parts[1].isdigit()
    ):
        raise ConfigurationError(
            "{0} time must be in HH:MM 24-hour format (got {1!r}).".format(
                mode.capitalize(), raw_value
            )
        )
    hour = int(parts[0])
    minute = int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ConfigurationError(
            "{0} time must be between 00:00 and 23:59.".format(mode.capitalize())
        )
    return datetime.time(hour, minute)


def _parse_serial_section(
    raw_section: Any, defaults: SerialConfig
) -> SerialConfig:
    if not isinstance(raw_section, MappingABC):
        raise ConfigurationError("Serial configuration must be a JSON object.")

    unknown_keys = sorted(set(raw_section.keys()) - _ALLOWED_SERIAL_KEYS)
    if unknown_keys:
        raise ConfigurationError(
            "Unknown serial configuration key(s): {0}.".format(
                ", ".join(unknown_keys)
            )
        )

    enabled = (
        _parse_serial_enabled(raw_section["enabled"])
        if "enabled" in raw_section
        else defaults.enabled
    )
    port = (
        _parse_serial_port(raw_section["port"])
        if "port" in raw_section
        else defaults.port
    )
    baud_rate = (
        _parse_serial_baud_rate(raw_section["baud_rate"])
        if "baud_rate" in raw_section
        else defaults.baud_rate
    )
    timeout = (
        _parse_serial_timeout(raw_section["timeout"])
        if "timeout" in raw_section
        else defaults.timeout
    )
    startup_delay = (
        _parse_serial_startup_delay(raw_section["startup_delay"])
        if "startup_delay" in raw_section
        else defaults.startup_delay
    )
    return SerialConfig(
        enabled=enabled,
        port=port,
        baud_rate=baud_rate,
        timeout=timeout,
        startup_delay=startup_delay,
    )


def _parse_serial_enabled(raw_enabled: Any) -> bool:
    if not isinstance(raw_enabled, bool):
        raise ConfigurationError("Serial enabled must be true or false.")
    return raw_enabled


def _parse_serial_port(raw_port: Any) -> Optional[str]:
    if raw_port is None:
        return None
    if not isinstance(raw_port, str):
        raise ConfigurationError("Serial port must be a string or null.")
    value = raw_port.strip()
    return value or None


def _parse_serial_baud_rate(raw_baud_rate: Any) -> int:
    if (
        isinstance(raw_baud_rate, bool)
        or not isinstance(raw_baud_rate, int)
        or not (1 <= raw_baud_rate <= MAX_SERIAL_BAUD_RATE)
    ):
        raise ConfigurationError(
            "Serial baud_rate must be an integer between 1 and {0}.".format(
                MAX_SERIAL_BAUD_RATE
            )
        )
    return raw_baud_rate


def _parse_serial_timeout(raw_timeout: Any) -> float:
    if (
        isinstance(raw_timeout, bool)
        or not isinstance(raw_timeout, (int, float))
        or not (0 < float(raw_timeout) <= MAX_SERIAL_TIMEOUT)
    ):
        raise ConfigurationError(
            "Serial timeout must be a number greater than 0 and at most {0}.".format(
                MAX_SERIAL_TIMEOUT
            )
        )
    return float(raw_timeout)


def _parse_serial_startup_delay(raw_delay: Any) -> float:
    if (
        isinstance(raw_delay, bool)
        or not isinstance(raw_delay, (int, float))
        or not (0 <= float(raw_delay) <= MAX_SERIAL_STARTUP_DELAY)
    ):
        raise ConfigurationError(
            "Serial startup_delay must be a number from 0 to {0}.".format(
                MAX_SERIAL_STARTUP_DELAY
            )
        )
    return float(raw_delay)


def _parse_volume(mode: str, raw_volume: Any) -> int:
    if isinstance(raw_volume, bool) or not isinstance(raw_volume, int):
        raise ConfigurationError(
            "{0} volume must be an integer between {1} and {2}.".format(
                mode.capitalize(), MIN_VOLUME, MAX_VOLUME
            )
        )
    if not (MIN_VOLUME <= raw_volume <= MAX_VOLUME):
        raise ConfigurationError(
            "{0} volume must be between {1} and {2}.".format(
                mode.capitalize(), MIN_VOLUME, MAX_VOLUME
            )
        )
    return raw_volume
