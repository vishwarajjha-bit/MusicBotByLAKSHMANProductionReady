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
    from LakshmanMusic.utils.runtime_api_config import load_runtime_api_config
    from LakshmanMusic.utils.start_intro import load_start_intro

    await load_runtime_api_config()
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
    from LakshmanMusic.plugins.misc.join_request_dm import ensure_welcome_worker_started
    from LakshmanMusic.plugins.misc.vc_joining_card import (
        sync_vc_joining_card_watcher_state,
    )
    from LakshmanMusic.utils.download_manager import periodic_temp_cleanup_loop

    asyncio.create_task(periodic_temp_cleanup_loop())
    ensure_welcome_worker_started()
    try:
        await sync_vc_joining_card_watcher_state()
    except Exception:
        pass
    LOGGER("LakshmanMusic").info(
        "Bot started successfully (Rich UI, Live API Switcher, Join-Request Auto-DM, Lazy VC Watchers & Temp Cleanup)."
    )
    try:
        from LakshmanMusic.plugins.sudo.restart import notify_post_update_status

        await notify_post_update_status()
    except Exception:
        pass
    await idle()
    await app.stop()
    await userbot.stop()
    LOGGER("LakshmanMusic").info("Stopping LakshmanMusic Bot...")


if __name__ == "__main__":
    asyncio.get_event_loop().run_until_complete(init())
