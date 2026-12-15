#
# Copyright (C) 2021-2022 by LakshmanMusic, < https://github.com/LakshmanMusic >.
# This file is part of < https://github.com/LakshmanMusic/LakshmanMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/LakshmanMusic/LakshmanMusic/blob/master/LICENSE >
#
# All rights reserved.

import sys

from pyrogram import Client

import config

from ..log import LOGGER

assistants = []
assistantids = []


class Userbot(Client):
    def __init__(self):
        self.one = Client(
            name="LakshmanMusic1",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING1),
            no_updates=True,
        )
        self.two = Client(
            name="LakshmanMusic2",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING2),
            no_updates=True,
        )
        self.three = Client(
            name="LakshmanMusic3",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING3),
            no_updates=True,
        )
        self.four = Client(
            name="LakshmanMusic4",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING4),
            no_updates=True,
        )
        self.five = Client(
            name="LakshmanMusic5",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING5),
            no_updates=True,
        )

    async def _prime_bot_peer(self, client, log_msg=None):
        try:
            from LakshmanMusic import app
        except Exception:
            return
        try:
            await app.resolve_peer(client.id)
            return
        except Exception:
            pass
        if log_msg is not None:
            try:
                await app.get_messages(config.LOGGER_ID, log_msg.id)
            except Exception:
                pass
        if getattr(client, "username", None):
            try:
                await app.resolve_peer(client.username)
            except Exception:
                pass
        try:
            await app.resolve_peer(client.id)
            return
        except Exception:
            pass
        if getattr(app, "username", None):
            try:
                await client.send_message(app.username, "/start")
            except Exception:
                pass

    async def _start_assistant(self, client, index: int, label: str):
        await client.start()
        assistants.append(index)
        try:
            log_msg = await client.send_message(config.LOGGER_ID, "Assistant Started")
        except Exception:
            LOGGER(__name__).error(
                f"Assistant Account {index} has failed to access the log Group. Make sure that you have added your assistant to your log group and promoted as admin!"
            )
            sys.exit()
        client.id = client.me.id
        client.name = client.me.mention
        client.username = client.me.username
        assistantids.append(client.id)
        await self._prime_bot_peer(client, log_msg)
        LOGGER(__name__).info(f"Assistant{label} Started as {client.name}")

    async def start(self):
        LOGGER(__name__).info("Starting Assistants...")
        if config.STRING1:
            await self._start_assistant(self.one, 1, "")
        if config.STRING2:
            await self._start_assistant(self.two, 2, " Two")
        if config.STRING3:
            await self._start_assistant(self.three, 3, " Three")
        if config.STRING4:
            await self._start_assistant(self.four, 4, " Four")
        if config.STRING5:
            await self._start_assistant(self.five, 5, " Five")

    async def stop(self):
        LOGGER(__name__).info("Stopping Assistants...")
        try:
            if config.STRING1:
                await self.one.stop()
            if config.STRING2:
                await self.two.stop()
            if config.STRING3:
                await self.three.stop()
            if config.STRING4:
                await self.four.stop()
            if config.STRING5:
                await self.five.stop()
        except:
            pass
