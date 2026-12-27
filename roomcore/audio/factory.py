"""Select the audio backend for the running platform."""

import os

from roomcore.audio.base import AudioInterface
from roomcore.audio.unavailable import UnavailableAudioInterface


def create_audio_backend() -> AudioInterface:
    """Return the built-in Windows MCI backend on Windows, else unavailable."""
    if os.name == "nt":
        from roomcore.audio.windows_mci import WindowsMciAudio

        return WindowsMciAudio()
    return UnavailableAudioInterface()
