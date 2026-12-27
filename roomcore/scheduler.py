"""Daily Sleep/Wake scheduler: one-shot triggers, dedupe, and missed events."""

import datetime
import time as time_module
from typing import Callable, Dict, List, Mapping, Optional

from roomcore.control import consume_stop_request
from roomcore.core.engine import CoreEngine
from roomcore.errors import RoomCoreError
from roomcore.state.store import AppState, StateStore

DEFAULT_POLL_INTERVAL = 1.0
DEFAULT_GRACE_PERIOD = datetime.timedelta(minutes=1)


def next_occurrence(at: datetime.time, after: datetime.datetime) -> datetime.datetime:
    """Return the next scheduled local datetime strictly after *after*."""
    candidate = datetime.datetime.combine(after.date(), at)
    if candidate <= after:
        candidate += datetime.timedelta(days=1)
    return candidate


class Scheduler:
    """Run daily events for modes, playing at most one track per event.

    On start, each mode's next occurrence is the first scheduled time strictly
    after startup, so events missed while the process was not running are
    never replayed. If the running process stalls past an event by more than
    *grace_period*, that event is skipped rather than played late.
    """

    def __init__(
        self,
        engine: CoreEngine,
        state: StateStore,
        schedules: Mapping[str, datetime.time],
        clock: Optional[Callable[[], datetime.datetime]] = None,
        sleep: Optional[Callable[[float], None]] = None,
        poll_interval: float = DEFAULT_POLL_INTERVAL,
        grace_period: datetime.timedelta = DEFAULT_GRACE_PERIOD,
        on_error: Optional[Callable[[str, Exception], None]] = None,
    ) -> None:
        self._engine = engine
        self._state = state
        self._schedules: Dict[str, datetime.time] = dict(schedules)
        self._clock = clock if clock is not None else datetime.datetime.now
        self._sleep = sleep if sleep is not None else time_module.sleep
        self._poll_interval = poll_interval
        self._grace_period = grace_period
        self._on_error = on_error
        self._next_due: Dict[str, datetime.datetime] = {}
        self._started = False

    def start(self, now: Optional[datetime.datetime] = None) -> None:
        """Arm the next occurrence for each mode strictly after *now*."""
        current = self._clock() if now is None else now
        self._next_due = {
            mode: next_occurrence(at, current)
            for mode, at in self._schedules.items()
        }
        self._started = True
        consume_stop_request(self._state.path)

    def tick(self, now: Optional[datetime.datetime] = None) -> List[str]:
        """Process due events and playback completion once; return played modes."""
        if not self._started:
            self.start(now)
        current = self._clock() if now is None else now
        triggered: List[str] = []

        if consume_stop_request(self._state.path):
            try:
                self._engine.stop()
            except Exception as exc:
                self._report("stop", exc)
            return triggered

        due_modes = [
            mode for mode, due_at in self._next_due.items() if current >= due_at
        ]
        due_modes.sort(key=lambda item: (self._next_due[item], item))
        for mode in due_modes:
            due_at = self._next_due[mode]
            at = self._schedules[mode]
            if current - due_at <= self._grace_period:
                self._next_due[mode] = next_occurrence(at, due_at)
                if self._trigger(mode, due_at.date()):
                    triggered.append(mode)
            else:
                # Skip stale events entirely and jump to the next future slot.
                self._next_due[mode] = next_occurrence(at, current)

        self._poll_playback_completion()
        return triggered

    def run_forever(self) -> None:
        """Run the scheduler loop until interrupted or stopped externally."""
        self.start()
        while True:
            self.tick()
            self._sleep(self._poll_interval)

    def _trigger(self, mode: str, scheduled_date: datetime.date) -> bool:
        date_text = scheduled_date.isoformat()
        try:
            current = self._state.load()
            if current.last_triggered.get(mode) == date_text:
                return False
            updated = dict(current.last_triggered)
            updated[mode] = date_text
            self._state.save(
                AppState(active_mode=current.active_mode, last_triggered=updated)
            )
        except Exception as exc:
            self._report(mode, exc)
            return False

        try:
            self._engine.activate(mode)
            return True
        except Exception as exc:
            self._report(mode, exc)
            return False

    def _poll_playback_completion(self) -> None:
        try:
            current = self._state.load()
            if current.active_mode is not None and not self._engine.is_playing():
                self._engine.complete_playback()
        except RoomCoreError as exc:
            self._report("playback", exc)

    def _report(self, mode: str, exc: Exception) -> None:
        if self._on_error is not None:
            self._on_error(mode, exc)
