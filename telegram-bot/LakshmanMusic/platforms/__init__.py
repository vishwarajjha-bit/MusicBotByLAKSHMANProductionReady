#
# Copyright (C) 2024-2026 by LakshmanMusic.
# Released under the GNU v3.0 License Agreement.
#

from .Apple import AppleAPI
from .Carbon import CarbonAPI
from .Deezer import DeezerAPI
from .Gaana import GaanaAPI
from .Resso import RessoAPI
from .Saavn import SaavnAPI
from .Soundcloud import SoundAPI
from .Spotify import SpotifyAPI
from .Telegram import TeleAPI
from .Tidal import TidalAPI
from .Youtube import YouTubeAPI

__all__ = [
    "AppleAPI",
    "CarbonAPI",
    "DeezerAPI",
    "GaanaAPI",
    "RessoAPI",
    "SaavnAPI",
    "SoundAPI",
    "SpotifyAPI",
    "TeleAPI",
    "TidalAPI",
    "YouTubeAPI",
]
