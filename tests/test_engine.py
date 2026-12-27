import tempfile
import unittest
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from roomcore.audio.base import AudioInterface
from roomcore.config.manager import ModeConfig
from roomcore.core.engine import (
    MODE_ACTIVATED,
    MODE_ACTIVATION_FAILED,
    MODE_ACTIVATION_REQUESTED,
    PLAYBACK_COMPLETED,
    PLAYBACK_STOPPED,
    CoreEngine,
)
from roomcore.errors import AudioUnavailableError, StateError, UnknownModeError
from roomcore.events.bus import Event, EventBus
from roomcore.modules.sleep import SleepModule
from roomcore.modules.wake import WAKE_VOLUME_CAP, WakeModule
from roomcore.state.store import AppState, StateStore


class RecordingAudio(AudioInterface):
    def __init__(
        self,
        fail: bool = False,
        on_play: Optional[Callable[[], None]] = None,
    ) -> None:
        self.calls: List[Tuple[Path, int]] = []
        self.fail = fail
        self.on_play = on_play
        self.stop_calls = 0
        self.playing = False

    def play(self, track: Path, volume: int) -> None:
        self.calls.append((track, volume))
        if self.on_play is not None:
            self.on_play()
        if self.fail:
            raise AudioUnavailableError("simulated audio failure")
        self.playing = True

    def stop(self) -> None:
        self.stop_calls += 1
        self.playing = False

    def is_playing(self) -> bool:
        return self.playing


class FailingStateStore(StateStore):
    def save(self, state: AppState) -> None:
        raise StateError("simulated state failure")


class EngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp_dir.cleanup)
        self.root = Path(self._temp_dir.name)
        self.sleep_track = self._make_track("sleep.mp3")
        self.wake_track = self._make_track("wake.mp3")

    def _make_track(self, name: str) -> Path:
        path = self.root / "audio" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"placeholder audio file for engine tests")
        return path

    def _make_engine(
        self,
        audio: Optional[AudioInterface] = None,
        state: Optional[StateStore] = None,
    ) -> Tuple[CoreEngine, RecordingAudio, StateStore, List[Event]]:
        actual_audio = audio if audio is not None else RecordingAudio()
        actual_state = state if state is not None else StateStore(self.root / "state" / "state.json")
        bus = EventBus()
        events: List[Event] = []
        for name in (
            MODE_ACTIVATION_REQUESTED,
            MODE_ACTIVATED,
            MODE_ACTIVATION_FAILED,
        ):
            bus.subscribe(name, events.append)
        engine = CoreEngine(
            modules={
                "sleep": SleepModule(ModeConfig(track=self.sleep_track, volume=30)),
                "wake": WakeModule(ModeConfig(track=self.wake_track, volume=100)),
            },
            audio=actual_audio,
            state=actual_state,
            events=bus,
        )
        return engine, actual_audio, actual_state, events

    def test_plan_is_side_effect_free_and_wake_volume_is_capped(self) -> None:
        engine, audio, state, events = self._make_engine()

        plan = engine.plan("wake")

        self.assertEqual(plan.mode, "wake")
        self.assertEqual(plan.track, self.wake_track)
        self.assertEqual(plan.volume, WAKE_VOLUME_CAP)
        self.assertEqual(engine.modes, ("sleep", "wake"))
        self.assertEqual(audio.calls, [])
        self.assertFalse(state.path.exists())
        self.assertEqual(events, [])

    def test_activate_plays_audio_then_persists_state_and_publishes_events(self) -> None:
        timeline: List[Tuple[str, bool]] = []
        store = StateStore(self.root / "state" / "state.json")
        audio = RecordingAudio(
            on_play=lambda: timeline.append(("play", store.path.exists()))
        )
        bus = EventBus()
        bus.subscribe(
            MODE_ACTIVATION_REQUESTED,
            lambda event: timeline.append(("requested", store.path.exists())),
        )
        bus.subscribe(
            MODE_ACTIVATED,
            lambda event: timeline.append(("activated", store.path.exists())),
        )
        events: List[Event] = []
        for name in (
            MODE_ACTIVATION_REQUESTED,
            MODE_ACTIVATED,
            MODE_ACTIVATION_FAILED,
        ):
            bus.subscribe(name, events.append)
        engine = CoreEngine(
            modules={
                "sleep": SleepModule(ModeConfig(track=self.sleep_track, volume=30)),
                "wake": WakeModule(ModeConfig(track=self.wake_track, volume=100)),
            },
            audio=audio,
            state=store,
            events=bus,
        )

        plan = engine.activate("wake")

        self.assertEqual(plan.volume, WAKE_VOLUME_CAP)
        self.assertEqual(audio.calls, [(self.wake_track, WAKE_VOLUME_CAP)])
        self.assertEqual(
            timeline,
            [("requested", False), ("play", False), ("activated", True)],
        )
        self.assertEqual(
            [event.name for event in events],
            [MODE_ACTIVATION_REQUESTED, MODE_ACTIVATED],
        )
        self.assertEqual(events[-1].payload["mode"], "wake")
        self.assertEqual(events[-1].payload["volume"], WAKE_VOLUME_CAP)
        self.assertEqual(store.load(), AppState(active_mode="wake"))

    def test_audio_failure_does_not_persist_state_and_publishes_failure(self) -> None:
        audio = RecordingAudio(fail=True)
        engine, audio, state, events = self._make_engine(audio=audio)

        with self.assertRaises(AudioUnavailableError):
            engine.activate("sleep")

        self.assertEqual(audio.calls, [(self.sleep_track, 30)])
        self.assertFalse(state.path.exists())
        self.assertIsNone(state.load().active_mode)
        self.assertEqual(
            [event.name for event in events],
            [MODE_ACTIVATION_REQUESTED, MODE_ACTIVATION_FAILED],
        )
        self.assertEqual(events[-1].payload["mode"], "sleep")
        self.assertEqual(events[-1].payload["error"], "simulated audio failure")

    def test_state_failure_publishes_failure_after_audio_started(self) -> None:
        state = FailingStateStore(self.root / "state" / "state.json")
        engine, audio, state, events = self._make_engine(state=state)

        with self.assertRaises(StateError):
            engine.activate("sleep")

        self.assertEqual(audio.calls, [(self.sleep_track, 30)])
        self.assertEqual(
            [event.name for event in events],
            [MODE_ACTIVATION_REQUESTED, MODE_ACTIVATION_FAILED],
        )
        self.assertEqual(events[-1].payload["error"], "simulated state failure")

    def test_activation_preserves_last_triggered_state(self) -> None:
        state = StateStore(self.root / "state" / "state.json")
        state.save(AppState(last_triggered={"sleep": "2026-01-01"}))
        engine, audio, state, events = self._make_engine(state=state)

        engine.activate("wake")

        loaded = state.load()
        self.assertEqual(loaded.active_mode, "wake")
        self.assertEqual(loaded.last_triggered, {"sleep": "2026-01-01"})
        self.assertIs(audio.playing, True)

    def test_is_playing_delegates_to_audio(self) -> None:
        engine, audio, state, events = self._make_engine()
        self.assertFalse(engine.is_playing())
        engine.activate("sleep")
        self.assertTrue(engine.is_playing())
        audio.playing = False
        self.assertFalse(engine.is_playing())

    def test_stop_stops_audio_clears_active_mode_and_publishes(self) -> None:
        events_all = []
        audio = RecordingAudio()
        state = StateStore(self.root / "state" / "state.json")
        bus = EventBus()
        bus.subscribe(PLAYBACK_STOPPED, events_all.append)
        engine = CoreEngine(
            modules={
                "sleep": SleepModule(ModeConfig(track=self.sleep_track, volume=30)),
                "wake": WakeModule(ModeConfig(track=self.wake_track, volume=100)),
            },
            audio=audio,
            state=state,
            events=bus,
        )
        state.save(
            AppState(
                active_mode="sleep",
                last_triggered={"sleep": "2026-01-01"},
            )
        )

        engine.stop()

        self.assertEqual(audio.stop_calls, 1)
        self.assertEqual(
            state.load(),
            AppState(active_mode=None, last_triggered={"sleep": "2026-01-01"}),
        )
        self.assertEqual(len(events_all), 1)
        self.assertEqual(events_all[0].payload["mode"], "sleep")
        engine.stop()
        self.assertEqual(len(events_all), 2)

    def test_complete_playback_clears_active_mode_once(self) -> None:
        events_all = []
        audio = RecordingAudio()
        state = StateStore(self.root / "state" / "state.json")
        bus = EventBus()
        bus.subscribe(PLAYBACK_COMPLETED, events_all.append)
        engine = CoreEngine(
            modules={
                "sleep": SleepModule(ModeConfig(track=self.sleep_track, volume=30)),
                "wake": WakeModule(ModeConfig(track=self.wake_track, volume=100)),
            },
            audio=audio,
            state=state,
            events=bus,
        )

        engine.complete_playback()
        self.assertEqual(events_all, [])

        engine.activate("sleep")
        engine.complete_playback()
        self.assertIsNone(state.load().active_mode)
        self.assertEqual(len(events_all), 1)
        self.assertEqual(events_all[0].payload["mode"], "sleep")
        engine.complete_playback()
        self.assertEqual(len(events_all), 1)

    def test_unknown_mode_is_rejected_without_side_effects(self) -> None:
        engine, audio, state, events = self._make_engine()

        for action in (engine.plan, engine.activate):
            with self.subTest(action=action.__name__):
                with self.assertRaises(UnknownModeError):
                    action("party")

        self.assertEqual(audio.calls, [])
        self.assertFalse(state.path.exists())
        self.assertEqual(events, [])


if __name__ == "__main__":
    unittest.main()
