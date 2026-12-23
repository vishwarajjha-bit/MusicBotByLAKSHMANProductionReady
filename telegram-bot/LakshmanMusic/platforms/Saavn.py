#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import re
from typing import Any, Dict, List, Optional, Tuple
from LakshmanMusic.platforms.music_resolver import music_resolver


class SaavnAPI:
    def __init__(self):
        self.regex = r"(?:jiosaavn|saavn)\.com"
        self.name = "JioSaavn"
        self.base = "https://www.jiosaavn.com/"

    async def valid(self, link: str) -> bool:
        return bool(re.search(self.regex, str(link), re.IGNORECASE))

    async def download_track(self, link: str, chat_id: Optional[int] = None, *args, **kwargs) -> Optional[str]:
        return music_resolver.get_stream_url(link, dl_type="audio")

    async def download(
        self,
        link: str,
        mystic=None,
        video: bool = False,
        videoid: Optional[str] = None,
        songaudio: bool = False,
        songvideo: bool = False,
        *args,
        **kwargs,
    ) -> Tuple[Optional[str], bool]:
        target = videoid or link
        dl_type = "video" if (video or songvideo) else "audio"
        stream_link = music_resolver.get_stream_url(target, dl_type=dl_type)
        return stream_link, False

    async def track(self, link: str) -> Tuple[Dict[str, Any], Optional[str]]:
        return await music_resolver.track(link)

    async def playlist(self, url: str, limit: int = 20) -> Tuple[List[str], str]:
        return await music_resolver.playlist(url, limit=limit)

    async def album(self, url: str, limit: int = 20) -> Tuple[List[str], str]:
        return await music_resolver.album(url, limit=limit)

    async def artist(self, url: str, limit: int = 20) -> Tuple[List[str], str]:
        return await music_resolver.artist(url, limit=limit)


Saavn = SaavnAPI()
