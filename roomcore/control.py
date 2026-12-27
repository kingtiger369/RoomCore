"""Small cross-process control markers stored next to the state file."""

from pathlib import Path
from typing import Optional


def stop_request_path(state_path: Path) -> Path:
    """Return the stop-request marker path associated with *state_path*."""
    path = Path(state_path)
    return path.with_name(path.name + ".stop")


def request_stop(state_path: Path) -> None:
    """Ask any running scheduler/trigger loop to stop current playback."""
    marker = stop_request_path(state_path)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("stop\n", encoding="utf-8")


def consume_stop_request(state_path: Path) -> bool:
    """Remove and report whether a stop request was pending."""
    marker = stop_request_path(state_path)
    try:
        marker.unlink()
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


def discard_stop_request(state_path: Optional[Path]) -> None:
    """Discard a stale stop request before starting new playback loops."""
    if state_path is not None:
        consume_stop_request(state_path)
