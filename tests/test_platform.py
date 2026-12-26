import os
import tempfile
import unittest
from pathlib import Path

from roomcore.platform.factory import create_platform_adapter
from roomcore.platform.posix import PosixPlatformAdapter
from roomcore.platform.windows import WindowsPlatformAdapter


class PlatformAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp_dir.cleanup)
        self.root = Path(self._temp_dir.name)
        self.home = self.root / "home"
        self.local_app_data = self.root / "LocalAppData"
        self.xdg_data_home = self.root / "XdgData"

    def test_windows_uses_localappdata(self) -> None:
        adapter = WindowsPlatformAdapter(
            env={"LOCALAPPDATA": str(self.local_app_data)},
            home=self.home,
        )

        self.assertEqual(adapter.name, "windows")
        self.assertEqual(
            adapter.user_data_dir("RoomCore"),
            self.local_app_data / "RoomCore",
        )

    def test_windows_falls_back_to_home(self) -> None:
        adapter = WindowsPlatformAdapter(env={}, home=self.home)

        self.assertEqual(
            adapter.user_data_dir("RoomCore"),
            self.home / "AppData" / "Local" / "RoomCore",
        )

    def test_posix_uses_absolute_xdg_data_home(self) -> None:
        adapter = PosixPlatformAdapter(
            env={"XDG_DATA_HOME": str(self.xdg_data_home)},
            home=self.home,
        )

        self.assertEqual(adapter.name, "posix")
        self.assertEqual(
            adapter.user_data_dir("RoomCore"),
            self.xdg_data_home / "roomcore",
        )

    def test_posix_falls_back_when_xdg_is_missing_or_relative(self) -> None:
        expected = self.home / ".local" / "share" / "roomcore"
        for env in ({}, {"XDG_DATA_HOME": "relative/path"}):
            with self.subTest(env=env):
                adapter = PosixPlatformAdapter(env=env, home=self.home)
                self.assertEqual(adapter.user_data_dir("RoomCore"), expected)

    def test_factory_selects_adapter_for_current_os(self) -> None:
        adapter = create_platform_adapter()
        expected_name = "windows" if os.name == "nt" else "posix"

        self.assertEqual(adapter.name, expected_name)
        self.assertIsInstance(adapter.user_data_dir("RoomCore"), Path)


if __name__ == "__main__":
    unittest.main()
