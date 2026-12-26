# ©️ Dan Gazizullin, 2021-2023
# This file is a part of Hikka Userbot
# 🌐 https://github.com/hikariatama/Hikka
# You can redistribute it and/or modify it under the terms of the GNU AGPLv3
# 🔑 https://www.gnu.org/licenses/agpl-3.0.html

# ©️ Codrago, 2024-2030
# This file is a part of Heroku Userbot
# 🌐 https://github.com/coddrago/Heroku
# You can redistribute it and/or modify it under the terms of the GNU AGPLv3
# 🔑 https://www.gnu.org/licenses/agpl-3.0.html

import getpass
from collections import deque
import inspect
import logging
import os
import platform as lib_platform
import random
import time
from io import BytesIO
from urllib.parse import urlsplit

from herokutl.tl.types import Message
from herokutl.types import InputMediaWebPage

from .. import loader, main, utils
from ..inline.types import InlineCall

logger = logging.getLogger(__name__)

DEBUG_MODS_DIR = os.path.join(utils.get_base_dir(), "debug_modules")

if not os.path.isdir(DEBUG_MODS_DIR):
    os.mkdir(DEBUG_MODS_DIR, mode=0o755)

for mod in os.scandir(DEBUG_MODS_DIR):
    os.remove(mod.path)


LEGACY_PING = "<tg-emoji emoji-id=5920515922505765329>⚡️</tg-emoji> <b>𝙿𝚒𝚗𝚐: </b><code>{ping}</code><b> 𝚖𝚜 </b>\n<tg-emoji emoji-id=5900104897885376843>🕓</tg-emoji><b> 𝚄𝚙𝚝𝚒𝚖𝚎: </b><code>{uptime}</code>"
PREVIOUS_DEFAULT_PING = (
    "<b>✦ lafix</b>  ·  Ping\n"
    "<blockquote>↗  <code>{ping} ms</code>\n"
    "◷  <code>{uptime}</code></blockquote>"
)
DEFAULT_PING = (
    PREVIOUS_DEFAULT_PING.replace("✦", utils.get_platform_emoji())
    .replace("◷", '<tg-emoji emoji-id=5900104897885376843>🕓</tg-emoji>')
    .replace("↗", '<tg-emoji emoji-id=5920515922505765329>⚡️</tg-emoji>')
)


