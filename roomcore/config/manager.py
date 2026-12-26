"""Load, validate, and resolve RoomCore configuration."""

import json
from collections.abc import Mapping as MappingABC
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from roomcore.core.models import MAX_VOLUME, MIN_VOLUME
from roomcore.errors import ConfigurationError

DEFAULT_CONFIG_FILENAME = "config.local.json"
DEFAULT_SLEEP_VOLUME = 30
DEFAULT_WAKE_VOLUME = 20
_ALLOWED_ROOT_KEYS = frozenset(("sleep", "wake"))
_ALLOWED_MODE_KEYS = frozenset(("track", "volume"))


@dataclass(frozen=True)
class ModeConfig:
    """Validated settings for one mode. An unconfigured track is ``None``."""

    track: Optional[Path] = None
    volume: int = MIN_VOLUME


@dataclass(frozen=True)
class AppConfig:
    """Top-level configuration for the two supported modes."""

    sleep: ModeConfig
    wake: ModeConfig


def default_config() -> AppConfig:
    """Return an unconfigured default configuration."""
    return AppConfig(
        sleep=ModeConfig(track=None, volume=DEFAULT_SLEEP_VOLUME),
        wake=ModeConfig(track=None, volume=DEFAULT_WAKE_VOLUME),
    )


def load_config(path: Path) -> AppConfig:
    """Load *path*, returning defaults only when the file does not exist."""
    config_path = Path(path).expanduser()
    if not config_path.exists():
        return default_config()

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
    """Validate decoded JSON data and resolve relative tracks against *base_dir*."""
    if not isinstance(data, MappingABC):
        raise ConfigurationError("Configuration root must be a JSON object.")

    unknown_root_keys = sorted(set(data.keys()) - _ALLOWED_ROOT_KEYS)
    if unknown_root_keys:
        raise ConfigurationError(
            "Unknown configuration key(s): {0}.".format(", ".join(unknown_root_keys))
        )

    defaults = default_config()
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
    return AppConfig(sleep=sleep_settings, wake=wake_settings)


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
        _parse_track(mode, raw_section["track"], base_dir)
        if "track" in raw_section
        else defaults.track
    )
    volume = (
        _parse_volume(mode, raw_section["volume"])
        if "volume" in raw_section
        else defaults.volume
    )
    return ModeConfig(track=track, volume=volume)


def _parse_track(mode: str, raw_track: Any, base_dir: Path) -> Optional[Path]:
    if raw_track is None:
        return None
    if not isinstance(raw_track, str):
        raise ConfigurationError(
            "{0} track must be a string or null.".format(mode.capitalize())
        )

    value = raw_track.strip()
    if not value:
        return None

    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        candidate = Path(base_dir) / candidate
    return candidate.resolve(strict=False)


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
