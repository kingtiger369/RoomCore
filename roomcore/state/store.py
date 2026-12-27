"""JSON-backed, atomically written persistence for small runtime state."""

import datetime
import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

from roomcore.errors import StateError

STATE_VERSION = 1


@dataclass(frozen=True)
class AppState:
    """State that survives a process restart."""

    active_mode: Optional[str] = None
    last_triggered: Dict[str, str] = field(default_factory=dict)


class StateStore:
    """Read and write :class:`AppState` at a caller-selected path."""

    def __init__(self, path: Path) -> None:
        self._path = Path(path).expanduser()

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> AppState:
        if not self._path.exists():
            return AppState()

        try:
            raw_text = self._path.read_text(encoding="utf-8")
        except OSError as exc:
            raise StateError(
                "Could not read state file {0}: {1}".format(self._path, exc)
            )

        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise StateError(
                "State file {0} is not valid JSON: {1}".format(self._path, exc)
            )

        if not isinstance(data, dict):
            raise StateError(
                "State file {0} must contain a JSON object.".format(self._path)
            )

        version = data.get("version")
        if (
            isinstance(version, bool)
            or not isinstance(version, int)
            or version != STATE_VERSION
        ):
            raise StateError(
                "State file {0} has an unsupported version.".format(self._path)
            )

        active_mode = data.get("active_mode")
        if active_mode is not None and (
            not isinstance(active_mode, str) or not active_mode.strip()
        ):
            raise StateError(
                "State file {0} has an invalid active_mode.".format(self._path)
            )

        raw_last_triggered = data.get("last_triggered", {})
        last_triggered = self._validate_last_triggered(raw_last_triggered)
        return AppState(active_mode=active_mode, last_triggered=last_triggered)

    def save(self, state: AppState) -> None:
        active_mode = state.active_mode
        if active_mode is not None and (
            not isinstance(active_mode, str) or not active_mode.strip()
        ):
            raise StateError("active_mode must be a non-empty string or None.")
        last_triggered = self._validate_last_triggered(state.last_triggered)

        payload: Dict[str, Any] = {
            "version": STATE_VERSION,
            "active_mode": active_mode,
        }
        if last_triggered:
            payload["last_triggered"] = dict(sorted(last_triggered.items()))
        parent = self._path.parent
        temp_path: Optional[Path] = None
        try:
            parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(
                prefix=self._path.name + ".", suffix=".tmp", dir=str(parent)
            )
            temp_path = Path(temp_name)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2, sort_keys=True)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(str(temp_path), str(self._path))
            temp_path = None
        except OSError as exc:
            raise StateError(
                "Could not write state file {0}: {1}".format(self._path, exc)
            )
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink()
                except OSError:
                    pass

    @staticmethod
    def _validate_last_triggered(raw: Any) -> Dict[str, str]:
        if not isinstance(raw, dict):
            raise StateError("last_triggered must be a JSON object.")
        result: Dict[str, str] = {}
        for mode, date_text in raw.items():
            if not isinstance(mode, str) or not mode.strip():
                raise StateError("last_triggered keys must be non-empty strings.")
            if not isinstance(date_text, str):
                raise StateError(
                    "last_triggered values must be YYYY-MM-DD date strings."
                )
            try:
                datetime.date.fromisoformat(date_text)
            except ValueError:
                raise StateError(
                    "last_triggered values must be YYYY-MM-DD date strings."
                ) from None
            result[mode] = date_text
        return result
