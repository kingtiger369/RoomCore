import math
import os
import struct
import tempfile
import time
import unittest
import wave
from pathlib import Path

from roomcore.audio.windows_mci import WindowsMciAudio, strip_id3v2
from roomcore.errors import AudioPlaybackError


class FakeMci:
    def __init__(self, fail_fragment=None) -> None:
        self.commands = []
        self.mode = "stopped"
        self.fail_fragment = fail_fragment
        self.payloads = []

    def mciSendStringW(self, command, buffer, length, callback):
        self.commands.append(command)
        if self.fail_fragment is not None and self.fail_fragment in command:
            return 277
        if command.startswith("open "):
            self.mode = "stopped"
            self.payloads.append(command)
        elif command.startswith("play "):
            self.mode = "playing"
        elif command.startswith("stop "):
            self.mode = "stopped"
        elif command.startswith("status ") and command.endswith(" mode"):
            buffer.value = self.mode
        return 0

    def mciGetErrorStringW(self, code, buffer, length):
        buffer.value = "simulated MCI failure"
        return True


class MciBackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp_dir.cleanup)
        self.root = Path(self._temp_dir.name)

    def _make_file(self, name: str, content: bytes = b"audio") -> Path:
        path = self.root / name
        path.write_bytes(content)
        return path

    def _make_id3_mp3(self) -> Path:
        tag = b"ID3\x04\x00\x00\x00\x00\x00\x05" + b"12345"
        audio = b"\xff\xfb\x90\x00AUDIO"
        return self._make_file("tagged.mp3", tag + audio)

    def test_strip_id3v2_removes_tag_and_handles_footer(self) -> None:
        payload = b"\xff\xfb\x90\x00AUDIO"
        plain = strip_id3v2(payload)
        self.assertEqual(plain, payload)

        tagged = b"ID3\x03\x00\x00\x00\x00\x00\x04" + b"TAG!" + payload
        self.assertEqual(strip_id3v2(tagged), payload)

        footer_tagged = (
            b"ID3\x04\x00\x10\x00\x00\x00\x04" + b"TAG!" + b"3DI" + b"\x04\x00\x10\x00\x00\x00\x04"
        )
        self.assertEqual(strip_id3v2(footer_tagged + payload), payload)

        with self.assertRaises(AudioPlaybackError):
            strip_id3v2(b"ID3\x03\x00\x00\x80\x00\x00\x00" + payload)
        with self.assertRaises(AudioPlaybackError):
            strip_id3v2(b"ID3\x03\x00\x00\x00\x00\x00\x20" + b"short")

    def test_wav_playback_commands_volume_completion_and_stop(self) -> None:
        mci = FakeMci()
        backend = WindowsMciAudio(winmm=mci)
        wav = self._make_file("tone.wav")

        backend.play(wav, 30)

        self.assertEqual(len(mci.commands), 3)
        self.assertTrue(mci.commands[0].startswith('open "{0}" type mpegvideo'.format(wav)))
        self.assertIn("setaudio roomcore_", mci.commands[1])
        self.assertTrue(mci.commands[1].endswith(" volume to 300"))
        self.assertTrue(mci.commands[2].startswith("play roomcore_"))
        self.assertNotIn("repeat", " ".join(mci.commands).lower())
        self.assertTrue(backend.is_playing())

        mci.mode = "stopped"
        self.assertFalse(backend.is_playing())
        self.assertTrue(any(command.startswith("close ") for command in mci.commands))

    def test_volume_mapping_across_range(self) -> None:
        for volume in (0, 1, 30, 100):
            with self.subTest(volume=volume):
                mci = FakeMci()
                backend = WindowsMciAudio(winmm=mci)
                backend.play(self._make_file("v.wav"), volume)
                setaudio = [cmd for cmd in mci.commands if cmd.startswith("setaudio ")][0]
                self.assertTrue(setaudio.endswith(" volume to {0}".format(volume * 10)))

    def test_tagged_mp3_plays_from_clean_temp_copy_and_stop_cleans_up(self) -> None:
        mci = FakeMci()
        backend = WindowsMciAudio(winmm=mci)
        mp3 = self._make_id3_mp3()

        backend.play(mp3, 20)

        open_command = mci.commands[0]
        self.assertIn("type mpegvideo", open_command)
        self.assertNotIn(str(mp3), open_command)
        temp_path_text = open_command.split('"')[1]
        temp_path = Path(temp_path_text)
        self.assertTrue(temp_path.is_file())
        self.assertEqual(temp_path.read_bytes(), b"\xff\xfb\x90\x00AUDIO")
        self.assertIn(" volume to 200", mci.commands[1])
        self.assertTrue(backend.is_playing())

        backend.stop()
        self.assertFalse(temp_path.exists())
        self.assertFalse(backend.is_playing())

    def test_play_replaces_previous_track_without_pausing(self) -> None:
        mci = FakeMci()
        backend = WindowsMciAudio(winmm=mci)
        first = self._make_file("first.wav")
        second = self._make_file("second.wav")

        backend.play(first, 10)
        backend.play(second, 20)

        self.assertEqual(
            [cmd.split()[0] for cmd in mci.commands],
            ["open", "setaudio", "play", "stop", "close", "open", "setaudio", "play"],
        )
        self.assertIn(str(second), mci.commands[5])

    def test_invalid_inputs_and_mci_errors_raise_playback_error(self) -> None:
        backend = WindowsMciAudio(winmm=FakeMci())
        with self.assertRaises(AudioPlaybackError):
            backend.play(self.root / "missing.wav", 20)
        with self.assertRaises(AudioPlaybackError):
            backend.play(self._make_file("track.ogg"), 20)
        with self.assertRaises(AudioPlaybackError):
            backend.play(self._make_file("track.wav"), 101)
        with self.assertRaises(AudioPlaybackError):
            backend.play(self._make_file("track.wav"), True)

        failing = WindowsMciAudio(winmm=FakeMci(fail_fragment="play "))
        with self.assertRaises(AudioPlaybackError):
            failing.play(self._make_file("ok.wav"), 20)
        self.assertFalse(failing.is_playing())

    def test_stop_and_is_playing_are_safe_without_playback(self) -> None:
        backend = WindowsMciAudio(winmm=FakeMci())
        backend.stop()
        backend.stop()
        self.assertFalse(backend.is_playing())


