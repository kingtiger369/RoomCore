"""Wake mode: play one random track from the Wake music folder at a capped volume."""

import random
from typing import Optional

from roomcore.config.manager import ModeConfig
from roomcore.core.models import MAX_VOLUME, MIN_VOLUME, PlaybackPlan
from roomcore.errors import ConfigurationError
from roomcore.modules.base import ModeModule
from roomcore.music import select_random_track

# Applied by the mode itself, independently of what the configuration requests.
WAKE_VOLUME_CAP = 30


class WakeModule(ModeModule):
    """Resolve Wake playback settings and enforce the conservative volume cap."""

    mode = "wake"

    def __init__(
        self, settings: ModeConfig, rng: Optional[random.Random] = None
    ) -> None:
        self._settings = settings
        self._rng = rng

    def plan(self) -> PlaybackPlan:
        volume = self._settings.volume
        if not (MIN_VOLUME <= volume <= MAX_VOLUME):
            raise ConfigurationError(
                "Wake volume must be between {0} and {1}.".format(MIN_VOLUME, MAX_VOLUME)
            )

        track = select_random_track(
            self.mode, self._settings.music_dir, self._settings.track, self._rng
        )
        return PlaybackPlan(
            mode=self.mode,
            track=track,
            volume=min(volume, WAKE_VOLUME_CAP),
        )
