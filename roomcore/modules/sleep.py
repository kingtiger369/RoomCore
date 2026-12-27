"""Sleep mode: play one random track from the Sleep music folder."""

import random
from typing import Optional

from roomcore.config.manager import ModeConfig
from roomcore.core.models import MAX_VOLUME, MIN_VOLUME, PlaybackPlan
from roomcore.errors import ConfigurationError
from roomcore.modules.base import ModeModule
from roomcore.music import select_random_track


class SleepModule(ModeModule):
    """Resolve and validate the user's Sleep mode playback settings."""

    mode = "sleep"

    def __init__(
        self, settings: ModeConfig, rng: Optional[random.Random] = None
    ) -> None:
        self._settings = settings
        self._rng = rng

    def plan(self) -> PlaybackPlan:
        volume = self._settings.volume
        if not (MIN_VOLUME <= volume <= MAX_VOLUME):
            raise ConfigurationError(
                "Sleep volume must be between {0} and {1}.".format(MIN_VOLUME, MAX_VOLUME)
            )

        track = select_random_track(
            self.mode, self._settings.music_dir, self._settings.track, self._rng
        )
        return PlaybackPlan(mode=self.mode, track=track, volume=volume)