@unittest.skipUnless(
    os.name == "nt" and os.environ.get("ROOMCORE_REAL_AUDIO_TEST") == "1",
    "set ROOMCORE_REAL_AUDIO_TEST=1 on a Windows machine with an audio device",
)
class RealAudioHardwareTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp_dir.cleanup)
        self.root = Path(self._temp_dir.name)

    def _make_wav(self, seconds: float = 0.8) -> Path:
        path = self.root / "tone.wav"
        rate = 8000
        with wave.open(str(path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(rate)
            frames = b"".join(
                struct.pack("<h", int(2500 * math.sin(2 * math.pi * 440 * i / rate)))
                for i in range(int(rate * seconds))
            )
            handle.writeframes(frames)
        return path

    def test_real_wav_plays_once_completes_and_can_be_stopped(self) -> None:
        backend = WindowsMciAudio()
        wav = self._make_wav(0.6)

        backend.play(wav, 15)
        deadline = time.time() + 5.0
        saw_playing = backend.is_playing()
        while backend.is_playing() and time.time() < deadline:
            time.sleep(0.1)
        self.assertFalse(backend.is_playing())
        self.assertTrue(saw_playing)

        backend.play(wav, 15)
        time.sleep(0.15)
        self.assertTrue(backend.is_playing())
        backend.stop()
        self.assertFalse(backend.is_playing())


if __name__ == "__main__":
    unittest.main()
