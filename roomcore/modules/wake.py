"""Wake mode: play the configured motivational track at a capped volume."""

from roomcore.config.manager import ModeConfig
from roomcore.core.models import MAX_VOLUME, MIN_VOLUME, PlaybackPlan
from roomcore.errors import ConfigurationError, ModeNotConfiguredError
from roomcore.modules.base import ModeModule

# Applied by the mode itself, independently of what the configuration requests.
WAKE_VOLUME_CAP = 30


class WakeModule(ModeModule):
    """Resolve Wake playback settings and enforce the conservative volume cap."""

    mode = "wake"

    def __init__(self, settings: ModeConfig) -> None:
        self._settings = settings

    def plan(self) -> PlaybackPlan:
        track = self._settings.track
        if track is None:
            raise ModeNotConfiguredError("Wake mode has no track configured.")

        volume = self._settings.volume
        if not (MIN_VOLUME <= volume <= MAX_VOLUME):
            raise ConfigurationError(
                "Wake volume must be between {0} and {1}.".format(MIN_VOLUME, MAX_VOLUME)
            )

        if not track.is_file():
            raise ModeNotConfiguredError(
                "Wake track file was not found: {0}".format(track)
            )

        return PlaybackPlan(
            mode=self.mode,
            track=track,
            volume=min(volume, WAKE_VOLUME_CAP),
        )
