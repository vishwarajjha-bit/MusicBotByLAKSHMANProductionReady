#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
#
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import os

from LakshmanMusic.misc import db
from config import autoclean


async def auto_clean(popped, keep_file: str | None = None):
    try:
        rem = str(popped.get("file") or "")
        if not rem:
            return
        if rem in autoclean:
            autoclean.remove(rem)
        if keep_file and str(keep_file) == rem:
            return
        if rem.startswith(("http://", "https://", "vid_", "live_", "index_")):
            return
        # Never delete if still referenced anywhere in autoclean or any active chat queue
        if autoclean.count(rem) > 0:
            return
        for queue_items in list(db.values()):
            if not queue_items:
                continue
            for item in queue_items:
                if item is not popped and str(item.get("file") or "") == rem:
                    return
        if os.path.isfile(rem):
            try:
                os.remove(rem)
            except Exception:
                pass
    except Exception:
        pass
