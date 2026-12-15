#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import hashlib
import os

from LakshmanMusic.platforms.AllSupport import all_support
from LakshmanMusic.platforms.race_downloader import race_download_media
from LakshmanMusic.utils.formatters import time_to_seconds


class SoundAPI:
    async def valid(self, link: str):
        return "soundcloud" in str(link or "").lower()

    async def download(self, url):
        try:
            details, _vidid = await all_support.track(url)
        except Exception:
            return False
        if not details:
            return False
        safe_id = hashlib.sha1(str(url).encode("utf-8", "ignore")).hexdigest()[:12]
        fp = os.path.join("downloads", f"sc_{safe_id}.mp3")
        won_path, _src = await race_download_media(
            str(url),
            fp,
            "audio",
            yt_url=str(url),
            direct_url=details.get("stream_url"),
        )
        if not won_path:
            return False
        duration_min = details.get("duration_min") or "01:00"
        duration_sec = int(time_to_seconds(duration_min) or 0)
        track_details = {
            "title": details.get("title") or "SoundCloud Track",
            "duration_sec": duration_sec,
            "duration_min": duration_min,
            "uploader": details.get("query_info") or "SoundCloud",
            "filepath": won_path,
        }
        return track_details, won_path
