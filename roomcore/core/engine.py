"""Core orchestration for RoomCore modes."""

from typing import Dict, Mapping, Tuple

from roomcore.audio.base import AudioInterface
from roomcore.core.models import PlaybackPlan
from roomcore.errors import UnknownModeError
from roomcore.events.bus import Event, EventBus
from roomcore.modules.base import ModeModule
from roomcore.state.store import AppState, StateStore

MODE_ACTIVATION_REQUESTED = "mode.activation.requested"
MODE_ACTIVATED = "mode.activated"
MODE_ACTIVATION_FAILED = "mode.activation.failed"
PLAYBACK_COMPLETED = "playback.completed"
PLAYBACK_STOPPED = "playback.stopped"


class CoreEngine:
    """Coordinate mode modules, audio, persisted state, and events."""

    def __init__(
        self,
        modules: Mapping[str, ModeModule],
        audio: AudioInterface,
        state: StateStore,
        events: EventBus,
    ) -> None:
        self._modules: Dict[str, ModeModule] = dict(modules)
        self._audio = audio
        self._state = state
        self._events = events

    @property
    def modes(self) -> Tuple[str, ...]:
        """Names of registered modes in sorted order."""
        return tuple(sorted(self._modules))

    def plan(self, mode: str) -> PlaybackPlan:
        """Validate *mode* and describe its playback without side effects."""
        return self._module_for(mode).plan()

    def activate(self, mode: str) -> PlaybackPlan:
        """Start *mode* via the audio boundary, then persist the active mode."""
        plan = self.plan(mode)
        self._events.publish(
            Event(MODE_ACTIVATION_REQUESTED, {"mode": plan.mode})
        )

        try:
            self._audio.play(plan.track, plan.volume)
        except Exception as exc:
            self._publish_failure(plan, exc)
            raise

        try:
            current = self._state.load()
            self._state.save(
                AppState(
                    active_mode=plan.mode,
                    last_triggered=dict(current.last_triggered),
                )
            )
        except Exception as exc:
            self._publish_failure(plan, exc)
            raise

        self._events.publish(
            Event(
                MODE_ACTIVATED,
                {
                    "mode": plan.mode,
                    "track": str(plan.track),
                    "volume": plan.volume,
                },
            )
        )
        return plan

    def stop(self) -> None:
        """Stop any active playback and record that nothing is active."""
        self._audio.stop()
        current = self._state.load()
        active_mode = current.active_mode
        if active_mode is not None:
            self._state.save(
                AppState(
                    active_mode=None,
                    last_triggered=dict(current.last_triggered),
                )
            )
        self._events.publish(Event(PLAYBACK_STOPPED, {"mode": active_mode}))

    def is_playing(self) -> bool:
        """Return True while the audio backend reports active playback."""
        return self._audio.is_playing()

    def complete_playback(self) -> None:
        """Clear the active mode once a one-shot playback has finished."""
        current = self._state.load()
        active_mode = current.active_mode
        if active_mode is None:
            return
        self._state.save(
            AppState(
                active_mode=None,
                last_triggered=dict(current.last_triggered),
            )
        )
        self._events.publish(Event(PLAYBACK_COMPLETED, {"mode": active_mode}))

    def _module_for(self, mode: str) -> ModeModule:
        try:
            return self._modules[mode]
        except KeyError:
            raise UnknownModeError("Unknown mode: {0}".format(mode)) from None

    def _publish_failure(self, plan: PlaybackPlan, exc: Exception) -> None:
        self._events.publish(
            Event(
                MODE_ACTIVATION_FAILED,
                {"mode": plan.mode, "error": str(exc)},
            )
        )
