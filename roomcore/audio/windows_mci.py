"""Windows MCI audio backend using only the standard library (ctypes/winmm).

MCI is part of Windows (including Windows 8.1) and needs no third-party
packages. The ``mpegvideo`` MCI device plays both WAV and MP3 files and
supports ``setaudio ... volume to`` for volume control (0-1000 scale).
"""

import ctypes
import os
import tempfile
from pathlib import Path
from typing import Any, Optional

from roomcore.audio.base import AudioInterface
from roomcore.errors import AudioPlaybackError, AudioUnavailableError

SUPPORTED_EXTENSIONS = (".mp3", ".wav")
_MCI_VOLUME_MAX = 1000


def strip_id3v2(data: bytes) -> bytes:
    """Return MP3 audio bytes with a leading ID3v2 tag removed, if present.

    Some Windows MCI builds fail to open MP3 files that begin with an ID3v2
    tag, so the backend opens a temporary copy without the tag when needed.
    """
    if len(data) < 10 or data[:3] != b"ID3":
        return data
    version = data[3]
    flags = data[5]
    size_bytes = data[6:10]
    if any(byte & 0x80 for byte in size_bytes):
        raise AudioPlaybackError("MP3 file has an invalid ID3v2 tag size.")
    tag_size = (
        ((size_bytes[0] & 0x7F) << 21)
        | ((size_bytes[1] & 0x7F) << 14)
        | ((size_bytes[2] & 0x7F) << 7)
        | (size_bytes[3] & 0x7F)
    )
    offset = 10 + tag_size
    if version == 4 and (flags & 0x10):
        offset += 10  # ID3v2.4 footer
    if offset >= len(data):
        raise AudioPlaybackError("MP3 file contains no audio after its ID3v2 tag.")
    return data[offset:]


class WindowsMciAudio(AudioInterface):
    """One-shot MCI playback of a single MP3 or WAV file at a time."""

    def __init__(self, winmm: Optional[Any] = None) -> None:
        self._winmm = winmm
        self._alias: Optional[str] = None
        self._temp_path: Optional[Path] = None
        self._counter = 0

    def play(self, track: Path, volume: int) -> None:
        path = Path(track)
        if not path.is_file():
            raise AudioPlaybackError("Audio file was not found: {0}".format(path))
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            raise AudioPlaybackError(
                "Unsupported audio format: {0} (supported: MP3, WAV)".format(path.suffix)
            )
        if isinstance(volume, bool) or not isinstance(volume, int) or not 0 <= volume <= 100:
            raise AudioPlaybackError("Volume must be an integer from 0 to 100.")

        self.stop()
        winmm = self._load_winmm()
        self._counter += 1
        alias = "roomcore_{0}_{1}".format(os.getpid(), self._counter)
        open_path = path
        temp_path: Optional[Path] = None
        try:
            if path.suffix.lower() == ".mp3":
                raw = path.read_bytes()
                stripped = strip_id3v2(raw)
                if len(stripped) != len(raw):
                    handle = tempfile.NamedTemporaryFile(
                        prefix="roomcore_", suffix=".mp3", delete=False
                    )
                    try:
                        handle.write(stripped)
                    finally:
                        handle.close()
                    temp_path = Path(handle.name)
                    open_path = temp_path

            self._send(
                winmm,
                'open "{0}" type mpegvideo alias {1}'.format(open_path, alias),
            )
            self._alias = alias
            self._temp_path = temp_path
            mci_volume = int(volume) * 10
            self._send(winmm, "setaudio {0} volume to {1}".format(alias, mci_volume))
            self._send(winmm, "play {0}".format(alias))
        except Exception:
            self._close_current(winmm)
            if temp_path is not None:
                self._remove_temp(temp_path)
            raise

    def stop(self) -> None:
        winmm = self._winmm
        self._close_current(winmm)

    def is_playing(self) -> bool:
        if self._alias is None:
            return False
        winmm = self._load_winmm()
        try:
            mode = self._send(winmm, "status {0} mode".format(self._alias)).strip().lower()
        except AudioPlaybackError:
            self._close_current(winmm)
            return False
        if mode in ("playing", "paused"):
            return True
        self._close_current(winmm)
        return False

    def _load_winmm(self) -> Any:
        if self._winmm is not None:
            return self._winmm
        try:
            winmm = ctypes.WinDLL("winmm")
        except (OSError, AttributeError) as exc:
            raise AudioUnavailableError(
                "Windows winmm audio library is not available: {0}".format(exc)
            )
        winmm.mciSendStringW.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_wchar_p,
            ctypes.c_uint,
            ctypes.c_void_p,
        ]
        winmm.mciSendStringW.restype = ctypes.c_uint
        winmm.mciGetErrorStringW.argtypes = [
            ctypes.c_uint,
            ctypes.c_wchar_p,
            ctypes.c_uint,
        ]
        winmm.mciGetErrorStringW.restype = ctypes.c_bool
        self._winmm = winmm
        return winmm

    def _send(self, winmm: Any, command: str) -> str:
        buffer = ctypes.create_unicode_buffer(512)
        try:
            error_code = winmm.mciSendStringW(command, buffer, 511, None)
        except Exception as exc:
            raise AudioPlaybackError(
                "MCI command failed: {0}: {1}".format(command, exc)
            )
        if error_code:
            message_buffer = ctypes.create_unicode_buffer(512)
            try:
                winmm.mciGetErrorStringW(error_code, message_buffer, 511)
            except Exception:
                pass
            message = message_buffer.value or "MCI error {0}".format(error_code)
            raise AudioPlaybackError(
                "MCI command failed ({0}): {1} [{2}]".format(
                    message, command, error_code
                )
            )
        return buffer.value

    def _close_current(self, winmm: Optional[Any]) -> None:
        alias = self._alias
        temp_path = self._temp_path
        self._alias = None
        self._temp_path = None
        if alias is not None and winmm is not None:
            try:
                self._send(winmm, "stop {0}".format(alias))
            except AudioPlaybackError:
                pass
            try:
                self._send(winmm, "close {0}".format(alias))
            except AudioPlaybackError:
                pass
        if temp_path is not None:
            self._remove_temp(temp_path)

    @staticmethod
    def _remove_temp(path: Path) -> None:
        try:
            path.unlink()
        except OSError:
            pass

    def __del__(self) -> None:
        try:
            self._close_current(self._winmm)
        except Exception:
            pass