@loader.tds
class TestMod(loader.Module):
    """Perform operations based on userbot self-testing"""

    strings = {
        "name": "Tester",
    }

    def config_complete(self):
        if self.config["ping_emoji"] == "✦":
            self.config["ping_emoji"] = utils.get_platform_emoji()
        if self.config["custom_message"] == PREVIOUS_DEFAULT_PING:
            self.config["custom_message"] = DEFAULT_PING

    def __init__(self):
        self._memory = {}
        self._ping_banners = deque()
        self.config = loader.ModuleConfig(
            loader.ConfigValue(
                "force_send_all",
                False,
                (
                    "⚠️ Do not touch, if you don't know what it does!\nBy default, "
                    " Heroku will try to determine, which client caused logs. E.g. there"
                    " is a module TestModule installed on Client1 and TestModule2 on"
                    " Client2. By default, Client2 will get logs from TestModule2, and"
                    " Client1 will get logs from TestModule. If this option is enabled,"
                    " Heroku will send all logs to Client1 and Client2, even if it is"
                    " not the one that caused the log."
                ),
                validator=loader.validators.Boolean(),
                on_change=self._pass_config_to_logger,
            ),
            loader.ConfigValue(
                "tglog_level",
                "ERROR",
                (
                    "⚠️ Do not touch, if you don't know what it does!\n"
                    "Minimal loglevel for records to be sent in Telegram."
                ),
                validator=loader.validators.Choice(
                    ["ALL", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL", "DISABLE"]
                ),
                on_change=self._pass_config_to_logger,
            ),
            loader.ConfigValue(
                "ignore_common",
                True,
                "Ignore common errors (e.g. 'TypeError' in telethon)",
                validator=loader.validators.Boolean(),
                on_change=self._pass_config_to_logger,
            ),
            loader.ConfigValue(
                "disable_internet_warn",
                False,
                "Ignore all internet errors",
                validator=loader.validators.Boolean(),
            ),
            loader.ConfigValue(
                "custom_message",
                DEFAULT_PING,
                lambda: (
                    self.strings["configping"]
                    + (
                        "\n"
                        + self.strings["configpingph"].format(
                            "\n" + utils.config_placeholders()
                        )
                        if utils.config_placeholders()
                        else ""
                    )
                ),
                validator=loader.validators.String(),
            ),
            loader.ConfigValue(
                "hint",
                None,
                lambda: self.strings["hint"],
                validator=loader.validators.String(),
            ),
            loader.ConfigValue(
                "ping_emoji",
                utils.get_platform_emoji(),
                lambda: self.strings["ping_emoji"],
                validator=loader.validators.String(),
            ),
            loader.ConfigValue(
                "banner_url",
                None,
                lambda: self.strings["banner_url"],
                validator=loader.validators.RandomLink(),
            ),
            loader.ConfigValue(
                "quote_media",
                False,
                "Switch preview media to quote in ping",
                validator=loader.validators.Boolean(),
            ),
            loader.ConfigValue(
                "rich_mode",
                True,
                lambda: self.strings["_cfg_rich_mode"],
                validator=loader.validators.Boolean(),
            ),
            loader.ConfigValue(
                "invert_media",
                False,
                "Switch preview invert media in ping",
                validator=loader.validators.Boolean(),
            ),
        )

    def _pass_config_to_logger(self):
        logging.getLogger().handlers[0].force_send_all = self.config["force_send_all"]
        logging.getLogger().handlers[0].tg_level = {
            "ALL": 0,
            "DEBUG": 10,
            "INFO": 20,
            "WARNING": 30,
            "ERROR": 40,
            "CRITICAL": 50,
            "DISABLE": 50000,
        }[self.config["tglog_level"]]
        logging.getLogger().handlers[0].ignore_common = self.config["ignore_common"]

    @loader.command()
    async def clearlogs(self, message: Message):
        for handler in logging.getLogger().handlers:
            handler.buffer = []
            handler.handledbuffer = []
            handler.tg_buff = []

        await utils.answer(message, self.strings["logs_cleared"])

    @loader.command()
    async def logs(
        self,
        message: Message | InlineCall,
        force: bool = False,
        lvl: int | None = None,
    ):
        raw_args = utils.get_args_raw(message) if isinstance(message, Message) else ""
        args = raw_args.split()
        if "-f" in args or "--force" in args:
            force = True
            args = [arg for arg in args if arg not in {"-f", "--force"}]

        if not isinstance(lvl, int):
            if args:
                try:
                    try:
                        lvl = int(args[0])
                    except ValueError:
                        lvl = getattr(logging, args[0].upper(), None)
                except IndexError:
                    lvl = None
            else:
                lvl = None

        if not isinstance(lvl, int):
            if force:
                await utils.answer(message, self.strings["set_loglevel"])
                return

            try:
                if self.inline.init_complete:
                    await utils.answer(
                        message,
                        self.strings["choose_loglevel"],
                        reply_markup=utils.chunks(
                            [
                                {
                                    "text": name,
                                    "callback": self.logs,
                                    "args": (False, level),
                                }
                                for name, level in [
                                    ("🚫 Critical", 50),
                                    ("🚫 Error", 40),
                                    ("⚠️ Warning", 30),
                                    ("ℹ️ Info", 20),
                                    ("⚠️ Debug", 10),
                                    ("🧑‍💻 All", 0),
                                ]
                            ],
                            2,
                        )
                        + [[{"text": self.strings["cancel"], "action": "close"}]],
                    )
                else:
                    raise
            except Exception as e:
                await utils.answer(message, self.strings["set_loglevel"] + f"\n{e}")

            return

        logs = "\n\n".join(
            [
                "\n".join(
                    handler.dumps(lvl, client_id=self._client.tg_id)
                    if "client_id" in inspect.signature(handler.dumps).parameters
                    else handler.dumps(lvl)
                )
                for handler in logging.getLogger().handlers
            ]
        )

        named_lvl = (
            lvl
            if lvl not in logging._levelToName
            else logging._levelToName[lvl]  # skipcq: PYL-W0212
        )

        if lvl < logging.WARNING and not force:
            try:
                if not self.inline.init_complete:
                    raise

                cfg = {
                    "text": self.strings["confidential"].format(named_lvl),
                    "reply_markup": [
                        {
                            "text": self.strings["send_anyway"],
                            "callback": self.logs,
                            "args": [True, lvl],
                        },
                        {"text": self.strings["cancel"], "action": "close"},
                    ],
                }
                if isinstance(message, Message):
                    if not await self.inline.form(**cfg, message=message):
                        raise
                else:
                    await message.edit(**cfg)
            except Exception:
                await utils.answer(
                    message,
                    self.strings["confidential_text"].format(named_lvl),
                )

            return

        if len(logs) <= 2:
            await utils.answer(
                message,
                self.strings["no_logs"].format(named_lvl),
                **(
                    {}
                    if force
                    else {
                        "reply_markup": {
                            "text": self.strings["back"],
                            "callback": self.logs,
                        },
                    }
                ),
            )
            return

        logs = self.lookup("evaluator").censor(logs)

        logs = BytesIO(logs.encode("utf-8"))
        logs.name = "lafix-logs.txt"

        ghash = utils.get_git_hash()

        other = (
            *main.__version__,
            (
                " <a"
                f' href="https://github.com/betakanal/lafix/commit/{ghash}">@{ghash[:8]}</a>'
                if ghash
                else ""
            ),
        )

        caption = self.strings["logs_caption"].format(named_lvl, *other)

        if isinstance(message, Message):
            await utils.answer(
                message,
                caption,
                file=logs,
            )
        else:
            await self._client.send_file(
                message.form["chat"],
                logs,
                caption=caption,
                reply_to=message.form["top_msg_id"],
            )
            await message.delete()

    @loader.command()
    async def suspend(self, message: Message):
        try:
            time_sleep = float(utils.get_args_raw(message))
            if time_sleep > 86400 * 365 * 100:
                await utils.answer(message, self.strings["suspend_invalid_time"])
            else:
                await utils.answer(
                    message,
                    self.strings["suspended"].format(time_sleep),
                )
                time.sleep(time_sleep)
        except ValueError:
            await utils.answer(message, self.strings["suspend_invalid_time"])

    def _allow_ping_banner(self):
        now = time.monotonic()
        while self._ping_banners and now - self._ping_banners[0] >= 60:
            self._ping_banners.popleft()
        if len(self._ping_banners) >= 5:
            return False
        self._ping_banners.append(now)
        return True

    async def _ping_text(self, message, ms, uptime, ru):
        title = f"{utils.get_platform_emoji()} lafix  ·  Telegram"
        latency, online, unit = (
            ("Отклик", "Время работы", "мс") if ru else ("Latency", "Uptime", "ms")
        )
        rows = (
            ('<tg-emoji emoji-id=5920515922505765329>⚡️</tg-emoji>  ' + latency, f"{ms:g} {unit}"),
            ('<tg-emoji emoji-id=5900104897885376843>🕓</tg-emoji>  ' + online, uptime),
        )
        if self.config["rich_mode"]:
            table = "".join(
                f"<tr><td><b>{key}</b></td><td><code>{value}</code></td></tr>"
                for key, value in rows
            )
            try:
                return await utils.answer(
                    message, rich_message=f"<h2>{title}</h2><table>{table}</table>"
                )
            except Exception:
                logger.debug("Rich ping unavailable", exc_info=True)
        body = "\n".join(f"<b>{k}</b>   <code>{v}</code>" for k, v in rows)
        return await utils.answer(message, f"<b>{title}</b>\n<blockquote>{body}</blockquote>")

    @loader.command()
    async def ping(self, message: Message):
        """Measure Telegram latency. Use -text for a compact report."""
        text_only = "-text" in utils.get_args_raw(message).split()
        start = time.perf_counter_ns()
        message = await utils.answer(message, self.config["ping_emoji"])
        ms = round((time.perf_counter_ns() - start) / 10**6, 3)
        standard = self.config["custom_message"] in (DEFAULT_PING, LEGACY_PING)
        allow_banner = not text_only and self._allow_ping_banner()
        lang = str(self._db.get("heroku.translations", "lang", "ru"))
        ru = lang.startswith(("ru", "tiktok", "pz"))
        uptime = utils.formatted_uptime()
        if not allow_banner:
            return await self._ping_text(message, ms, utils.escape_html(uptime), ru)
        if standard and not self.config["banner_url"]:
            try:
                from ..device_cards import ping_card

                card = await utils.run_sync(ping_card, ms, uptime, ru)
                await message.edit("", file=card)
                return
            except Exception:
                logger.debug("Ping banner unavailable", exc_info=True)
                return await self._ping_text(message, ms, utils.escape_html(uptime), ru)
        # RandomLinkList selects a new entry on every str() call.
        url = str(self.config["banner_url"] or "")
        animated = urlsplit(url).path.lower().endswith((".mp4", ".gif", ".mov", ".webm"))
        rich = self.config["rich_mode"] and not animated
        banner = url or None
        if standard and url:
            if self.config["rich_mode"]:
                try:
                    from ..info_card import ping_article

                    await ping_article(message, url, animated, ms, ru)
                    return
                except Exception:
                    logger.debug("Falling back to a captioned ping banner", exc_info=True)
            unit = "мс" if ru else "ms"
            caption = (
                '<tg-emoji emoji-id=5920515922505765329>⚡️</tg-emoji> '
                f"<code>{ms:g} {unit}</code>"
            )
            return await utils.answer_with_media_fallback(
                message, caption, file=url, invert_media=self.config["invert_media"]
            )
        if url and self.config["quote_media"] and not animated:
            banner = InputMediaWebPage(url, optional=True)

        data = {
            "ping": ms,
            "uptime": uptime,
            "ping_hint": (
                (self.config["hint"]) if random.choice([0, 0, 1]) == 1 else ""
            ),
            "hostname": lib_platform.node(),
            "user": getpass.getuser(),
            "platform": utils.get_platform_name(),
            "img": (
                f'<img src="{utils.escape_html(url)}"/>'
                if rich and url
                else ""
            ),
        }
        template = self.config["custom_message"]
        if template == LEGACY_PING:
            template = DEFAULT_PING
        data = await utils.get_placeholders(data, template)
        try:
            placeholders_msg = template.format(**data)
        except KeyError:
            logger.exception("Missing placeholder in custom_message")
            placeholders_msg = "<tg-emoji emoji-id=5210952531676504517>🚫</tg-emoji>"
        if rich:
            if url and "{img}" not in template:
                placeholders_msg = data["img"] + placeholders_msg
            rich_message = placeholders_msg.replace("\r\n", "<br>").replace(
                "\n", "<br>"
            )
            await utils.answer_with_media_fallback(
                message,
                rich_message=rich_message,
            )
            return

        await utils.answer_with_media_fallback(
            message,
            placeholders_msg,
            file=banner,
            invert_media=self.config["invert_media"],
        )

    async def client_ready(self):
        self._content_channel_id = await utils.wait_for_content_channel(self._db)
        self.logchat = int(f"-100{self._content_channel_id}")
        logging.getLogger().handlers[0].install_tg_log(self)
        logger.debug("Bot logging installed for %s", self.logchat)

        self._pass_config_to_logger()
