"""Sleep mode: play the configured relaxing track."""

from roomcore.config.manager import ModeConfig
from roomcore.core.models import MAX_VOLUME, MIN_VOLUME, PlaybackPlan
from roomcore.errors import ConfigurationError, ModeNotConfiguredError
from roomcore.modules.base import ModeModule


class SleepModule(ModeModule):
    """Resolve and validate the user's Sleep mode playback settings."""

    mode = "sleep"

    def __init__(self, settings: ModeConfig) -> None:
        self._settings = settings

    def plan(self) -> PlaybackPlan:
        track = self._settings.track
        if track is None:
            raise ModeNotConfiguredError("Sleep mode has no track configured.")

        volume = self._settings.volume
        if not (MIN_VOLUME <= volume <= MAX_VOLUME):
            raise ConfigurationError(
                "Sleep volume must be between {0} and {1}.".format(MIN_VOLUME, MAX_VOLUME)
            )

        if not track.is_file():
            raise ModeNotConfiguredError(
                "Sleep track file was not found: {0}".format(track)
            )

        return PlaybackPlan(mode=self.mode, track=track, volume=volume)
