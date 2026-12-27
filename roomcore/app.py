"""Application composition root: wires concrete components together."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from roomcore.audio.base import AudioInterface
from roomcore.audio.factory import create_audio_backend
from roomcore.config.manager import (
    DEFAULT_CONFIG_FILENAME,
    AppConfig,
    load_config,
)
from roomcore.core.engine import CoreEngine
from roomcore.devices.serial_adapter import SerialDevice
from roomcore.events.bus import EventBus
from roomcore.modules.sleep import SleepModule
from roomcore.modules.wake import WakeModule
from roomcore.platform.base import PlatformAdapter
from roomcore.platform.factory import create_platform_adapter
from roomcore.state.store import StateStore


@dataclass(frozen=True)
class RoomCoreApp:
    """Wired application components for one process."""

    platform: PlatformAdapter
    config_path: Path
    config: AppConfig
    state: StateStore
    events: EventBus
    engine: CoreEngine
    device: SerialDevice


def create_app(
    config_path: Optional[Path] = None,
    state_path: Optional[Path] = None,
    audio: Optional[AudioInterface] = None,
    platform: Optional[PlatformAdapter] = None,
    serial_factory: Optional[Callable[..., Any]] = None,
) -> RoomCoreApp:
    """Build the object graph; only configuration is read here."""
    adapter = platform if platform is not None else create_platform_adapter()
    resolved_config_path = (
        Path(config_path).expanduser()
        if config_path is not None
        else Path.cwd() / DEFAULT_CONFIG_FILENAME
    )
    config = load_config(resolved_config_path)

    store = StateStore(
        Path(state_path).expanduser()
        if state_path is not None
        else adapter.user_data_dir() / "state.json"
    )
    events = EventBus()
    engine = CoreEngine(
        modules={
            "sleep": SleepModule(config.sleep),
            "wake": WakeModule(config.wake),
        },
        audio=audio if audio is not None else create_audio_backend(),
        state=store,
        events=events,
    )
    return RoomCoreApp(
        platform=adapter,
        config_path=resolved_config_path,
        config=config,
        state=store,
        events=events,
        engine=engine,
        device=SerialDevice(config.serial, serial_factory=serial_factory),
    )
