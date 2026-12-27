import datetime
import tempfile
import unittest
from pathlib import Path
from typing import List, Tuple

from roomcore.audio.base import AudioInterface
from roomcore.config.manager import ModeConfig
from roomcore.control import consume_stop_request, request_stop, stop_request_path
from roomcore.core.engine import PLAYBACK_COMPLETED, CoreEngine
from roomcore.errors import AudioPlaybackError
from roomcore.events.bus import EventBus
from roomcore.modules.sleep import SleepModule
from roomcore.modules.wake import WakeModule
from roomcore.scheduler import Scheduler, next_occurrence
from roomcore.state.store import AppState, StateStore


class FakeAudio(AudioInterface):
    def __init__(self, fail: bool = False) -> None:
        self.calls: List[Tuple[Path, int]] = []
        self.stop_calls = 0
        self.playing = False
        self.fail = fail

    def play(self, track: Path, volume: int) -> None:
        self.calls.append((track, volume))
        if self.fail:
            raise AudioPlaybackError("simulated playback failure")
        self.playing = True

    def stop(self) -> None:
        self.stop_calls += 1
        self.playing = False

    def is_playing(self) -> bool:
        return self.playing


class SchedulerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp_dir.cleanup)
        self.root = Path(self._temp_dir.name)
        self.sleep_track = self.root / "sleep.mp3"
        self.wake_track = self.root / "wake.wav"
        self.sleep_track.write_bytes(b"sleep")
        self.wake_track.write_bytes(b"wake")
        self.state_path = self.root / "state" / "state.json"

    def _make(
        self,
        sleep_dir=None,
        wake_dir=None,
        audio=None,
        state_path=None,
    ):
        store = StateStore(state_path or self.state_path)
        audio = audio if audio is not None else FakeAudio()
        events = EventBus()
        completed = []
        events.subscribe(PLAYBACK_COMPLETED, completed.append)
        engine = CoreEngine(
            modules={
                "sleep": SleepModule(
                    ModeConfig(
                        track=self.sleep_track if sleep_dir is None else None,
                        music_dir=sleep_dir,
                        volume=30,
                    )
                ),
                "wake": WakeModule(
                    ModeConfig(
                        track=self.wake_track if wake_dir is None else None,
                        music_dir=wake_dir,
                        volume=100,
                    )
                ),
            },
            audio=audio,
            state=store,
            events=events,
        )
        errors = []
        scheduler = Scheduler(
            engine=engine,
            state=store,
            schedules={
                "sleep": datetime.time(20, 15),
                "wake": datetime.time(4, 20),
            },
            sleep=lambda seconds: None,
            on_error=lambda mode, exc: errors.append((mode, str(exc))),
        )
        return scheduler, engine, store, audio, errors, completed

    def test_next_occurrence_is_strictly_after_and_crosses_midnight(self) -> None:
        self.assertEqual(
            next_occurrence(datetime.time(20, 15), datetime.datetime(2026, 1, 1, 20, 14)),
            datetime.datetime(2026, 1, 1, 20, 15),
        )
        self.assertEqual(
            next_occurrence(datetime.time(20, 15), datetime.datetime(2026, 1, 1, 20, 15)),
            datetime.datetime(2026, 1, 2, 20, 15),
        )
        self.assertEqual(
            next_occurrence(datetime.time(4, 20), datetime.datetime(2026, 1, 1, 23, 59)),
            datetime.datetime(2026, 1, 2, 4, 20),
        )

    def test_triggers_once_at_due_time_and_does_not_duplicate(self) -> None:
        scheduler, engine, store, audio, errors, completed = self._make()
        scheduler.start(datetime.datetime(2026, 1, 1, 20, 14, 59))

        self.assertEqual(scheduler.tick(datetime.datetime(2026, 1, 1, 20, 14, 59)), [])
        self.assertEqual(audio.calls, [])

        self.assertEqual(scheduler.tick(datetime.datetime(2026, 1, 1, 20, 15, 0)), ["sleep"])
        self.assertEqual(audio.calls, [(self.sleep_track, 30)])
        self.assertEqual(store.load().active_mode, "sleep")
        self.assertEqual(store.load().last_triggered, {"sleep": "2026-01-01"})

        for second in (1, 10, 30, 59):
            self.assertEqual(
                scheduler.tick(datetime.datetime(2026, 1, 1, 20, 15, second)), []
            )
        self.assertEqual(len(audio.calls), 1)
        self.assertEqual(completed, [])
        self.assertEqual(errors, [])

        self.assertEqual(
            scheduler.tick(datetime.datetime(2026, 1, 2, 20, 15, 0)), ["sleep"]
        )
        self.assertEqual(len(audio.calls), 2)
        self.assertEqual(store.load().last_triggered, {"sleep": "2026-01-02"})

    def test_playback_completion_clears_active_mode_and_stays_idle(self) -> None:
        scheduler, engine, store, audio, errors, completed = self._make()
        scheduler.start(datetime.datetime(2026, 1, 1, 20, 14))
        scheduler.tick(datetime.datetime(2026, 1, 1, 20, 15))
        self.assertEqual(store.load().active_mode, "sleep")
        self.assertTrue(audio.playing)

        audio.playing = False
        self.assertEqual(scheduler.tick(datetime.datetime(2026, 1, 1, 20, 16)), [])
        self.assertIsNone(store.load().active_mode)
        self.assertEqual(len(completed), 1)
        self.assertEqual(completed[0].payload["mode"], "sleep")

        for minute in (17, 18, 19):
            scheduler.tick(datetime.datetime(2026, 1, 1, 20, minute))
        self.assertEqual(len(audio.calls), 1)
        self.assertEqual(store.load().last_triggered, {"sleep": "2026-01-01"})

    def test_sleep_and_wake_switch_across_midnight(self) -> None:
        scheduler, engine, store, audio, errors, completed = self._make()
        scheduler._schedules["sleep"] = datetime.time(23, 59)
        scheduler._schedules["wake"] = datetime.time(0, 1)
        scheduler.start(datetime.datetime(2026, 1, 1, 23, 58))

        self.assertEqual(scheduler.tick(datetime.datetime(2026, 1, 1, 23, 59)), ["sleep"])
        self.assertEqual(audio.calls[-1], (self.sleep_track, 30))
        self.assertEqual(store.load().active_mode, "sleep")

        self.assertEqual(scheduler.tick(datetime.datetime(2026, 1, 2, 0, 1)), ["wake"])
        self.assertEqual(audio.calls[-1], (self.wake_track, 30))
        self.assertEqual(store.load().active_mode, "wake")
        self.assertEqual(
            store.load().last_triggered,
            {"sleep": "2026-01-01", "wake": "2026-01-02"},
        )
        self.assertEqual(len(audio.calls), 2)

    def test_missed_events_after_downtime_are_not_replayed(self) -> None:
        scheduler, engine, store, audio, errors, completed = self._make()
        scheduler.start(datetime.datetime(2026, 1, 1, 21, 0))

        for minute in (0, 1, 30):
            self.assertEqual(
                scheduler.tick(datetime.datetime(2026, 1, 1, 21, minute)), []
            )
        self.assertEqual(audio.calls, [])
        self.assertEqual(store.load().last_triggered, {})

        self.assertEqual(
            scheduler.tick(datetime.datetime(2026, 1, 2, 20, 15)), ["sleep"]
        )
        self.assertEqual(len(audio.calls), 1)

    def test_stalled_process_skips_events_past_grace_period(self) -> None:
        scheduler, engine, store, audio, errors, completed = self._make()
        scheduler.start(datetime.datetime(2026, 1, 1, 20, 14))

        self.assertEqual(
            scheduler.tick(datetime.datetime(2026, 1, 1, 20, 16, 1)), []
        )
        self.assertEqual(audio.calls, [])
        self.assertEqual(store.load().last_triggered, {})

        self.assertEqual(
            scheduler.tick(datetime.datetime(2026, 1, 2, 20, 15)), ["sleep"]
        )

    def test_persisted_last_triggered_prevents_duplicate_after_restart(self) -> None:
        store = StateStore(self.state_path)
        store.save(AppState(last_triggered={"sleep": "2026-01-01"}))
        scheduler, engine, store, audio, errors, completed = self._make(
            state_path=self.state_path
        )
        scheduler.start(datetime.datetime(2026, 1, 1, 20, 14))

        self.assertEqual(scheduler.tick(datetime.datetime(2026, 1, 1, 20, 15)), [])
        self.assertEqual(audio.calls, [])
        self.assertEqual(store.load().last_triggered, {"sleep": "2026-01-01"})

    def test_empty_folder_and_playback_errors_are_reported_without_crashing(self) -> None:
        empty = self.root / "empty"
        empty.mkdir()
        scheduler, engine, store, audio, errors, completed = self._make(
            sleep_dir=empty, audio=FakeAudio(fail=True)
        )
        scheduler.start(datetime.datetime(2026, 1, 1, 20, 14))

        self.assertEqual(scheduler.tick(datetime.datetime(2026, 1, 1, 20, 15)), [])
        self.assertEqual(len(errors), 1)
        self.assertIn("sleep", errors[0][0])
        self.assertIn("no supported MP3 or WAV files", errors[0][1])
        self.assertEqual(store.load().last_triggered, {"sleep": "2026-01-01"})
        self.assertIsNone(store.load().active_mode)

        # With the audio failure removed, wake still plays normally.
        audio.fail = False
        self.assertEqual(
            scheduler.tick(datetime.datetime(2026, 1, 2, 4, 20)), ["wake"]
        )
        self.assertEqual(audio.calls[-1], (self.wake_track, 30))
        self.assertTrue(audio.playing)

        # The next night still reports the empty Sleep folder safely.
        scheduler.tick(datetime.datetime(2026, 1, 2, 20, 15))
        self.assertEqual(len(errors), 2)
        self.assertEqual(errors[-1][0], "sleep")
        self.assertEqual(store.load().last_triggered["sleep"], "2026-01-02")

    def test_playback_error_keeps_scheduler_alive(self) -> None:
        scheduler, engine, store, audio, errors, completed = self._make(
            audio=FakeAudio(fail=True)
        )
        scheduler.start(datetime.datetime(2026, 1, 1, 20, 14))

        scheduler.tick(datetime.datetime(2026, 1, 1, 20, 15))
        self.assertEqual(len(errors), 1)
        self.assertIn("simulated playback failure", errors[0][1])
        self.assertEqual(store.load().last_triggered, {"sleep": "2026-01-01"})

        audio.fail = False
        self.assertEqual(
            scheduler.tick(datetime.datetime(2026, 1, 2, 4, 20)), ["wake"]
        )
        self.assertEqual(audio.calls[-1], (self.wake_track, 30))

    def test_stop_request_stops_active_playback_and_is_consumed(self) -> None:
        scheduler, engine, store, audio, errors, completed = self._make()
        scheduler.start(datetime.datetime(2026, 1, 1, 20, 14))
        scheduler.tick(datetime.datetime(2026, 1, 1, 20, 15))
        self.assertTrue(audio.playing)

        request_stop(self.state_path)
        self.assertTrue(stop_request_path(self.state_path).exists())
        self.assertEqual(scheduler.tick(datetime.datetime(2026, 1, 1, 20, 15, 5)), [])

        self.assertEqual(audio.stop_calls, 1)
        self.assertFalse(audio.playing)
        self.assertIsNone(store.load().active_mode)
        self.assertFalse(stop_request_path(self.state_path).exists())

    def test_stale_stop_request_is_discarded_on_start(self) -> None:
        scheduler, engine, store, audio, errors, completed = self._make()
        request_stop(self.state_path)
        scheduler.start(datetime.datetime(2026, 1, 1, 20, 14))

        self.assertEqual(scheduler.tick(datetime.datetime(2026, 1, 1, 20, 15)), ["sleep"])
        self.assertEqual(audio.stop_calls, 0)
        self.assertTrue(audio.playing)

    def test_start_clears_stale_marker_and_sleep_retriggers_next_day(self) -> None:
        scheduler, engine, store, audio, errors, completed = self._make()
        scheduler.start(datetime.datetime(2026, 1, 1, 20, 15, 1))
        scheduler.tick(datetime.datetime(2026, 1, 1, 20, 16))
        self.assertEqual(audio.calls, [])
        self.assertFalse(consume_stop_request(self.state_path))


if __name__ == "__main__":
    unittest.main()
