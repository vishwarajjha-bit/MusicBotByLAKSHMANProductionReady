#
# Copyright (C) 2024-2026 by LakshmanMusic.
# Released under the GNU v3.0 License Agreement.
#

from LakshmanMusic.core.bot import Lakshman
from LakshmanMusic.core.dir import dirr
from LakshmanMusic.core.userbot import Userbot
from LakshmanMusic.misc import dbb

from .log import LOGGER

dirr()
dbb()

app = Lakshman()
userbot = Userbot()

from .platforms import (
    Apple,
    Carbon,
    Deezer,
    Gaana,
    Resso,
    Saavn,
    Soundcloud,
    Spotify,
    Telegram,
    Tidal,
    Youtube,
)

Apple = Apple.AppleAPI()
Carbon = Carbon.CarbonAPI()
Deezer = Deezer.DeezerAPI()
Gaana = Gaana.GaanaAPI()
Resso = Resso.RessoAPI()
Saavn = Saavn.SaavnAPI()
SoundCloud = Soundcloud.SoundAPI()
Spotify = Spotify.SpotifyAPI()
Telegram = Telegram.TeleAPI()
Tidal = Tidal.TidalAPI()
YouTube = Youtube.YouTubeAPI()
