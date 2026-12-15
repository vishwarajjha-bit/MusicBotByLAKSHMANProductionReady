#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import sys

from pyrogram import Client, errors
from pyrogram.enums import ChatMemberStatus, ParseMode
from pyrogram.types import MenuButtonWebApp, WebAppInfo

import config

from ..log import LOGGER


class Lakshman(Client):
    def __init__(self):
        LOGGER(__name__).info("Starting Bot...")
        bot_prefix = str(config.BOT_TOKEN or "bot").split(":", 1)[0]
        super().__init__(
            name=f"LakshmanMusic_{bot_prefix}",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            bot_token=config.BOT_TOKEN,
            in_memory=False,
            parse_mode=ParseMode.HTML,
            max_concurrent_transmissions=7,
        )

    async def start(self):
        from LakshmanMusic.utils.inline.buttons import install_styled_button_hooks

        install_styled_button_hooks()
        await super().start()
        self.id = self.me.id
        self.name = self.me.first_name + " " + (self.me.last_name or "")
        self.username = self.me.username
        self.mention = self.me.mention

        mini_app_url = getattr(config, "MINI_APP_URL", "").strip()
        if mini_app_url.startswith("https://"):
            try:
                await self.set_chat_menu_button(
                    menu_button=MenuButtonWebApp(
                        text="🎧 Mini App",
                        web_app=WebAppInfo(url=mini_app_url),
                    )
                )
            except Exception as exc:
                LOGGER(__name__).warning(f"MenuButtonWebApp setup skipped: {exc}")

        try:
            from LakshmanMusic.utils.bot_commands import register_bot_commands

            await register_bot_commands(
                self,
                owner_id=getattr(config, "OWNER_ID", None),
                logger=LOGGER(__name__),
            )
            LOGGER(__name__).info("Registered Telegram '/' slash-command menus for groups & DMs.")
        except Exception as exc:
            LOGGER(__name__).warning(f"Slash-command registration skipped: {exc}")

        try:
            await self.send_message(
                chat_id=config.LOGGER_ID,
                text=f"<u><b>» {self.mention} ʙᴏᴛ sᴛᴀʀᴛᴇᴅ :</b></u>\n\nɪᴅ : <code>{self.id}</code>\nɴᴀᴍᴇ : {self.name}\nᴜsᴇʀɴᴀᴍᴇ : @{self.username}",
            )
        except (errors.ChannelInvalid, errors.PeerIdInvalid):
            LOGGER(__name__).error(
                "Bot has failed to access the log group/channel. Make sure that you have added your bot to your log group/channel."
            )
            sys.exit()
        except Exception as ex:
            LOGGER(__name__).error(
                f"Bot has failed to access the log group/channel.\n  Reason : {type(ex).__name__}."
            )
            sys.exit()

        a = await self.get_chat_member(config.LOGGER_ID, self.id)
        if a.status != ChatMemberStatus.ADMINISTRATOR:
            LOGGER(__name__).error(
                "Please promote your bot as an admin in your log group/channel."
            )
            sys.exit()
        LOGGER(__name__).info(f"Music Bot Started as {self.name}")

    async def stop(self):
        await super().stop()
