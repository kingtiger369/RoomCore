import json
import tempfile
import unittest
from pathlib import Path

from roomcore.errors import StateError
from roomcore.state.store import AppState, STATE_VERSION, StateStore


class StateStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp_dir.cleanup)
        self.root = Path(self._temp_dir.name)

    def test_missing_file_returns_default_state(self) -> None:
        store = StateStore(self.root / "state.json")

        self.assertEqual(store.load(), AppState(active_mode=None))

    def test_save_creates_parent_and_round_trips_atomically(self) -> None:
        store = StateStore(self.root / "nested" / "data" / "state.json")

        store.save(AppState(active_mode="sleep"))

        self.assertEqual(store.load(), AppState(active_mode="sleep"))
        store.save(AppState(active_mode="wake"))
        self.assertEqual(store.load(), AppState(active_mode="wake"))
        self.assertEqual(
            sorted(path.name for path in store.path.parent.iterdir()),
            ["state.json"],
        )
        payload = json.loads(store.path.read_text(encoding="utf-8"))
        self.assertEqual(
            payload, {"version": STATE_VERSION, "active_mode": "wake"}
        )

    def test_invalid_state_files_raise_state_error(self) -> None:
        store = StateStore(self.root / "state.json")
        invalid_contents = [
            "not json",
            "",
            "[]",
            "{}",
            '{"version": 2, "active_mode": null}',
            '{"version": true, "active_mode": null}',
            '{"version": 1.0, "active_mode": null}',
            '{"version": 1, "active_mode": 5}',
            '{"version": 1, "active_mode": ""}',
        ]
        for content in invalid_contents:
            with self.subTest(content=content):
                store.path.write_text(content, encoding="utf-8")
                with self.assertRaises(StateError):
                    store.load()

    def test_save_rejects_invalid_active_mode(self) -> None:
        store = StateStore(self.root / "state.json")
        for value in ("", "   ", 5):
            with self.subTest(value=value):
                with self.assertRaises(StateError):
                    store.save(AppState(active_mode=value))


if __name__ == "__main__":
    unittest.main()
