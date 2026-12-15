#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import asyncio
import importlib
import sys

from pyrogram import idle
from pytgcalls.exceptions import NoActiveGroupCall

import config
from LakshmanMusic import LOGGER, app, userbot
from LakshmanMusic.core.call import Lakshman
from LakshmanMusic.misc import sudo
from LakshmanMusic.plugins import ALL_MODULES
from LakshmanMusic.utils.database import get_banned_users, get_gbanned
from config import BANNED_USERS


async def init():
    if (
        not config.STRING1
        and not config.STRING2
        and not config.STRING3
        and not config.STRING4
        and not config.STRING5
    ):
        LOGGER(__name__).error("Assistant client variables not defined, exiting...")
        sys.exit()
    await sudo()
    try:
        users = await get_gbanned()
        for user_id in users:
            BANNED_USERS.add(user_id)
        users = await get_banned_users()
        for user_id in users:
            BANNED_USERS.add(user_id)
    except:
        pass
    from LakshmanMusic.utils.owner_links import load_owner_links
    from LakshmanMusic.utils.start_intro import load_start_intro

    await load_owner_links()
    await load_start_intro()
    await app.start()
    for all_module in ALL_MODULES:
        importlib.import_module("LakshmanMusic.plugins" + all_module)
    LOGGER("LakshmanMusic.plugins").info("Successfully Imported Modules...")
    await userbot.start()
    await Lakshman.start()
    try:
        await Lakshman.stream_call("https://te.legra.ph/file/29f784eb49d230ab62e9e.mp4")
    except NoActiveGroupCall:
        LOGGER("LakshmanMusic").error(
            "Please turn on the videochat of your log group/channel.\n\nStopping Bot..."
        )
        sys.exit()
    except:
        pass
    await Lakshman.decorators()
    from LakshmanMusic.utils.miniapp_bridge import miniapp_command_worker
    from LakshmanMusic.plugins.tools.group_stats import weekly_auto_wrapped_loop
    from LakshmanMusic.plugins.tools.music_quiz import group_music_quiz_scheduler_loop
    from LakshmanMusic.plugins.misc.vc_joining_card import (
        ensure_vc_joining_card_watcher_started,
    )

    from LakshmanMusic.utils.download_manager import periodic_temp_cleanup_loop

    asyncio.create_task(miniapp_command_worker())
    asyncio.create_task(weekly_auto_wrapped_loop())
    asyncio.create_task(group_music_quiz_scheduler_loop())
    asyncio.create_task(periodic_temp_cleanup_loop())
    ensure_vc_joining_card_watcher_started()
    LOGGER("LakshmanMusic").info(
        "Bot started successfully with Mini App Bridge, Weekly Wrapped, Music Quiz Scheduler & Auto Temp Cleanup."
    )
    await idle()
    await app.stop()
    await userbot.stop()
    LOGGER("LakshmanMusic").info("Stopping LakshmanMusic Bot...")


if __name__ == "__main__":
    asyncio.get_event_loop().run_until_complete(init())
