import ast
import asyncio
import html
import inspect
import re
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock


class HelpTables(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tree = ast.parse(Path("heroku/modules/help.py").read_text(encoding="utf8"))
        methods = [n for n in ast.walk(tree)
                   if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                   and n.name in ("_table", "_send_table", "help", "modhelp", "_module_name")]
        for method in methods:
            method.decorator_list = []
        self.send = AsyncMock()
        utils = NS(answer_with_media_fallback=self.send, escape_html=html.escape,
                   get_args_raw=lambda msg: msg, module_placeholders=lambda _: [],
                   help_placeholders=lambda *_: [], run_sync=asyncio.to_thread)
        self.ns = dict(globals(), utils=utils, logger=Mock(), Message=str,
                       __package__="heroku.modules",
                       loader=NS(Library=type("Library", (), {})))
        exec(compile(ast.Module(methods, []), "help", "exec"), self.ns)
        self.mods = [
            NS(strings={"name": name}, __origin__=origin, inline_handlers={},
               commands={"ping": NS(__doc__="Check <latency>")})
            for name, origin in [("Tester", "<core>"), ("A&B", "local")]
        ]
        self.bot = NS(
            config=dict(rich_mode=True, banner_url=None, desc_icon="✦", core_emoji="◆",
                        plain_emoji="◆", command_emoji="◆", invert_media=False,
                        show_preview_in_help=False),
            strings=dict(all_header="{} / {}", rich_core="Core", rich_modules="Extra",
                         rich_commands="Commands", core_notice="Built in"),
            _module_name=self.ns["_module_name"], get=lambda *_: [], get_prefix=lambda: "8", find_aliases=lambda _: ["p"],
            lookup=lambda _: NS(fully_loaded=True),
            allmodules=NS(modules=self.mods, check_security=AsyncMock(return_value=True)),
            _db=Mock(get=Mock(return_value="ru")),
        )

    async def test_sections_and_fallback(self):
        for args, count in [("", 2), ("-c", 1), ("-l", 1)]:
            await self.ns["help"](self.bot, args)
            body = self.send.await_args.kwargs["rich_message"]
            self.assertEqual(body.count("<details>"), count)
            self.assertIn("<tg-emoji emoji-id=5870772616305839506>👥</tg-emoji>", body)
            self.assertEqual("<b>Tester</b>: (ping)" in body, args != "-l")
            self.assertEqual("<b>A&amp;B</b>: (ping)" in body, args != "-c")
        self.send.side_effect = [ValueError(), None]
        await self.ns["help"](self.bot, "")
        self.assertIn("<blockquote expandable>", self.send.await_args.args[1])

    async def test_module(self):
        self.mods[0].strings = lambda _: "Tester"
        self.bot.lookup = lambda _: self.mods[0]
        await self.ns["modhelp"](self.bot, None, "Tester")
        body = self.send.await_args.kwargs["rich_message"]
        self.assertIn("<code>8ping</code><br><code>8p</code>", body)
        self.assertIn("<td>Check &lt;latency&gt;</td>", body)

    async def test_banner_uses_userbot_client(self):
        from unittest.mock import patch

        from heroku import device_cards, info_card

        with patch.object(device_cards, "render", return_value=[b"banner"]), \
             patch.object(info_card, "send_with_banner", new_callable=AsyncMock) as sender:
            await self.ns["help"](self.bot, "")
        sender.assert_awaited_once()
        self.send.assert_not_awaited()
